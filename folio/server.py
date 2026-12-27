"""本地网页界面：复用同一套阶段函数，只做界面和任务调度。

真实模式：所有状态来自磁盘与真实执行结果，不模拟进度、不伪造成功。
"""

from __future__ import annotations

import csv
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import requests

from . import cnki, folders, history, research, dedupe, downloads, imports, llm, notes, obsidian, paths, settings, sources, stages
from .archive import archive as archive_stage
from .config import Config, load
from .evidence import evidence_key
from .llm import DeepSeek, LLMError
from .state import STAGES, State
from .summarize import TEMPLATES, summarize as summarize_stage
from .translate import translate as translate_stage
from .util import read_json, reason, split_pages

VERSION = "0.5.0"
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
TEXT_KINDS = ("md", "zh", "summary")
MAX_BODY_BYTES = 120 * 1024 * 1024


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
        self.id = ""
        self.cancel_requested = False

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
            self.id = uuid.uuid4().hex[:10]
            self.cancel_requested = False
        self.log(f"开始：{name}")

        def runner() -> None:
            try:
                fn()
            except Exception as exc:  # 界面要看到失败原因，不能静默
                self.log(f"[错误] {exc}")
            finally:
                with self.lock:
                    if self.cancel_requested:
                        self.lines.append("任务已取消，已完成的部分保留，可继续运行未完成步骤")
                    self.running, self.name = False, ""

        threading.Thread(target=runner, daemon=True).start()
        return True

    def cancel(self) -> bool:
        with self.lock:
            if not self.running:
                return False
            self.cancel_requested = True
        self.log("收到取消请求，正在停止当前步骤…")
        return True

    def should_stop(self) -> bool:
        with self.lock:
            return self.cancel_requested

    def snapshot(self) -> dict:
        with self.lock:
            if self.total:
                percent = int(self.done / self.total * 100)
            else:
                percent = 0 if self.running else 100
            return {
                "id": self.id,
                "running": self.running,
                "name": self.name,
                "lines": self.lines[-200:],
                "done": self.done,
                "total": self.total,
                "label": self.label,
                "percent": min(100, percent),
                "elapsed": int(time.time() - self.started_at) if self.running and self.started_at else 0,
                "cancel_requested": self.cancel_requested,
            }


JOB = Job()


def _load(cfg_path: str) -> tuple[Config, State]:
    cfg = load(cfg_path)
    cfg.ensure_dirs()
    return cfg, State.load(cfg.state_path)


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _valid_summary(cfg: Config, slug: str, paper: dict | None) -> bool:
    ok, _reason = notes.summary_status(cfg, slug, paper)
    return ok


def _stage_detail(state: State, slug: str, stage: str) -> dict:
    entry = state.stage(slug, stage) or {}
    paper = state.papers.get(slug, {})
    complete = entry.get("ok")
    if stage == "archive" and (entry.get("partial") or paper.get("note_stale")):
        complete = False if entry.get("partial") else None
    return {
        "ok": complete,
        "at": entry.get("at"),
        "error": entry.get("error"),
        "artifact": entry.get("artifact"),
        "pages": entry.get("pages"),
        "chunks": entry.get("chunks"),
        "warnings": entry.get("warnings") or [],
        "note": entry.get("note"),
        "reason": entry.get("reason"),
        "skipped": bool(entry.get("skipped")),
        "template": entry.get("template"),
        "evidence": entry.get("evidence"),
        "targets": entry.get("targets") or {},
        "partial": bool(entry.get("partial")),
        "failed_targets": entry.get("failed_targets") or [],
        "mode": entry.get("mode"),
        "zotero_key": entry.get("zotero_key") or paper.get("zotero_key"),
    }


def _data_boundary(cfg: Config) -> dict:
    return {
        "library_root": str(cfg.library_root),
        "pdf_dir": str(cfg.pdf_dir),
        "md_dir": str(cfg.md_dir),
        "meta_dir": str(cfg.meta_dir),
        "notes_dir": str(notes.notes_dir(cfg)),
        "state_path": str(cfg.state_path),
        "config_path": str(cfg.path),
        "env_path": str(cfg.env_path()),
        "obsidian_vault": str(cfg.get("obsidian.vault", "") or ""),
        "obsidian_enabled": bool(cfg.get("obsidian.enabled", True)),
        "zotero_enabled": bool(cfg.get("zotero.enabled", False)),
        "model_endpoint": llm.endpoint(cfg),
        "model": llm.model_name(cfg),
    }


