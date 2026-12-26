"""摘要证据核对：把引文放回提取正文里找。

区分三种自动结果，自动匹配不等于人工核对通过：
- exact   原文精确匹配：忽略空白与普通标点后逐字一致（保留否定词、数字、小数点、正负号与单位符号）。
          状态记为 verified（原文匹配），仍建议人工复核。
- similar 相似候选：只在滑窗模糊匹配里找到相近句子（OCR 错字、增删字词等）。默认待核对（pending），
          并给出候选句、字符级差异和否定词 / 数值 / 方向词不一致提示。
- none    未定位：page 为 None，不沿用模型声称的页码，状态待核对。

页码一律用 PDF 文件页序（来自 <!-- 第 N 页 --> 标记），不猜印刷页码。
每条证据带稳定 key（引文正文 + 实际页码 + 命中句），用于绑定人工核对状态：
内容或来源位置变化后 key 变化，旧的人工确认自动失效。
"""

from __future__ import annotations

import difflib
import hashlib
import re
import unicodedata

from .util import split_pages

# 保留：数字、字母、汉字、小数点占位 ·、负号占位 −，以及会改变含义的符号（%、±、×、÷、≤、≥、~、°）
KEEP = re.compile(r"[^0-9a-zA-Z\u3400-\u4dbf\u4e00-\u9fff·−%‰±×÷≤≥~°]+")
_NUMISH = set("0123456789·−%‰°")

NEGATIONS = (
    "不能", "不可", "不会", "不得", "不要", "不是", "没有", "无法", "并非", "并不", "禁止", "缺乏", "避免", "拒绝",
    "未", "不", "无", "非", "没", "否", "勿", "莫",
)
DIRECTIONS = (
    "上升", "下降", "增加", "减少", "提高", "降低", "增强", "减弱", "显著", "不显著",
    "正相关", "负相关", "促进", "抑制", "高于", "低于", "大于", "小于",
)
NUMBER_RE = re.compile(r"[+\-−]?\d+(?:\.\d+)?\s*[%‰°]?")


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    # 小数点与负号先换成占位符，避免被当成普通标点删掉（0.5 与 5、-1 与 1 不能混同）
    t = re.sub(r"(?<=\d)[.．](?=\d)", "·", t)
    t = re.sub(r"(?<![0-9a-z])[-−–—](?=\d)", "−", t)
    return KEEP.sub("", t)


def _sentences(body: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;\.])\s*|\n+", body or "")
    return [part.strip() for part in parts if part.strip()]


def _best_sentence(body: str, quote: str) -> str:
    qn = _norm(quote)
    best, score = "", 0.0
    for sentence in _sentences(body):
        sn = _norm(sentence)
        if not sn:
            continue
        if qn and (qn in sn or (len(sn) >= 8 and sn in qn)):
            return sentence
        ratio = difflib.SequenceMatcher(None, qn, sn).ratio() if qn else 0.0
        if ratio > score:
            best, score = sentence, ratio
    return best


def _boundary_ok(flat: str, start: int, end: int) -> bool:
    """防止把数字的一部分当成精确匹配：0.5 里找 5、10.5 里找 0.5、10% 里找 10 都不算。"""
    if start > 0 and flat[start - 1] in _NUMISH and flat[start] in _NUMISH:
        return False
    if end < len(flat) and flat[end] in _NUMISH and flat[end - 1] in _NUMISH:
        return False
    return True


def _find_exact(flat: str, qn: str) -> int:
    pos = flat.find(qn)
    while pos != -1:
        if _boundary_ok(flat, pos, pos + len(qn)):
            return pos
        pos = flat.find(qn, pos + 1)
    return -1


def _prune(items: set[str]) -> list[str]:
    """去掉被更长词包含的短词（报「不能」就不再重复报「不」）。"""
    kept: list[str] = []
    for word in sorted(items, key=len, reverse=True):
        if not any(word in other for other in kept):
            kept.append(word)
    return kept


def _numbers(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text or "")
    found = []
    for raw in NUMBER_RE.findall(t):
        found.append(re.sub(r"\s+", "", raw).replace("−", "-"))
    return found


def _warnings(quote: str, sentence: str) -> list[str]:
    """指出引文与候选句在否定词、数值、方向 / 程度词上的不一致。"""
    out: list[str] = []
    q, s = quote or "", sentence or ""

    q_neg = {w for w in NEGATIONS if w in q}
    s_neg = {w for w in NEGATIONS if w in s}
    extra_q = _prune(q_neg - s_neg)
    extra_s = _prune(s_neg - q_neg)
    if extra_q:
        out.append("否定词不一致：引文多出「" + "、".join(extra_q) + "」")
    if extra_s:
        out.append("否定词不一致：原文多出「" + "、".join(extra_s) + "」")

    q_num, s_num = _numbers(q), _numbers(s)
    if q_num and s_num and set(q_num) != set(s_num):
        out.append("数值不一致：引文 " + "、".join(q_num) + "；原文 " + "、".join(s_num))

    q_dir = {w for w in DIRECTIONS if w in q}
    s_dir = {w for w in DIRECTIONS if w in s}
    extra_qd = _prune(q_dir - s_dir)
    extra_sd = _prune(s_dir - q_dir)
    if extra_qd or extra_sd:
        detail = []
        if extra_qd:
            detail.append("引文多出「" + "、".join(extra_qd) + "」")
        if extra_sd:
            detail.append("原文多出「" + "、".join(extra_sd) + "」")
        out.append("方向 / 程度词不一致：" + "；".join(detail))
    return out


