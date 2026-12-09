"""Generate the OrbiTUS app icon.

Writes, next to this script:
  icon.png   1024 x 1024 master image
  icon.icns  macOS icon (built with /usr/bin/iconutil from a temporary .iconset)
  icon.ico   Windows icon (16 ... 256 px)
and, for the header of the app window,
  ../src/orbitus/web/img/brand.png   BRAND_PX square, the motif without the
                                     white square (see write_brand)

Design: benzene seen from above.  A regular (pointy-top) hexagon in green
stands for the carbon ring; on each of its six vertices sits a round
p-orbital lobe, coloured alternately blue / yellow around the ring.  This
alternating sign is the phase pattern of benzene's highest pi* orbital
(the b2g orbital, a node between every pair of neighbouring carbons).
The exact six-fold geometry is kept.  In the centre of the ring sits a
plain filled disc in the same green as the hexagon, so the icon has exactly
one green (GREEN).  Everything is drawn here from simple shapes; no image
file is read.

Small sizes (16 and 32 px, and their @2x where those are 32/64 px in the
.icns) are rendered from a simplified master; see SMALL_GEOM below.

Run with the project venv:
  .venv/bin/python packaging/make_icon.py
Optional:  --preview  also writes the comparison renders variant-*.png,
default-256.png and contact-sheet.png next to this script.
"""
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
SS = 4                      # supersampling factor
N = 1024 * SS               # working canvas
# The one green of the icon ("TUS green"): hexagon line and central disc.
GREEN = (62, 152, 82)       # #3E9852
YELLOW = (255, 196, 0)
YELLOW_EDGE = (214, 150, 0)
BLUE = (30, 110, 230)
BLUE_EDGE = (16, 70, 170)

# Diameter of the central disc on the 1024 master (px); hexagon R = 262.
DISC_PX = 230
SMALL_DISC_PX = 170         # same on the simplified 16/32 px master (R = 250)

# Geometry of the 1024 master (px).  Centre of the square = (512, 512).
GEOM = dict(
    R=262,          # hexagon centre-to-vertex
    lobe=96,        # lobe radius
    line=24,        # hexagon line width
    edge=11,        # darker edge ring of a lobe
    disc=DISC_PX,   # central disc diameter
)
# Simplified master for 16/32 px: bolder ring, bigger lobes, no highlight,
# a smaller central disc so a white gap to the lobes survives at 16 px.
SMALL_GEOM = dict(R=250, lobe=100, line=40, edge=0, disc=SMALL_DISC_PX)


def s(v):
    return int(round(v * SS))


def base(band, plate=True):
    """White rounded square on the macOS Big Sur+ grid with a soft shadow
    (plate=False: transparent canvas only)."""
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    if not plate:
        return img
    box = (s(100), s(100), s(924), s(924))
    radius = s(185)
    shadow = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (box[0], box[1] + s(12), box[2], box[3] + s(12)), radius, fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(s(14)))
    img.alpha_composite(shadow)
    ImageDraw.Draw(img).rounded_rectangle(box, radius, fill=(255, 255, 255, 255))
    if band:
        bandimg = Image.new("RGBA", (N, N), (0, 0, 0, 0))
        ImageDraw.Draw(bandimg).rectangle((box[0], s(842), box[2], box[3]), fill=GREEN + (255,))
        mask = Image.new("L", (N, N), 0)
        ImageDraw.Draw(mask).rounded_rectangle(box, radius, fill=255)
        bandimg.putalpha(ImageChops.multiply(bandimg.getchannel("A"), mask))
        img.alpha_composite(bandimg)
    return img


def hexagon(cx, cy, R):
    """Pointy-top regular hexagon: vertices at 90 + 60 k degrees."""
    return [(cx + R * math.cos(math.radians(90 + 60 * k)),
             cy - R * math.sin(math.radians(90 + 60 * k))) for k in range(6)]


def draw_ring(img, verts, width):
    d = ImageDraw.Draw(img)
    d.line(verts + [verts[0]], fill=GREEN + (255,), width=width, joint="curve")
    # round the six corners exactly
    for x, y in verts:
        r = width / 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=GREEN + (255,))


def draw_lobes(img, verts, r, edge, highlight):
    for k, (x, y) in enumerate(verts):
        fill, rim = (BLUE, BLUE_EDGE) if k % 2 == 0 else (YELLOW, YELLOW_EDGE)
        d = ImageDraw.Draw(img)
        if edge:
            d.ellipse((x - r, y - r, x + r, y + r), fill=rim + (255,))
            ri = r - edge
            # inner disc nudged up-left, so the rim is thicker bottom-right
            ox = oy = -edge * 0.35
            d.ellipse((x + ox - ri, y + oy - ri, x + ox + ri, y + oy + ri), fill=fill + (255,))
        else:
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill + (255,))
        if highlight:
            hx, hy = x - 0.32 * r, y - 0.36 * r
            hl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(hl).ellipse((hx - 0.36 * r, hy - 0.24 * r, hx + 0.36 * r, hy + 0.24 * r),
                                       fill=(255, 255, 255, 105))
            img.alpha_composite(hl.filter(ImageFilter.GaussianBlur(0.1 * r)))


