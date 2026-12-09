"""Generate the QuantumChem-TUS app icon.

Writes, next to this script:
  icon.png   1024 x 1024 master image
  icon.icns  macOS icon (built with /usr/bin/iconutil from a temporary .iconset)
  icon.ico   Windows icon (16 ... 256 px)

Design: a stylised p-type molecular orbital (two lobes, yellow = positive
phase, blue = negative phase) on a white rounded square, with the TUS green
#06A654 as accent (nucleus and nodal plane).

Run with the project venv:
  .venv/bin/python packaging/make_icon.py
"""
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
SS = 4                      # supersampling factor
N = 1024 * SS               # working canvas
GREEN = (6, 166, 84)        # #06A654
YELLOW = (255, 196, 0)
YELLOW_EDGE = (214, 150, 0)
BLUE = (30, 110, 230)
BLUE_EDGE = (16, 70, 170)


def s(v):
    return int(round(v * SS))


def lobe(cx, cy, length, angle, n=720):
    """Outline of one lobe of |cos(theta)|^2 (polar), pointing along `angle`."""
    pts = []
    for i in range(n + 1):
        t = -math.pi / 2 + math.pi * i / n
        r = length * math.cos(t) ** 2
        a = angle + t
        pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    return pts


def master():
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))

    # macOS Big Sur+ grid: 824 px rounded square centred on a 1024 canvas
    box = (s(100), s(100), s(924), s(924))
    radius = s(185)

    shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (box[0], box[1] + s(12), box[2], box[3] + s(12)), radius, fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(s(14)))
    img.alpha_composite(shadow)

    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius, fill=(255, 255, 255, 255))
    # green accent band along the bottom edge, clipped to the rounded square
    band = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(band).rectangle((box[0], s(842), box[2], box[3]), fill=GREEN + (255,))
    mask = Image.new("L", (N, N), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius, fill=255)
    img.paste(band, (0, 0), Image.composite(band, Image.new("RGBA", (N, N)), mask).getchannel("A"))

    cx, cy = s(512), s(470)
    ang = math.radians(40)
    length = s(330)
    # nodal plane (perpendicular to the lobe axis), drawn under the lobes
    nx, ny = math.cos(ang + math.pi / 2), -math.sin(ang + math.pi / 2)
    h = s(250)
    d.line((cx - nx * h, cy - ny * h, cx + nx * h, cy + ny * h), fill=GREEN + (255,), width=s(14))

    for direction, fill, edge in ((0.0, YELLOW, YELLOW_EDGE), (math.pi, BLUE, BLUE_EDGE)):
        pts = lobe(cx, cy, length, ang + direction)
        d.polygon(pts, fill=edge + (255,))
        inner = lobe(cx, cy, length - s(22), ang + direction)
        d.polygon(inner, fill=fill + (255,))
        # soft highlight
        hx = cx + 0.55 * length * math.cos(ang + direction) - s(18)
        hy = cy - 0.55 * length * math.sin(ang + direction) - s(18)
        hl = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        ImageDraw.Draw(hl).ellipse((hx - s(40), hy - s(28), hx + s(40), hy + s(28)), fill=(255, 255, 255, 110))
        img.alpha_composite(hl.filter(ImageFilter.GaussianBlur(s(10))))
        d = ImageDraw.Draw(img)

    # nucleus
    r = s(30)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GREEN + (255,), outline=(255, 255, 255, 255), width=s(8))
    return img.resize((1024, 1024), Image.LANCZOS)


def main():
    png = master()
    png.save(HERE / "icon.png")

    png.save(HERE / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    iconutil = shutil.which("iconutil")
    if sys.platform != "darwin" or iconutil is None:
        print("iconutil not available: icon.icns not regenerated")
        return
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            png.resize((size, size), Image.LANCZOS).save(iconset / f"icon_{size}x{size}.png")
            png.resize((2 * size, 2 * size), Image.LANCZOS).save(iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run([iconutil, "-c", "icns", str(iconset), "-o", str(HERE / "icon.icns")], check=True)
    print("wrote", HERE / "icon.png", HERE / "icon.icns", HERE / "icon.ico")


if __name__ == "__main__":
    main()
