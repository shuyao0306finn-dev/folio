"""阶段 1：知网检索与 PDF 下载，通过浏览器自动化完成。

只做三件事：读检索结果、打开详情页点「PDF下载」、把落盘文件按分类归档。
浏览器通道有两条：Chrome（DevTools 协议，推荐）和 Safari（AppleScript）。
不绕权限、不破验证码；遇到安全验证就停下来让人处理。
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from .browser import BrowserError, ChromeDriver, driver_for
from .config import Config
from .state import State
from . import rules
from .util import slugify, write_json

CNKIError = BrowserError

CNKI_HOST = "cnki.net"
HOME_URL = "https://kns.cnki.net/"


_DRIVER = None


def driver(cfg: Config | None = None):
    """当前浏览器通道：auto 优先 Chrome（不受 Apple Events 限制），退回 Safari。"""
    global _DRIVER
    if _DRIVER is None:
        _DRIVER = driver_for(cfg)
    return _DRIVER


def use_driver(cfg: Config):
    """按配置重建通道：换了 [cnki] driver 之后要重跑一次。"""
    global _DRIVER
    _DRIVER = driver_for(cfg)
    return _DRIVER


def osascript(script: str, timeout: int = 60) -> str:
    return driver().osascript(script, timeout)


def safari_js(js: str, timeout: int = 60) -> str:
    return driver().js(js, timeout)


def open_in_safari(url: str) -> None:
    driver().goto(url)


def wait_ready(timeout: int = 45) -> None:
    driver().wait_ready(timeout)


def downloads_dir() -> Path:
    return driver().download_dir()


def open_login(cfg: Config, url: str = "https://kns.cnki.net/") -> dict:
    """打开一个可见窗口，让用户自己登录 / 过验证；登录态会留在浏览器 profile 里。"""
    drv = driver(cfg)
    if isinstance(drv, ChromeDriver):
        drv.open_for_login(url)
    else:
        open_in_safari(url)
    return {"driver": drv.name, "label": drv.label}


READ_JS = r"""
JSON.stringify((() => {
  const clean = (s) => (s || "").trim().replace(/\s+/g, " ");
  const rows = Array.from(document.querySelectorAll("tr")).map((tr) => {
    const link = tr.querySelector("td.name a");
    if (!link) return null;
    const cell = (name) => clean(tr.querySelector("td." + name)?.innerText || "");
    return {
      title: clean(link.innerText),
      href: link.href,
      author: cell("author"),
      source: cell("source"),
      date: cell("date"),
      database: cell("data")
    };
  }).filter(Boolean);
  const mark = document.querySelector(".countPageMark")?.innerText || "";
  const total = document.querySelector(".pagerTitleCell em")?.innerText || "";
  const body = document.body?.innerText || "";
  const login = /退出/.test(body) ? "in" : (/登录/.test(body) ? "out" : "unknown");
  return {rows, mark, total, login, url: location.href,
          blocked: /安全验证|请完成验证/.test(body.slice(0, 400)) || document.title.includes("安全验证")};
})())
"""


def read_results() -> dict:
    raw = safari_js(READ_JS, timeout=90)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CNKIError(f"检索页内容解析失败：{raw[:120]}") from exc


CHECKED_JS = r"""
JSON.stringify((() => {
  const clean = (s) => (s || "").trim().replace(/\s+/g, " ");
  const selected = (tr) => {
    const box = tr.querySelector("input[type=checkbox]");
    if (box && box.checked) return true;
    const cls = String(tr.className || "");
    return /(^|\s)(selected|is-checked|checked)(\s|$)/.test(cls) || tr.getAttribute("aria-selected") === "true";
  };
  const rows = Array.from(document.querySelectorAll("tr")).map((tr) => {
    const link = tr.querySelector("td.name a") || tr.querySelector("a.fz14");
    if (!link || !selected(tr)) return null;
    const cell = (name) => clean(tr.querySelector("td." + name)?.innerText || "");
    return {
      title: clean(link.innerText),
      href: link.href,
      author: cell("author"),
      source: cell("source"),
      date: cell("date"),
      database: cell("data")
    };
  }).filter(Boolean);
  const body = document.body?.innerText || "";
  const login = /退出/.test(body) ? "in" : (/登录/.test(body) ? "out" : "unknown");
  return {rows, login, url: location.href,
          blocked: /安全验证|请完成验证/.test(body.slice(0, 400)) || document.title.includes("安全验证"),
          boxes: document.querySelectorAll("input[type=checkbox]").length};
})())
"""


def open_home(cfg: Config, url: str = HOME_URL) -> dict:
    """只在新标签页打开知网首页：登录、检索、勾选都由用户自己做。"""
    cfg.ensure_dirs()
    drv = use_driver(cfg)
    drv.open_new_tab(url)
    return {"driver": drv.name, "label": drv.label, "url": url}


def collect_checked(cfg: Config) -> dict:
    """读知网页面里用户勾选的条目，不检索、不翻页、不下载。"""
    cfg.ensure_dirs()
    drv = use_driver(cfg)
    try:
        raw = drv.js_on_host(CNKI_HOST, CHECKED_JS, timeout=60)
    except CNKIError:
        raise
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CNKIError(f"知网页面解析失败：{raw[:120]}") from exc
    if data.get("blocked"):
        raise CNKIError("知网停在安全验证页：先在那个标签页里过验证，再回来读勾选")

    rows: list[dict] = []
    seen: set[str] = set()
    for row in data.get("rows") or []:
        title = str(row.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        rows.append({**row, "category": classify(row), "status": "", "reason": "", "file": ""})

    result = {
        "mode": "checked",
        "at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "url": data.get("url") or "",
        "login": data.get("login") or "unknown",
        "found": len(rows),
        "wanted": len(rows),
        "downloaded": 0,
        "dry_run": False,
        "rows": rows,
    }
    if rows:
        result["csv"] = str(_write_list(cfg, rows))
    else:
        result["csv"] = ""
        if int(data.get("boxes") or 0) == 0:
            result["note"] = "这个页面没有勾选框：确认标签页停在检索结果列表，而不是首页或详情页"
        else:
            result["note"] = "这一页没有勾选任何条目：在文献前面的小方框里打勾，再回来读取"
    _save_last(cfg, result)
    return result


NEXT_JS = r"""
(() => {
  const nodes = Array.from(document.querySelectorAll("a, button"));
  const next = nodes.find((el) => {
    const text = (el.innerText || el.title || "").trim();
    return /下一页|下页/.test(text) || el.id === "PageNext";
  });
  if (!next) return "none";
  next.click();
  return "clicked";
})()
"""


CLICK_PDF_JS = r"""
(() => {
  const nodes = Array.from(document.querySelectorAll("a, button, span"));
  const target = nodes.find((el) => /PDF\s*下载|PDF下载/.test((el.innerText || "").trim()));
  if (!target) return "none";
  const link = target.closest("a") || target;
  if (link.href && !/^javascript/i.test(link.href)) {
    link.setAttribute("target", "_self");
  }
  link.click();
  return "clicked";
})()
"""


DEFAULT_SEARCH_URL = "https://kns.cnki.net/kns8s/defaultresult/index?kw={kw}&korder=SU"

HIGH_LEVEL = ("SCI", "SCIE", "EI", "CSSCI", "CSCD", "北大核心", "AMI", "核心期刊")

STATUS_OK = "成功"
STATUS_FAIL = "失败"
STATUS_READY = "待下载"
STATUS_SKIP = "跳过"


def classify(row: dict) -> str:
    database = str(row.get("database") or "")
    text = " ".join(str(row.get(k) or "") for k in ("title", "source"))
    if any(tag in text for tag in HIGH_LEVEL):
        return "高水平期刊"
    if "硕士" in database or "博士" in database or "学位" in database:
        return "学位论文"
    if "会议" in database:
        return "会议论文"
    if "报纸" in database:
        return "报纸"
    if "图书" in database:
        return "图书"
    if "期刊" in database:
        return "普通期刊"
    return "其他"


def _latest_new_pdf(folder: Path, since: float) -> Path | None:
    recent, partial = [], False
    for entry in folder.iterdir():
        try:
            stamp = entry.stat().st_mtime
        except OSError:
            continue
        if stamp < since - 1:
            continue
        if entry.name.endswith((".download", ".crdownload")):
            partial = True
        elif entry.suffix.lower() == ".pdf":
            recent.append(entry)
    if recent and not partial:
        recent.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return recent[0]
    return None


def wait_download(download_dir: Path, since: float, timeout: int = 45) -> Path | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = _latest_new_pdf(download_dir, since)
        if found is not None:
            return found
        time.sleep(1)
    return None


def _blocked_reason(drv) -> str:
    """知网把人踢到付费/错误页时，把它自己写的原因读出来，别让用户猜。"""
    try:
        raw = drv.url()
    except CNKIError:
        return ""
    match = re.search(r"ErrMsg=([^&]+)", raw)
    if match:
        text = unquote(match.group(1)).strip()
        if text:
            return text[:80]
    if "fee_AI" in raw:
        return "跳到了知网单篇付费页：需要付费、会员或机构权限"
    if "/bar/ErrorMsg" in raw:
        return "知网弹了错误页，没有给出具体原因"
    return ""


def download_one(row: dict, cfg: Config, log=print) -> tuple[Path | None, str]:
    """下载单篇。所有分支都必须返回原因，绝不抛出去拖住整轮。"""
    drv = driver(cfg)
    drv.prepare(cfg.work_dir / "downloads")
    try:
        # 走「知网那个标签页」跳转：不会把用户正在看的页面顶掉，也不会新开一堆窗口
        drv.goto_host(CNKI_HOST, row["href"])
        drv.wait_ready(40)
    except CNKIError as exc:
        return None, "详情页打不开：" + str(exc).splitlines()[0][:60]
    time.sleep(1.5)
    try:
        page = safari_js("(document.title || '') + '|' + ((document.body && document.body.innerText || '').slice(0, 400))", timeout=60)
    except CNKIError as exc:
        return None, "读不到详情页内容：" + str(exc).splitlines()[0][:60]
    if "安全验证" in page or "请完成验证" in page:
        return None, "遇到安全验证，需要在那个浏览器窗口手动过一次"
    blocked = _blocked_reason(drv)
    if blocked:
        return None, blocked
    if any(word in page for word in ("购买全文", "单篇付费阅读", "订阅后阅读", "付费下载全文")):
        return None, "知网页面显示需要付费，已跳过"
    if "账户余额不足" in page:
        return None, "知网提示账户余额不足：要充值、开通会员或有机构权限"
    before = time.time()
    try:
        clicked = safari_js(CLICK_PDF_JS, timeout=60)
    except CNKIError as exc:
        return None, "点不到 PDF 下载：" + str(exc).splitlines()[0][:60]
    if clicked != "clicked":
        return None, "详情页没有 PDF 下载入口（可能要付费或没权限）"
    found = None
    deadline = time.time() + 25
    while time.time() < deadline:
        found = _latest_new_pdf(drv.download_dir(), before)
        if found is not None:
            break
        jump = _blocked_reason(drv)
        if jump:
            return None, jump
        time.sleep(1.5)
    if found is None:
        return None, "点了下载但 25 秒内没出现文件（可能被浏览器拦下，或需要登录）"
    with found.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            return None, "无效 PDF，原文件保留在浏览器下载目录"
    category = classify(row)
    folder = cfg.library_root / "pdf" / category
    folder.mkdir(parents=True, exist_ok=True)
    stem = rules.stem(cfg, row["title"], row.get("author") or "")
    target = folder / f"{stem}.pdf"
    index = 2
    while target.exists():
        target = folder / f"{stem}-{index}.pdf"
        index += 1
    found.replace(target)
    return target, "成功"


DB_ALIASES = {
    "学术期刊": ("期刊", "学术辑刊", "特色期刊", "辑刊"),
    "学位论文": ("学位", "硕士", "博士"),
    "会议": ("会议",),
    "报纸": ("报纸",),
    "图书": ("图书",),
}


def _db_match(database: str, wanted: str) -> bool:
    """知网页面上写「期刊」，配置里写「学术期刊」，得认成同一类。"""
    text = str(database or "")
    if not text:
        return False
    if wanted in text:
        return True
    return any(alias in text for alias in DB_ALIASES.get(wanted, ()))


def _filter(rows: list[dict], databases: list[str]) -> list[dict]:
    if not databases:
        return list(rows)
    return [row for row in rows if any(_db_match(row.get("database"), db) for db in databases)]


def _pause(seconds: float, should_stop=None) -> bool:
    """可打断的等待；被取消时返回 False。"""
    end = time.monotonic() + max(0.0, seconds)
    while time.monotonic() < end:
        if should_stop and should_stop():
            return False
        time.sleep(min(0.5, max(0.0, end - time.monotonic())))
    return not (should_stop and should_stop())


def download_rows(rows: list[dict], cfg: Config, state: State, interval: float = 10, log=print, progress=None, should_stop=None) -> int:
    """逐篇下载：单篇失败只记原因，绝不影响后面几篇；已入库的自动跳过，不重复登记。"""
    from . import dedupe, downloads

    completed = 0
    total = len(rows)
    downloaded = 0
    skipped = 0
    failures: dict[str, int] = {}
    for index, row in enumerate(rows, 1):
        if progress:
            progress(index - 1, total, row.get("title", ""))
        if should_stop and should_stop():
            log("已取消：下载提前结束")
            break
        source_id = row.get("href") or ""
        if source_id:
            prior = next((p for p in state.papers.values() if p.get("source_id") == source_id
                          and p.get("pdf_path") and Path(p["pdf_path"]).is_file()), None)
            if prior:
                row.update(status=STATUS_SKIP, reason="已入库，跳过重复下载", file=prior["pdf_path"])
                skipped += 1
                completed += 1
                downloads.record_cnki(cfg, row, log)
                log(f"   跳过重复：{row.get('title','')}")
                continue
        log(f"[{index}/{total}] 下载：{str(row.get('title', ''))[:40]}")
        try:
            path, reason = download_one(row, cfg, log)
        except Exception as exc:  # 任何意外都只算这一篇失败，接着下一篇
            path, reason = None, "下载出错：" + str(exc).splitlines()[0][:80]
        if path:
            title = row.get("title", "")
            author = (row.get("author") or "").split(";")[0]
            sha = dedupe.file_sha256(path)
            hit = dedupe.check(state, title=title, author=author, sha256=sha, source_id=row.get("href") or "")
            if hit["kind"] == "exact":
                existing = state.papers.get(hit["slug"]) or {}
                if str(existing.get("pdf_path") or "") != str(path):
                    try:
                        path.unlink()
                    except OSError:
                        pass
                row["status"] = STATUS_SKIP
                row["reason"] = f"已入库（{existing.get('title') or hit['slug']}），跳过重复下载"
                row["file"] = str(existing.get("pdf_path") or "")
                skipped += 1
                completed += 1
                downloads.record_cnki(cfg, row, log)
                log(f"   跳过：已在清单里（{existing.get('title') or hit['slug']}）")
                if index < total and not _pause(interval, should_stop):
                    log("已取消：下载提前结束")
                    break
                continue
            downloaded += 1
            category = classify(row)
            row["category"] = category
            slug = slugify(title, author)
            taken = set(state.papers)
            base, serial = slug, 2
            while slug in taken:
                slug = f"{base}-{serial}"
                serial += 1
            state.upsert(
                slug,
                title=title,
                author=author,
                category=category,
                pdf_path=str(path),
                source=row.get("source"),
                date=row.get("date"),
                database=row.get("database"),
                url=row.get("href"),
                source_id=row.get("href") or "",
                sha256=sha,
            )
            if hit["kind"] == "possible":
                state.upsert(slug, possible_duplicates=hit["matches"])
                log(f"   ! 题名与已有文献相同但作者不同，保留为新文献，请人工核对：{hit['slug']}")
            state.mark(slug, "download", ok=True, file=str(path))
            row["status"] = STATUS_OK
            row["reason"] = ""
            row["file"] = str(path)
            log(f"   已存：{path.name}")
        else:
            row["status"] = STATUS_FAIL
            row["reason"] = reason
            row["file"] = ""
            failures[reason] = failures.get(reason, 0) + 1
            log(f"   失败：{reason}")
        completed += 1
        downloads.record_cnki(cfg, row, log)
        if index < total and not _pause(interval, should_stop):
            log("已取消：下载提前结束")
            break
    if progress:
        progress(completed, total, "")
    state.save()
    if failures:
        detail = "；".join(f"{name} × {count}" for name, count in sorted(failures.items(), key=lambda kv: -kv[1]))
        log(f"本轮成功 {downloaded} 篇，跳过重复 {skipped} 篇，失败 {sum(failures.values())} 篇 —— {detail}")
    elif skipped:
        log(f"本轮成功 {downloaded} 篇，跳过重复 {skipped} 篇")
    return downloaded


def _write_list(cfg: Config, rows: list[dict]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path = cfg.library_root / f"清单_{cfg.topic}_{stamp}.csv"
    fields = ["title", "author", "source", "date", "database", "href", "category", "status", "reason", "file"]
    # 手写 BOM：打包后的环境里没有 encodings.utf_8_sig 这个编解码器，直接用 utf-8-sig 会报 unknown encoding
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("\ufeff")
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return csv_path


def _save_last(cfg: Config, payload: dict) -> None:
    write_json(cfg.work_dir / "cnki_last.json", payload)


def last_result(cfg: Config) -> dict | None:
    path = cfg.work_dir / "cnki_last.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def preflight(cfg: Config) -> dict:
    """只检查浏览器这一侧：通道能不能执行 JS、当前页是不是知网、有没有登录。"""
    if not cfg.work_dir.exists():
        cfg.ensure_dirs()
    drv = use_driver(cfg)
    info: dict = {
        "driver": drv.name,
        "label": drv.label,
        "safari": "ok",
        "page": "",
        "login": "unknown",
        "blocked": False,
        "note": "",
    }
    try:
        info["page"] = safari_js("location.href", timeout=12)
        data = json.loads(safari_js(READ_JS, timeout=20))
        info["login"] = data.get("login", "unknown")
        info["blocked"] = bool(data.get("blocked")) or "/verify" in str(info["page"])
    except CNKIError as exc:
        info["safari"] = "bad"
        info["note"] = str(exc).splitlines()[0][:120]
        return info
    if info["blocked"]:
        info["note"] = "浏览器停在知网安全验证页：先在那个窗口里手动过验证"
    elif "kns.cnki.net" not in str(info["page"]):
        info["note"] = "当前标签页不是知网，检索时会自动打开检索页"
    elif info["login"] == "out":
        info["note"] = "看起来还没登录，能下的文献会受权限限制"
    return info


def verify(cfg: Config, open_page: bool = True) -> dict:
    """核对登录：不打扰当前页面，只有不在知网时才跳检索页，然后读页面判断登录态。"""
    cfg.ensure_dirs()
    drv = use_driver(cfg)
    info: dict = {
        "ready": False,
        "driver": drv.name,
        "label": drv.label,
        "login": "unknown",
        "blocked": False,
        "page": "",
        "note": "",
    }
    try:
        page = drv.url()
        if open_page and "cnki.net" not in page:
            template = str(cfg.get("cnki.search_url", DEFAULT_SEARCH_URL))
            drv.goto(template.format(kw="研究"))
            drv.wait_ready(60)
            time.sleep(1.5)
        data = json.loads(drv.js(READ_JS, timeout=30))
    except CNKIError as exc:
        info["note"] = "浏览器通道不通：" + str(exc).splitlines()[0][:120]
        return info
    info["page"] = data.get("url") or page
    info["login"] = data.get("login") or "unknown"
    info["blocked"] = bool(data.get("blocked")) or "/verify" in str(info["page"])
    if info["blocked"]:
        info["note"] = "浏览器停在知网安全验证页：先在窗口里过验证，再点一次核对"
    elif info["login"] == "in":
        info["ready"] = True
        info["note"] = "已登录，可以开始检索下载"
    elif info["login"] == "out":
        info["note"] = "还没登录：在知网窗口点右上角「登录」，登录完回来点「我已登录，核对」"
    else:
        info["note"] = "没读到登录状态：确认浏览器窗口停在知网页面"
    return info


def run(
    keyword: str,
    cfg: Config,
    state: State,
    pages: int = 1,
    limit: int = 10,
    dry_run: bool = False,
    databases: list[str] | None = None,
    interval: float | None = None,
    log=print,
    progress=None,
    should_stop=None,
) -> dict:
    cfg.ensure_dirs()
    use_driver(cfg)
    dbs = list(databases) if databases is not None else list(cfg.get("cnki.databases") or [])
    gap = float(cfg.get("cnki.interval", 10) if interval is None else interval)
    template = str(cfg.get("cnki.search_url", "https://kns.cnki.net/kns8s/defaultresult/index?kw={kw}&korder=SU"))
    open_in_safari(template.format(kw=keyword))
    wait_ready(60)
    log(f"已在 {driver(cfg).label} 里打开知网检索页。若未登录，先用「打开浏览器登录知网」登一次，再回来继续。")
    time.sleep(3)

    collected: list[dict] = []
    seen: set[str] = set()
    login = "unknown"
    for _ in range(max(1, pages)):
        data = read_results()
        if data.get("blocked"):
            raise CNKIError("检索页出现安全验证：在这个浏览器窗口里手动过验证，或先点「打开浏览器登录知网」登录一次，再重跑")
        login = data.get("login") or login
        for row in data.get("rows", []):
            if row["title"] in seen:
                continue
            seen.add(row["title"])
            collected.append(row)
        log(f"本页读到 {len(data.get('rows', []))} 条，累计 {len(collected)} 条")
        try:
            if safari_js(NEXT_JS, timeout=30) != "clicked":
                break
        except CNKIError:
            break
        time.sleep(3)

    wanted = _filter(collected, dbs)
    targets = wanted[: max(0, limit)]
    target_titles = {row["title"] for row in targets}

    if not collected:
        raise CNKIError(
            f"检索页没读到任何条目。当前页面：{driver(cfg).url()[:90] or '空白'}。"
            "如果停在安全验证或付费/错误页，先在那个浏览器窗口处理，再重试。"
        )

    rows_out: list[dict] = []
    for row in collected:
        category = classify(row)
        if row["title"] not in target_titles:
            reason = "不在所选数据库" if row not in wanted else f"超出本次上限 {limit} 篇"
            rows_out.append({**row, "category": category, "status": STATUS_SKIP, "reason": reason, "file": ""})
        else:
            rows_out.append({
                **row,
                "category": category,
                "status": STATUS_READY if dry_run else "",
                "reason": "预检：只列清单，没有动手" if dry_run else "",
                "file": "",
            })

    log(
        f"检索到 {len(collected)} 条，符合数据库条件 {len(wanted)} 条，"
        + ("本次只预检，不下载" if dry_run else f"准备下载 {len(targets)} 篇")
        + ("" if login != "out" else "；注意：当前页面看似未登录")
    )

    downloaded = 0
    if dry_run:
        if progress:
            progress(len(targets), len(targets), "")
    else:
        picked = [row for row in rows_out if row["title"] in target_titles]
        downloaded = download_rows(picked, cfg, state, interval=gap, log=log, progress=progress, should_stop=should_stop)

    csv_path = _write_list(cfg, rows_out)
    result = {
        "keyword": keyword,
        "at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "pages": pages,
        "limit": limit,
        "databases": dbs,
        "interval": gap,
        "dry_run": dry_run,
        "login": login,
        "found": len(collected),
        "wanted": len(wanted),
        "downloaded": downloaded,
        "csv": str(csv_path),
        "rows": rows_out,
    }
    _save_last(cfg, result)
    log(f"清单已写入：{csv_path}")
    return result


def pick(titles: list[str], cfg: Config, state: State, interval: float | None = None, log=print, progress=None, should_stop=None) -> dict:
    """按预检清单里的题名下载指定条目（勾选下载）。"""
    use_driver(cfg)
    last = last_result(cfg) or {}
    rows = [row for row in (last.get("rows") or []) if row.get("title") in set(titles)]
    if not rows:
        raise CNKIError("上次清单里找不到这些题名，先重新检索一次")
    gap = float(cfg.get("cnki.interval", 10) if interval is None else interval)
    log(f"按勾选下载 {len(rows)} 篇")
    downloaded = download_rows(rows, cfg, state, interval=gap, log=log, progress=progress, should_stop=should_stop)

    by_title = {row["title"]: row for row in rows}
    merged = []
    for row in last.get("rows") or []:
        merged.append(by_title.get(row.get("title"), row))
    last.update({
        "at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "rows": merged,
        "downloaded": downloaded,
        "dry_run": False,
    })
    last["csv"] = str(_write_list(cfg, merged))
    _save_last(cfg, last)
    return last
