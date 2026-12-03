"""Draw the app icon and README banner with Pillow. Run from the repo root:

    .venv\\Scripts\\python tools\\make_assets.py

Writes assets/icon.png, assets/icon-32.png, assets/icon.ico and docs/banner.png.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
BG_TOP, BG_BOTTOM = (34, 38, 48), (16, 18, 23)
AMBER = (232, 163, 61)
INK = (18, 20, 25)
S = 1024  # draw large, then scale down for smooth edges


def gradient(size, top, bottom):
    w, h = size
    img = Image.new("RGB", size, top)
    px = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(h - 1, 1)
        px.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img


def shield(cx, cy, w, h):
    """Points of a simple shield: flat top, straight sides, curved to a point."""
    pts = [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy)]
    steps = 24
    for i in range(1, steps + 1):  # right curve down to the tip
        t = i / steps
        pts.append((cx + w / 2 * (1 - t ** 1.8), cy + h / 2 * t))
    for i in range(steps - 1, -1, -1):  # left curve back up
        t = i / steps
        pts.append((cx - w / 2 * (1 - t ** 1.8), cy + h / 2 * t))
    return pts


def icon(size: int) -> Image.Image:
    img = gradient((S, S), BG_TOP, BG_BOTTOM).convert("RGBA")
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255)
    img.putalpha(mask)
    d = ImageDraw.Draw(img)
    cx, cy = S / 2, S * 0.5
    d.polygon(shield(cx, cy, S * 0.58, S * 0.66), fill=AMBER)
    d.polygon(shield(cx, cy + S * 0.006, S * 0.47, S * 0.55), fill=INK)
    # three stacked "pak" layers inside the shield
    bar_w, bar_h, gap = S * 0.27, S * 0.055, S * 0.085
    top = cy - S * 0.15
    for i, strength in enumerate((1.0, 0.72, 0.48)):
        y = top + i * gap
        w = bar_w * (1 - i * 0.16)
        fill = tuple(int(i_ + (a - i_) * strength) for a, i_ in zip(AMBER, INK))  # solid, no transparency
        d.rounded_rectangle([cx - w / 2, y, cx + w / 2, y + bar_h], radius=bar_h / 2, fill=fill)
    return img.resize((size, size), Image.LANCZOS)


def banner() -> Image.Image:
    w, h = 1280, 400
    img = gradient((w, h), (26, 29, 37), (14, 16, 20)).convert("RGBA")
    ic = icon(220)
    img.alpha_composite(ic, (110, (h - 220) // 2))
    d = ImageDraw.Draw(img)
    fonts = Path("C:/Windows/Fonts")
    title = ImageFont.truetype(str(fonts / "segoeuib.ttf"), 64)
    sub = ImageFont.truetype(str(fonts / "segoeui.ttf"), 30)
    d.text((380, 120), "Simple Deadlock", font=title, fill=(231, 233, 238))
    d.text((380, 192), "Mod Manager", font=title, fill=AMBER)
    d.text((382, 286), "Small, local and easy to audit.", font=sub, fill=(140, 147, 161))
    return img


def main() -> None:
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "docs").mkdir(exist_ok=True)
    big = icon(256)
    big.save(ROOT / "assets" / "icon.png")
    icon(32).save(ROOT / "assets" / "icon-32.png")
    big.save(ROOT / "assets" / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    banner().convert("RGB").save(ROOT / "docs" / "banner.png", optimize=True)
    print("wrote assets/icon.png, assets/icon-32.png, assets/icon.ico, docs/banner.png")


if __name__ == "__main__":
    main()
