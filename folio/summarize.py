"""阶段 4：结构化摘要，产出 JSON + 可读 Markdown。

- 学科模板：通用 / 人文社科 / 理工科，字段不同但都保留通用字段供横向对比。
- 证据核对：模型给的引文回原文定位，找得到标「已核对」，找不到标「待核对」。
- 空响应 / 截断 JSON 自动重试一次；仍失败则标原因，不写半成品。
"""

from __future__ import annotations

import re
from datetime import datetime

import yaml

from . import history
from .config import Config
from .evidence import verify_quotes
from .llm import DeepSeek, LLMError
from .state import State
from .util import chunk_pages, parse_json_reply, reason, split_authors, split_pages, write_json

YEAR = re.compile(r"(19|20)\d{2}")
MISSING = "原文未说明。"

TEMPLATES = {
    "general": {
        "label": "通用",
        "extra": "",
    },
    "humanities": {
        "label": "人文社科",
        "extra": (
            "\n\n【学科模板：人文社科】在原有 JSON 字段基础上，额外输出以下字段（没有就写「原文未说明」）：\n"
            "- theoretical_framework：理论框架或分析视角\n"
            "- materials：史料、文本或研究对象\n"
            "- debates：与既有研究的对话或学术争议（字符串数组）\n"
            "- argument_path：论证脉络（3-5 步，字符串数组）\n"
        ),
    },
    "stem": {
        "label": "理工科",
        "extra": (
            "\n\n【学科模板：理工科】在原有 JSON 字段基础上，额外输出以下字段（没有就写「原文未说明」）：\n"
            "- objective：研究目标\n"
            "- experimental_design：实验或技术路线（含对照、变量、评价指标）\n"
            "- data_source：数据来源与规模\n"
            "- results：关键结果（尽量保留数值，字符串数组）\n"
            "- novelty：相对已有工作的创新点\n"
        ),
    },
}


def template_label(name: str | None) -> str:
    return TEMPLATES.get(name or "general", TEMPLATES["general"])["label"]


def _pick_source(cfg: Config, slug: str, paper: dict):
    """优先用中文译文，但译文明显残缺时（上次翻译中断留下的）改用原文。"""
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


def _validate(data) -> dict:
    """模型返回空对象 / 缺关键结论时视为失败，不让空摘要写进库里。"""
    if not isinstance(data, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    one = str(data.get("one_sentence") or "").strip()
    findings = data.get("findings")
    if isinstance(findings, str):
        findings = [findings] if findings.strip() else []
        data["findings"] = findings
    findings = [str(item).strip() for item in (findings or []) if str(item).strip()]
    if not one and not findings:
        raise ValueError("模型返回空摘要：缺少一句话结论和主要结论")
    if not one:
        data["one_sentence"] = findings[0]
    if not findings:
        data["findings"] = [one]
    return data


def _single_page_scope(text: str, title: str) -> str:
    """单页刊物可能与上篇文章共页。只在有明确的独立题名行时切分模型输入。"""
    pages = split_pages(text)
    norm = lambda line: re.sub(r"\s+", "", line).casefold()
    key = norm(title or "")
    if len(pages) != 1 or len(key) < 8:
        return text
    number, body = pages[0]
    lines = body.splitlines(keepends=True)
    hits = [i for i, line in enumerate(lines) if norm(line.lstrip("# ")) == key]
    if len(hits) != 1 or len(norm("".join(lines[:hits[0]]))) < 150:
        return text
    if len(norm("".join(lines[hits[0]+1:]))) < 45:
        raise ValueError("同页题名后的正文过短，请核对 PDF 是否完整")
    header = f"<!-- 第 {number} 页 -->\n\n" if number else ""
    return header + "".join(lines[hits[0]:])


def _summarize_text(llm: DeepSeek, cfg: Config, text: str, template: str = "general") -> dict:
    system = cfg.prompt("summarize") + TEMPLATES.get(template, TEMPLATES["general"])["extra"]
    limit = int(cfg.get("deepseek.summary_chars", 55000))
    if len(text) <= limit:
        reply = llm.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": text}],
            json_mode=True,
            temperature=0.1,
            max_tokens=6500,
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
        max_tokens=6500,
    )
    return parse_json_reply(reply)


