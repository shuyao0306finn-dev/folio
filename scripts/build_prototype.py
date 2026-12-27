#!/usr/bin/env python3
"""把 folio/web 的界面打包成单文件示例原型：设计预览/Folio-交互原型.html。

同一套界面代码，两种运行方式：
- 本地服务（folio ui / Folio.app）→ 真实模式；
- 这个单文件（file:// 或静态托管）→ 强制示例模式，明确标注「示例模式 · 示例数据」。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "folio" / "web"
OUT = ROOT.parent / "设计预览" / "Folio-交互原型.html"


def build() -> Path:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("style", "app", "research", "workspace"):
        css = (WEB / f"{name}.css").read_text(encoding="utf-8")
        html = html.replace(f'<link rel="stylesheet" href="{name}.css">', f"<style>\n{css}\n</style>")
    html = html.replace("<head>", "<head><script>window.__FOLIO_FORCE_DEMO__ = true;</script>", 1)
    for name in ("demo", "downloads", "workspace", "research", "app"):
        js = (WEB / f"{name}.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
        html = html.replace(f'<script src="{name}.js"></script>', f"<script>\n{js}\n</script>")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    target = build()
    size = target.stat().st_size
    print(f"已生成 {target}（{size / 1024:.1f} KB）")
    sys.exit(0)