def _char_diff(quote: str, sentence: str) -> dict:
    """引文与候选句的字符级差异（保留原始字符，便于阅读）。"""
    a = unicodedata.normalize("NFKC", quote or "").strip()
    b = unicodedata.normalize("NFKC", sentence or "").strip()
    sm = difflib.SequenceMatcher(None, a, b)
    ops: list[dict] = []
    sentence_extra: list[str] = []
    quote_extra: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "insert":
            sentence_extra.append(b[j1:j2])
            ops.append({"op": "sentence_extra", "text": b[j1:j2]})
        elif tag == "delete":
            quote_extra.append(a[i1:i2])
            ops.append({"op": "quote_extra", "text": a[i1:i2]})
        else:  # replace
            quote_extra.append(a[i1:i2])
            sentence_extra.append(b[j1:j2])
            ops.append({"op": "replace", "quote": a[i1:i2], "sentence": b[j1:j2]})
    return {"ops": ops, "sentence_extra": "".join(sentence_extra), "quote_extra": "".join(quote_extra)}


def contains_quote(text: str, quote: str) -> bool:
    needle = _norm(quote)
    return bool(needle) and _find_exact(_norm(text), needle) >= 0


def locate(md_text: str, quote: str, claimed_page: int | None = None, threshold: float = 0.82) -> dict:
    """在带页码标记的 Markdown 里定位一条引文。

    先精确匹配（忽略空白与普通标点，但保留否定词、数字、小数点、正负号与单位符号）；
    精确找不到时再用滑窗模糊匹配找相似候选（仅作候选，不能当成已核对）。
    找不到时 page 为 None，不沿用模型声称的页码。
    """
    empty = {
        "matched": False,
        "kind": "none",
        "exact": False,
        "page": None,
        "sentence": "",
        "claimed_page": claimed_page,
        "similarity": 0.0,
        "diff": None,
        "warnings": [],
    }
    qn = _norm(quote)
    if not qn:
        return empty
    pages = split_pages(md_text or "")
    for number, body in pages:
        flat = _norm(body)
        if _find_exact(flat, qn) != -1:
            return {
                "matched": True,
                "kind": "exact",
                "exact": True,
                "page": number,
                "sentence": _best_sentence(body, quote),
                "claimed_page": claimed_page,
                "similarity": 1.0,
                "diff": None,
                "warnings": [],
            }

    best = (0.0, None, "")
    size = len(qn)
    for number, body in pages:
        flat = _norm(body)
        if len(flat) < max(8, int(size * 0.6)):
            continue
        step = max(1, size // 6)
        for start in range(0, max(1, len(flat) - size + 1), step):
            ratio = difflib.SequenceMatcher(None, qn, flat[start : start + size]).ratio()
            if ratio > best[0]:
                best = (ratio, number, _best_sentence(body, quote))
    if best[0] >= threshold and best[1] is not None:
        sentence = best[2] or ""
        return {
            "matched": True,
            "kind": "similar",
            "exact": False,
            "page": best[1],
            "sentence": sentence,
            "claimed_page": claimed_page,
            "similarity": round(best[0], 4),
            "diff": _char_diff(quote, sentence),
            "warnings": _warnings(quote, sentence),
        }
    empty["similarity"] = round(best[0], 4)
    return empty


def evidence_key(item: dict) -> str:
    """稳定关联键：引文正文 + 实际页码 + 命中句。内容或来源位置变了 key 就变。"""
    text = _norm(str(item.get("text") or ""))
    page = item.get("page")
    sentence = _norm(str(item.get("sentence") or ""))
    raw = f"{text}|{page if page not in (None, '') else ''}|{sentence[:240]}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def verify_quotes(md_text: str, quotes) -> list[dict]:
    """逐条核对模型给出的引文，返回带状态、匹配类型、差异与稳定 key 的证据列表。"""
    out: list[dict] = []
    for item in quotes or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        claimed = item.get("page")
        try:
            claimed = int(claimed) if claimed not in (None, "") else None
        except (TypeError, ValueError):
            claimed = None
        hit = locate(md_text, text, claimed)
        kind = hit["kind"]
        entry = {
            "index": len(out),
            "text": text,
            "claimed_page": claimed,
            "page": hit["page"],
            "matched": hit["matched"],
            "match_kind": kind,
            "sentence": hit["sentence"],
            "status": "verified" if kind == "exact" else "pending",
        }
        if kind == "similar":
            entry["similarity"] = hit["similarity"]
            entry["diff"] = hit["diff"]
            entry["warnings"] = hit["warnings"]
        entry["key"] = evidence_key(entry)
        out.append(entry)
    return out
