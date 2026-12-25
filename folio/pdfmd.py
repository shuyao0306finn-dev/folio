"""阶段 2：自己实现的 PDF → Markdown。

思路：拿字符坐标 → 聚成行 → 判断分栏 → 按栏内几何还原段落。
文字层不可用（扫描件）才退化到本地 OCR。
"""

from __future__ import annotations

import math
import re
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

MAX_PAGES = 400
MAX_OCR_PIXELS = 12_000_000

SENTENCE_END = tuple("。．.！!？?；;：:…\"'”’）)】]")
# 行尾是虚词，几乎一定是折行而不是段尾
CONTINUATION = re.compile(
    r"(\b(of|the|and|in|on|to|for|with|by|as|at|from|that|which|a|an|or|is|are|was|were|be|"
    r"this|these|those|we|our|their|its|not|but)\W*$|[的地得了和与及或在是为对把被从将更而但却])",
    re.I,
)
HEADING = re.compile(
    r"^(\d+(\.\d+)*[.、\s]|[一二三四五六七八九十]+[、.]|"
    r"(abstract|keywords?|introduction|background|related work|methods?|materials|results?|"
    r"discussion|conclusions?|references|acknowledg\w*|appendix|摘要|关键词|引言|前言|方法|结果|讨论|结论|参考文献|致谢)\b)",
    re.I,
)
LIST_START = ("![", "[图", "#", "|", ">", "- ", "* ", "• ", "· ")


@dataclass
class Line:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float


class ConvertError(RuntimeError):
    pass


def _chars(page) -> list[tuple[str, float, float, float, float]]:
    import pypdfium2.raw as pdfium_raw

    height = page.get_height()
    angle_of = getattr(pdfium_raw, "FPDFText_GetCharAngle", None)
    out = []
    with closing(page.get_textpage()) as textpage:
        total = textpage.count_chars()
        for index in range(total):
            ch = textpage.get_text_range(index, 1)
            if not ch or ch in ("\n", "\r") or ch in "\ufffe\ufffd\u00ad\u200b\ufeff":
                continue
            # 旋转文字（页边印章、竖排标签）会和正文交错，直接丢掉
            if angle_of is not None:
                try:
                    if abs(angle_of(textpage.raw, index)) > 0.15:
                        continue
                except Exception:
                    pass
            box = textpage.get_charbox(index)
            if not all(math.isfinite(value) for value in box):
                continue
            x0, y0, x1, y1 = box
            out.append((ch, x0, x1, height - y1, height - y0))
    return out


def _to_line(chars: list[tuple[str, float, float, float, float]]) -> Line:
    chars = sorted(chars, key=lambda c: c[1])
    sizes = [c[4] - c[3] for c in chars if c[0].strip()]
    size = sum(sizes) / len(sizes) if sizes else 10.0
    text = ""
    previous = None
    for ch, x0, x1, top, bottom in chars:
        if previous is not None and ch != " " and not text.endswith(" "):
            if x0 - previous[2] > max(size * 0.38, 1.2):
                text += " "
        text += ch
        previous = (ch, x0, x1, top, bottom)
    return Line(
        text=re.sub(r"\s+", " ", text).strip(),
        x0=min(c[1] for c in chars),
        x1=max(c[2] for c in chars),
        top=min(c[3] for c in chars),
        bottom=max(c[4] for c in chars),
        size=size,
    )


def _segments(chars, size: float) -> list[list]:
    """同一水平线上的字符，遇到很大的横向空隙就断开——这就是左右栏的分界。"""
    chars = sorted(chars, key=lambda c: c[1])
    gap_limit = max(size * 2.5, 18.0)
    parts: list[list] = [[chars[0]]]
    for char in chars[1:]:
        if char[1] - parts[-1][-1][2] > gap_limit:
            parts.append([char])
        else:
            parts[-1].append(char)
    return parts


def build_lines(chars) -> list[Line]:
    # 用纵向重叠判断同一行：逗号、句号、带下伸部的 g/p 与字母重叠够多，
    # 而上下两行几乎不重叠，比按顶边/底边距离更稳。
    rows: list[dict] = []
    for char in sorted(chars, key=lambda c: (c[3], c[1])):
        height = max(1.0, char[4] - char[3])
        for row in reversed(rows[-4:]):
            overlap = min(char[4], row["bottom"]) - max(char[3], row["top"])
            if overlap >= 0.5 * min(height, row["height"]):
                row["chars"].append(char)
                row["top"] = min(row["top"], char[3])
                row["bottom"] = max(row["bottom"], char[4])
                row["height"] = max(row["height"], height)
                break
        else:
            rows.append({"chars": [char], "top": char[3], "bottom": char[4], "height": height})

    lines: list[Line] = []
    for row in rows:
        sizes = [c[4] - c[3] for c in row["chars"] if c[0].strip()]
        size = sum(sizes) / len(sizes) if sizes else 10.0
        for segment in _segments(row["chars"], size):
            line = _to_line(segment)
            if line.text:
                lines.append(line)
    lines.sort(key=lambda l: (round(l.top, 1), l.x0))
    return lines


def is_two_column(lines: list[Line], width: float) -> bool:
    if len(lines) < 12:
        return False
    left = sum(1 for l in lines if l.x1 <= width * 0.53)
    right = sum(1 for l in lines if l.x0 >= width * 0.47)
    return left >= len(lines) * 0.3 and right >= len(lines) * 0.3


