"""阶段 3：英文 → 中文，分块翻译 + 术语表统一译法。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import yaml

from . import history
from .config import Config
from .llm import DeepSeek, LLMError
from .state import State
from .util import chunk_pages, cjk_ratio, parse_json_reply, reason, split_pages

CHINESE_THRESHOLD = 0.2
HEADER = (
    "# 术语表：英文 → 中文，翻译时强制使用。\n"
    "# 程序会自动补词；你手改的优先级最高，不会被覆盖。\n"
    "terms:\n"
)


def load_glossary(path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(k): str(v) for k, v in (data.get("terms") or {}).items()}


def save_glossary(path, terms: dict[str, str]) -> None:
    body = yaml.safe_dump(dict(sorted(terms.items())), allow_unicode=True, width=100, default_flow_style=False)
    path.write_text(HEADER + "".join(f"  {line}\n" for line in body.splitlines()), encoding="utf-8")


def extract_terms(llm: DeepSeek, cfg: Config, text: str, existing: dict[str, str]) -> dict[str, str]:
    reply = llm.chat(
        [{"role": "system", "content": cfg.prompt("glossary")}, {"role": "user", "content": text[:6000]}],
        json_mode=True,
        temperature=0.1,
        max_tokens=2000,
    )
    known = {key.lower() for key in existing}
    added = {}
    for item in (parse_json_reply(reply).get("terms") or [])[:40]:
        en = str(item.get("en", "")).strip()
        zh = str(item.get("zh", "")).strip()
        if en and zh and en.lower() not in known:
            added[en] = zh
    return added


def _applicable(terms: dict[str, str], text: str) -> dict[str, str]:
    lowered = text.lower()
    return {en: zh for en, zh in terms.items() if en.lower() in lowered}


def _chunk(llm: DeepSeek, system: str, chunk: str, terms: dict[str, str]) -> str:
    if terms:
        table = "\n".join(f"- {en} → {zh}" for en, zh in list(terms.items())[:80])
        content = f"术语表（必须使用以下译法）：\n{table}\n\n原文：\n\n{chunk}"
    else:
        content = f"原文：\n\n{chunk}"
    return llm.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": content}],
        temperature=0.2,
        max_tokens=8000,
    ).strip()


def select_pending(cfg: Config, state: State, slugs: list[str] | None = None, force: bool = False) -> tuple[list[str], dict[str, str]]:
    """统一的翻译筛选条件（全流程、单段、前端待办计数共用同一套规则）。

    - 已完成翻译阶段（且非 force）→ 跳过
    - 未开启翻译且未显式指定文献 → 跳过
    - 已有译文文件（且非 force）→ 跳过
    - backfill=False 且已完成摘要（旧文献）→ 跳过（只译新增）
    - 中文原文在翻译阶段内标原因跳过（[跳过] 中文原文，无需翻译）
    返回 (queue, skipped_reasons)。
    """
    explicit = slugs is not None
    enabled = bool(cfg.get("translate.enabled", False))
    backfill = bool(cfg.get("translate.backfill", False))
    queue: list[str] = []
    skipped: dict[str, str] = {}
    pool = list(slugs) if explicit else list(state.papers)
    for slug in pool:
        paper = state.papers.get(slug)
        if paper is None:
            continue
        if state.done(slug, "translate") and not force:
            skipped[slug] = "已完成翻译"
            continue
        if not explicit and not enabled:
            skipped[slug] = "翻译未启用"
            continue
        md = cfg.md_path(slug, paper, "md")
        if not md.exists():
            if explicit:
                queue.append(slug)  # 显式指定时在循环里报「缺 Markdown」
            else:
                skipped[slug] = "缺 Markdown"
            continue
        if cfg.md_path(slug, paper, "zh").exists() and not force:
            skipped[slug] = "已有译文"
            continue
        if not explicit and not backfill and state.done(slug, "summarize") and not force:
            skipped[slug] = "只译新增：已摘要的旧文献不补译（可在设置开启「补译旧文献」）"
            continue
        queue.append(slug)
    return queue, skipped


def translate(cfg: Config, state: State, slugs: list[str] | None = None, force: bool = False, refresh_glossary: bool = False, log=print, progress=None, should_stop=None) -> dict:
    stats = {"ok": 0, "skipped": 0, "chinese": 0, "failed": 0}
    explicit = slugs is not None
    queue, pre_skipped = select_pending(cfg, state, slugs, force)
    if not queue:
        if not cfg.get("translate.enabled", False) and not explicit:
            log("翻译未启用（[translate] enabled = false），跳过翻译")
        else:
            counts: dict[str, int] = {}
            for reason_text in pre_skipped.values():
                counts[reason_text] = counts.get(reason_text, 0) + 1
            detail = "；".join(f"{key} {value} 篇" for key, value in counts.items())
            log("翻译：没有需要翻译的文献" + (f"（{detail}）" if detail else ""))
            for slug, reason_text in pre_skipped.items():
                if reason_text.startswith("只译新增"):
                    log(f"[跳过] {state.papers[slug].get('title', slug)}：{reason_text}")
                    stats["skipped"] += 1
                elif reason_text in ("翻译未启用", "已有译文", "缺 Markdown"):
                    stats["skipped"] += 1
        return stats

    llm = DeepSeek.from_config(cfg)
    llm.task = "全文翻译"
    system = cfg.prompt("translate")
    limit = int(cfg.get("deepseek.chunk_chars", 3000))
    workers = max(1, int(cfg.get("deepseek.concurrency", 2)))
    terms = load_glossary(cfg.glossary_path)
    for slug, reason_text in pre_skipped.items():
        if reason_text.startswith("只译新增"):
            log(f"[跳过] {state.papers[slug].get('title', slug)}：{reason_text}")
            stats["skipped"] += 1
        elif reason_text == "翻译未启用":
            stats["skipped"] += 1

    total = len(queue)
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if should_stop and should_stop():
            log("已取消：翻译阶段提前结束")
            break
        if paper is None:
            continue
        llm.subject = (state.papers.get(slug) or {}).get("title") or slug
        if state.done(slug, "translate") and not force:
            stats["skipped"] += 1
            continue
        source = cfg.md_path(slug, paper, "md")
        if not source.exists():
            state.mark(slug, "translate", ok=False, error="还没有 Markdown")
            stats["failed"] += 1
            log(f"[失败] {paper.get('title', slug)}：缺 Markdown")
            continue

        text = source.read_text(encoding="utf-8")
        if cjk_ratio(text) >= CHINESE_THRESHOLD:
            state.mark(slug, "translate", ok=True, skipped=True, reason="原文已是中文")
            stats["chinese"] += 1
            log(f"[跳过] {paper.get('title', slug)}：中文原文，无需翻译")
            continue
        if cfg.md_path(slug, paper, "zh").exists() and not force:
            state.mark(slug, "translate", ok=True, skipped=True, reason="已有译文")
            stats["skipped"] += 1
            log(f"[跳过] {paper.get('title', slug)}：已有译文")
            continue

        if refresh_glossary or not terms:
            try:
                added = extract_terms(llm, cfg, text, terms)
            except (LLMError, ValueError) as exc:
                log(f"[警告] 术语抽取失败，用现有术语表继续：{reason(exc)}")
                added = {}
            except Exception as exc:  # 术语表是锦上添花，绝不能拖垮翻译
                log(f"[警告] 术语抽取失败，用现有术语表继续：{reason(exc)}")
                added = {}
            if added:
                try:
                    terms.update(added)
                    save_glossary(cfg.glossary_path, terms)
                    log(f"[术语] 新增 {len(added)} 条，累计 {len(terms)} 条")
                except OSError as exc:
                    log(f"[警告] 术语表写不进去，本次翻译仍然继续：{reason(exc)}")

        chunks = chunk_pages(split_pages(text), limit)
        log(f"[翻译] {paper.get('title', slug)}：{len(chunks)} 块，并发 {workers}")
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_chunk, llm, system, chunk, _applicable(terms, chunk)) for chunk in chunks]
                translated = [future.result() for future in futures]
            target = cfg.md_path(slug, paper, "zh", fresh=True)
            old = cfg.md_path(slug, paper, "zh")
            if old.exists():
                history.snapshot(cfg, slug, paper, "translation", old.read_text(encoding="utf-8"), "旧版本", legacy=True)
            target.write_text("\n\n".join(translated) + "\n", encoding="utf-8")
            history.snapshot(cfg, slug, paper, "translation", target.read_text(encoding="utf-8"), getattr(llm, "model", ""))
            legacy = cfg.md_dir / f"{slug}.zh.md"
            if legacy != target and legacy.exists():
                legacy.unlink(missing_ok=True)
        except Exception as exc:  # 单篇失败只标原因，继续下一篇
            state.mark(slug, "translate", ok=False, error=reason(exc))
            stats["failed"] += 1
            log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
            continue

        state.mark(slug, "translate", ok=True, artifact=str(target), chunks=len(chunks), chars=len(text))
        stats["ok"] += 1
        log(f"   完成 → {target.name}")

    if progress:
        progress(total, total, "")
    return stats