def draw_disc(img, cx, cy, diameter):
    """Plain filled disc in GREEN at the centre of the ring."""
    R = diameter / 2
    ImageDraw.Draw(img).ellipse((cx - R, cy - R, cx + R, cy + R), fill=GREEN + (255,))


def master(band=False, line_over=False, small=False, plate=True, disc=None):
    """Render one 1024 px icon.

    band      green band along the bottom (the old icon's accent)
    line_over hexagon drawn over the lobes instead of under them
    small     simplified master for 16/32 px
    plate     False: no white rounded square / shadow (transparent background)
    disc      central disc diameter on the 1024 grid (default: from the geometry)
    """
    g = dict(SMALL_GEOM if small else GEOM)
    if disc is not None:
        g["disc"] = disc
    img = base(band, plate)
    cx, cy, k = 512, 512, 1.0
    if band:                 # fit into the white area above the band
        cx, cy, k = 512, 471, 0.86
    R, r, w, dd = (g["R"] * k, g["lobe"] * k, g["line"] * k, g["disc"] * k)
    verts = hexagon(s(cx), s(cy), s(R))
    if not line_over:
        draw_ring(img, verts, s(w))
    draw_lobes(img, verts, s(r), s(g["edge"] * k), highlight=not small)
    if line_over:
        draw_ring(img, verts, s(w))
    draw_disc(img, s(cx), s(cy), s(dd))
    return img.resize((1024, 1024), Image.LANCZOS)


ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
SMALL_MAX = 32               # sizes <= this come from the simplified master


def sized(big, small, size):
    src = small if size <= SMALL_MAX else big
    return src.resize((size, size), Image.LANCZOS)


def write_icons(big, small):
    big.save(HERE / "icon.png")
    frames = [sized(big, small, n) for n in ICO_SIZES]
    frames[-1].save(HERE / "icon.ico", sizes=[(n, n) for n in ICO_SIZES], append_images=frames[:-1])
    iconutil = shutil.which("iconutil") or ("/usr/bin/iconutil" if Path("/usr/bin/iconutil").exists() else None)
    if sys.platform != "darwin" or iconutil is None:
        print("iconutil not available: icon.icns not regenerated")
        return
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            sized(big, small, size).save(iconset / f"icon_{size}x{size}.png")
            sized(big, small, 2 * size).save(iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run([iconutil, "-c", "icns", str(iconset), "-o", str(HERE / "icon.icns")], check=True)


BRAND = HERE.parent / "src" / "orbitus" / "web" / "img" / "brand.png"
BRAND_PX = 128               # shown at 30 CSS px in the header (about 4x, for HiDPI)


def write_brand():
    """Header mark of the app window: the motif (ring, lobes, disc) without the
    white square, which would be invisible on the white header and only make
    the motif smaller; cropped to the motif with a small margin."""
    im = master(plate=False)
    x0, y0, x1, y1 = im.getchannel("A").getbbox()
    side = max(x1 - x0, y1 - y0) + 16
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    box = tuple(int(round(v)) for v in (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2))
    BRAND.parent.mkdir(parents=True, exist_ok=True)
    im.crop(box).resize((BRAND_PX, BRAND_PX), Image.LANCZOS).save(BRAND, optimize=True)


def preview(big, small):
    variants = {
        "a-default": big,
        "b-band": master(band=True),
        "d-line-over": master(line_over=True),
        "e-small-master": small,
    }
    variants = dict(sorted(variants.items()))
    for name, im in variants.items():
        im.save(HERE / f"variant-{name}.png")
    sized(big, small, 256).save(HERE / "default-256.png")

    pad = 24
    row1 = [im.resize((448, 448), Image.LANCZOS) for im in variants.values()]
    w = pad + len(row1) * (448 + pad)
    smalls = [sized(big, small, n) for n in (256, 128, 64, 32, 16)]
    zoom = [smalls[3].resize((128, 128), Image.NEAREST), smalls[4].resize((64, 64), Image.NEAREST)]
    row2 = smalls + zoom
    h_half = pad + 448 + pad + 256 + pad
    sheet = Image.new("RGBA", (w, 2 * h_half), (0, 0, 0, 255))
    for j, bg in enumerate(((236, 236, 236), (43, 43, 43))):
        y0 = j * h_half
        sheet.paste(Image.new("RGBA", (w, h_half), bg + (255,)), (0, y0))
        x = pad
        for im in row1:
            sheet.alpha_composite(im, (x, y0 + pad))
            x += 448 + pad
        x = pad
        for im in row2:
            sheet.alpha_composite(im, (x, y0 + pad + 448 + pad + (256 - im.height) // 2))
            x += im.width + pad
    sheet.convert("RGB").save(HERE / "contact-sheet.png")


def main():
    big = master()
    small = master(small=True)
    write_icons(big, small)
    write_brand()
    print("wrote", HERE / "icon.png", HERE / "icon.icns", HERE / "icon.ico", BRAND)
    if "--preview" in sys.argv:
        preview(big, small)
        print("wrote variant-*.png, default-256.png, contact-sheet.png")


if __name__ == "__main__":
    main()
