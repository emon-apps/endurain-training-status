#!/usr/bin/env python3
"""Regenerate the launcher icon and splash image from the Endurain logo.

Usage: scripts/make-icons.py /path/to/endurain/logo/brand_logo_light_theme.png

The logo is a white "E" on a green square. It is only resized and re-centred
here: the green becomes the adaptive icon background, the white shape becomes
the foreground (and, unchanged, the themed-icon layer). Needs Pillow.
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

GREEN = (0x1D, 0x9E, 0x75)
RES = Path(__file__).resolve().parent.parent / "android/app/src/main/res"
DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def letter_mask(logo: Image.Image) -> Image.Image:
    """Alpha of the white shape: 0 on the green, 255 on the white."""
    red = logo.convert("RGB").split()[0]
    lo = GREEN[0]
    return red.point(lambda v: max(0, min(255, round((v - lo) * 255 / (255 - lo)))))


def white_shape(mask: Image.Image, canvas: int, frame: int) -> Image.Image:
    """White shape on a transparent square canvas, logo frame scaled to `frame` px."""
    m = mask.resize((frame, frame), Image.LANCZOS)
    alpha = Image.new("L", (canvas, canvas), 0)
    alpha.paste(m, ((canvas - frame) // 2, (canvas - frame) // 2))
    out = Image.new("RGBA", (canvas, canvas), (255, 255, 255, 0))
    out.putalpha(alpha)
    return out


def legacy_icon(mask: Image.Image, size: int, round_: bool) -> Image.Image:
    """Pre-Android 8 icon: the logo on a rounded square or a disc."""
    big = size * 4
    shape = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(shape)
    if round_:
        draw.ellipse((0, 0, big - 1, big - 1), fill=255)
        frame = round(size * 0.70)
    else:
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * 0.18, fill=255)
        frame = size
    shape = shape.resize((size, size), Image.LANCZOS)
    icon = Image.new("RGBA", (size, size), GREEN + (255,))
    letter = white_shape(mask, size, frame)
    icon.alpha_composite(letter)
    icon.putalpha(ImageChops.multiply(icon.split()[3], shape))
    return icon


def save(img: Image.Image, rel: str) -> None:
    path = RES / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)
    print(path.relative_to(RES.parents[4]), img.size)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    mask = letter_mask(Image.open(sys.argv[1]))
    for name, scale in DENSITIES.items():
        # adaptive layers are 108dp, of which the middle 66dp is always visible
        canvas = round(108 * scale)
        save(white_shape(mask, canvas, round(66 * scale)), f"mipmap-{name}/ic_launcher_foreground.png")
        save(legacy_icon(mask, round(48 * scale), False), f"mipmap-{name}/ic_launcher.png")
        save(legacy_icon(mask, round(48 * scale), True), f"mipmap-{name}/ic_launcher_round.png")
    # splash: 288dp canvas, shape inside the middle two thirds
    save(white_shape(mask, 864, 528), "drawable-xxhdpi/splash.png")


if __name__ == "__main__":
    main()
