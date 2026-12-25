# -*- coding: utf-8 -*-
"""Generate the Windows application icon (green rounded square + white musical notes).

Run from the project root:
    python scripts/generate_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
PNG_PATH = ASSETS / "app_icon.png"
ICO_PATH = ASSETS / "app_icon.ico"
BASE = 1024


def rounded_mask(size: int, box: tuple[int, int, int, int], radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def lerp_color(start: tuple[int, int, int], end: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(round(start[i] + (end[i] - start[i]) * t) for i in range(3))


def rotated_ellipse(
    draw: ImageDraw.ImageDraw,
    center: tuple[int, int],
    rx: int,
    ry: int,
    angle: float,
    fill: tuple[int, int, int, int],
) -> None:
    pad = max(rx, ry) * 2
    tile = Image.new("RGBA", (pad * 2, pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(tile).ellipse(
        (pad - rx, pad - ry, pad + rx, pad + ry),
        fill=fill,
    )
    tile = tile.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)
    draw._image.alpha_composite(tile, (center[0] - pad, center[1] - pad))


def draw_icon() -> Image.Image:
    canvas = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))

    # Soft drop shadow behind the rounded square.
    shadow = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((84, 100, 940, 964), radius=214, fill=(0, 72, 46, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(30))
    canvas.alpha_composite(shadow)

    # Rounded square with a fresh green vertical gradient.
    box = (74, 66, 950, 942)
    radius = 212
    mask = rounded_mask(BASE, box, radius)
    gradient = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    grad_draw = ImageDraw.Draw(gradient)
    top = (24, 208, 142)
    bottom = (0, 151, 94)
    x0, y0, x1, y1 = box
    for y in range(y0, y1 + 1):
        color = lerp_color(top, bottom, (y - y0) / max(1, y1 - y0))
        grad_draw.line([(x0, y), (x1, y)], fill=color + (255,))
    canvas.paste(gradient, (0, 0), mask)

    # Subtle glossy highlight clipped to the rounded square.
    gloss = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    gloss_draw = ImageDraw.Draw(gloss)
    gloss_draw.ellipse((-260, -430, 1220, 350), fill=(255, 255, 255, 40))
    gloss = gloss.filter(ImageFilter.GaussianBlur(18))
    gloss_clip = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    gloss_clip.paste(gloss, (0, 0), mask)
    canvas.alpha_composite(gloss_clip)

    # Thin light rim for definition at small sizes.
    rim = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    rim_draw = ImageDraw.Draw(rim)
    rim_draw.rounded_rectangle((80, 72, 944, 936), radius=206, outline=(255, 255, 255, 68), width=10)
    canvas.alpha_composite(rim)

    # White beamed musical notes (the "🎶" motif), drawn on its own layer.
    notes = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    note_draw = ImageDraw.Draw(notes)
    white = (255, 255, 255, 255)

    # Stems.
    note_draw.rounded_rectangle((436, 360, 482, 708), radius=23, fill=white)
    note_draw.rounded_rectangle((724, 300, 770, 652), radius=23, fill=white)
    # Beam connecting both stems, tilted slightly upward to the right.
    note_draw.polygon([(434, 356), (770, 296), (770, 392), (434, 452)], fill=white)
    # Note heads, rotated for a natural music-note look.
    rotated_ellipse(note_draw, (352, 706), 88, 62, 20, white)
    rotated_ellipse(note_draw, (640, 648), 88, 62, 20, white)

    # Keep note heads clean above the stems.
    note_mask = notes.getchannel("A")

    note_shadow = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    note_shadow.paste((0, 74, 48, 88), (0, 0), note_mask)
    note_shadow = note_shadow.filter(ImageFilter.GaussianBlur(14))
    shifted_shadow = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    shifted_shadow.alpha_composite(note_shadow, (0, 18))
    canvas.alpha_composite(shifted_shadow)
    canvas.alpha_composite(notes)

    # Small sparkle accent to make the icon feel lively.
    sparkle = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    sparkle_draw = ImageDraw.Draw(sparkle)
    sparkle_draw.polygon(
        [(806, 150), (826, 206), (882, 226), (826, 246), (806, 302), (786, 246), (730, 226), (786, 206)],
        fill=(255, 255, 255, 214),
    )
    canvas.alpha_composite(sparkle)

    return canvas


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = draw_icon()
    icon.save(PNG_PATH)
    icon.save(
        ICO_PATH,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Saved {PNG_PATH} and {ICO_PATH}")


if __name__ == "__main__":
    main()