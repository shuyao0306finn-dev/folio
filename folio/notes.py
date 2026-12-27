"""用户层数据（个人笔记、摘要手改、证据标记）、摘要有效性校验、Markdown 导出与 Obsidian 受管正文。

生成结果与用户修订分开存：重新生成摘要不会覆盖手改；导出与 Obsidian 同步时把两者与证据状态合到一起。
证据人工标记按稳定 key（引文正文 + 实际页码 + 命中句）保存：引文内容或来源变化后旧标记自动失效；
旧版按序号保存的标记在写入时按当前摘要迁移，读到时若无法对应同一条引文则不生效（降为待核对）。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from .config import Config
from .evidence import evidence_key
from .state import State
from .util import read_json, split_authors, write_json

UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
PLACEHOLDERS = {
    "原文未说明。", "原文未说明", "原文未明确说明。", "原文未明确说明",
    "（尚未生成摘要）", "暂无", "-", "—",
}
FACT_RE = re.compile(r"^\s*-\s*\*\*(原文标题|作者|来源|年份|分类|摘要模板|导出时间|DOI|链接|Zotero|原文|附件)\*\*[：:]")


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def notes_dir(cfg: Config) -> Path:
    return cfg.work_dir / "notes"


def user_path(cfg: Config, slug: str) -> Path:
    return notes_dir(cfg) / f"{slug}.json"


def load_user(cfg: Config, slug: str) -> dict:
    data = read_json(user_path(cfg, slug), default=None) or {}
    data.setdefault("notes", "")
    data.setdefault("summary_edit", "")
    data.setdefault("evidence", {})
    data.setdefault("updated_at", "")
    return data


def _migrate_evidence(cfg: Config, slug: str, mapping: dict) -> dict:
    """把旧版按序号保存的证据标记迁移成稳定 key。

    只有当前摘要元数据里确实存在该序号时才迁移；迁移后 key 与引文正文、页码、命中句绑定，
    之后摘要换了引文，旧标记不会落到新引文上。
    """
    meta = read_json(cfg.meta_dir / f"{slug}.json", default=None) or {}
    items = [item for item in (meta.get("evidence") or []) if isinstance(item, dict)]
    out: dict[str, str] = {}
    for raw_key, status in (mapping or {}).items():
        if status not in ("verified", "doubt"):
            continue
        key = str(raw_key)
        if key.isdigit():
            index = int(key)
            if 0 <= index < len(items):
                item = items[index]
                out[item.get("key") or evidence_key(item)] = status
        else:
            out[key] = status
    return out


def save_user(cfg: Config, slug: str, **fields) -> dict:
    data = load_user(cfg, slug)
    for key, value in fields.items():
        if value is None:
            continue
        if key == "evidence":
            value = _migrate_evidence(cfg, slug, value)
        data[key] = value
    data["updated_at"] = _now()
    write_json(user_path(cfg, slug), data)
    return data


def strip_front(text: str) -> str:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            return parts[2].lstrip("\n")
    return text


def generated_summary(cfg: Config, slug: str, paper: dict | None) -> tuple[str, dict]:
    md_path = cfg.md_path(slug, paper, "summary")
    text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    meta = read_json(cfg.meta_dir / f"{slug}.json", default=None) or {}
    return text, meta


def effective_summary(cfg: Config, slug: str, paper: dict | None) -> str:
    user = load_user(cfg, slug)
    if (user.get("summary_edit") or "").strip():
        return user["summary_edit"]
    text, _meta = generated_summary(cfg, slug, paper)
    return text


def summary_status(cfg: Config, slug: str, paper: dict | None) -> tuple[bool, str]:
    """判断摘要文件是否真的有效：去掉 front matter、标题、元数据事实行与占位符后必须还有正文。

    不按字节数阈值拒绝合法短结论；仅标题、仅元数据、空结论、空文件都判无效。
    """
    path = cfg.md_path(slug, paper, "summary")
    if not path.exists():
        return False, "还没有摘要"
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return False, "摘要文件读不出来"
    if not raw.strip():
        return False, "摘要文件是空的"

    meta_file = cfg.meta_dir / f"{slug}.json"
    meta = read_json(meta_file, default=None) if meta_file.exists() else None
    if isinstance(meta, dict):
        one = str(meta.get("one_sentence") or "").strip()
        findings = meta.get("findings")
        if isinstance(findings, str):
            findings = [findings]
        conclusions = [str(x).strip() for x in (findings or []) if str(x).strip()]
        meaningful = [x for x in ([one] + conclusions) if x and x not in PLACEHOLDERS]
        if not meaningful:
            return False, "摘要没有有效结论（仅标题、元数据或空结论）"

    body = strip_front(raw)
    lines: list[str] = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("---"):
            continue
        if FACT_RE.match(s):
            continue
        if s.startswith(">") and ("证据状态说明" in s or "摘要置信度" in s):
            continue
        if s in PLACEHOLDERS:
            continue
        text = re.sub(r"^[-*>]\s*", "", s).strip().replace("**", "").strip()
        if not text or text in PLACEHOLDERS:
            continue
        lines.append(text)
    if len("".join(lines).strip()) < 2:
        return False, "摘要没有正文内容（仅标题、元数据或空结论）"
    return True, ""


def evidence_override(user: dict, item: dict) -> str:
    """按稳定 key 取人工标记；旧版数字序号无法证明对应同一条引文，不生效（降为待核对）。"""
    mapping = user.get("evidence") or {}
    key = item.get("key") or evidence_key(item)
    value = mapping.get(key)
    return value if value in ("verified", "doubt") else ""


def evidence_label(user: dict, item: dict) -> str:
    """区分人工确认、存疑、原文精确匹配（自动）、相似候选与未定位。"""
    override = evidence_override(user, item)
    if override == "verified":
        return "人工确认"
    if override == "doubt":
        return "存疑"
    kind = item.get("match_kind") or ("exact" if item.get("status") == "verified" else "none")
    if kind == "exact":
        return "原文匹配"
    if kind == "similar":
        return "待核对·相似候选"
    return "待核对"


def _evidence_lines(user: dict, evidence) -> list[str]:
    lines: list[str] = []
    items = [item for item in (evidence or []) if isinstance(item, dict)]
    if not items:
        return lines
    lines += ["## 证据核对", ""]
    for item in items:
        label = evidence_label(user, item)
        page = item.get("page")
        loc = f"PDF 第 {page} 页" if page else "未在正文中定位"
        lines.append(f"- [{label}] {item.get('text', '')}（{loc}）")
        if item.get("match_kind") == "similar" and item.get("warnings"):
            lines.append(f"  - 差异提示：{'；'.join(item['warnings'])}")
    lines += [
        "> 状态说明：原文匹配=引文在提取正文中逐字出现（自动核对，仍建议人工复核）；"
        "人工确认 / 存疑=你的手工标记；待核对=相似候选或未定位，请打开 PDF 人工确认。",
        "",
    ]
    return lines


def export_markdown(cfg: Config, state: State, slug: str) -> str:
    """导出一篇：题名、作者、年份、来源/DOI、摘要（含手改）、证据状态、个人笔记。缺失字段不补造。"""
    paper = state.papers.get(slug) or {}
    text, meta = generated_summary(cfg, slug, paper)
    user = load_user(cfg, slug)
    title = paper.get("title") or slug

    lines = [f"# {title}", ""]
    authors = "; ".join(split_authors(paper.get("author") or ""))
    info = []
    if authors:
        info.append(f"- **作者**：{authors}")
    if paper.get("source"):
        info.append(f"- **来源**：{paper['source']}")
    if paper.get("date"):
        info.append(f"- **年份**：{paper['date']}")
    if paper.get("doi"):
        info.append(f"- **DOI**：{paper['doi']}")
    if paper.get("category"):
        info.append(f"- **分类**：{paper['category']}")
    if paper.get("url"):
        info.append(f"- **链接**：{paper['url']}")
    info.append(f"- **导出时间**：{_now()}")
    lines += info + [""]

    edited = bool((user.get("summary_edit") or "").strip())
    body = user["summary_edit"].strip() if edited else strip_front(text).strip()
    if not body.strip():
        lines += ["## 摘要", "", "（尚未生成摘要）", ""]
    else:
        if edited:
            lines += ["> 说明：以下摘要包含用户手工修订；生成版本见附录。", ""]
        lines += [body, ""]

    lines += _evidence_lines(user, meta.get("evidence") or [])

    notes_text = (user.get("notes") or "").strip()
    if notes_text:
        lines += ["## 个人笔记", "", notes_text, ""]

    if edited:
        generated = strip_front(text).strip()
        if generated:
            lines += ["---", "", "## 附录：模型生成版本（未修订）", "", generated, ""]

    lines += ["---", "", "由 Folio 导出；缺失字段未做补造，标「待核对」的引文请在原文中人工确认。", ""]
    return "\n".join(lines)


def vault_state(cfg: Config, slug: str) -> dict:
    user = load_user(cfg, slug)
    data = user.get("vault")
    return data if isinstance(data, dict) else {}


def save_vault_state(cfg: Config, slug: str, **fields) -> dict:
    data = load_user(cfg, slug)
    current = data.get("vault") if isinstance(data.get("vault"), dict) else {}
    current.update(fields)
    data["vault"] = current
    data["updated_at"] = _now()
    write_json(user_path(cfg, slug), data)
    return current


def vault_body(cfg: Config, slug: str, paper: dict, zotero_key: str | None = None, pdf_link: str | None = None) -> str:
    """Obsidian 笔记的受管正文：当前选用的摘要（手改优先）、证据状态、个人笔记与生成版本附录。"""
    text, meta = generated_summary(cfg, slug, paper)
    user = load_user(cfg, slug)
    edited = bool((user.get("summary_edit") or "").strip())
    body = user["summary_edit"].strip() if edited else strip_front(text).strip()

    lines: list[str] = []
    links = []
    if zotero_key:
        links.append(f"- **Zotero**：[在 Zotero 中打开](zotero://select/library/items/{zotero_key})")
    if pdf_link:
        links.append(f"- **原文**：[打开 PDF](<{pdf_link}>)")
    if links:
        lines += links + [""]
    if edited:
        lines += ["> 说明：以下摘要为你的手工修订版（同步时已选用修订）；生成版本见附录。", ""]
    if body:
        lines += [body, ""]
    else:
        lines += ["## 摘要", "", "（尚未生成摘要）", ""]

    lines += _evidence_lines(user, meta.get("evidence") or [])

    notes_text = (user.get("notes") or "").strip()
    if notes_text:
        lines += ["## 个人笔记", "", notes_text, ""]

    if edited:
        generated = strip_front(text).strip()
        if generated:
            lines += ["---", "", "### 附录：模型生成版本（未修订）", "", generated, ""]

    lines += ["---", "", "由 Folio 同步；缺失字段未做补造，标「待核对」的引文请在原文中人工确认。", ""]
    return "\n".join(lines)


def export_filename(paper: dict | None, slug: str, cfg=None) -> str:
    if cfg and paper:
        from . import rules
        return rules.stem(cfg, paper.get("title") or slug, paper.get("author") or "") + ".md"
    raw = (paper or {}).get("title") or slug
    name = UNSAFE.sub("-", str(raw).strip())
    name = re.sub(r"\s+", " ", name).strip(" .")[:80].strip(" .") or slug
    return f"{name}.md"
