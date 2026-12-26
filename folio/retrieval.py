"""Local lexical search. No network calls or persistent copies of the library."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .summarize import _single_page_scope
from .util import split_pages

LIMIT = 36_000
_BLOCK = 850
_WORD = re.compile(r"[一-鿿]+|[a-z0-9]+", re.I)
_STOP = set(("请问 论文 文章 文献 分析 总结 研究 什么 哪些 如何 以及 进行 方面 对比 比较 根据 这些 这篇 "
             "分别 有何 给出 说明 作者 提供 原文 依据 的是 中的 是否 之间 the and for are what how does "
             "which from paper study this with that these please").split())


def terms(text):
    tokens = set()
    for word in _WORD.findall(text.lower()):
        if "一" <= word[0] <= "鿿":
            tokens.update(word[i:i+2] for i in range(len(word)-1))
        elif len(word) >= 2:
            tokens.add(word)
    return tokens - _STOP


def blocks(text):
    for page, body in split_pages(text):
        start = 0
        while start < len(body):
            end = start + _BLOCK
            if end < len(body):
                # Prefer complete sentences, even when PDF extraction removed line breaks.
                split = max(body.rfind(c, start + 530, end) for c in "。！？\n;；.")
                if split >= 0:
                    end = split + 1
            yield page, body[start:end]
            start = end


@dataclass
class Passage:
    page: int
    text: str
    hits: set[str]


def rank(text, query, context=""):
    main = terms(query)
    wanted = main | terms(context)
    parts = [Passage(page, chunk, terms(chunk) & wanted) for page, chunk in blocks(text)]
    frequency = Counter(term for p in parts for term in p.hits)
    weights = {t: (1 + math.log((1 + len(parts)) / (1 + n))) * (1 if t in main else .25)
               for t, n in frequency.items()}

    def score(i):
        p = parts[i]
        # Offset the advantage of longer blocks. Avoid breaking ties in favor of boilerplate.
        return math.fsum(weights[t] for t in p.hits) / (0.75 + .25 * len(p.text) / _BLOCK)

    order = sorted(range(len(parts)), key=lambda i: (-score(i), i not in (0, len(parts)-1), i))
    return parts, order


def excerpts(text, question, budget, context=""):
    parts, order = rank(text, question, context)
    chosen = []
    for i in order:
        length = len(parts[i].text)
        if length <= budget:
            chosen.append(i)
            budget -= length
    # Rejoin only neighboring blocks. Quotes must not span a gap in the model's input.
    result = []
    previous = -2
    for i in sorted(chosen):
        if i == previous + 1 and parts[i].page == parts[previous].page:
            result[-1]["text"] += parts[i].text
        else:
            result.append({"page": parts[i].page, "text": parts[i].text})
        previous = i
    return result, len(chosen) < len(parts)


def budgets(originals):
    # Share unspent capacity from short papers without favoring the input order.
    left = LIMIT
    allocations = {}
    sizes = {slug: sum(len(s) for _, s in split_pages(text)) for slug, text in originals.items()}
    for remaining, slug in enumerate(sorted(sizes, key=sizes.get)):
        allotment = min(sizes[slug], left // (len(sizes) - remaining))
        allocations[slug] = allotment
        left -= allotment
    return allocations


def shortlist(cfg, state, question):
    query = terms(question)
    if not query:
        raise ValueError("请补充具体的主题词，例如「课堂观察」")
    rows = []
    skipped = 0
    frequency = Counter()
    for slug, paper in state.papers.items():
        title = paper.get("title") or slug
        try:
            text = _single_page_scope(cfg.md_path(slug, paper, "md").read_text(encoding="utf-8"), title)
            parts, order = rank(text, question)
        except (ValueError, OSError):
            skipped += 1
            continue
        if not parts:
            skipped += 1
            continue
        title_hits = terms(title) & query
        best = parts[order[0]]
        hits = best.hits | title_hits
        if not hits:
            continue
        frequency.update(hits)
        position = min((best.text.lower().find(t) for t in best.hits), default=0)
        start = max(0, position - 45)
        item = dict(slug=slug, title=title, page=best.page or None, snippet=best.text[start:start+155],
                    matches=sorted(hits))
        rows.append((item, hits, title_hits))
    total = len(state.papers) - skipped
    weights = {t: 1 + math.log((total+1)/(n+1)) for t, n in frequency.items()}

    def order_key(row):
        item, hits, title_hits = row
        relevance = math.fsum(weights[t] * (1.5 if t in title_hits else 1) for t in hits)
        return -relevance, item["slug"]

    return dict(scanned=total, skipped=skipped, matched=len(rows),
                items=[item for item, _, _ in sorted(rows, key=order_key)[:20]])
