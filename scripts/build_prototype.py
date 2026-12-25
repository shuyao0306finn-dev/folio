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
    css = (WEB / "style.css").read_text(encoding="utf-8") + "\n" + (WEB / "app.css").read_text(encoding="utf-8")
    demo_js = (WEB / "demo.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    app_js = (WEB / "app.js").read_text(encoding="utf-8").replace("</script", "<\\/script")

    html = html.replace('<link rel="stylesheet" href="style.css">', "<style>\n" + css + "\n</style>")
    html = html.replace('<link rel="stylesheet" href="app.css">', "")
    html = html.replace(
        '<script src="demo.js"></script>\n<script src="app.js"></script>',
        "<script>window.__FOLIO_FORCE_DEMO__ = true;</script>\n<script>\n" + demo_js + "\n</script>\n<script>\n" + app_js + "\n</script>",
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    return OUT


if __name__ == "__main__":
    target = build()
    size = target.stat().st_size
    print(f"已生成 {target}（{size / 1024:.1f} KB）")
    sys.exit(0)
