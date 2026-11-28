"""Generate the Windows icons used by the desktop shortcuts.

Two icons are produced in ``assets/``:

* ``jarvis.ico`` — the project logo, in every size Windows asks for,
* ``jarvis-stop.ico`` — a red power button, for the shortcut that stops
  everything.

The script needs Pillow, which is not a runtime dependency of OpenJarvis:

    uv run --with pillow python scripts/make-icons.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SOURCE = ASSETS / "OpenJarvis_Circular_Logo.png"

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

# The power button of the "stop" shortcut.
STOP_RING = (15, 23, 42, 255)
STOP_BORDER = (30, 41, 59, 255)
STOP_GLYPH = (239, 68, 68, 255)


def build_logo() -> Image.Image:
    """Return the logo, cropped to a square."""
    image = Image.open(SOURCE).convert("RGBA")
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side))


def build_stop(size: int = 1024) -> Image.Image:
    """Draw the power button of the stop shortcut."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    margin = int(size * 0.045)
    draw.ellipse(
        (margin, margin, size - margin, size - margin),
        fill=STOP_RING,
        outline=STOP_BORDER,
        width=max(2, size // 64),
    )

    # The broken ring of the power symbol.
    center = size / 2
    radius = size * 0.26
    stroke = max(4, int(size * 0.075))
    gap = math.radians(50)
    draw.arc(
        (center - radius, center - radius, center + radius, center + radius),
        start=-90 + math.degrees(gap) / 2,
        end=-90 + 360 - math.degrees(gap) / 2,
        fill=STOP_GLYPH,
        width=stroke,
    )

    # The vertical bar of the power symbol.
    bar_width = stroke
    bar_top = center - radius * 0.92
    bar_bottom = center - radius * 0.12
    draw.rounded_rectangle(
        (
            center - bar_width / 2,
            bar_top,
            center + bar_width / 2,
            bar_bottom,
        ),
        radius=bar_width / 2,
        fill=STOP_GLYPH,
    )
    return image


def main() -> int:
    if not SOURCE.exists():
        raise SystemExit(f"logo introuvable : {SOURCE}")

    logo = build_logo()
    jarvis = ASSETS / "jarvis.ico"
    logo.save(jarvis, format="ICO", sizes=SIZES)
    print(f"{jarvis} ({jarvis.stat().st_size} octets)")

    stop = build_stop()
    stop_icon = ASSETS / "jarvis-stop.ico"
    stop.save(stop_icon, format="ICO", sizes=SIZES)
    print(f"{stop_icon} ({stop_icon.stat().st_size} octets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