def state_payload(cfg_path: str) -> dict:
    cfg, state = _load(cfg_path)
    default_tpl = str(cfg.get("summary.template", "general") or "general")
    papers = []
    for slug, paper in state.papers.items():
        detail = {stage: _stage_detail(state, slug, stage) for stage in STAGES}
        has_md = cfg.md_path(slug, paper, "md").is_file()
        if detail["convert"]["ok"] and not has_md:
            detail["convert"].update(ok=False, error="正文文件缺失，请重新转换 PDF")
        user = notes.load_user(cfg, slug)
        archive_entry = detail.get("archive") or {}
        papers.append(
            {
                "slug": slug,
                "title": paper.get("title") or slug,
                "author": paper.get("author") or "",
                "category": paper.get("category") or "其他",
                "source": paper.get("source") or "",
                "date": paper.get("date") or "",
                "database": paper.get("database") or "",
                "url": paper.get("url") or "",
                "doi": paper.get("doi") or "",
                "source_id": paper.get("source_id") or "",
                "sha256": paper.get("sha256") or "",
                "pdf_path": paper.get("pdf_path") or "",
                "note_path": paper.get("note_path") or "",
                "marks": {stage: detail[stage]["ok"] for stage in STAGES},
                "stages": detail,
                "confidence": (state.stage(slug, "summarize") or {}).get("confidence"),
                "error": next((info.get("error") for info in detail.values() if info.get("error")), None),
                "has_md": has_md,
                "has_zh": cfg.md_path(slug, paper, "zh").exists(),
                "has_summary": _valid_summary(cfg, slug, paper),
                "template": paper.get("template") or default_tpl,
                "note_stale": bool(paper.get("note_stale")),
                "possible_duplicates": paper.get("possible_duplicates") or [],
                "possible_reasons": paper.get("possible_reasons") or [],
                "source_type": paper.get("source_type") or "",
                "has_user_notes": bool((user.get("notes") or "").strip()),
                "has_summary_edit": bool((user.get("summary_edit") or "").strip()),
                "archive_targets": archive_entry.get("targets") or {},
                "archive_mode": archive_entry.get("mode"),
                "archive_partial": bool(archive_entry.get("partial")),
                "archive_skipped": bool(archive_entry.get("skipped")),
                "evidence": (detail.get("summarize") or {}).get("evidence"),
            }
        )
    dup_groups = dedupe.duplicates(state)
    return {
        "app_mode": "real",
        "version": VERSION,
        "topic": cfg.topic,
        "root": str(cfg.library_root),
        "vault": str(cfg.get("obsidian.vault", "") or ""),
        "zotero": bool(cfg.get("zotero.enabled", False)),
        "obsidian": bool(cfg.get("obsidian.enabled", True)),
        "key_ok": llm.key_ready(cfg),
        "config_path": str(cfg.path),
        "env_path": str(cfg.env_path()),
        "translate_enabled": bool(cfg.get("translate.enabled", False)),
        "translate_backfill": bool(cfg.get("translate.backfill", False)),
        "model": llm.model_name(cfg),
        "endpoint": llm.endpoint(cfg),
        "template_default": default_tpl,
        "templates": [{"id": key, "label": value["label"]} for key, value in TEMPLATES.items()],
        "papers": papers,
        "busy": JOB.running,
        "job_id": JOB.id,
        "cancel_requested": JOB.cancel_requested,
        "cnki": {
            "databases": list(cfg.get("cnki.databases") or []),
            "interval": float(cfg.get("cnki.interval", 10) or 10),
            "max_pages": int(cfg.get("cnki.max_pages", 3) or 3),
        },
        "categories": cfg.categories,
        "data_boundary": _data_boundary(cfg),
        "duplicates": [{"slugs": group, "titles": [state.papers[s].get("title") or s for s in group]} for group in dup_groups],
    }


def _probe_endpoint(cfg: Config) -> tuple[str, str, str]:
    base = llm.endpoint(cfg)
    if not llm.key_ready(cfg):
        return "unconfigured", f"还没配置模型 key（填在 {cfg.env_path()}）", "到设置里填 key，或改用本机 Ollama 地址"
    headers = {"Authorization": f"Bearer {llm.api_key(cfg)}"}
    try:
        response = requests.get(base.rstrip("/") + "/models", headers=headers, timeout=3)
    except requests.RequestException as exc:
        return "bad", f"{base} 连不上（{exc.__class__.__name__}）", "检查网络或模型地址；翻译和摘要依赖它"
    if response.status_code == 200:
        return "ok", f"{base} 可达 · 模型 {llm.model_name(cfg)}", ""
    if response.status_code in (401, 403):
        return "bad", f"{base} 可达，但 key 被拒（HTTP {response.status_code}）", "到设置里换一个有效的 key"
    if response.status_code in (404, 405, 501):
        return "ok", f"{base} 在线（不提供 /models 列表，不影响对话）", "可用「测试模型」发一条真实消息确认"
    return "bad", f"{base} 返回 HTTP {response.status_code}", "检查模型地址是否写对"


def _probe_browser(cfg: Config) -> tuple[str, str, str]:
    """真的试一次：Chrome 通道看调试端口，Safari 通道看 Apple Events JS。"""
    try:
        drv = cnki.use_driver(cfg)
        status, detail = drv.probe()
        if status == "ok":
            return "ok", detail, ""
        return "bad", detail, "知网下载需要本机 Chrome/Safari 通道；不下载也能用「导入 PDF」完成其余流程"
    except Exception as exc:  # 探测本身不能把体检搞崩
        return "bad", f"浏览器通道不可用：{exc}", "不影响导入 PDF、摘要、对比与导出"


