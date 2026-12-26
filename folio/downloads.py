"""Persistent per-library download journal, plus batch processing."""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import dedupe, fulltext, imports, sources

RETRYABLE = {"timeout", "network", "http", "service", "limited", "error", "cancelled"}


def _safe(row):
    result = {k: row.get(k) or "" for k in ("title", "author", "date", "source", "url", "doi", "pdf")}
    for k in ("url", "pdf", "title"):
        if result[k].startswith(("http://", "https://")):
            result[k] = re.split(r"[?#]", result[k])[0]
    return result


def journal(cfg):
    return cfg.work_dir / "downloads.jsonl"


def record(cfg, site, row, code, reason="", log=print):
    item = {
        "id": uuid.uuid4().hex,
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "site": site,
        "code": code,
        "reason": reason or fulltext.MESSAGES[code],
        "row": _safe(row),
    }
    item["retry"] = (
        site != "cnki"
        and code in RETRYABLE
        and all(not row.get(k) or row[k] == item["row"][k] for k in ("url", "pdf"))
    )
    try:
        path = journal(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    except OSError:
        log("[警告] 无法写入下载记录，请检查本机磁盘空间和权限")


def history(cfg):
    file = journal(cfg)
    if not file.is_file():
        return []
    items = []
    with file.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                item = json.loads(line)
                if isinstance(item, dict) and isinstance(item.get("row"), dict):
                    items.append(item)
            except ValueError:
                continue
    return items[::-1]


def record_cnki(cfg, row, log):
    if row.get("status") == "成功" or row.get("file"):
        code = "duplicate" if row.get("reason") else "ok"
    else:
        reason = row.get("reason", "")
        code = next(
            (
                k
                for k, pattern in [
                    ("paid", "账户余额不足|需要付费|单篇付费|购买全文|订阅后|充值"),
                    ("verify", "验证"),
                    ("timeout", "秒内|超时"),
                    ("login", "请先登录|需要登录"),
                    ("missing", "没有 PDF"),
                    ("invalid", "无效|损坏"),
                ]
                if re.search(pattern, reason)
            ),
            "error",
        )
    reason = re.sub(r"https?://\S+", "链接", row.get("reason") or "")[:160]
    record(cfg, "cnki", row, code, reason, log)


def existing(state, row):
    if row["url"] and "?" not in row["url"] and row["url"].count("/") > 2 and not row["url"].endswith("/"):
        for p in state.papers.values():
            if (
                p.get("url") == row["url"]
                and p.get("pdf_path")
                and Path(p["pdf_path"]).is_file()
                and not (p.get("doi") and row["doi"] and dedupe.norm_doi(p["doi"]) != row["doi"])
            ):
                return True
    hit = dedupe.check(state, title=row["title"], author=row["author"], doi=row["doi"])
    if hit["kind"] == "exact":
        paper = state.papers[hit["slug"]]
        if paper.get("pdf_path") and Path(paper["pdf_path"]).is_file():
            return True
    return False


def run(cfg, state, site, rows, log, progress, stop):
    counts = Counter()
    total = len(rows)
    for i, row in enumerate(rows):
        if stop():
            break
        title = _safe(row)["title"][:90]
        progress(i, total, title)
        log(f"[{i + 1}/{total}] {title}")
        try:
            if existing(state, row):
                raise fulltext.Failure("duplicate")
            content = fulltext.resolve(row, stop)
            if stop():
                raise fulltext.Failure("cancelled")
            clean = _safe(row)
            clean["database"] = sources.SITES[site][0]
            clean["url"] = clean["url"] or clean["pdf"]
            result = imports.import_pdf_bytes(
                cfg, state, "article.pdf", content, source=site, log=log, metadata=clean
            )
            code = "duplicate" if result["duplicate"] else "ok"
            reason = fulltext.MESSAGES[code]
        except fulltext.Failure as exc:
            code, reason = exc.code, str(exc)
        except Exception as exc:
            code, reason = "error", fulltext.MESSAGES["error"] + " (" + type(exc).__name__ + ")"
        record(cfg, site, row, code, reason, log)
        log(f"   {reason}")
        if code == "cancelled":
            break
        counts[code] += 1
        progress(i + 1, total, title)
    failed = sum(counts.values()) - counts["ok"] - counts["duplicate"]
    log(f"本轮入库 {counts['ok']} 篇，重复 {counts['duplicate']} 篇，未下载 {failed} 篇。详见下载记录。")