def reading_blocks(lines: list[Line], width: float, two_column: bool) -> list[list[Line]]:
    if not two_column:
        return [lines]
    # 只把「窄行且起点在右半页」当右栏；通栏的标题、摘要不算，否则分栏起点会被抬到页眉
    narrow = [l for l in lines if (l.x1 - l.x0) < width * 0.6]
    right_side = [l for l in narrow if l.x0 >= width * 0.47]
    split = None
    for line in right_side:
        below = sum(1 for l in narrow if l.top > line.top and l.x1 <= width * 0.53)
        # 右栏必须是真的成栏：它下面 60pt 内还得有连续几行右栏，否则只是页眉右上角的一行
        follow = sum(1 for l in right_side if 0 < l.top - line.top < 60)
        if below >= 2 and follow >= 3:
            split = line.top
            break
    if split is None:
        split = right_side[0].top if right_side else 0.0
    header = sorted([l for l in lines if l.top < split], key=lambda l: (l.top, l.x0))
    rest = [l for l in lines if l.top >= split]
    left = sorted([l for l in rest if (l.x0 + l.x1) / 2 < width * 0.5], key=lambda l: (l.top, l.x0))
    right = sorted([l for l in rest if (l.x0 + l.x1) / 2 >= width * 0.5], key=lambda l: (l.top, l.x0))
    return [block for block in (header, left, right) if block]


def _join(left: str, right: str) -> str:
    if left.endswith("-") and not left.endswith("--"):
        return left[:-1] + right
    if re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]$", left) or re.match(r"[\u3400-\u4dbf\u4e00-\u9fff]", right):
        return left + right
    return f"{left} {right}"


def paragraphs(lines: list[Line]) -> str:
    if not lines:
        return ""
    right_edge = max(l.x1 for l in lines)
    out: list[str] = []
    mergeable = False
    for line in lines:
        heading_like = bool(HEADING.match(line.text)) and len(line.text) <= 40
        standalone = heading_like or line.text.startswith(LIST_START)
        if out and mergeable and not standalone:
            out[-1] = _join(out[-1], line.text)
        else:
            out.append(line.text)
        wide = line.x1 >= right_edge - max(line.size * 1.5, 10)
        mergeable = (wide or bool(CONTINUATION.search(line.text))) and not line.text.endswith(SENTENCE_END)
    return "\n\n".join(out)


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=2)


def ocr_lines(page) -> list[Line]:
    import numpy as np

    width, height = page.get_size()
    scale = min(2.5, math.sqrt(MAX_OCR_PIXELS / max(width * height, 1.0)))
    bitmap = page.render(scale=scale)
    try:
        image = bitmap.to_pil().copy()
    finally:
        bitmap.close()
    result, _ = _ocr_engine()(np.asarray(image.convert("RGB")))
    lines = []
    for box, text, _score in result or []:
        text = (text or "").strip()
        if not text:
            continue
        xs = [point[0] for point in box]
        ys = [point[1] for point in box]
        lines.append(
            Line(
                text=text,
                x0=min(xs) / scale,
                x1=max(xs) / scale,
                top=min(ys) / scale,
                bottom=max(ys) / scale,
                size=(max(ys) - min(ys)) / scale,
            )
        )
    lines.sort(key=lambda l: (round(l.top, 1), l.x0))
    return lines


def _extract_images(page, page_number: int, figure_dir: Path | None, slug: str, warnings: list[str]) -> str:
    if figure_dir is None:
        return ""
    import pypdfium2 as pdfium

    figure_dir.mkdir(parents=True, exist_ok=True)
    links = []
    for order, obj in enumerate(page.get_objects()):
        if not isinstance(obj, pdfium.PdfImage):
            continue
        try:
            bitmap = obj.get_bitmap()
            try:
                image = bitmap.to_pil().copy()
            finally:
                bitmap.close()
        except Exception:
            warnings.append(f"第 {page_number} 页有图片没取出来")
            continue
        if image.width < 80 or image.height < 80:
            continue
        name = f"{slug}-p{page_number}-{order}.png"
        image.save(figure_dir / name)
        links.append(f"![图](../figures/{name})")
    return ("\n\n" + "\n\n".join(links)) if links else ""


def pdf_to_markdown(
    path: Path,
    *,
    slug: str = "paper",
    ocr_threshold: int = 40,
    extract_images: bool = False,
    figure_dir: Path | None = None,
    max_pages: int = MAX_PAGES,
) -> tuple[str, int, list[str]]:
    import pypdfium2 as pdfium

    pages_md: list[str] = []
    warnings: list[str] = []
    with pdfium.PdfDocument(str(path)) as pdf:
        total = len(pdf)
        if total > max_pages:
            raise ConvertError(f"PDF 有 {total} 页，超过上限 {max_pages} 页，请拆分")
        for index in range(total):
            with closing(pdf[index]) as page:
                width, _height = page.get_size()
                chars = _chars(page)
                visible = sum(1 for c in chars if c[0].strip())
                used_ocr = visible < ocr_threshold
                lines = ocr_lines(page) if used_ocr else build_lines(chars)
                two_column = is_two_column(lines, width)
                body = "\n\n".join(paragraphs(block) for block in reading_blocks(lines, width, two_column))
                if used_ocr:
                    warnings.append(f"第 {index + 1} 页是扫描页，已用 OCR，需要校对")
                if extract_images:
                    body += _extract_images(page, index + 1, figure_dir, slug, warnings)
                if not body.strip():
                    warnings.append(f"第 {index + 1} 页没抽到内容")
                pages_md.append(f"<!-- 第 {index + 1} 页 -->\n\n{body}".strip())
    return "\n\n".join(pages_md), total, warnings
