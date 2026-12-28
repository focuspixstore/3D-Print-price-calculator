"""Generate crisp Material-styled app icon and splash assets for PrintQuote 3D."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def draw_cube_icon(size: int, output_path: Path, with_background: bool = True) -> None:
    """Draw a clean isometric 3D print nozzle + cube emblem."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if with_background:
        # Deep slate rounded square background
        pad = int(size * 0.04)
        radius = int(size * 0.22)
        draw.rounded_rectangle(
            [pad, pad, size - pad, size - pad],
            radius=radius,
            fill=(15, 23, 42, 255),
        )
        # Subtle outer teal accent ring
        stroke = max(4, int(size * 0.016))
        draw.rounded_rectangle(
            [pad + stroke, pad + stroke, size - pad - stroke, size - pad - stroke],
            radius=max(1, radius - stroke),
            outline=(20, 184, 166, 180),
            width=stroke,
        )

    cx = size * 0.50
    cy = size * 0.56
    r = size * 0.27

    # Isometric hexagon vertices for the printed 3D cube
    top = (cx, cy - r)
    upper_right = (cx + r * 0.866, cy - r * 0.5)
    lower_right = (cx + r * 0.866, cy + r * 0.5)
    bottom = (cx, cy + r)
    lower_left = (cx - r * 0.866, cy + r * 0.5)
    upper_left = (cx - r * 0.866, cy - r * 0.5)
    center = (cx, cy)

    # Top face (bright teal)
    draw.polygon([top, upper_right, center, upper_left], fill=(45, 212, 191, 255))
    # Left face (medium teal)
    draw.polygon([upper_left, center, bottom, lower_left], fill=(13, 148, 136, 255))
    # Right face (deep cyan-teal)
    draw.polygon([upper_right, lower_right, bottom, center], fill=(15, 118, 110, 255))

    # Layer lines across cube faces for 3D printing aesthetic
    line_w = max(2, int(size * 0.008))
    for frac in (0.33, 0.66):
        ly_l = upper_left[1] + (lower_left[1] - upper_left[1]) * frac
        ly_c = center[1] + (bottom[1] - center[1]) * frac
        draw.line([(upper_left[0], ly_l), (center[0], ly_c)], fill=(204, 251, 241, 140), width=line_w)
        draw.line([(center[0], ly_c), (upper_right[0], ly_l)], fill=(153, 246, 228, 110), width=line_w)

    # Stylized extruder nozzle above cube
    nozzle_top_y = size * 0.14
    nozzle_mid_y = size * 0.24
    nozzle_tip_y = size * 0.30
    half_w = size * 0.09
    tip_w = size * 0.022
    draw.rectangle(
        [cx - half_w, nozzle_top_y, cx + half_w, nozzle_mid_y],
        fill=(245, 158, 11, 255),
    )
    draw.polygon(
        [
            (cx - half_w, nozzle_mid_y),
            (cx + half_w, nozzle_mid_y),
            (cx + tip_w, nozzle_tip_y),
            (cx - tip_w, nozzle_tip_y),
        ],
        fill=(217, 119, 6, 255),
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")


def main() -> None:
    draw_cube_icon(1024, ASSETS_DIR / "icon.png", with_background=True)
    draw_cube_icon(512, ASSETS_DIR / "splash.png", with_background=False)
    print(f"Generated assets in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
