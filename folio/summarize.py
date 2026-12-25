"""阶段 4：结构化摘要，产出 JSON + 可读 Markdown。"""

from __future__ import annotations

import re

import yaml

from .config import Config
from .llm import DeepSeek, LLMError
from .state import State
from .util import chunk_pages, parse_json_reply, reason, split_authors, split_pages, write_json

YEAR = re.compile(r"(19|20)\d{2}")


def _pick_source(cfg: Config, slug: str, paper: dict):
    """优先用中文译文，但译文明显残缺时（上次翻译中断留下的）改用原文。

    译文比原文短太多基本只有一个原因：翻译中途失败或只写了一半。
    拿这种文本做摘要，模型会一本正经地总结残缺内容，比不做还糟。
    """
    translated = cfg.md_path(slug, paper, "zh")
    raw = cfg.md_path(slug, paper, "md")
    if translated.exists() and translated.stat().st_size > 0:
        if not raw.exists():
            return translated, "zh"
        raw_size = raw.stat().st_size
        if translated.stat().st_size >= max(800, int(raw_size * 0.35)):
            return translated, "zh"
        return raw, "orig"
    if raw.exists():
        return raw, "orig"
    return None, ""


def _year(paper: dict) -> int | None:
    match = YEAR.search(str(paper.get("date") or ""))
    return int(match.group(0)) if match else None


def _summarize_text(llm: DeepSeek, cfg: Config, text: str) -> dict:
    system = cfg.prompt("summarize")
    limit = int(cfg.get("deepseek.summary_chars", 55000))
    if len(text) <= limit:
        reply = llm.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": text}],
            json_mode=True,
            temperature=0.1,
            max_tokens=4000,
        )
        return parse_json_reply(reply)

    map_system = cfg.prompt("summarize_map")
    notes = []
    for index, segment in enumerate(chunk_pages(split_pages(text), max(8000, limit // 2)), 1):
        note = llm.chat(
            [{"role": "system", "content": map_system}, {"role": "user", "content": segment}],
            temperature=0.2,
            max_tokens=2000,
        ).strip()
        notes.append(f"### 第 {index} 部分笔记\n{note}")
    reply = llm.chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": "以下是同一篇论文的分段笔记，据此输出完整 JSON：\n\n" + "\n\n".join(notes)[: limit * 2]},
        ],
        json_mode=True,
        temperature=0.1,
        max_tokens=4000,
    )
    return parse_json_reply(reply)


def _title_ok(original: str, candidate: str) -> bool:
    """模型给的中文题名必须与原题名对得上，否则当作它胡说，用原题名。

    原文是英文时，中文译名本来就和原名字面对不上，直接采用；
    原文是中文时，要求两者共享至少 4 个连续汉字。
    """
    original = (original or "").strip()
    candidate = (candidate or "").strip()
    if not candidate:
        return False
    if not original or not re.search(r"[\u4e00-\u9fff]", original):
        return True
    for size in range(min(10, len(original)), 3, -1):
        for start in range(0, len(original) - size + 1):
            piece = original[start : start + size]
            if re.search(r"[\u4e00-\u9fff]", piece) and piece in candidate:
                return True
    return False


def render(cfg: Config, paper: dict, data: dict) -> str:
    original_title = str(paper.get("title") or "")
    candidate = str(data.get("title_zh") or "").strip()
    meta = {
        "title": candidate if _title_ok(original_title, candidate) else (original_title or candidate),
        "title_original": original_title or data.get("title_original"),
        "authors": split_authors(paper.get("author") or ""),
        "year": _year(paper),
        "source": paper.get("source"),
        "database": paper.get("database"),
        "category": paper.get("category"),
        "topic": cfg.topic,
        "keywords": data.get("keywords") or [],
        "confidence": data.get("confidence"),
    }
    meta = {k: v for k, v in meta.items() if v not in (None, "", [])}
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=100, default_flow_style=False)
    lines = ["---", front.strip(), "---", "", f"# {meta.get('title') or paper.get('title')}", ""]
    if data.get("one_sentence"):
        lines += [f"> {data['one_sentence']}", ""]

    facts = [
        ("原文标题", data.get("title_original") or paper.get("title")),
        ("作者", paper.get("author")),
        ("来源", paper.get("source")),
        ("年份", _year(paper)),
        ("分类", paper.get("category")),
    ]
    for label, value in facts:
        if value:
            lines.append(f"- **{label}**：{value}")
    lines.append("")

    def section(title: str, body: str | None) -> None:
        if body and body.strip():
            lines.extend([f"## {title}", "", body.strip(), ""])

    def bullets(title: str, items, empty: str | None = None) -> None:
        items = [str(item).strip() for item in (items or []) if str(item).strip()]
        if items:
            lines.extend([f"## {title}", ""] + [f"- {item}" for item in items] + [""])
        elif empty:
            lines.extend([f"## {title}", "", empty, ""])

    section("研究问题", data.get("research_question"))
    section("方法与数据", "\n\n".join(x for x in [data.get("method"), data.get("data_and_sample")] if x))
    bullets("主要结论", data.get("findings"))
    bullets("创新点", data.get("contributions"), "原文未明确说明。")
    bullets("局限", data.get("limitations"))

    quotes = [q for q in (data.get("quotes") or []) if isinstance(q, dict) and q.get("text")]
    if quotes:
        lines += ["## 可引用观点", ""]
        for quote in quotes:
            lines.append(f"- p.{quote.get('page') or 0}：{quote['text']}")
        lines.append("")

    if data.get("confidence") and data["confidence"] != "high":
        lines += [f"> 摘要置信度：{data['confidence']}（{data.get('confidence_reason') or '未说明'}）", ""]

    return "\n".join(lines)


