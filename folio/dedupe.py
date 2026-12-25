"""查重：来源 ID、规范化 DOI、文件指纹优先。

题名 + 第一作者只是「可能同一篇」的辅助信号，不能覆盖有效标识冲突：
- DOI 不同、文件指纹不同 → 不判重（允许并存，标疑似重复请人工核对）；
- 缺作者、作者子串（Wang / Wang Xiaoming）、作者不同 → 只标疑似重复；
- 只有题名与第一作者完全一致且没有冲突标识时才算 exact。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .util import normalize, split_authors


def norm_doi(value) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text)
    return text if text.startswith("10.") else ""


def file_sha256(path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _first_author(author: str) -> str:
    parts = split_authors(author or "")
    if not parts:
        return ""
    first = parts[0]
    # RIS 常见「姓, 名」写法：取姓氏部分，避免把 "Wang, San" 与 "Wang" 判成不同作者
    if "," in first:
        first = first.split(",", 1)[0]
    return normalize(first)


def _title(value: str) -> str:
    return normalize(value or "")


def matches_title_author(paper: dict, *, title: str = "", author: str = "") -> bool:
    """题名一致且第一作者一致（或一方缺作者）→ 可用于「无附件题录补件」的候选匹配。"""
    tn = _title(title)
    if not tn or _title(paper.get("title")) != tn:
        return False
    an = _first_author(author)
    other = _first_author(paper.get("author") or "")
    if an and other:
        return an == other
    return True


def check(state, *, title: str = "", author: str = "", doi: str = "", source_id: str = "", sha256: str = "") -> dict:
    """检查一篇待入库文献是否已存在。

    返回 {"kind": "exact" | "possible" | None, "slug": 命中的 slug, "matches": [...], "reasons": [...]}。
    exact：同一来源 ID / DOI / 文件指纹，或题名 + 第一作者完全一致且没有任何冲突标识；
    possible：疑似重复（DOI 冲突、文件不同、作者不同 / 作者子串 / 缺作者），保留为新文献并提示人工核对。
    """
    doi_n = norm_doi(doi)
    if source_id:
        for slug, paper in state.papers.items():
            if paper.get("source_id") and paper.get("source_id") == source_id:
                return {"kind": "exact", "slug": slug, "matches": [slug], "reasons": ["source_id"]}
    if doi_n:
        for slug, paper in state.papers.items():
            if norm_doi(paper.get("doi")) == doi_n:
                return {"kind": "exact", "slug": slug, "matches": [slug], "reasons": ["doi"]}
    if sha256:
        for slug, paper in state.papers.items():
            if paper.get("sha256") and paper.get("sha256") == sha256:
                return {"kind": "exact", "slug": slug, "matches": [slug], "reasons": ["sha256"]}

    title_n = _title(title)
    if not title_n:
        return {"kind": None, "slug": None, "matches": [], "reasons": []}
    author_n = _first_author(author)
    exact_slug: str | None = None
    possible: list[str] = []
    reasons: list[str] = []
    for slug, paper in state.papers.items():
        if _title(paper.get("title")) != title_n:
            continue
        other = _first_author(paper.get("author") or "")
        other_doi = norm_doi(paper.get("doi"))
        if doi_n and other_doi and doi_n != other_doi:
            possible.append(slug)
            reasons.append("doi_conflict")
            continue
        if doi_n and not other_doi:
            # 来件带 DOI、已有条目没有 DOI：无法确认同一篇，不静默判重，允许并存并提示核对
            possible.append(slug)
            reasons.append("doi_unverified")
            continue
        if sha256 and paper.get("sha256") and paper.get("sha256") != sha256:
            possible.append(slug)
            reasons.append("file_diff")
            continue
        if not author_n or not other:
            possible.append(slug)
            reasons.append("missing_author")
            continue
        if author_n == other:
            if exact_slug is None:
                exact_slug = slug
            continue
        if author_n in other or other in author_n:
            possible.append(slug)
            reasons.append("author_partial")
            continue
        possible.append(slug)
        reasons.append("author_mismatch")
    if exact_slug:
        return {"kind": "exact", "slug": exact_slug, "matches": [exact_slug], "reasons": ["title_author"]}
    if possible:
        return {"kind": "possible", "slug": possible[0], "matches": possible, "reasons": list(dict.fromkeys(reasons))}
    return {"kind": None, "slug": None, "matches": [], "reasons": []}


def duplicates(state) -> list[list[str]]:
    """历史重复预览：按规范化题名分组；DOI 有效冲突的条目不放进同一组（不自动删除，交给用户决定）。"""
    groups: dict[str, list[str]] = {}
    for slug, paper in state.papers.items():
        key = _title(paper.get("title"))
        if key:
            groups.setdefault(key, []).append(slug)
    out: list[list[str]] = []
    for slugs in groups.values():
        if len(slugs) < 2:
            continue
        clusters: list[list[str]] = []
        for slug in slugs:
            doi = norm_doi(state.papers[slug].get("doi"))
            placed = False
            for cluster in clusters:
                dois = {norm_doi(state.papers[s].get("doi")) for s in cluster} - {""}
                if not doi or not dois or doi in dois:
                    cluster.append(slug)
                    placed = True
                    break
            if not placed:
                clusters.append([slug])
        out.extend(cluster for cluster in clusters if len(cluster) > 1)
    return out


def merge_into(state, keep_slug: str, drop_slug: str) -> dict:
    """手动合并：把 drop 的元数据补进 keep，保留 PDF，不删文件。DOI 有效冲突时禁止合并。"""
    keep = state.papers.get(keep_slug)
    drop = state.papers.get(drop_slug)
    if not keep or not drop or keep_slug == drop_slug:
        raise ValueError("要合并的两篇文献不存在或相同")
    keep_doi = norm_doi(keep.get("doi"))
    drop_doi = norm_doi(drop.get("doi"))
    if keep_doi and drop_doi and keep_doi != drop_doi:
        raise ValueError("两篇文献的 DOI 不同（有效标识冲突），不能合并；请分别保留或手动确认后再处理")
    merged: list[str] = list(keep.get("merged_from") or [])
    for field in ("author", "source", "date", "doi", "url", "database", "zotero_key", "sha256", "pdf_path"):
        if not keep.get(field) and drop.get(field):
            keep[field] = drop.get(field)
    if drop.get("pdf_path") and drop.get("pdf_path") != keep.get("pdf_path"):
        pdfs = list(keep.get("merged_pdfs") or [])
        if drop["pdf_path"] not in pdfs:
            pdfs.append(drop["pdf_path"])
        keep["merged_pdfs"] = pdfs
    stages = keep.setdefault("stages", {})
    for name, entry in (drop.get("stages") or {}).items():
        if name not in stages and entry:
            stages[name] = entry
    merged.append(drop_slug)
    keep["merged_from"] = merged
    state.papers.pop(drop_slug, None)
    state.save()
    return keep
