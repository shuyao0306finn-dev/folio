"""通用工具：标识、清洗、分页、切块、JSON。"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import requests

PAGE_MARK = re.compile(r"<!--\s*第\s*(\d+)\s*页\s*-->")
IMAGE_MD = re.compile(r"!\[([^\]]*)\]\(([^)]*)\)")
CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
KEEP = re.compile(r"[^0-9a-zA-Z\u3400-\u4dbf\u4e00-\u9fff]+")
UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def split_authors(author: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;；]", author or "") if part.strip()]


def stem_parts(title: str, author: str) -> tuple[str, str]:
    def clean(text: str, limit: int) -> str:
        text = UNSAFE_NAME.sub("-", (text or "").strip())
        return re.sub(r"\s+", " ", text).strip(" .")[:limit].strip(" .")

    authors = split_authors(author)
    return clean(title, 80), clean(authors[0], 20) if authors else ""


def display_stem(title: str, author: str) -> str:
    head, tail = stem_parts(title, author)
    return f"{head}_{tail}" if tail else (head or "paper")


def reason(exc: BaseException) -> str:
    """把异常翻成一句能写进清单、也能让人看懂的原因。"""
    if isinstance(exc, requests.Timeout):
        return "网络超时，稍后重跑这一步就行"
    if isinstance(exc, requests.ConnectionError):
        return "连不上服务器：检查网络或代理"
    if isinstance(exc, requests.RequestException):
        return f"网络请求失败（{exc.__class__.__name__}）"
    if isinstance(exc, PermissionError):
        return f"没有写入权限：{exc.filename or ''}"
    if isinstance(exc, FileNotFoundError):
        return f"文件不见了：{exc.filename or exc}"
    text = str(exc).strip()
    return text or exc.__class__.__name__


def normalize(text: str) -> str:
    return KEEP.sub("", unicodedata.normalize("NFKC", text or "").lower())


def paper_key(title: str, author: str) -> str:
    return f"{normalize(title)}|{normalize(author)}"


def slugify(title: str, author: str) -> str:
    def clean(text: str, limit: int) -> str:
        text = unicodedata.normalize("NFKC", text or "").lower()
        text = re.sub(r"[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+", "-", text)
        return text.strip("-")[:limit].strip("-")

    head = clean(title, 48)
    tail = clean(author, 16)
    return f"{head}_{tail}" if tail else (head or "paper")


def cjk_ratio(text: str) -> float:
    chars = [c for c in text if not c.isspace()]
    return len(CJK.findall(text)) / len(chars) if chars else 0.0


def has_cjk(text: str) -> bool:
    return bool(CJK.search(text or ""))


def split_pages(text: str) -> list[tuple[int, str]]:
    marks = list(PAGE_MARK.finditer(text))
    if not marks:
        return [(0, text.strip())]
    pages = []
    for index, mark in enumerate(marks):
        start = mark.end()
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        pages.append((int(mark.group(1)), text[start:end].strip()))
    return pages


def chunk_pages(pages: list[tuple[int, str]], limit: int) -> list[str]:
    chunks: list[str] = []
    buffer: list[tuple[int, str]] = []
    size = 0

    def flush() -> None:
        nonlocal buffer, size
        if buffer:
            chunks.append("\n\n".join(f"<!-- 第 {n} 页 -->\n\n{body}" for n, body in buffer))
            buffer, size = [], 0

    for number, body in pages:
        if len(body) > limit:
            flush()
            chunks.extend(_split_page(number, body, limit))
            continue
        if size + len(body) > limit:
            flush()
        buffer.append((number, body))
        size += len(body)
    flush()
    return chunks


def _split_page(number: int, body: str, limit: int) -> list[str]:
    parts, current, size = [], [], 0
    for paragraph in body.split("\n\n"):
        if size + len(paragraph) > limit and current:
            parts.append("\n\n".join(current))
            current, size = [], 0
        current.append(paragraph)
        size += len(paragraph)
    if current:
        parts.append("\n\n".join(current))
    return [f"<!-- 第 {number} 页 -->\n\n{part}" for part in parts]


def read_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _repair_json(text: str) -> str:
    """修模型 JSON 的常见小毛病：字符串里没转义的英文引号、尾随逗号。"""
    out: list[str] = []
    in_str = False
    escaped = False
    index = 0
    size = len(text)
    while index < size:
        ch = text[index]
        if not in_str:
            if ch == '"':
                in_str = True
            out.append(ch)
            index += 1
            continue
        if escaped:
            out.append(ch)
            escaped = False
            index += 1
            continue
        if ch == "\\":
            out.append(ch)
            escaped = True
            index += 1
            continue
        if ch == '"':
            look = index + 1
            while look < size and text[look] in " \t\r\n":
                look += 1
            if look >= size or text[look] in ":,}]":
                in_str = False
                out.append(ch)
            else:
                # 字符串内部的英文双引号（例如从论文里抄来的 "时间消耗"）：转义掉
                out.append('\\"')
            index += 1
            continue
        out.append(ch)
        index += 1
    repaired = "".join(out)
    return re.sub(r",\s*([}\]])", r"\1", repaired)


def parse_json_reply(text: str) -> dict:
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            candidate = text[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                return json.loads(_repair_json(candidate))
        raise