def _probe_zotero(cfg: Config) -> tuple[str, str, str]:
    from .zotero import Zotero, ZoteroError

    if not cfg.get("zotero.enabled"):
        return "off", "未启用，归档只写 Obsidian", ""
    missing = [key for key in ("ZOTERO_API_KEY", "ZOTERO_USER_ID") if not (os.environ.get(key) or "").strip()]
    if missing:
        return "unconfigured", "已启用，但缺 " + "、".join(missing), f"到设置里补填（{cfg.env_path()}）"
    try:
        zotero = Zotero.from_config(cfg)
        if zotero is None:
            return "unconfigured", "Zotero 配置不完整", "到设置里补填 Zotero key 与 userID"
        zotero.collections()
        return "ok", "已连接 Zotero API", ""
    except ZoteroError as exc:
        return "bad", f"连接失败：{exc}", "检查 key / userID 与网络"
    except Exception as exc:
        return "bad", f"连接失败：{reason(exc)}", "检查 key / userID 与网络"


def _probe_obsidian(cfg: Config) -> tuple[str, str, str]:
    if not cfg.get("obsidian.enabled", True):
        return "off", "未启用，归档只写 Zotero", ""
    vault = cfg.path_value("obsidian.vault")
    if vault is None:
        return "unconfigured", "已启用但没填 vault 路径", "到设置里选择 Obsidian 库目录"
    if not vault.is_dir():
        return "bad", f"vault 路径不存在：{vault}", "到设置里改成真实存在的库目录"
    return "ok", f"{vault} → {cfg.get('obsidian.root', '文献库')}/{cfg.topic}", ""


def health_payload(cfg_path: str) -> dict:
    cfg, _state = _load(cfg_path)
    items = []
    now = time.strftime("%H:%M:%S")

    def add(item_id: str, label: str, status: str, detail: str, next_step: str = "") -> None:
        items.append({"id": item_id, "label": label, "status": status, "detail": detail, "next": next_step, "checked_at": now})

    try:
        cfg.ensure_dirs()
        probe = cfg.work_dir / ".folio_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("library", "文献库目录", "ok", str(cfg.library_root))
    except OSError as exc:
        add("library", "文献库目录", "bad", f"不可写：{exc}", "到设置里换一个有写权限的目录")

    add("endpoint", "模型端点", *_probe_endpoint(cfg))
    add("browser", "浏览器通道（知网下载）", *_probe_browser(cfg))
    add("zotero", "Zotero", *_probe_zotero(cfg))
    add("obsidian", "Obsidian", *_probe_obsidian(cfg))

    pdfs = len(list(cfg.pdf_dir.rglob("*.pdf")))
    add("pdf", "pdf/ 目录", "ok" if pdfs else "off", f"{pdfs} 个 PDF", "" if pdfs else "导入 PDF 或从知网下载后这里会更新")

    return {"at": now, "items": items}


def test_model(cfg: Config) -> dict:
    if not llm.key_ready(cfg):
        return {"ok": False, "code": "unconfigured", "error": f"还没配置模型 key（{cfg.env_path()}）"}
    started = time.time()
    try:
        client = DeepSeek.from_config(cfg)
        reply = client.chat([{"role": "user", "content": "只回复两个字：可用"}], temperature=0, max_tokens=16)
        return {"ok": True, "ms": int((time.time() - started) * 1000), "reply": reply.strip()[:40], "model": llm.model_name(cfg)}
    except Exception as exc:
        return {"ok": False, "error": reason(exc), "ms": int((time.time() - started) * 1000)}


def paper_detail(cfg: Config, state: State, slug: str) -> dict:
    paper = state.papers.get(slug)
    if not paper:
        raise KeyError("找不到这篇文献")
    md_path = cfg.md_path(slug, paper, "md")
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    pages = [{"page": number, "text": body[:8000]} for number, body in split_pages(md_text)]
    text, meta = notes.generated_summary(cfg, slug, paper)
    user = notes.load_user(cfg, slug)
    evidence = []
    for item in meta.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        entry.setdefault("key", evidence_key(entry))
        entry.setdefault("match_kind", "exact" if item.get("status") == "verified" else "none")
        # 人工标记只按稳定 key 关联：引文内容或来源位置变了，旧确认自动失效（降为待核对）
        override = notes.evidence_override(user, entry)
        entry["user_status"] = override
        entry["auto_status"] = item.get("status") or "pending"
        entry["status"] = override if override in ("verified", "doubt") else entry["auto_status"]
        entry["label"] = notes.evidence_label(user, entry)
        evidence.append(entry)
    default_tpl = str(cfg.get("summary.template", "general") or "general")
    edited_text = (user.get("summary_edit") or "").strip()
    effective_text = edited_text if edited_text else notes.strip_front(text)
    return {
        "slug": slug,
        "title": paper.get("title") or slug,
        "author": paper.get("author") or "",
        "category": paper.get("category") or "其他",
        "source": paper.get("source") or "",
        "date": paper.get("date") or "",
        "database": paper.get("database") or "",
        "url": paper.get("url") or "",
        "doi": paper.get("doi") or "",
        "pdf_url": f"/api/pdf/{quote(slug)}",
        "has_pdf": bool(paper.get("pdf_path") and Path(paper["pdf_path"]).exists()),
        "pages": pages,
        "md_chars": len(md_text),
        "summary_generated": notes.strip_front(text),
        "summary_effective": effective_text,
        "summary_edited": bool(edited_text),
        "meta": {
            key: meta.get(key)
            for key in (
                "one_sentence",
                "research_question",
                "method",
                "data_and_sample",
                "findings",
                "limitations",
                "contributions",
                "keywords",
                "confidence",
                "template",
                "generated_at",
                "source_lang",
            )
        },
        "evidence": evidence,
        "user": {
            "notes": user.get("notes") or "",
            "summary_edit": user.get("summary_edit") or "",
            "updated_at": user.get("updated_at") or "",
        },
        "template": paper.get("template") or meta.get("template") or default_tpl,
        "templates": [{"id": key, "label": value["label"]} for key, value in TEMPLATES.items()],
        "note_stale": bool(paper.get("note_stale")),
        "note_path": paper.get("note_path") or "",
        "zotero_key": paper.get("zotero_key") or "",
        "archive": _stage_detail(state, slug, "archive"),
        "has_zh": cfg.md_path(slug, paper, "zh").exists(),
        "has_md": md_path.exists(),
        "has_summary": _valid_summary(cfg, slug, paper),
    }


