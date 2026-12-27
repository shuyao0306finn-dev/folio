"""导入：PDF 文件（上传 / 目录扫描共用）、RIS 题录。

- PDF 上传会校验格式 / 大小 / 重复；同名同作者的无附件题录（如 RIS 导入的「待补 PDF」）会被自动补件，
  保留原 DOI、来源、年份与用户层数据；存在多条候选时返回 needs_choice 交给界面选择。
- 同一附件重复上传不会增加记录；不同 DOI、不同文件或作者不同的同名文献只标疑似重复并允许并存。
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path

from . import dedupe
from .config import Config
from .state import State
from . import rules
from .util import display_stem, slugify

MAX_PDF_BYTES = 80 * 1024 * 1024


class ImportError_(RuntimeError):
    pass


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _unique_slug(state: State, base: str) -> str:
    slug, index = base, 2
    while slug in state.papers:
        slug = f"{base}-{index}"
        index += 1
    return slug


def _split_stem(stem: str) -> tuple[str, str]:
    if "_" in stem:
        title, author = stem.rsplit("_", 1)
        return title.strip(), author.strip()
    return stem.strip(), ""


def _category(cfg: Config, raw: str | None) -> str:
    value = (raw or "").strip()
    return value if value in cfg.categories else "其他"


def _has_pdf(paper: dict | None) -> bool:
    if not paper:
        return False
    raw = paper.get("pdf_path")
    return bool(raw) and Path(raw).exists()


def _save_pdf_file(cfg: Config, category: str, title: str, author: str, data: bytes) -> Path:
    folder = cfg.pdf_dir / category
    folder.mkdir(parents=True, exist_ok=True)
    stem = rules.stem(cfg, title or "未命名文献", author or "")
    target = folder / f"{stem}.pdf"
    index = 2
    while target.exists():
        if target.stat().st_size == len(data) and hashlib.sha256(target.read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest():
            return target
        target = folder / f"{stem}-{index}.pdf"
        index += 1
    target.write_bytes(data)
    return target


def _attach_pdf(cfg: Config, state: State, slug: str, filename: str, data: bytes, sha: str, log) -> dict:
    """把 PDF 补到已有的无附件题录上：保留原题录信息与用户层，不新增记录。"""
    paper = state.papers[slug]
    category = paper.get("category") or "其他"
    title = paper.get("title") or _split_stem(Path(filename).stem)[0] or slug
    author = paper.get("author") or ""
    target = _save_pdf_file(cfg, category, title, author, data)
    state.upsert(slug, pdf_path=str(target), sha256=sha, attached_at=_now())
    state.mark(slug, "download", ok=True, file=str(target), source="upload", note="PDF 已补件（关联到已有题录）")
    state.save()
    log(f"[补件] {filename} → 关联到已有题录「{title}」（保留原 DOI / 来源 / 笔记）")
    return {"slug": slug, "duplicate": False, "attached": True, "possible": [], "title": title}


def import_pdf_bytes(
    cfg: Config,
    state: State,
    filename: str,
    data: bytes,
    category: str | None = None,
    source: str = "upload",
    log=print,
    attach_to: str | None = None,
    force_new: bool = False,
    metadata: dict | None = None,
) -> dict:
    """把一份 PDF 字节流登记进文献库。校验格式 / 大小 / 查重 / 补件，返回入库结果。"""
    name = Path(filename or "paper.pdf").name
    if not name.lower().endswith(".pdf"):
        raise ImportError_("只支持 PDF 文件")
    if not data:
        raise ImportError_("文件是空的")
    if len(data) > MAX_PDF_BYTES:
        raise ImportError_(f"文件超过 {MAX_PDF_BYTES // 1024 // 1024} MB 上限")
    if not data[:5].startswith(b"%PDF-"):
        raise ImportError_("不是有效的 PDF 文件（缺少 %PDF 头，可能已损坏）")

    title, author = _split_stem(Path(name).stem)
    if metadata:
        title, author = metadata["title"], metadata["author"]
    sha = hashlib.sha256(data).hexdigest()

    # 1) 同一附件重复上传：已有记录带相同指纹 / 已有 PDF 字节完全相同 → 不新增记录
    for slug, paper in state.papers.items():
        if paper.get("sha256") == sha and _has_pdf(paper):
            log(f"[跳过] {name}：已在清单里（{paper.get('title', slug)}）")
            return {"slug": slug, "duplicate": True, "possible": [], "title": title}
        raw = paper.get("pdf_path")
        if raw and Path(raw).exists():
            try:
                if Path(raw).stat().st_size == len(data) and dedupe.file_sha256(raw) == sha:
                    log(f"[跳过] {name}：同一附件已在清单里（{paper.get('title', slug)}）")
                    return {"slug": slug, "duplicate": True, "possible": [], "title": title}
            except OSError:
                pass

    # 2) 用户明确指定关联到某条题录
    if attach_to:
        if attach_to not in state.papers:
            raise ImportError_("要关联的题录不存在")
        paper = state.papers[attach_to]
        if _has_pdf(paper):
            raise ImportError_("这条题录已经有 PDF 附件了；如要另存为新文献请选择「作为新文献导入」")
        return _attach_pdf(cfg, state, attach_to, name, data, sha, log)

    # 3) 同名同作者、没有 PDF 的题录（如 RIS 待补 PDF）：补件而不是判重跳过
    if not force_new and not metadata:
        candidates = [
            slug
            for slug, paper in state.papers.items()
            if not _has_pdf(paper) and dedupe.matches_title_author(paper, title=title, author=author)
        ]
        if len(candidates) == 1:
            return _attach_pdf(cfg, state, candidates[0], name, data, sha, log)
        if len(candidates) > 1:
            log(f"[待选择] {name}：有 {len(candidates)} 条无 PDF 的同名题录，等待选择关联哪一条")
            return {
                "needs_choice": True,
                "duplicate": False,
                "title": title,
                "possible": [],
                "candidates": [
                    {
                        "slug": s,
                        "title": state.papers[s].get("title") or s,
                        "author": state.papers[s].get("author") or "",
                        "doi": state.papers[s].get("doi") or "",
                        "source": state.papers[s].get("source") or "",
                        "date": state.papers[s].get("date") or "",
                    }
                    for s in candidates
                ],
            }

    # 4) 常规查重（exact 只认强标识或题名+作者且无冲突）
    hit = dedupe.check(state, title=title, author=author, sha256=sha, doi=(metadata or {}).get("doi", ""))
    if hit["kind"] == "exact":
        slug = hit["slug"]
        paper = state.papers[slug]
        if not _has_pdf(paper):
            return _attach_pdf(cfg, state, slug, name, data, sha, log)
        log(f"[跳过] {name}：已在清单里（{paper.get('title', slug)}）")
        return {"slug": slug, "duplicate": True, "possible": [], "title": title}

    cat = _category(cfg, category)
    target = _save_pdf_file(cfg, cat, title, author, data)
    base = slugify(title, author)
    slug = _unique_slug(state, base)
    state.upsert(
        slug,
        title=title or name,
        author=author,
        category=cat,
        pdf_path=str(target),
        sha256=sha,
        source=(metadata.get("source") or metadata["database"]) if metadata else source,
        **({k: metadata[k] for k in ("doi", "date", "url", "database")} if metadata else {}),
        **({"source_type": source} if metadata else {}),
        imported_at=_now(),
    )
    if hit["kind"] == "possible":
        state.upsert(slug, possible_duplicates=hit["matches"], possible_reasons=hit.get("reasons") or [])
    state.mark(slug, "download", ok=True, file=str(target), source=source)
    state.save()
    log(f"[导入] {name} → {target.name}（{len(data) // 1024} KB）")
    return {
        "slug": slug,
        "duplicate": False,
        "attached": False,
        "possible": hit["matches"] if hit["kind"] == "possible" else [],
        "reasons": hit.get("reasons") or [],
        "title": title or name,
    }


def import_pdf_base64(
    cfg: Config,
    state: State,
    filename: str,
    data_b64: str,
    category: str | None = None,
    log=print,
    attach_to: str | None = None,
    force_new: bool = False,
) -> dict:
    import base64
    import binascii

    try:
        data = base64.b64decode(data_b64 or "", validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ImportError_(f"文件内容解码失败：{exc}") from exc
    return import_pdf_bytes(
        cfg, state, filename, data, category=category, log=log, attach_to=attach_to, force_new=force_new
    )


def parse_ris(text: str) -> list[dict]:
    """解析 RIS 题录（CNKI / Web of Science / EndNote 都能导出这种格式）。"""
    records: list[dict] = []
    current: dict[str, list[str]] = {}
    last_tag: str | None = None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        match = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if match:
            tag, value = match.group(1), match.group(2).strip()
            if tag == "ER":
                if current:
                    records.append(current)
                current, last_tag = {}, None
                continue
            current.setdefault(tag, []).append(value)
            last_tag = tag
        elif last_tag and line.strip() and current.get(last_tag):
            current[last_tag][-1] += " " + line.strip()
    if current:
        records.append(current)

    out = []
    for rec in records:
        def first(*tags: str) -> str:
            for tag in tags:
                values = rec.get(tag) or []
                if values and values[0].strip():
                    return values[0].strip()
            return ""

        out.append(
            {
                "title": first("TI", "T1"),
                "author": "; ".join(v.strip() for v in (rec.get("AU") or rec.get("A1") or []) if v.strip()),
                "date": first("PY", "DA", "Y1")[:4],
                "source": first("JO", "JF", "T2"),
                "doi": first("DO"),
                "url": first("UR"),
                "pdf": first("L1"),
                "database": first("DB"),
                "abstract": first("AB", "N2"),
            }
        )
    return [item for item in out if item["title"]]


def _import_records(
    cfg: Config, state: State, records: list[dict], source_type: str, category: str | None = None, log=print
) -> dict:
    added, skipped, possible = 0, 0, []
    for item in records:
        hit = dedupe.check(state, title=item["title"], author=item["author"], doi=item["doi"])
        if hit["kind"] == "exact":
            skipped += 1
            continue
        base = slugify(item["title"], item["author"])
        slug = _unique_slug(state, base)
        cat = _category(cfg, category)
        state.upsert(
            slug,
            title=item["title"],
            author=item["author"],
            category=cat,
            date=item["date"],
            source=item["source"],
            doi=item["doi"],
            url=item["url"],
            database=item["database"],
            source_type=source_type,
            bibtex_type=item.get("bibtex_type") or "",
            imported_at=_now(),
        )
        if hit["kind"] == "possible":
            state.upsert(slug, possible_duplicates=hit["matches"], possible_reasons=hit.get("reasons") or [])
            possible.append(slug)
        state.mark(slug, "download", ok=False, error="待补 PDF：可下载 PDF 后拖进页面，或放进 pdf/ 再扫描")
        added += 1
    state.save()
    label = "BibTeX " if source_type == "bibtex" else ""
    log(f"[题录] {label}解析 {len(records)} 条：新增 {added} 条待补 PDF，跳过重复 {skipped} 条")
    return {"parsed": len(records), "added": added, "skipped": skipped, "possible": possible}


def import_ris(cfg: Config, state: State, text: str, category: str | None = None, log=print) -> dict:
    records = parse_ris(text)
    if not records:
        raise ImportError_("没解析出 RIS 题录（需要以 TY  - 开头、ER  - 结束的记录）")
    return _import_records(cfg, state, records, "ris", category=category, log=log)


def _clean_bib_text(value: str) -> str:
    text = (value or "").strip()
    if text.startswith("{") and text.endswith("}"):
        text = text[1:-1]
    text = text.replace("{", "").replace("}", "")
    text = re.sub(r"\\([&%$#_{}])", r"\1", text)
    text = re.sub(r"\\['\"`^~]\{?([A-Za-z])\}?", r"\1", text)
    text = re.sub(r"\\[A-Za-z]+\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip('"').strip()


def _bib_entries(text: str) -> list[tuple[str, str]]:
    """按大括号配对切出 BibTeX 条目，返回 [(类型, 条目正文)]。"""
    out: list[tuple[str, str]] = []
    src = text or ""
    i, n = 0, len(src)
    while i < n:
        at = src.find("@", i)
        if at < 0:
            break
        m = re.match(r"@\s*([A-Za-z]+)\s*\{", src[at:])
        if not m:
            i = at + 1
            continue
        kind = m.group(1).lower()
        start = at + m.end()
        depth, j = 1, start
        while j < n and depth:
            if src[j] == "{":
                depth += 1
            elif src[j] == "}":
                depth -= 1
            j += 1
        if depth:
            break
        out.append((kind, src[start : j - 1]))
        i = j
    return out


def _parse_bib_fields(body: str) -> dict[str, str]:
    # 跳过引用键（第一个逗号之前）
    comma = body.find(",")
    content = body[comma + 1 :] if comma >= 0 else body
    fields: dict[str, str] = {}
    i, n = 0, len(content)
    while i < n:
        while i < n and content[i] in " \t\r\n,":
            i += 1
        m = re.match(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", content[i:])
        if not m:
            nxt = content.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
            continue
        key = m.group(1).lower()
        i += m.end()
        if i < n and content[i] == "{":
            depth, j = 1, i + 1
            while j < n and depth:
                if content[j] == "{":
                    depth += 1
                elif content[j] == "}":
                    depth -= 1
                j += 1
            value = content[i + 1 : j - 1]
            i = j
        elif i < n and content[i] == '"':
            j = i + 1
            depth = 0
            while j < n:
                if content[j] == "{":
                    depth += 1
                elif content[j] == "}":
                    depth -= 1
                elif content[j] == '"' and depth == 0:
                    break
                j += 1
            value = content[i + 1 : j]
            i = j + 1
        else:
            j = i
            while j < n and content[j] not in ",\n\r":
                j += 1
            value = content[i:j].strip()
            i = j
        fields[key] = value
    return fields


def parse_bibtex(text: str) -> list[dict]:
    """解析 BibTeX 题录（Google Scholar / Zotero / CNKI 等导出的 .bib）。"""
    out: list[dict] = []
    for kind, body in _bib_entries(text):
        f = _parse_bib_fields(body)
        title = _clean_bib_text(f.get("title", ""))
        if not title:
            continue
        authors = [
            _clean_bib_text(a)
            for a in re.split(r"\s+and\s+", f.get("author") or f.get("editor") or "")
            if _clean_bib_text(a)
        ]
        year = f.get("year") or f.get("date") or ""
        year = re.search(r"\d{4}", year).group(0) if re.search(r"\d{4}", year) else year
        if kind in ("inproceedings", "conference", "incollection"):
            source = f.get("booktitle") or f.get("journal") or ""
        elif kind in ("phdthesis", "mastersthesis"):
            source = f.get("school") or ""
        elif kind == "techreport":
            source = f.get("institution") or ""
        elif kind == "book":
            source = f.get("publisher") or ""
        else:
            source = f.get("journal") or f.get("booktitle") or f.get("publisher") or f.get("howpublished") or ""
        doi = _clean_bib_text(f.get("doi", ""))
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.I)
        out.append(
            {
                "title": title,
                "author": "; ".join(authors),
                "date": year,
                "source": _clean_bib_text(source),
                "doi": doi,
                "url": _clean_bib_text(f.get("url", "")),
                "database": "",
                "abstract": _clean_bib_text(f.get("abstract", "")),
                "bibtex_type": kind,
            }
        )
    return out


def import_bibtex(cfg: Config, state: State, text: str, category: str | None = None, log=print) -> dict:
    records = parse_bibtex(text)
    if not records:
        raise ImportError_("没解析出 BibTeX 题录（需要 @article{…, title={…}, …} 形式）")
    return _import_records(cfg, state, records, "bibtex", category=category, log=log)


# ---------- 题录导出（RIS / BibTeX） ----------

def _author_list(paper: dict) -> list[str]:
    raw = str(paper.get("author") or "")
    return [part.strip() for part in re.split(r"\s*[;；]\s*", raw) if part.strip()]


def _year(paper: dict) -> str:
    m = re.search(r"\d{4}", str(paper.get("date") or ""))
    return m.group(0) if m else ""


def _ris_type(paper: dict) -> str:
    bt = str(paper.get("bibtex_type") or "").lower()
    if bt in ("phdthesis", "mastersthesis"):
        return "THES"
    if bt in ("inproceedings", "conference", "incollection"):
        return "CPAPER"
    if bt == "book":
        return "BOOK"
    cat = str(paper.get("category") or "")
    if "学位" in cat:
        return "THES"
    if "会议" in cat:
        return "CPAPER"
    if "报纸" in cat:
        return "NEWS"
    if "图书" in cat:
        return "BOOK"
    return "JOUR"


def _bib_type(paper: dict) -> str:
    bt = str(paper.get("bibtex_type") or "").lower()
    if bt in ("phdthesis", "mastersthesis"):
        return "phdthesis"
    if bt in ("inproceedings", "conference", "incollection"):
        return "inproceedings"
    if bt == "book":
        return "book"
    if bt == "article":
        return "article"
    cat = str(paper.get("category") or "")
    if "学位" in cat:
        return "phdthesis"
    if "会议" in cat:
        return "inproceedings"
    if "图书" in cat:
        return "book"
    if "报纸" in cat:
        return "misc"
    return "article"


def to_ris(paper: dict) -> str:
    """把一篇文献题录导出为 RIS（Zotero / EndNote / NoteExpress 可读）。"""
    lines = [f"TY  - {_ris_type(paper)}", f"TI  - {paper.get('title') or ''}"]
    for author in _author_list(paper):
        lines.append(f"AU  - {author}")
    if _year(paper):
        lines.append(f"PY  - {_year(paper)}")
    if paper.get("source"):
        lines.append(f"JO  - {paper.get('source')}")
    if paper.get("doi"):
        lines.append(f"DO  - {paper.get('doi')}")
    if paper.get("url"):
        lines.append(f"UR  - {paper.get('url')}")
    if paper.get("database"):
        lines.append(f"DB  - {paper.get('database')}")
    if paper.get("abstract"):
        lines.append(f"AB  - {str(paper.get('abstract')).replace(chr(10), ' ')}")
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"


def _bib_key(paper: dict, index: int) -> str:
    raw = str(paper.get("slug") or paper.get("title") or f"folio{index}")
    key = re.sub(r"[^A-Za-z0-9_:.-]", "-", raw).strip("-")
    if not key or key[0].isdigit():
        key = f"folio-{key}" if key else f"folio{index}"
    return key


def to_bibtex(paper: dict, index: int = 1) -> str:
    """把一篇文献题录导出为 BibTeX（Zotero / LaTeX / Pandoc 可读）。"""
    kind = _bib_type(paper)
    fields: list[tuple[str, str]] = [("title", "{" + str(paper.get("title") or "") + "}")]
    authors = _author_list(paper)
    if authors:
        fields.append(("author", "{" + " and ".join(authors) + "}"))
    if _year(paper):
        fields.append(("year", "{" + _year(paper) + "}"))
    source = str(paper.get("source") or "")
    if source:
        if kind == "article":
            fields.append(("journal", "{" + source + "}"))
        elif kind == "inproceedings":
            fields.append(("booktitle", "{" + source + "}"))
        elif kind == "phdthesis":
            fields.append(("school", "{" + source + "}"))
        elif kind == "book":
            fields.append(("publisher", "{" + source + "}"))
        else:
            fields.append(("howpublished", "{" + source + "}"))
    if paper.get("doi"):
        fields.append(("doi", "{" + str(paper.get("doi")) + "}"))
    if paper.get("url"):
        fields.append(("url", "{" + str(paper.get("url")) + "}"))
    body = ",\n".join(f"  {k} = {v}" for k, v in fields)
    return f"@{kind}{{{_bib_key(paper, index)},\n{body}\n}}\n"


def export_records(papers: list[dict], fmt: str) -> str:
    """导出题录文本；fmt 为 ris 或 bibtex（bib 视作 bibtex）。"""
    name = (fmt or "").lower()
    if name == "ris":
        return "\n".join(to_ris(p) for p in papers)
    if name in ("bibtex", "bib"):
        return "\n".join(to_bibtex(p, i + 1) for i, p in enumerate(papers))
    raise ValueError("不支持的题录格式（支持 ris / bibtex）")


def records_filename(papers: list[dict], fmt: str, topic: str = "Folio", cfg=None) -> str:
    ext = "ris" if (fmt or "").lower() == "ris" else "bib"
    if len(papers) == 1:
        p = papers[0]
        args = (p.get("title") or "题录", p.get("author") or "")
        stem = rules.stem(cfg, *args) if cfg else display_stem(*args)
    else:
        stem = re.sub(r'[\\/:*?"<>|\s]+', "-", (topic or "Folio").strip()) or "Folio"
        stem += "-题录"
    return f"{stem}.{ext}"
