"""阶段 5：把结果写进 Zotero 和 Obsidian。"""

from __future__ import annotations

import re
from pathlib import Path

from .config import Config
from .obsidian import write_note
from .state import State
from .util import reason, split_authors
from .zotero import Zotero, ZoteroError

JOURNAL_CATEGORIES = {"高水平期刊", "普通期刊"}


def _creators(author: str) -> list[dict]:
    """把「李博; 杨洪泽; 杨宛萤」拆成多个作者；外文名拆姓和名，中文名整串放 name。"""
    creators = []
    for name in split_authors(author):
        if " " in name and re.search(r"[A-Za-z]", name):
            parts = name.split()
            creators.append({"creatorType": "author", "firstName": " ".join(parts[:-1]), "lastName": parts[-1]})
        else:
            creators.append({"creatorType": "author", "name": name})
    return creators


def _payload(cfg: Config, slug: str, paper: dict, collection_key: str) -> dict:
    category = paper.get("category") or "其他"
    tags = list(dict.fromkeys([cfg.topic, category]))
    item_type = "journalArticle" if category in JOURNAL_CATEGORIES and paper.get("source") else "document"
    payload = {
        "itemType": item_type,
        "title": paper.get("title") or slug,
        "creators": _creators(paper.get("author") or ""),
        "date": paper.get("date") or "",
        "url": paper.get("url") or "",
        "tags": [{"tag": tag} for tag in tags],
        "collections": [collection_key],
        "extra": f"Folio slug: {slug}\nCNKI 数据库：{paper.get('database') or '未知'}",
    }
    if item_type == "journalArticle":
        payload["publicationTitle"] = paper.get("source") or ""
    return payload


def archive(cfg: Config, state: State, slugs: list[str] | None = None, force: bool = False, log=print, progress=None) -> dict:
    write_notes = bool(cfg.get("obsidian.enabled", True))
    zotero = None
    try:
        zotero = Zotero.from_config(cfg)
    except ZoteroError as exc:
        log(f"[警告] Zotero 不可用，这次只写 Obsidian：{exc}")
    if zotero is None and cfg.get("zotero.enabled"):
        log(f"[警告] Zotero 已启用但配置不全，这次只写 Obsidian。key 填在：{cfg.env_path()}")

    collections: dict[str, str] = {}
    if zotero:
        try:
            root = zotero.ensure_collection(str(cfg.get("zotero.collection_root") or cfg.topic))
            for category in cfg.categories:
                collections[category] = zotero.ensure_collection(category, root)
            log(f"Zotero 分类就绪：{cfg.topic} / {len(collections)} 个子分类")
        except ZoteroError as exc:
            log(f"[警告] Zotero 不可用，只写 Obsidian：{exc}")
            zotero = None
    if not zotero and not write_notes:
        log("Zotero 和 Obsidian 都没启用（config.toml 里 [zotero] enabled 与 [obsidian] enabled 都是 false），归档这一步先跳过")
        return {"ok": 0, "skipped": len(slugs or state.papers), "failed": 0, "zotero": 0}
    if not zotero:
        log("Zotero 未启用，本次只写 Obsidian")
    if not write_notes:
        log("Obsidian 未启用（[obsidian] enabled = false），本次只写 Zotero")

    stats = {"ok": 0, "skipped": 0, "failed": 0, "zotero": 0}
    queue = slugs or list(state.papers)
    total = len(queue)
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if paper is None:
            continue
        if state.done(slug, "archive") and not force:
            stats["skipped"] += 1
            continue
        if write_notes and not cfg.md_path(slug, paper, "summary").exists():
            state.mark(slug, "archive", ok=False, error="还没有摘要")
            stats["failed"] += 1
            log(f"[失败] {paper.get('title', slug)}：先跑 summarize（跳过这一篇，继续后面的）")
            continue

        key = paper.get("zotero_key")
        if zotero and not key:
            try:
                key = zotero.find_by_slug(slug) or zotero.find_by_tag(slug)
                if not key:
                    collection = collections.get(paper.get("category") or "其他")
                    if not collection:
                        collection = zotero.ensure_collection(paper.get("category") or "其他")
                        collections[paper.get("category") or "其他"] = collection
                    key = zotero.create_item(_payload(cfg, slug, paper, collection))
                    stats["zotero"] += 1
                    log(f"[Zotero] 新建条目 {key}")
                state.upsert(slug, zotero_key=key)
            except Exception as exc:
                log(f"[警告] Zotero 建条目失败，继续写 Obsidian：{reason(exc)}")
                key = None

        if zotero and key:
            pdf = paper.get("pdf_path")
            if pdf and Path(pdf).exists():
                try:
                    if zotero.ensure_pdf(key, Path(pdf), paper.get("title") or slug):
                        log("   PDF 已附到条目上")
                    else:
                        log("[警告] PDF 没上传，Zotero 里只有条目没有文件")
                except Exception as exc:
                    log(f"[警告] PDF 没传上去：{reason(exc)}")
            elif pdf:
                log(f"[警告] 本地 PDF 不见了，Zotero 里只有条目：{pdf}")

        note = None
        if write_notes:
            try:
                note = write_note(cfg, slug, paper, key)
            except Exception as exc:
                state.mark(slug, "archive", ok=False, error=reason(exc), zotero_key=key)
                stats["failed"] += 1
                log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
                continue

        state.mark(slug, "archive", ok=True, note=str(note) if note else None, zotero_key=key)
        if note:
            state.upsert(slug, note_path=str(note))
            state.save()
        stats["ok"] += 1
        if note:
            log(f"   笔记 → {note}")
        elif key:
            log("   条目已就绪（Obsidian 未启用，没写笔记）")

    if progress:
        progress(total, total, "")
    return stats