def _safe_name(name: str) -> str:
    cleaned = "".join("-" if ch in '\\/:*?"<>|\r\n' else ch for ch in name).strip(" .")
    return cleaned[:80] or "export"


def build_export_zip(cfg: Config, state: State, slugs: list[str]) -> tuple[bytes, str]:
    buffer = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for slug in slugs:
            if slug not in state.papers:
                continue
            name = notes.export_filename(state.papers.get(slug), slug, cfg)
            base, dot, ext = name.rpartition(".")
            serial = 2
            while name in used:
                name = f"{base}-{serial}.{ext}"
                serial += 1
            used.add(name)
            bundle.writestr(name, notes.export_markdown(cfg, state, slug))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    return buffer.getvalue(), f"Folio-导出-{stamp}.zip"


def clear_local_data(cfg: Config) -> dict:
    """删除本地生成物（Markdown、摘要、译文、用户笔记层、清单状态）；PDF 与 Obsidian/Zotero 里的内容不动。"""
    counts: dict[str, int] = {}
    for name, folder in (
        ("md", cfg.md_dir),
        ("meta", cfg.meta_dir),
        ("notes", notes.notes_dir(cfg)),
        ("figures", cfg.figure_dir),
    ):
        removed = 0
        if folder.exists():
            for item in sorted(folder.rglob("*"), reverse=True):
                if item.is_file():
                    item.unlink(missing_ok=True)
                    removed += 1
                elif item.is_dir():
                    try:
                        item.rmdir()
                    except OSError:
                        pass
        counts[name] = removed
    counts["research"] = history.clear(cfg)
    downloads.journal(cfg).unlink(missing_ok=True)
    if cfg.state_path.exists():
        cfg.state_path.unlink(missing_ok=True)
        counts["state"] = 1
    else:
        counts["state"] = 0
    return counts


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


def request_open(cfg: Config, state: State, target: str, slug: str = "", path: str = "") -> dict:
    """只发起「打开」请求，不假设外部应用一定已聚焦；返回里统一用「已请求打开」措辞。"""
    name = (target or "").strip().lower()
    paper = state.papers.get(slug) or {}
    if name == "obsidian":
        note = paper.get("note_path") or ""
        if not note or not Path(note).exists():
            raise ValueError("还没有 Obsidian 笔记：先归档这篇文献再打开")
        vault = str(cfg.get("obsidian.vault") or "").strip()
        if vault:
            root = Path(vault).expanduser().resolve()
            note_p = Path(note).expanduser().resolve()
            if note_p != root and root not in note_p.parents:
                raise ValueError("笔记不在当前配置的 Obsidian 库里")
        args = ["open", "-a", "Obsidian", str(note)] if sys.platform == "darwin" and Path("/Applications/Obsidian.app").exists() else (
            ["open", str(note)] if sys.platform == "darwin" else ["xdg-open", str(note)]
        )
        subprocess.run(args, check=False, timeout=20)
        return {"ok": True, "requested": True, "target": "obsidian", "path": note, "message": "已请求打开 Obsidian（笔记路径已交给系统；若未切到前台请手动切换）"}
    if name == "zotero":
        key = paper.get("zotero_key") or ""
        if not key:
            raise ValueError("还没有 Zotero 条目：先归档这篇文献（或仅 PDF 入库）再打开")
        mac_app = Path("/Applications/Zotero.app").exists() or (Path.home() / "Applications/Zotero.app").exists()
        if sys.platform == "darwin" and not mac_app:
            raise ValueError("本机未找到 Zotero 客户端：可复制条目 key 到 Zotero 里搜索")
        args = ["open", "-a", "Zotero"] if sys.platform == "darwin" else ["xdg-open", "zotero://select/library/items/" + key]
        subprocess.run(args, check=False, timeout=20)
        return {"ok": True, "requested": True, "target": "zotero", "key": key, "message": "已请求打开 Zotero（条目 key 已给出；若未切到前台请手动切换）"}
    if name in ("file", "folder", "pdf"):
        raw = path or paper.get("pdf_path") or ""
        if not raw:
            raise ValueError("没有可定位的文件路径")
        reveal(cfg, raw)
        return {"ok": True, "requested": True, "target": name, "path": raw, "message": "已请求在访达中显示"}
    raise ValueError("不支持的打开目标")


