"""Regenerate the NEXUS Remote PWA icons (remote/static/icons). Pillow only."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[2] / "remote" / "static" / "icons"


def icon(size: int, maskable: bool = False) -> Image.Image:
    s = size * 4
    img = Image.new("RGB", (s, s), (5, 7, 12))
    glow = Image.new("RGB", (s, s), (0, 0, 0))
    d, g = ImageDraw.Draw(img), ImageDraw.Draw(glow)
    c = s / 2
    scale = 0.72 if maskable else 1.0
    for k, (r, w) in enumerate(((0.40, 0.022), (0.32, 0.016), (0.25, 0.012))):
        rr = r * s * scale
        col = (80, 234, 255) if k == 0 else (60, 148, 174)
        d.ellipse((c - rr, c - rr, c + rr, c + rr), outline=col, width=int(w * s))
        g.ellipse((c - rr, c - rr, c + rr, c + rr), outline=(80, 234, 255), width=int(w * s * 3))
    core = 0.11 * s * scale
    g.ellipse((c - core * 2, c - core * 2, c + core * 2, c + core * 2), fill=(40, 160, 190))
    d.ellipse((c - core, c - core, c + core, c + core), fill=(210, 252, 255))
    glow = glow.filter(ImageFilter.GaussianBlur(s * 0.03))
    img = Image.blend(img, Image.composite(glow, img, glow.convert("L")), 0.55)
    d = ImageDraw.Draw(img)
    d.ellipse((c - core, c - core, c + core, c + core), fill=(225, 253, 255))
    return img.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon(192).save(OUT / "icon-192.png", optimize=True)
    icon(512).save(OUT / "icon-512.png", optimize=True)
    icon(512, maskable=True).save(OUT / "maskable-512.png", optimize=True)
    print("icons written to", OUT)