def summarize(cfg: Config, state: State, slugs: list[str] | None = None, force: bool = False, log=print, progress=None) -> dict:
    llm = DeepSeek.from_config(cfg)
    cfg.meta_dir.mkdir(parents=True, exist_ok=True)
    stats = {"ok": 0, "skipped": 0, "failed": 0}

    queue = slugs or list(state.papers)
    total = len(queue)
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if paper is None:
            continue
        if state.done(slug, "summarize") and not force:
            stats["skipped"] += 1
            continue
        source, lang = _pick_source(cfg, slug, paper)
        if source is None:
            state.mark(slug, "summarize", ok=False, error="没有可用的 Markdown")
            stats["failed"] += 1
            log(f"[失败] {paper.get('title', slug)}：没有 Markdown")
            continue

        log(f"[摘要] {paper.get('title', slug)}（{'中文译文' if lang == 'zh' else '原文'}）")
        if lang == "orig" and cfg.md_path(slug, paper, "zh").exists():
            log("   译文比原文短太多，像是上次没译完，这次直接用原文摘要")
        try:
            text = source.read_text(encoding="utf-8")
            data = None
            for attempt in (1, 2):
                try:
                    data = _summarize_text(llm, cfg, text)
                    break
                except (LLMError, ValueError) as exc:
                    # 模型偶尔会吐出被截断的 JSON，重试一次再放弃
                    if attempt == 1:
                        log(f"   摘要返回不完整（{reason(exc)}），重试一次")
                        continue
                    raise
            write_json(cfg.meta_dir / f"{slug}.json", data)
            out = cfg.md_path(slug, paper, "summary", fresh=True)
            out.write_text(render(cfg, paper, data), encoding="utf-8")
            legacy = cfg.md_dir / f"{slug}.summary.md"
            if legacy != out and legacy.exists():
                legacy.unlink(missing_ok=True)
        except (LLMError, ValueError) as exc:
            state.mark(slug, "summarize", ok=False, error=reason(exc))
            stats["failed"] += 1
            log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
            continue
        except Exception as exc:  # 单篇炸掉不能影响整批
            state.mark(slug, "summarize", ok=False, error=reason(exc))
            stats["failed"] += 1
            log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
            continue

        state.mark(slug, "summarize", ok=True, artifact=str(out), confidence=data.get("confidence"), source=lang)
        stats["ok"] += 1
        log(f"   {data.get('confidence', '?')} → {out.name}｜{(data.get('one_sentence') or '').strip()}")

    if progress:
        progress(total, total, "")
    return stats
