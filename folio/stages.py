"""阶段 1.5 与 2：登记已有 PDF、转 Markdown。"""

from __future__ import annotations

from pathlib import Path

from .config import Config
from .pdfmd import ConvertError, pdf_to_markdown
from .state import State
from .util import reason, slugify


def scan(cfg: Config, state: State, log=print) -> dict:
    cfg.ensure_dirs()
    categories = set(cfg.categories)
    taken = set(state.papers)
    added = 0
    for pdf in sorted(cfg.pdf_dir.rglob("*.pdf")):
        slug = None
        for existing, paper in state.papers.items():
            if paper.get("pdf_path") == str(pdf):
                slug = existing
                break
        if slug:
            continue
        stem = pdf.stem
        title, author = (stem.rsplit("_", 1) + [""])[:2] if "_" in stem else (stem, "")
        category = pdf.parent.name if pdf.parent.name in categories else "其他"
        base = slugify(title, author)
        slug, index = base, 2
        while slug in taken:
            slug = f"{base}-{index}"
            index += 1
        taken.add(slug)
        state.upsert(slug, title=title, author=author, category=category, pdf_path=str(pdf))
        state.mark(slug, "download", ok=True, file=str(pdf))
        added += 1
    state.save()
    log(f"登记 PDF：新增 {added} 篇，清单共 {len(state.papers)} 篇")
    return {"added": added, "total": len(state.papers)}


def convert(cfg: Config, state: State, slugs: list[str] | None = None, force: bool = False, log=print, progress=None, should_stop=None) -> dict:
    cfg.md_dir.mkdir(parents=True, exist_ok=True)
    stats = {"ok": 0, "skipped": 0, "failed": 0}
    queue = slugs or list(state.papers)
    total = len(queue)
    for index, slug in enumerate(queue, 1):
        paper = state.papers.get(slug)
        if progress:
            progress(index - 1, total, (paper or {}).get("title") or slug)
        if should_stop and should_stop():
            log("已取消：转换阶段提前结束")
            break
        if paper is None:
            continue
        if state.done(slug, "convert") and not force:
            stats["skipped"] += 1
            continue
        raw = paper.get("pdf_path")
        pdf = Path(raw) if raw else None
        if not pdf or not pdf.exists():
            state.mark(slug, "convert", ok=False, error="找不到 PDF")
            stats["failed"] += 1
            log(f"[失败] {paper.get('title', slug)}：PDF 不见了")
            continue

        log(f"[转换] {paper.get('title', slug)}")
        try:
            markdown, pages, warnings = pdf_to_markdown(
                pdf,
                slug=slug,
                ocr_threshold=int(cfg.get("pdf.ocr_threshold", 40)),
                extract_images=bool(cfg.get("pdf.extract_images", False)),
                figure_dir=cfg.figure_dir,
            )
            target = cfg.md_path(slug, paper, "md", fresh=True)
            target.write_text(markdown, encoding="utf-8")
            legacy = cfg.md_dir / f"{slug}.md"
            if legacy != target and legacy.exists():
                legacy.unlink(missing_ok=True)
        except (ConvertError, ValueError, OSError) as exc:
            state.mark(slug, "convert", ok=False, error=reason(exc))
            stats["failed"] += 1
            log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
            continue
        except Exception as exc:  # 单篇炸掉不能影响整批
            state.mark(slug, "convert", ok=False, error=reason(exc))
            stats["failed"] += 1
            log(f"   失败：{reason(exc)}（跳过这一篇，继续后面的）")
            continue

        state.mark(slug, "convert", ok=True, artifact=str(target), pages=pages, warnings=warnings)
        stats["ok"] += 1
        log(f"   {pages} 页 → {target.name}（{len(markdown)} 字）")
        for warning in warnings[:5]:
            log(f"   ! {warning}")
    if progress:
        progress(total, total, "")
    return stats
