"""阶段 5b：生成 Obsidian 笔记，按主题/分类落盘。"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import yaml

from .config import Config

UNSAFE = re.compile(r'[\\/:*?"<>|]')


def safe_name(text: str, limit: int = 80) -> str:
    return UNSAFE.sub("-", (text or "").strip())[:limit].strip(" .")


def _split_front(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    try:
        return yaml.safe_load(parts[1]) or {}, parts[2].lstrip("\n")
    except yaml.YAMLError:
        return {}, text


def vault_target(cfg: Config, category: str) -> Path:
    vault = cfg.path_value("obsidian.vault")
    if vault is None:
        raise ValueError("config.toml 的 [obsidian] 里没填 vault 路径")
    if not vault.is_dir():
        raise ValueError(f"Obsidian vault 路径不存在：{vault}（在 config.toml 的 [obsidian] vault 里改成你的库路径）")
    root = str(cfg.get("obsidian.root", "文献库"))
    return vault / root / cfg.topic / category


def write_note(cfg: Config, slug: str, paper: dict, zotero_key: str | None = None) -> Path:
    summary = cfg.md_dir / f"{slug}.summary.md"
    if not summary.exists():
        raise FileNotFoundError(f"没有摘要文件：{summary}")
    meta, body = _split_front(summary.read_text(encoding="utf-8"))

    folder = vault_target(cfg, paper.get("category") or "其他")
    folder.mkdir(parents=True, exist_ok=True)

    pdf_link = None
    pdf = paper.get("pdf_path")
    if pdf and Path(pdf).exists():
        if cfg.get("obsidian.copy_pdf", True):
            attach = folder / "附件"
            attach.mkdir(parents=True, exist_ok=True)
            target = attach / Path(pdf).name
            if not target.exists():
                shutil.copyfile(pdf, target)
            pdf_link = str(target.relative_to(folder))
        else:
            pdf_link = str(pdf)

    meta.update(
        {
            "zotero_key": zotero_key,
            "pdf": pdf_link,
            "tags": list(dict.fromkeys([cfg.topic, paper.get("category") or "其他"])),
        }
    )
    meta = {k: v for k, v in meta.items() if v not in (None, "", [])}
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=100, default_flow_style=False)

    extra = []
    if zotero_key:
        extra.append(f"- **Zotero**：[在 Zotero 中打开](zotero://select/library/items/{zotero_key})")
    if pdf_link:
        link = f"[打开 PDF](<{pdf_link}>)"
        extra.append(f"- **原文**：{link}")
    if extra:
        head, rest = body.split("\n", 1) if "\n" in body else (body, "")
        body = head + "\n\n" + "\n".join(extra) + "\n" + rest

    # 文件名用 slug（与摘要同名），不依赖模型输出的题名：模型偶尔会给错标题
    note = folder / f"{safe_name(slug)}.md"
    note.write_text(f"---\n{front.strip()}\n---\n\n{body.lstrip()}", encoding="utf-8")
    return note
