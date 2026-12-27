"""阶段 5：把结果写进 Zotero 和 Obsidian。

- 归档前检查依赖：要写笔记就必须有有效摘要；只入库 PDF 时允许没有摘要并明确标注「仅 PDF 已入库」。
- 分目标记录结果（obsidian / zotero / pdf 附件），部分失败如实返回，重试时只补失败的目标。
- 全部目标关闭时不假装成功，提示可导出 Markdown。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import notes
from . import rules
from .config import Config
from .obsidian import NoteConflict, sync_note, write_note
from .state import State
from .util import reason, split_authors
from .zotero import Zotero, ZoteroError

JOURNAL_CATEGORIES = {"高水平期刊", "普通期刊"}
_DEFAULT_WRITE_NOTE = write_note


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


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
    tags = rules.tags(cfg, category)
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


def _summary_ready(cfg: Config, slug: str, paper: dict) -> tuple[bool, str]:
    """归档前校验：原文 Markdown 必须存在且非空；摘要必须是有效摘要（不是仅标题 / 仅元数据 / 空结论）。"""
    md = cfg.md_path(slug, paper, "md")
    if not md.exists():
        return False, "缺少原文 Markdown，先完成「转 Markdown」再归档"
    try:
        if md.stat().st_size == 0 or not md.read_text(encoding="utf-8").strip():
            return False, "原文 Markdown 是空的，先重新「转 Markdown」再归档"
    except OSError:
        return False, "原文 Markdown 读不出来，先重新「转 Markdown」再归档"
    return notes.summary_status(cfg, slug, paper)


def _has_summary(cfg: Config, slug: str, paper: dict) -> bool:
    ok, _reason = _summary_ready(cfg, slug, paper)
    return ok


def archive(
    cfg: Config,
    state: State,
    slugs: list[str] | None = None,
    force: bool = False,
    pdf_only: bool = False,
    conflict_policy: str = "merge",
    log=print,
    progress=None,
    should_stop=None,
) -> dict:
    write_notes = bool(cfg.get("obsidian.enabled", True))
    want_zotero = bool(cfg.get("zotero.enabled", False))
    zotero = None
    zotero_reason = ""
    if want_zotero:
        try:
            zotero = Zotero.from_config(cfg)
        except ZoteroError as exc:
            zotero_reason = f"Zotero 已启用但不可用：{exc}"
            log(f"[警告] {zotero_reason}")

    collections: dict[str, str] = {}
    if zotero:
        try:
            cache = {}

            def collection_for(category):
                parent = None
                for name in rules.parts(cfg, "zotero", category):
                    pair = (parent, name)
                    if pair not in cache:
                        cache[pair] = zotero.ensure_collection(name, parent)
                    parent = cache[pair]
                return parent

            for category in cfg.categories:
                collections[category] = collection_for(category)
            log("Zotero 分类就绪")
        except ZoteroError as exc:
            zotero_reason = f"Zotero 已启用但不可用：{exc}"
            log(f"[警告] {zotero_reason}，本次只写 Obsidian")
            zotero = None

    queue = slugs or list(state.papers)
    total = len(queue)

    if not write_notes and not zotero:
        msg = "归档目标都已关闭或不可用，本次跳过；可在阅读页导出 Markdown"
        if zotero_reason:
            msg += f"（{zotero_reason}）"
        log(msg)
        for slug in queue:
            state.mark(slug, "archive", ok=False, skipped=True, error=msg)
        state.save()
        if progress:
            progress(total, total, "")
        return {"ok": 0, "skipped": total, "failed": 0, "zotero": 0, "message": msg}
    if not zotero:
        log("Zotero 未启用或不可用，本次只写 Obsidian")
    if not write_notes:
        log("Obsidian 未启用（[obsidian] enabled = false），本次只写 Zotero")

    stats = {"ok": 0, "skipped": 0, "failed": 0, "zotero": 0, "partial": 0}
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if should_stop and should_stop():
            log("已取消：归档阶段提前结束")
            break
        if paper is None:
            continue
        prior = state.stage(slug, "archive") or {}
        retry = bool(prior.get("partial") or paper.get("note_stale"))
        if state.done(slug, "archive") and not force and not retry:
            stats["skipped"] += 1
            continue

        has_summary, summary_reason = _summary_ready(cfg, slug, paper)
        do_notes = write_notes
        mode_note = ""
        skipped_obsidian: dict | None = None
        if do_notes and not has_summary:
            if pdf_only:
                do_notes = False
                mode_note = f"未生成有效摘要（{summary_reason}），本次仅 PDF 入库"
                skipped_obsidian = {"ok": False, "skipped": True, "reason": mode_note}
                log(f"[仅 PDF] {paper.get('title', slug)}：{mode_note}")
            else:
                state.mark(slug, "archive", ok=False, error=f"{summary_reason}；先跑摘要再归档（需要原文 Markdown 与有效摘要）")
                stats["failed"] += 1
                log(f"[失败] {paper.get('title', slug)}：{summary_reason}（跳过这一篇，继续后面的）")
                continue

        # 重试时只补失败的目标：上一次已成功且产物还在的目标直接沿用
        prev_targets = (prior.get("targets") or {}) if (force or retry) else {}
        targets: dict[str, dict] = {}

        key = paper.get("zotero_key")
        if zotero:
            prev_z = prev_targets.get("zotero") or {}
            if prev_z.get("ok") and key:
                targets["zotero"] = dict(prev_z)
            else:
                try:
                    if not key:
                        category = paper.get("category") or "其他"
                        collection = collections.get(category)
                        if not collection:
                            collection = collection_for(category)
                            collections[category] = collection
                        key = zotero.find_by_slug(slug, collection) or zotero.find_by_tag(slug, collection)
                    if not key:
                        key = zotero.create_item(_payload(cfg, slug, paper, collection))
                        stats["zotero"] += 1
                        log(f"[Zotero] 新建条目 {key}")
                    else:
                        log(f"[Zotero] 复用已有条目 {key}")
                    state.upsert(slug, zotero_key=key)
                    targets["zotero"] = {"ok": True, "key": key}
                except Exception as exc:
                    targets["zotero"] = {"ok": False, "error": reason(exc)}
                    log(f"[警告] Zotero 建条目失败：{reason(exc)}")

            prev_pdf = prev_targets.get("pdf") or {}
            if targets.get("zotero", {}).get("ok") and key:
                if prev_pdf.get("ok"):
                    targets["pdf"] = dict(prev_pdf)
                else:
                    pdf = paper.get("pdf_path")
                    if pdf and Path(pdf).exists():
                        try:
                            if zotero.ensure_pdf(key, Path(pdf), paper.get("title") or slug):
                                targets["pdf"] = {"ok": True}
                                log("   PDF 已附到条目上")
                            else:
                                targets["pdf"] = {"ok": False, "error": "Zotero 未接受附件"}
                                log("[警告] PDF 没上传，Zotero 里只有条目没有文件")
                        except Exception as exc:
                            targets["pdf"] = {"ok": False, "error": reason(exc)}
                            log(f"[警告] PDF 没传上去：{reason(exc)}")
                    else:
                        targets["pdf"] = {"ok": False, "error": "本地 PDF 不存在"}
                        log("[警告] 本地 PDF 不见了，Zotero 里只有条目没有文件")
            else:
                targets["pdf"] = {"ok": False, "error": "Zotero 条目未就绪"}

        if skipped_obsidian is not None:
            targets["obsidian"] = skipped_obsidian

        note = None
        if do_notes:
            prev_o = prev_targets.get("obsidian") or {}
            prev_note = prev_o.get("note") or paper.get("note_path")
            prev_stage = prior
            retrying_partial = bool(prev_stage.get("partial") or prev_stage.get("failed_targets"))
            if prev_o.get("ok") and prev_note and Path(prev_note).exists() and not paper.get("note_stale") and retrying_partial:
                note = Path(prev_note)
                targets["obsidian"] = {"ok": True, "note": str(note)}
                log("   Obsidian 笔记上次已写入，本次不重复写（只补上次失败的目标）")
            elif write_note is not _DEFAULT_WRITE_NOTE:
                # 单测 / 外部替换了 write_note：沿用旧调用方式
                try:
                    note = write_note(cfg, slug, paper, key)
                    targets["obsidian"] = {"ok": True, "note": str(note)}
                except Exception as exc:
                    targets["obsidian"] = {"ok": False, "error": reason(exc)}
                    log(f"[警告] Obsidian 笔记写入失败：{reason(exc)}")
            else:
                try:
                    info = sync_note(cfg, slug, paper, key, policy=conflict_policy)
                    note = Path(info["path"])
                    targets["obsidian"] = {
                        "ok": True,
                        "note": str(note),
                        "external_edit": bool(info.get("external_edit")),
                        "conflict": bool(info.get("conflict")),
                        "backup": info.get("backup") or "",
                        "diff": info.get("diff") or "",
                        "unchanged": bool(info.get("unchanged")),
                        "preserved_external": bool(info.get("preserved_external")),
                    }
                    if info.get("conflict"):
                        kept = "已保留外部修改" if info.get("preserved_external") else "旧文件已另存备份"
                        backup_note = f"，备份：{info['backup']}" if info.get("backup") else ""
                        log(f"[提示] Obsidian 笔记检测到外部修改（{info.get('reason') or '同步后被改动'}）：{kept}{backup_note}")
                except NoteConflict as exc:
                    targets["obsidian"] = {
                        "ok": False,
                        "error": f"Obsidian 笔记有外部修改，已中止同步（原文件未改动）：{exc.path}",
                        "conflict": True,
                        "diff": exc.diff,
                        "path": exc.path,
                    }
                    log(f"[冲突] Obsidian 笔记有外部修改，已中止同步，原文件未改动：{exc.path}")
                except Exception as exc:
                    targets["obsidian"] = {"ok": False, "error": reason(exc)}
                    log(f"[警告] Obsidian 笔记写入失败：{reason(exc)}")

        note_ok = bool(targets.get("obsidian", {}).get("ok"))
        zotero_ok = bool(targets.get("zotero", {}).get("ok"))
        requested = []
        if write_notes:
            requested.append("obsidian")
        if want_zotero:
            requested.append("zotero")
            if zotero_ok:
                requested.append("pdf")
        failed_targets = [name for name in requested if not targets.get(name, {}).get("ok") and not targets.get(name, {}).get("skipped")]
        ok = note_ok or zotero_ok
        mode = "pdf_only" if (ok and not note_ok) else "full"

        if ok:
            partial = bool(failed_targets)
            state.mark(
                slug,
                "archive",
                ok=True,
                note=str(note) if note else None,
                zotero_key=key,
                targets=targets,
                partial=partial,
                failed_targets=failed_targets,
                mode=mode,
                at=_now(),
                error=("部分目标失败：" + "；".join(f"{name}: {targets[name].get('error', '')}" for name in failed_targets)) if partial else None,
            )
            if note_ok:
                state.upsert(slug, note_stale=False)
            if note:
                state.upsert(slug, note_path=str(note))
            state.save()
            stats["ok"] += 1
            if partial:
                stats["partial"] += 1
            if note:
                log(f"   笔记 → {note}")
            if mode == "pdf_only" and zotero_ok and targets.get("pdf", {}).get("ok"):
                log("   仅 PDF 已入库（没有写阅读笔记）")
        else:
            errors = "；".join(f"{name}: {targets[name].get('error', '未完成')}" for name in requested if not targets.get(name, {}).get("ok"))
            state.mark(slug, "archive", ok=False, error=errors or "归档未完成", targets=targets, at=_now())
            state.save()
            stats["failed"] += 1
            log(f"   失败：{errors or '归档未完成'}（跳过这一篇，继续后面的）")

    if progress:
        progress(total, total, "")
    return stats