def _title_ok(original: str, candidate: str) -> bool:
    """模型给的中文题名必须与原题名对得上，否则当作它胡说，用原题名。"""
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


def _clean(value) -> str:
    if isinstance(value, list):
        value = "；".join(str(item).strip() for item in value if str(item).strip())
    return str(value or "").strip()


def render(cfg: Config, paper: dict, data: dict, template: str | None = None) -> str:
    tpl = template or data.get("template") or "general"
    if tpl not in TEMPLATES:
        tpl = "general"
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
        "template": TEMPLATES[tpl]["label"],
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
        ("摘要模板", TEMPLATES[tpl]["label"]),
    ]
    for label, value in facts:
        if value:
            lines.append(f"- **{label}**：{value}")
    lines.append("")

    def section(title: str, body, empty: str | None = MISSING) -> None:
        text = _clean(body)
        if text:
            lines.extend([f"## {title}", "", text, ""])
        elif empty:
            lines.extend([f"## {title}", "", empty, ""])

    def bullets(title: str, items, empty: str | None = MISSING) -> None:
        if isinstance(items, str):
            items = [items]
        items = [str(item).strip() for item in (items or []) if str(item).strip()]
        if items:
            lines.extend([f"## {title}", ""] + [f"- {item}" for item in items] + [""])
        elif empty:
            lines.extend([f"## {title}", "", empty, ""])

    if tpl == "humanities":
        section("研究问题", data.get("research_question"))
        section("理论框架", data.get("theoretical_framework"))
        section("史料与研究对象", data.get("materials") or data.get("data_and_sample"))
        section("研究方法", data.get("method"))
        bullets("学术争议与对话", data.get("debates"))
        bullets("论证脉络", data.get("argument_path"))
        bullets("主要结论", data.get("findings"))
        bullets("创新点", data.get("contributions"))
        bullets("局限", data.get("limitations"))
    elif tpl == "stem":
        section("研究目标", data.get("objective") or data.get("research_question"))
        section("研究问题", data.get("research_question"))
        section("实验设计与方法", data.get("experimental_design") or data.get("method"))
        section("数据来源", data.get("data_source") or data.get("data_and_sample"))
        bullets("关键结果", data.get("results") or data.get("findings"))
        bullets("创新点", data.get("novelty") or data.get("contributions"))
        bullets("局限", data.get("limitations"))
    else:
        section("研究问题", data.get("research_question"))
        section("方法与数据", "\n\n".join(x for x in [_clean(data.get("method")), _clean(data.get("data_and_sample"))] if x))
        bullets("主要结论", data.get("findings"))
        bullets("创新点", data.get("contributions"), "原文未明确说明。")
        bullets("局限", data.get("limitations"))

    evidence = data.get("evidence")
    quotes = [q for q in (data.get("quotes") or []) if isinstance(q, dict) and q.get("text")]
    if quotes:
        ev_by_index = {item.get("index"): item for item in (evidence or []) if isinstance(item, dict)}
        lines += ["## 可引用观点", ""]
        for index, quote in enumerate(quotes):
            item = ev_by_index.get(index, {})
            page = item.get("page") if item else quote.get("page")
            status = item.get("status") if item else "pending"
            kind = item.get("match_kind") or ("exact" if status == "verified" else "none")
            loc = f"PDF 第 {page} 页" if page else "未在正文中定位"
            if kind == "exact":
                mark = "原文精确匹配（已核对，自动；仍建议人工复核）"
            elif kind == "similar":
                mark = "相似候选，待核对"
            else:
                mark = "未定位，待核对"
            lines.append(f"- {quote['text']}（{loc} · {mark}）")
            if kind == "similar" and item.get("warnings"):
                lines.append(f"  - 差异提示：{'；'.join(item['warnings'])}")
        lines += [
            "> 证据状态说明：已核对=引文在提取正文中逐字出现（自动匹配，不等同于人工确认）；"
            "相似候选 / 未定位=待核对，请打开 PDF 人工核对；人工确认与存疑以用户层标记为准。",
            "",
        ]

    if data.get("confidence") and data["confidence"] != "high":
        lines += [f"> 摘要置信度：{data['confidence']}（{data.get('confidence_reason') or '未说明'}）", ""]

    return "\n".join(lines)