class Handler(BaseHTTPRequestHandler):
    cfg_path = ""

    def log_message(self, *args) -> None:  # 终端里不刷访问日志
        pass

    def _send(self, body: bytes, code: int = 200, ctype: str = "application/json; charset=utf-8", headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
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

    def _serve_pdf(self, slug: str) -> None:
        cfg, state = _load(self.cfg_path)
        paper = state.papers.get(slug)
        raw = (paper or {}).get("pdf_path")
        path = Path(raw) if raw else None
        if not path or not path.exists():
            return self._json({"error": "这篇没有可打开的 PDF"}, 404)
        data = path.read_bytes()
        name = quote(path.name)
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Disposition": f"inline; filename*=UTF-8''{name}",
        }
        range_header = self.headers.get("Range") or ""
        if range_header.startswith("bytes=") and "," not in range_header:
            spec = range_header[6:].strip()
            start_s, _, end_s = spec.partition("-")
            try:
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else len(data) - 1
            except ValueError:
                start, end = 0, len(data) - 1
            start = max(0, min(start, len(data) - 1))
            end = max(start, min(end, len(data) - 1))
            chunk = data[start : end + 1]
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            return self._send(chunk, 206, "application/pdf", headers)
        return self._send(data, 200, "application/pdf", headers)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        path = parsed.path

        if path == "/favicon.ico":
            return self._send(b"", 204, "image/x-icon")

        if path == "/api/state":
            try:
                return self._json(state_payload(self.cfg_path))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if path == "/api/downloads/history":
            cfg, _ = _load(self.cfg_path)
            return self._json({"items": downloads.history(cfg)})
        if path == "/api/job":
            return self._json(JOB.snapshot())
        if path == "/api/health":
            try:
                return self._json(health_payload(self.cfg_path))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if path == "/api/settings":
            try:
                cfg, _state = _load(self.cfg_path)
                return self._json(settings.read(cfg))
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        if path == "/api/cnki/last":
            cfg, _state = _load(self.cfg_path)
            return self._json(cnki.last_result(cfg) or {})

        if path.startswith("/api/pdf/"):
            return self._serve_pdf(unquote(path[len("/api/pdf/") :]))

        if path.startswith("/api/paper/"):
            slug = unquote(path[len("/api/paper/") :])
            cfg, state = _load(self.cfg_path)
            try:
                return self._json(paper_detail(cfg, state, slug))
            except KeyError as exc:
                return self._json({"error": str(exc)}, 404)
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)

        if path == "/api/note-check":
            cfg, state = _load(self.cfg_path)
            slug = (query.get("slug") or [""])[0]
            paper = state.papers.get(slug)
            if not paper:
                return self._json({"error": "找不到这篇文献"}, 404)
            try:
                return self._json(obsidian.check_note(cfg, slug, paper, paper.get("zotero_key")))
            except Exception as exc:
                return self._json({"exists": False, "external_edit": False, "error": reason(exc)})

        if path == "/api/export":
            cfg, state = _load(self.cfg_path)
            slug = (query.get("slug") or [""])[0]
            want_all = (query.get("all") or [""])[0] in ("1", "true")
            fmt = ((query.get("format") or [""])[0] or "md").lower()
            if fmt in ("ris", "bibtex", "bib"):
                if want_all:
                    picked = list(state.papers.values())
                else:
                    if not slug or slug not in state.papers:
                        return self._json({"error": "找不到这篇文献"}, 404)
                    picked = [state.papers[slug]]
                if not picked:
                    return self._json({"error": "清单还是空的，没有可导出的题录"}, 400)
                text = imports.export_records(picked, fmt)
                name = imports.records_filename(picked, fmt, str(cfg.get("topic") or "Folio"), cfg)
                ctype = "application/x-research-info-systems; charset=utf-8" if fmt == "ris" else "application/x-bibtex; charset=utf-8"
                return self._send(
                    text.encode("utf-8"),
                    200,
                    ctype,
                    {"Content-Disposition": f"attachment; filename=\"records.{ 'ris' if fmt == 'ris' else 'bib' }\"; filename*=UTF-8''{quote(name)}"},
                )
            if want_all:
                body, name = build_export_zip(cfg, state, list(state.papers))
                return self._send(
                    body,
                    200,
                    "application/zip",
                    {"Content-Disposition": f"attachment; filename=\"folio-export.zip\"; filename*=UTF-8''{quote(name)}"},
                )
            if not slug or slug not in state.papers:
                return self._json({"error": "找不到这篇文献"}, 404)
            text = notes.export_markdown(cfg, state, slug)
            name = notes.export_filename(state.papers.get(slug), slug, cfg)
            return self._send(
                text.encode("utf-8"),
                200,
                "text/markdown; charset=utf-8",
                {"Content-Disposition": f"attachment; filename=\"export.md\"; filename*=UTF-8''{quote(name)}"},
            )

        if path in ("/api/note", "/api/file"):
            kind = (query.get("type") or query.get("kind") or [""])[0]
            if path == "/api/note" and not kind:
                kind = "summary"
            slug = (query.get("slug") or [""])[0]
            if kind not in TEXT_KINDS or not slug:
                return self._json({"error": "参数不全"}, 400)
            cfg, state = _load(self.cfg_path)
            target = cfg.md_path(slug, state.papers.get(slug), kind)
            if not target.exists():
                # 用 200 + 标记头表示「还没有」，避免浏览器控制台出现无意义的 404 红字
                return self._send(b"", 200, "text/plain; charset=utf-8", {"X-Folio-Missing": "1"})
            return self._send(target.read_text(encoding="utf-8").encode(), ctype="text/plain; charset=utf-8")
        if path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        return self._static(path.lstrip("/") or "index.html")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            return self._json({"error": "请求体太大（上限约 90 MB PDF）"}, 413)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "请求体不是 JSON"}, 400)

        if not isinstance(data, dict):
            return self._json({"error": "请求应为 JSON 对象"}, 400)
        cfg_path = self.cfg_path
        force = bool(data.get("force"))
        slugs = [str(item) for item in (data.get("slugs") or []) if str(item).strip()] or None

        def stage_job(label: str, fn):
            def runner() -> None:
                cfg, state = _load(cfg_path)
                fn(cfg, state)

            name = f"{label} · {len(slugs)} 篇" if slugs else label
            if not history.gate.acquire(blocking=False):
                return self._json({"error": "正在分析文献，请稍后再启动任务"}, 409)
            try:
                return self._json({"started": JOB.start(name, runner), "job_id": JOB.id})
            finally:
                history.gate.release()

        if path == "/api/choose-folder":
            host = self.headers.get("Host", "")
            if (self.client_address[0] not in ("127.0.0.1", "::1")
                    or host not in {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1", "[::1]")}
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get_content_type() != "application/json"):
                return self._json({"error": "请在运行 Folio 的电脑上选择文件夹"}, 403)
            try:
                return self._json(folders.choose(data))
            except (ValueError, RuntimeError) as exc:
                return self._json({"error": str(exc)}, 400)
            except (OSError, subprocess.SubprocessError):
                return self._json({"error": "无法打开系统选择窗口，请重新选择或直接输入路径"}, 400)

        if path.startswith("/api/downloads/"):
            origin = self.headers.get("Origin")
            if self.headers.get_content_type() != "application/json" or (
                origin and origin != "http://" + self.headers.get("Host", "")
            ):
                return self._json({"error": "请从本机 Folio 界面操作"}, 403)
            try:
                cfg, state = _load(cfg_path)
                site = data.get("site")
                if not isinstance(site, str) or site not in sources.SITES:
                    raise ValueError("请选择文献来源")
                label, _, home = sources.SITES[site]
                if JOB.running:
                    return self._json({"error": "请等待当前任务完成"}, 409)
                if path == "/api/downloads/open":
                    cnki.open_home(cfg, home)
                    return self._json({"ok": True})
                if path == "/api/downloads/preview":
                    rows = sources.parse(data["text"]) if "text" in data else sources.read_page(cfg, site)
                    for row in rows:
                        row["duplicate"] = downloads.existing(state, row)
                    return self._json({"rows": rows})
                if path == "/api/downloads/start":
                    rows = sources.prepare(data.get("rows") or [])
                    return stage_job(f"{label} · 下载 {len(rows)} 篇", lambda cfg, state:
                        downloads.run(cfg, state, site, rows, JOB.log, JOB.progress, JOB.should_stop))
            except (ValueError, csv.Error) as exc:
                return self._json({"error": str(exc)}, 400)
            except (cnki.CNKIError, OSError, RuntimeError):
                return self._json({"error": "无法连接浏览器或文献库，请检查本机权限，或使用题录文件"}, 400)

        actions = {
            "/api/scan": lambda: stage_job("扫描 PDF", lambda cfg, state: stages.scan(cfg, state, log=JOB.log)),
            "/api/convert": lambda: stage_job(
                "PDF 转 Markdown",
                lambda cfg, state: stages.convert(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress, should_stop=JOB.should_stop),
            ),
            "/api/translate": lambda: stage_job(
                "英译中",
                lambda cfg, state: translate_stage(cfg, state, slugs, force, log=JOB.log, progress=JOB.progress, should_stop=JOB.should_stop),
            ),
            "/api/summarize": lambda: stage_job(
                "生成摘要",
                lambda cfg, state: summarize_stage(
                    cfg,
                    state,
                    slugs,
                    force,
                    template=(str(data.get("template")) if data.get("template") else None),
                    log=JOB.log,
                    progress=JOB.progress,
                    should_stop=JOB.should_stop,
                ),
            ),
            "/api/archive": lambda: stage_job(
                "归档",
                lambda cfg, state: archive_stage(
                    cfg,
                    state,
                    slugs,
                    force,
                    pdf_only=bool(data.get("pdf_only")),
                    conflict_policy=str(data.get("conflict_policy") or "merge"),
                    log=JOB.log,
                    progress=JOB.progress,
                    should_stop=JOB.should_stop,
                ),
            ),
        }

        if path == "/api/settings":
            if JOB.running:
                return self._json({"error": "有任务在跑，等它跑完再改设置"}, 409)
            try:
                cfg, _state = _load(cfg_path)
                if not history.gate.acquire(blocking=False):
                    return self._json({"error": "正在分析文献，请稍后再修改设置"}, 409)
                try:
                    result = settings.apply(cfg, data)
                finally:
                    history.gate.release()
                fresh, _ = _load(cfg_path)
                result.update({"settings": settings.read(fresh)})
                return self._json(result)
            except Exception as exc:
                return self._json({"error": str(exc)}, 400)

        if path == "/api/cancel":
            return self._json({"cancelled": JOB.cancel(), "job_id": JOB.id})

        if path == "/api/test-model":
            cfg, _state = _load(cfg_path)
            return self._json(test_model(cfg))

        if path.startswith("/api/import/") and JOB.running:
            return self._json({"error": "请等待当前任务结束后再导入，避免覆盖文献记录"}, 409)
        if path == "/api/import/pdf":
            cfg, state = _load(cfg_path)
            try:
                result = imports.import_pdf_base64(
                    cfg,
                    state,
                    str(data.get("filename") or "paper.pdf"),
                    str(data.get("data") or ""),
                    category=data.get("category"),
                    log=JOB.log,
                    attach_to=(str(data.get("attach_to")) if data.get("attach_to") else None),
                    force_new=bool(data.get("force_new")),
                )
                return self._json({"ok": True, **result})
            except imports.ImportError_ as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:
                return self._json({"error": reason(exc)}, 500)

        if path == "/api/import/ris":
            cfg, state = _load(cfg_path)
            try:
                result = imports.import_ris(cfg, state, str(data.get("text") or ""), category=data.get("category"), log=JOB.log)
                return self._json({"ok": True, **result})
            except imports.ImportError_ as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:
                return self._json({"error": reason(exc)}, 500)

        if path == "/api/import/bibtex":
            cfg, state = _load(cfg_path)
            try:
                result = imports.import_bibtex(cfg, state, str(data.get("text") or ""), category=data.get("category"), log=JOB.log)
                return self._json({"ok": True, **result})
            except imports.ImportError_ as exc:
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:
                return self._json({"error": reason(exc)}, 500)

        if path == "/api/compare" or path.startswith("/api/research/"):
            origin = self.headers.get("Origin")
            if self.headers.get_content_type() != "application/json" or (
                origin and origin != "http://" + self.headers.get("Host", "")
            ):
                return self._json({"error": "请从本机 Folio 页面操作"}, 403)
            try:
                action = path.rsplit("/", 1)[-1]
                if JOB.running and action in ("compare", "ask", "vault"):
                    return self._json({"error": "请等待当前任务结束"}, 409)
                cfg, state = _load(cfg_path)
                if data.get("library") and data["library"] != str(cfg.library_root):
                    return self._json({"error": "文献库已切换，请刷新页面"}, 409)
                result = research.dispatch(cfg, state, action, data)
                return self._json(result)
            except (ValueError, llm.LLMError, KeyError, RuntimeError) as exc:
                return self._json({"error": reason(exc)}, 400)
            except (OSError, sqlite3.Error) as exc:
                return self._json({"error": "读写失败，请检查文献库路径和权限。" + reason(exc)}, 500)

        if path == "/api/duplicates/merge":
            cfg, state = _load(cfg_path)
            try:
                keep = dedupe.merge_into(state, str(data.get("keep") or ""), str(data.get("drop") or ""))
                return self._json({"ok": True, "keep": keep.get("slug") if isinstance(keep, dict) and keep.get("slug") else str(data.get("keep"))})
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)

        if path == "/api/data/clear":
            if JOB.running:
                return self._json({"error": "有任务在跑，等它跑完再清理"}, 409)
            if str(data.get("confirm") or "").strip() != "DELETE":
                return self._json({"error": "需要确认：请传入 confirm = DELETE"}, 400)
            cfg, _state = _load(cfg_path)
            try:
                if not history.gate.acquire(blocking=False):
                    return self._json({"error": "有研究正在进行，请稍后清理"}, 409)
                try:
                    counts = clear_local_data(cfg)
                finally:
                    history.gate.release()
                JOB.log(f"已清理本地生成数据：{counts}（PDF 与 Obsidian / Zotero 内容未动）")
                return self._json({"ok": True, "counts": counts})
            except Exception as exc:
                return self._json({"error": reason(exc)}, 500)

        if path.startswith("/api/paper/"):
            cfg, state = _load(cfg_path)
            parts = path[len("/api/paper/") :].split("/")
            slug = unquote(parts[0])
            if slug not in state.papers:
                return self._json({"error": "找不到这篇文献"}, 404)
            action = "/".join(parts[1:])

            def mark_note_stale() -> None:
                paper = state.papers.get(slug) or {}
                if paper.get("note_path"):
                    state.upsert(slug, note_stale=True)
                    state.save()

            try:
                if action == "notes":
                    if not isinstance(data.get("notes"), str):
                        return self._json({"error": "notes 必须是字符串"}, 400)
                    user = notes.save_user(cfg, slug, notes=data["notes"])
                    mark_note_stale()
                    return self._json({"ok": True, "notes": user["notes"], "updated_at": user["updated_at"]})
                if action == "summary":
                    text = str(data.get("markdown") or "").strip()
                    if not text:
                        return self._json({"error": "摘要不能为空；要恢复生成版本请点「恢复生成版本」"}, 400)
                    user = notes.save_user(cfg, slug, summary_edit=text)
                    mark_note_stale()
                    return self._json({"ok": True, "summary_edit": user["summary_edit"], "updated_at": user["updated_at"]})
                if action == "summary/restore":
                    user = notes.save_user(cfg, slug, summary_edit="")
                    mark_note_stale()
                    return self._json({"ok": True, "summary_edit": "", "updated_at": user["updated_at"]})
                if action == "evidence":
                    status = str(data.get("status") or "")
                    if status not in ("verified", "doubt", "reset"):
                        return self._json({"error": "status 只能是 verified / doubt / reset"}, 400)
                    key = str(data.get("key") or "").strip()
                    if not key:
                        # 兼容旧调用：按当前摘要里的序号换算出稳定 key
                        meta = read_json(cfg.meta_dir / f"{slug}.json", default=None) or {}
                        items = [item for item in (meta.get("evidence") or []) if isinstance(item, dict)]
                        try:
                            index = int(data.get("index"))
                        except (TypeError, ValueError):
                            index = -1
                        if 0 <= index < len(items):
                            key = items[index].get("key") or evidence_key(items[index])
                    if not key:
                        return self._json({"error": "缺少引文标识（key）：请刷新这篇文献后重试"}, 400)
                    user = notes.load_user(cfg, slug)
                    mapping = dict(user.get("evidence") or {})
                    if status == "reset":
                        mapping.pop(key, None)
                    else:
                        mapping[key] = status
                    user = notes.save_user(cfg, slug, evidence=mapping)
                    mark_note_stale()
                    return self._json({"ok": True, "evidence": user["evidence"], "updated_at": user["updated_at"]})
                if action == "template":
                    tpl = str(data.get("template") or "")
                    if tpl not in TEMPLATES:
                        return self._json({"error": "未知的摘要模板"}, 400)
                    state.upsert(slug, template=tpl)
                    state.save()
                    return self._json({"ok": True, "template": tpl})
                return self._json({"error": "not found"}, 404)
            except Exception as exc:
                return self._json({"error": reason(exc)}, 500)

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
                cnki.pick(titles, cfg, state, interval=gap, log=JOB.log, progress=JOB.progress, should_stop=JOB.should_stop)

            return self._json({"started": JOB.start(f"下载勾选 {len(titles)} 篇", run_pick), "job_id": JOB.id})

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
                    should_stop=JOB.should_stop,
                )

            name = f"知网{'预检' if dry_run else '下载'}：{keyword}"
            return self._json({"started": JOB.start(name, run_cnki), "job_id": JOB.id})

        if path == "/api/run":
            template = str(data.get("template") or "") or None

            def run_all() -> None:
                cfg, state = _load(cfg_path)
                stop = JOB.should_stop
                stages.scan(cfg, state, log=JOB.log)
                if stop():
                    return
                stages.convert(cfg, state, force=force, log=JOB.log, progress=JOB.progress, should_stop=stop)
                if stop():
                    return
                if cfg.get("translate.enabled", False):
                    try:
                        translate_stage(cfg, state, force=force, log=JOB.log, progress=JOB.progress, should_stop=stop)
                    except Exception as exc:
                        JOB.log(f"[警告] 翻译阶段跳过：{reason(exc)}（继续摘要与归档）")
                    if stop():
                        return
                else:
                    JOB.log("翻译：默认跳过（[translate] enabled = false），摘要直接读原文，省下全文翻译的 token")
                summarize_stage(cfg, state, force=force, template=template, log=JOB.log, progress=JOB.progress, should_stop=stop)
                if stop():
                    return
                archive_stage(cfg, state, force=force, log=JOB.log, progress=JOB.progress, should_stop=stop)

            return self._json({"started": JOB.start("全流程", run_all), "job_id": JOB.id})

        if path == "/api/reveal":
            cfg, _state = _load(cfg_path)
            try:
                reveal(cfg, str(data.get("path") or ""))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"ok": True, "requested": True, "message": "已请求在访达中显示"})

        if path == "/api/open":
            cfg, state = _load(cfg_path)
            try:
                return self._json(request_open(cfg, state, str(data.get("target") or ""), str(data.get("slug") or ""), str(data.get("path") or "")))
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                return self._json({"error": str(exc)}, 400)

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
