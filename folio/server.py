"""本地网页界面：复用同一套阶段函数，只做界面和任务调度。"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from . import cnki, llm, paths, settings, stages
from .archive import archive as archive_stage
from .config import Config, load
from .state import STAGES, State
from .summarize import summarize as summarize_stage
from .translate import translate as translate_stage

WEB_DIR = paths.bundle_root() / "folio" / "web"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}
TEXT_KINDS = {"md": "{slug}.md", "zh": "{slug}.zh.md", "summary": "{slug}.summary.md"}


class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.lines: list[str] = []
        self.running = False
        self.name = ""
        self.total = 0
        self.done = 0
        self.label = ""
        self.started_at = 0.0

    def log(self, message) -> None:
        with self.lock:
            self.lines.append(str(message))
            if len(self.lines) > 500:
                del self.lines[:200]

    def progress(self, done, total=None, label: str = "") -> None:
        with self.lock:
            if total:
                self.total = int(total)
            self.done = max(0, int(done))
            if label:
                self.label = str(label)

    def start(self, name: str, fn) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running, self.name, self.lines = True, name, []
            self.total, self.done, self.label = 0, 0, ""
            self.started_at = time.time()
        self.log(f"开始：{name}")

        def runner() -> None:
            try:
                fn()
            except Exception as exc:  # 界面要看到失败原因，不能静默
                self.log(f"[错误] {exc}")
            finally:
                with self.lock:
                    self.running, self.name = False, ""

        threading.Thread(target=runner, daemon=True).start()
        return True

    def snapshot(self) -> dict:
        with self.lock:
            if self.total:
                percent = int(self.done / self.total * 100)
            else:
                percent = 0 if self.running else 100
            return {
                "running": self.running,
                "name": self.name,
                "lines": self.lines[-150:],
                "done": self.done,
                "total": self.total,
                "label": self.label,
                "percent": min(100, percent),
                "elapsed": int(time.time() - self.started_at) if self.running and self.started_at else 0,
            }


JOB = Job()


def _load(cfg_path: str) -> tuple[Config, State]:
    cfg = load(cfg_path)
    cfg.ensure_dirs()
    return cfg, State.load(cfg.state_path)


def _stage_detail(state: State, slug: str, stage: str) -> dict:
    entry = state.stage(slug, stage) or {}
    paper = state.papers.get(slug, {})
    return {
        "ok": entry.get("ok"),
        "at": entry.get("at"),
        "error": entry.get("error"),
        "artifact": entry.get("artifact"),
        "pages": entry.get("pages"),
        "chunks": entry.get("chunks"),
        "warnings": entry.get("warnings") or [],
        "note": entry.get("note"),
        "reason": entry.get("reason"),
        "zotero_key": entry.get("zotero_key") or paper.get("zotero_key"),
    }


def state_payload(cfg_path: str) -> dict:
    cfg, state = _load(cfg_path)
    papers = []
    for slug, paper in state.papers.items():
        detail = {stage: _stage_detail(state, slug, stage) for stage in STAGES}
        papers.append(
            {
                "slug": slug,
                "title": paper.get("title") or slug,
                "author": paper.get("author") or "",
                "category": paper.get("category") or "其他",
                "source": paper.get("source") or "",
                "date": paper.get("date") or "",
                "database": paper.get("database") or "",
                "pdf_path": paper.get("pdf_path") or "",
                "note_path": paper.get("note_path") or "",
                "marks": {stage: detail[stage]["ok"] for stage in STAGES},
                "stages": detail,
                "confidence": (state.stage(slug, "summarize") or {}).get("confidence"),
                "error": next((info.get("error") for info in detail.values() if info.get("error")), None),
                "has_summary": (cfg.md_dir / f"{slug}.summary.md").exists(),
            }
        )
    return {
        "topic": cfg.topic,
        "root": str(cfg.library_root),
        "vault": str(cfg.get("obsidian.vault", "") or ""),
        "zotero": bool(cfg.get("zotero.enabled", False)),
        "obsidian": bool(cfg.get("obsidian.enabled", True)),
        "key_ok": llm.key_ready(cfg),
        "config_path": str(cfg.path),
        "env_path": str(cfg.env_path()),
        "translate_enabled": bool(cfg.get("translate.enabled", False)),
        "model": llm.model_name(cfg),
        "endpoint": llm.endpoint(cfg),
        "papers": papers,
        "busy": JOB.running,
        "cnki": {
            "databases": list(cfg.get("cnki.databases") or []),
            "interval": float(cfg.get("cnki.interval", 10) or 10),
            "max_pages": int(cfg.get("cnki.max_pages", 3) or 3),
        },
        "categories": cfg.categories,
    }


def _probe_endpoint(cfg: Config) -> tuple[str, str]:
    base = llm.endpoint(cfg)
    headers = {}
    key = llm.api_key(cfg)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        response = requests.get(base.rstrip("/") + "/models", headers=headers, timeout=3)
    except requests.RequestException as exc:
        if llm.key_ready(cfg):
            return "warn", f"{base} 连不上（{exc.__class__.__name__}），翻译和摘要会失败"
        return "bad", f"{base} 连不上，而且没配 key"
    if response.status_code == 200:
        return "ok", f"{base} 可达 · 模型 {llm.model_name(cfg)}"
    if response.status_code in (401, 403):
        return "warn", f"{base} 可达，但 key 被拒（HTTP {response.status_code}）"
    if response.status_code in (404, 405, 501):
        return "ok", f"{base} 在线（不提供 /models 列表，不影响对话）"
    return "warn", f"{base} 返回 HTTP {response.status_code}"


def _probe_browser(cfg: Config) -> tuple[str, str]:
    """真的试一次：Chrome 通道看调试端口，Safari 通道看 Apple Events JS。"""
    try:
        drv = cnki.use_driver(cfg)
        return drv.probe()
    except Exception as exc:  # 探测本身不能把体检搞崩
        return "warn", f"浏览器通道不可用：{exc}"


def _probe_zotero(cfg: Config) -> tuple[str, str]:
    if not cfg.get("zotero.enabled"):
        return "off", "未启用，归档只写 Obsidian"
    missing = [key for key in ("ZOTERO_API_KEY", "ZOTERO_USER_ID") if not (os.environ.get(key) or "").strip()]
    if missing:
        return "warn", "已启用，但缺 " + "、".join(missing) + f"（填在 {cfg.env_path()}）"
    return "ok", "已启用，key 已配置"


def _probe_obsidian(cfg: Config) -> tuple[str, str]:
    if not cfg.get("obsidian.enabled", True):
        return "off", "未启用，归档只写 Zotero"
    vault = cfg.path_value("obsidian.vault")
    if vault is None:
        return "warn", "已启用但没填 vault 路径"
    if not vault.is_dir():
        return "bad", f"vault 路径不存在：{vault}"
    return "ok", f"{vault} → {cfg.get('obsidian.root', '文献库')}/{cfg.topic}"


def health_payload(cfg_path: str) -> dict:
    cfg, _state = _load(cfg_path)
    items = []

    try:
        cfg.ensure_dirs()
        probe = cfg.work_dir / ".folio_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        items.append({"id": "library", "label": "文献库目录", "status": "ok", "detail": str(cfg.library_root)})
    except OSError as exc:
        items.append({"id": "library", "label": "文献库目录", "status": "bad", "detail": f"不可写：{exc}"})

    status, detail = _probe_endpoint(cfg)
    items.append({"id": "endpoint", "label": "模型端点", "status": status, "detail": detail})

    status, detail = _probe_browser(cfg)
    items.append({"id": "browser", "label": "浏览器通道", "status": status, "detail": detail})

    status, detail = _probe_zotero(cfg)
    items.append({"id": "zotero", "label": "Zotero", "status": status, "detail": detail})

    status, detail = _probe_obsidian(cfg)
    items.append({"id": "obsidian", "label": "Obsidian", "status": status, "detail": detail})

    pdfs = len(list(cfg.pdf_dir.rglob("*.pdf")))
    items.append({"id": "pdf", "label": "pdf/ 目录", "status": "ok" if pdfs else "off", "detail": f"{pdfs} 个 PDF"})

    return {"at": time.strftime("%H:%M:%S"), "items": items}


def _inside_library(cfg: Config, raw: str) -> Path:
    target = Path(raw).expanduser().resolve()
    root = cfg.library_root.resolve()
    if target != root and root not in target.parents:
        raise ValueError("只能打开文献库目录里的产物")
    if not target.exists():
        raise ValueError("这个路径还不存在")
    return target


def reveal(cfg: Config, raw: str) -> None:
    target = _inside_library(cfg, raw)
    if sys.platform == "darwin":
        args = ["open", "-R", str(target)] if target.is_file() else ["open", str(target)]
    else:
        args = ["xdg-open", str(target if target.is_dir() else target.parent)]
    subprocess.run(args, check=False, timeout=20)


class Handler(BaseHTTPRequestHandler):
    cfg_path = ""

    def log_message(self, *args) -> None:  # 终端里不刷访问日志
        pass

    def _send(self, body: bytes, code: int = 200, ctype: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode(), code)

    def _static(self, rel: str) -> None:
        target = (WEB_DIR / rel).resolve()
        if WEB_DIR.resolve() not in target.parents or not target.is_file():
            return self._json({"error": "not found"}, 404)
        ctype = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        return self._send(target.read_bytes(), ctype=ctype)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/api/state":
            try:
                return self._json(state_payload(self.cfg_path))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if parsed.path == "/api/job":
            return self._json(JOB.snapshot())
        if parsed.path == "/api/health":
            try:
                return self._json(health_payload(self.cfg_path))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if parsed.path == "/api/settings":
            try:
                cfg, _state = _load(self.cfg_path)
                return self._json(settings.read(cfg))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if parsed.path == "/api/cnki/last":
            cfg, _state = _load(self.cfg_path)
            return self._json(cnki.last_result(cfg) or {})
        if parsed.path in ("/api/note", "/api/file"):
            kind = (query.get("type") or query.get("kind") or [""])[0]
            if parsed.path == "/api/note" and not kind:
                kind = "summary"
            slug = (query.get("slug") or [""])[0]
            pattern = TEXT_KINDS.get(kind)
            if not pattern or not slug:
                return self._json({"error": "参数不全"}, 400)
            cfg, _state = _load(self.cfg_path)
            target = cfg.md_dir / pattern.format(slug=slug)
            if not target.exists():
                names = {"md": "Markdown 原文", "zh": "中文译文", "summary": "摘要"}
                return self._json({"error": f"这篇还没有{names.get(kind, '文件')}"}, 404)
            return self._send(target.read_text(encoding="utf-8").encode(), ctype="text/plain; charset=utf-8")
        if parsed.path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        return self._static(parsed.path.lstrip("/") or "index.html")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "请求体不是 JSON"}, 400)

        cfg_path = self.cfg_path
        force = bool(data.get("force"))
        slugs = [str(item) for item in (data.get("slugs") or []) if str(item).strip()] or None

        def stage_job(label: str, fn):
            def runner() -> None:
                cfg, state = _load(cfg_path)
                fn(cfg, state)

            name = f"{label} · {len(slugs)} 篇" if slugs else label
            return self._json({"started": JOB.start(name, runner)})

        actions = {
            "/api/scan": lambda: stage_job("扫描 PDF", lambda cfg, state: stages.scan(cfg, state, log=JOB.log)),
            "/api/convert": lambda: stage_job(
                "PDF 转 Markdown",
                lambda cfg, state: stages.convert(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress),
            ),
            "/api/translate": lambda: stage_job(
                "英译中",
                lambda cfg, state: translate_stage(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress),
            ),
            "/api/summarize": lambda: stage_job(
                "生成摘要",
                lambda cfg, state: summarize_stage(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress),
            ),
            "/api/archive": lambda: stage_job(
                "归档",
                lambda cfg, state: archive_stage(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress),
            ),
        }

        if path == "/api/settings":
            if JOB.running:
                return self._json({"error": "有任务在跑，等它跑完再改设置"}, 409)
            try:
                cfg, _state = _load(cfg_path)
                result = settings.apply(cfg, data)
                fresh, _ = _load(cfg_path)
                result.update({"settings": settings.read(fresh)})
                return self._json(result)
            except Exception as exc:
                return self._json({"error": str(exc)}, 400)

        if path in actions:
            return actions[path]()

        if path == "/api/cnki/open":
            cfg, _state = _load(cfg_path)
            try:
                return self._json(cnki.open_home(cfg))
            except cnki.CNKIError as exc:
                return self._json({"error": str(exc)}, 500)

        if path == "/api/cnki/collect":
            cfg, _state = _load(cfg_path)
            try:
                return self._json(cnki.collect_checked(cfg))
            except cnki.CNKIError as exc:
                return self._json({"error": str(exc)}, 500)

        if path == "/api/cnki/preflight":
            cfg, _state = _load(cfg_path)
            try:
                return self._json(cnki.preflight(cfg))
            except cnki.CNKIError as exc:
                return self._json({"safari": "bad", "note": str(exc), "login": "unknown"})

        if path == "/api/cnki/verify":
            cfg, _state = _load(cfg_path)
            try:
                return self._json(cnki.verify(cfg))
            except cnki.CNKIError as exc:
                return self._json({"ready": False, "login": "unknown", "note": str(exc)})

        if path == "/api/cnki/login":
            cfg, _state = _load(cfg_path)
            try:
                return self._json(cnki.open_login(cfg))
            except cnki.CNKIError as exc:
                return self._json({"error": str(exc)}, 500)

        if path == "/api/cnki/last":
            cfg, _state = _load(cfg_path)
            return self._json(cnki.last_result(cfg) or {})

        if path == "/api/cnki/pick":
            titles = [str(item) for item in (data.get("titles") or []) if str(item).strip()]
            if not titles:
                return self._json({"error": "先勾选要下载的条目"}, 400)
            interval = data.get("interval")

            def run_pick() -> None:
                cfg, state = _load(cfg_path)
                gap = float(interval) if interval not in (None, "") else None
                cnki.pick(titles, cfg, state, interval=gap, log=JOB.log, progress=JOB.progress)

            return self._json({"started": JOB.start(f"下载勾选 {len(titles)} 篇", run_pick)})

        if path == "/api/cnki":
            keyword = str(data.get("keyword") or "").strip()
            if not keyword:
                return self._json({"error": "先填检索词"}, 400)
            pages = max(1, int(data.get("pages") or 1))
            limit = max(0, int(data.get("limit") or 10))
            dry_run = bool(data.get("dry_run"))
            databases = data.get("databases")
            databases = [str(item) for item in databases] if isinstance(databases, list) else None
            interval = data.get("interval")

            def run_cnki() -> None:
                cfg, state = _load(cfg_path)
                gap = float(interval) if interval not in (None, "") else None
                cnki.run(
                    keyword,
                    cfg,
                    state,
                    pages=pages,
                    limit=limit,
                    dry_run=dry_run,
                    databases=databases,
                    interval=gap,
                    log=JOB.log,
                    progress=JOB.progress,
                )

            name = f"知网{'预检' if dry_run else '下载'}：{keyword}"
            return self._json({"started": JOB.start(name, run_cnki)})

        if path == "/api/run":
            def run_all() -> None:
                cfg, state = _load(cfg_path)
                stages.scan(cfg, state, log=JOB.log)
                stages.convert(cfg, state, force=force, log=JOB.log, progress=JOB.progress)
                if cfg.get("translate.enabled", False):
                    translate_stage(cfg, state, force=force, log=JOB.log, progress=JOB.progress)
                else:
                    JOB.log("翻译：默认跳过（[translate] enabled = false），摘要直接读原文，省下全文翻译的 token")
                summarize_stage(cfg, state, force=force, log=JOB.log, progress=JOB.progress)
                archive_stage(cfg, state, force=force, log=JOB.log, progress=JOB.progress)

            return self._json({"started": JOB.start("全流程", run_all)})

        if path == "/api/reveal":
            cfg, _state = _load(cfg_path)
            try:
                reveal(cfg, str(data.get("path") or ""))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True})

        return self._json({"error": "not found"}, 404)


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return ""


def _already_running(port: int) -> bool:
    """端口被占时先问一句：是不是我们自己在跑？"""
    try:
        response = requests.get(f"http://127.0.0.1:{port}/api/state", timeout=1.5)
        return response.status_code == 200 and "papers" in response.text
    except requests.RequestException:
        return False


def serve(cfg_path: str | None = None, host: str | None = None, port: int | None = None, open_browser: bool = True) -> None:
    cfg = load(cfg_path)
    Handler.cfg_path = str(cfg.path)
    bind_host = str(host or cfg.get("ui.host", "127.0.0.1") or "127.0.0.1")
    want_port = int(port or cfg.get("ui.port", 8788) or 8788)

    # 端口可能被别的程序占了（macOS 的 AirDrop 就常年占着 8770），
    # 从想要的那个开始往后找十个，别让用户卡在「打不开」上
    httpd = None
    bind_port = want_port
    for candidate in range(want_port, want_port + 10):
        try:
            httpd = ThreadingHTTPServer((bind_host, candidate), Handler)
            bind_port = candidate
            break
        except OSError as exc:
            if _already_running(candidate):
                local = f"http://127.0.0.1:{candidate}/"
                print(f"Folio 已经在 {local} 运行，直接打开界面", flush=True)
                if open_browser:
                    threading.Timer(0.2, lambda: webbrowser.open(local)).start()
                return
            last_error = exc
    if httpd is None:
        raise SystemExit(f"{want_port}–{want_port + 9} 这些端口都起不来（{last_error}）。用 folio ui --port 9000 换一个")

    local_url = f"http://127.0.0.1:{bind_port}/"
    print(f"配置：{cfg.path}", flush=True)
    if bind_port != want_port:
        print(f"端口 {want_port} 被别的程序占了，改用 {bind_port}", flush=True)
    print(f"Folio 界面：{local_url}（Ctrl+C 退出）", flush=True)
    if bind_host not in ("127.0.0.1", "localhost"):
        lan = _lan_ip()
        if lan:
            print(f"已监听 {bind_host}，同一网络的设备可以访问 http://{lan}:{bind_port}/", flush=True)
        print("注意：这个端口没有账号鉴权，只在自己信任的网络里这样开。", flush=True)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(local_url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")
