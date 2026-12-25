"""生成 Folio 图标：近黑圆角底 + 白色 F 折角标记，和界面里的 logo 同源。"""

from urllib.parse import quote
from pathlib import Path

from PIL import Image, ImageDraw

MARK = [
    [(26,29),(77,19),(77,32),(40,40),(40,76),(26,81)],
    [(46,46),(70,41),(70,54),(46,59)],
]
SCALE = 4
SIZE = 1024
BIG = SIZE * SCALE
INK = (10, 10, 11, 255)
PAPER = (245, 245, 245, 255)


def draw(size: int) -> Image.Image:
    big = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)

    # 圆角底：macOS 图标安全区约 82%，留出系统圆角阴影
    pad = int(BIG * 0.075)
    radius = int(BIG * 0.222)
    d.rounded_rectangle([pad, pad, BIG - pad, BIG - pad], radius=radius, fill=INK)

    # Two stacked page folds form an F. Match the 100-unit SVG glyph.
    for poly in MARK:
        d.polygon([(pad + x*(BIG-2*pad)/100,pad + y*(BIG-2*pad)/100) for x,y in poly],fill=PAPER)
    return big.resize((size, size), Image.LANCZOS)


def main() -> None:
    root = Path(__file__).resolve().parent
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    iconset = assets / "Folio.iconset"
    iconset.mkdir(exist_ok=True)

    paths = "".join("M" + " ".join(f"{x} {y}" for x,y in poly) + "Z" for poly in MARK)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="24" fill="#0a0a0b"/><path fill="#fff" d="{paths}"/></svg>'
    (assets / "Folio.svg").write_text(svg,encoding="utf-8")
    web = root / "folio/web/index.html"
    import re
    markup = re.sub(r'data:image/svg\+xml,[^"]+', "data:image/svg+xml,"+quote(svg,safe=""), web.read_text(encoding="utf-8"))
    web.write_text(markup,encoding="utf-8")
    for base in (16, 32, 64, 128, 256, 512):
        draw(base).save(iconset / f"icon_{base}x{base}.png")
        draw(base * 2).save(iconset / f"icon_{base}x{base}@2x.png")
    draw(512).save(assets / "icon-512.png")
    draw(1024).save(assets / "icon-1024.png")

    draw(1024).save(assets / "Folio.icns", format="ICNS")
    print(f"图标已生成：{assets / 'Folio.icns'}")


if __name__ == "__main__":
    main()
