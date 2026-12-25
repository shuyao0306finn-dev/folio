"""生成 Folio 图标：近黑圆角底 + 白色 F 折角标记，和界面里的 logo 同源。"""

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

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

    # F 折角标记，与界面 logo 的 6,18 6,6 17,6 6,12 14,12 同比例
    w = int(BIG * 0.082)
    x0 = int(BIG * 0.344)
    y0 = int(BIG * 0.282)
    x1 = int(BIG * 0.672)
    y1 = int(BIG * 0.718)
    xm = int(BIG * 0.583)
    ym = int(BIG * 0.497)
    for a, b in (((x0, y1), (x0, y0)), ((x0, y0), (x1, y0)), ((x0, ym), (xm, ym))):
        d.line([a, b], fill=PAPER, width=w)
        r = w / 2
        for point in (a, b):
            d.ellipse([point[0] - r, point[1] - r, point[0] + r, point[1] + r], fill=PAPER)

    return big.resize((size, size), Image.LANCZOS)


def main() -> None:
    root = Path(__file__).resolve().parent
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    iconset = assets / "Folio.iconset"
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir()

    for base in (16, 32, 64, 128, 256, 512):
        draw(base).save(iconset / f"icon_{base}x{base}.png")
        draw(base * 2).save(iconset / f"icon_{base}x{base}@2x.png")
    draw(512).save(assets / "icon-512.png")
    draw(1024).save(assets / "icon-1024.png")

    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(assets / "Folio.icns")], check=True)
    print(f"图标已生成：{assets / 'Folio.icns'}")


if __name__ == "__main__":
    main()