def summarize(
    cfg: Config,
    state: State,
    slugs: list[str] | None = None,
    force: bool = False,
    template: str | None = None,
    log=print,
    progress=None,
    should_stop=None,
) -> dict:
    llm = DeepSeek.from_config(cfg)
    llm.task = "论文摘要"
    cfg.meta_dir.mkdir(parents=True, exist_ok=True)
    stats = {"ok": 0, "skipped": 0, "failed": 0}
    default_tpl = template or str(cfg.get("summary.template", "general") or "general")

    queue = slugs or list(state.papers)
    total = len(queue)
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if should_stop and should_stop():
            log("已取消：摘要阶段提前结束")
            break
        if paper is None:
            continue
        llm.subject = (state.papers.get(slug) or {}).get("title") or slug
        if state.done(slug, "summarize") and not force:
            stats["skipped"] += 1
            continue
        tpl = template or paper.get("template") or default_tpl
        if tpl not in TEMPLATES:
            tpl = "general"
        source, lang = _pick_source(cfg, slug, paper)
        if source is None:
            state.mark(slug, "summarize", ok=False, error="没有可用的 Markdown")
            stats["failed"] += 1
            log(f"[失败] {paper.get('title', slug)}：没有 Markdown")
            continue

        log(f"[摘要] {paper.get('title', slug)}（{'中文译文' if lang == 'zh' else '原文'} · {TEMPLATES[tpl]['label']}模板）")
        if lang == "orig" and cfg.md_path(slug, paper, "zh").exists():
            log("   译文比原文短太多，像是上次没译完，这次直接用原文摘要")
        try:
            text = source.read_text(encoding="utf-8")
            raw_md = cfg.md_path(slug, paper, "md")
            original = raw_md.read_text(encoding="utf-8") if raw_md.exists() else text
            scoped = _single_page_scope(original, paper.get("title") or "")
            isolated = scoped != original
            if isolated:
                text, lang = scoped, "orig"
                log("   检测到单页合刊，按题名截取正文，保留完整 PDF 供核对")
                text = "仅根据以下题名后的片段提取事实。片段可能不完整，未提到的字段留空，不续写。\n" + text
            data = None
            for attempt in (1, 2):
                try:
                    data = _validate(_summarize_text(llm, cfg, text, tpl))
                    break
                except (LLMError, ValueError) as exc:
                    if attempt == 1:
                        log(f"   摘要返回不完整（{reason(exc)}），重试一次")
                        continue
                    raise
            if isolated:
                data["confidence"] = "low"
                data["confidence_reason"] = "单页合刊，仅依据题名后的片段，可能缺页，请查阅原文。"
            evidence = verify_quotes(scoped, data.get("quotes"))
            data["evidence"] = evidence
            data["template"] = tpl
            data["generated_at"] = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            data["source_lang"] = lang
            old = cfg.md_path(slug, paper, "summary")
            if old.exists():
                history.snapshot(cfg, slug, paper, "summary", old.read_text(encoding="utf-8"), "旧版本", legacy=True)
            write_json(cfg.meta_dir / f"{slug}.json", data)
            out = cfg.md_path(slug, paper, "summary", fresh=True)
            out.write_text(render(cfg, paper, data, tpl), encoding="utf-8")
            history.snapshot(cfg, slug, paper, "summary", out.read_text(encoding="utf-8"), getattr(llm, "model", ""))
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

        verified = sum(1 for item in evidence if item.get("status") == "verified")
        pending = len(evidence) - verified
        similar = sum(1 for item in evidence if item.get("match_kind") == "similar")
        state.mark(
            slug,
            "summarize",
            ok=True,
            artifact=str(out),
            confidence=data.get("confidence"),
            source=lang,
            template=tpl,
            evidence={"verified": verified, "pending": pending},
        )
        state.upsert(slug, template=tpl)
        if paper.get("note_path") and force:
            state.upsert(slug, note_stale=True)
        state.save()
        stats["ok"] += 1
        log(
            f"   {data.get('confidence', '?')} → {out.name}｜证据 {verified} 条原文匹配 / {pending} 条待核对"
            + (f"（其中 {similar} 条相似候选）" if similar else "")
            + f"｜{(data.get('one_sentence') or '').strip()}"
        )

    if progress:
        progress(total, total, "")
    return stats
