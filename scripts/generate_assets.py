"""Generate app icons, Windows ICO/MSIX tiles, and optimized UI illustrations for PrintQuote 3D."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"
SOURCE_IMAGES_DIR = REPO_ROOT / "images and icon"

ICON_SOURCE_NAME = "price calculator icon.png"
SECTION_IMAGE_MAP: dict[str, str] = {
    "overhead_pricing.png": "Overhead pricing.png",
    "final_summary.png": "final summasry.png",
    "material_filament.png": "material and filament cost calculator.png",
    "tooling_processing.png": "tooling and prossesing price.png",
}


def render_cube_icon(size: int, with_background: bool = True) -> Image.Image:
    """Fallback procedural isometric 3D print nozzle + cube emblem as an RGBA Image."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if with_background:
        pad = int(size * 0.04)
        radius = int(size * 0.22)
        draw.rounded_rectangle(
            [pad, pad, size - pad, size - pad],
            radius=radius,
            fill=(15, 23, 42, 255),
        )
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

    top = (cx, cy - r)
    upper_right = (cx + r * 0.866, cy - r * 0.5)
    lower_right = (cx + r * 0.866, cy + r * 0.5)
    bottom = (cx, cy + r)
    lower_left = (cx - r * 0.866, cy + r * 0.5)
    upper_left = (cx - r * 0.866, cy - r * 0.5)
    center = (cx, cy)

    draw.polygon([top, upper_right, center, upper_left], fill=(45, 212, 191, 255))
    draw.polygon([upper_left, center, bottom, lower_left], fill=(13, 148, 136, 255))
    draw.polygon([upper_right, lower_right, bottom, center], fill=(15, 118, 110, 255))

    line_w = max(2, int(size * 0.008))
    for frac in (0.33, 0.66):
        ly_l = upper_left[1] + (lower_left[1] - upper_left[1]) * frac
        ly_c = center[1] + (bottom[1] - center[1]) * frac
        draw.line([(upper_left[0], ly_l), (center[0], ly_c)], fill=(204, 251, 241, 140), width=line_w)
        draw.line([(center[0], ly_c), (upper_right[0], ly_l)], fill=(153, 246, 228, 110), width=line_w)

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

    return img


def draw_cube_icon(size: int, output_path: Path, with_background: bool = True) -> None:
    """Draw a clean isometric 3D print nozzle + cube emblem and save as PNG."""
    img = render_cube_icon(size, with_background=with_background)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")


def extract_app_icon(source_path: Path) -> Image.Image:
    """Crop the rounded-square app icon tile from source artwork with clean transparent corners."""
    img = Image.open(source_path).convert("RGBA")
    w, h = img.size

    # Verified 1px-inset rounded-square bounds from the 2048x2048 source master
    x0 = int(round(w * 311 / 2048))
    y0 = int(round(h * 311 / 2048))
    x1 = int(round(w * 1737 / 2048))
    y1 = int(round(h * 1737 / 2048))

    tile = img.crop((x0, y0, x1, y1))
    tw, th = tile.size

    # 2x supersampled anti-aliased rounded-rectangle alpha mask to trim outer backdrop/shadow
    mask_hi = Image.new("L", (tw * 2, th * 2), 0)
    mask_draw = ImageDraw.Draw(mask_hi)
    radius = int(round(min(tw, th) * 2 * 0.225))
    mask_draw.rounded_rectangle(
        [0, 0, tw * 2 - 1, th * 2 - 1],
        radius=radius,
        fill=255,
    )
    mask = mask_hi.resize((tw, th), Image.Resampling.LANCZOS)
    tile.putalpha(mask)
    return tile


def generate_windows_assets(icon_master: Image.Image) -> None:
    """Generate Windows multi-resolution .ico and MSIX visual tile PNG assets."""
    win_dir = ASSETS_DIR / "windows"
    msix_dir = win_dir / "msix"
    win_dir.mkdir(parents=True, exist_ok=True)
    msix_dir.mkdir(parents=True, exist_ok=True)

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    # Save to both assets/icon.ico (auto-picked by Flet + page.window.icon) and assets/windows/icon.ico (Inno Setup)
    icon_master.save(ASSETS_DIR / "icon.ico", format="ICO", sizes=ico_sizes)
    icon_master.save(win_dir / "icon.ico", format="ICO", sizes=ico_sizes)

    # Exact scale-100 MSIX visual assets required by makeappx.exe
    square_targets = {
        "StoreLogo.png": 50,
        "Square44x44Logo.png": 44,
        "Square150x150Logo.png": 150,
    }
    for filename, dim in square_targets.items():
        resized = icon_master.resize((dim, dim), Image.Resampling.LANCZOS)
        resized.save(msix_dir / filename, format="PNG", optimize=True)

    # Wide310x150Logo.png: #0F172A slate background with centered 130x130 app icon
    wide_img = Image.new("RGBA", (310, 150), (15, 23, 42, 255))
    emblem = icon_master.resize((130, 130), Image.Resampling.LANCZOS)
    offset = ((310 - 130) // 2, (150 - 130) // 2)
    wide_img.alpha_composite(emblem, dest=offset)
    wide_img.save(msix_dir / "Wide310x150Logo.png", format="PNG", optimize=True)


def generate_section_illustrations(target_width: int = 960) -> None:
    """Optimize the 4 workflow section illustrations into assets/illustrations/."""
    dest_dir = ASSETS_DIR / "illustrations"
    dest_dir.mkdir(parents=True, exist_ok=True)

    for dest_name, src_name in SECTION_IMAGE_MAP.items():
        src_path = SOURCE_IMAGES_DIR / src_name
        if not src_path.is_file():
            continue
        img = Image.open(src_path).convert("RGB")
        target_height = int(round(img.height * target_width / img.width))
        resized = img.resize((target_width, target_height), Image.Resampling.LANCZOS)
        resized.save(dest_dir / dest_name, format="PNG", optimize=True)


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    icon_source = SOURCE_IMAGES_DIR / ICON_SOURCE_NAME
    if icon_source.is_file():
        icon_master = extract_app_icon(icon_source).resize((1024, 1024), Image.Resampling.LANCZOS)
    else:
        icon_master = render_cube_icon(1024, with_background=True)

    icon_master.save(ASSETS_DIR / "icon.png", format="PNG", optimize=True)
    icon_master.resize((512, 512), Image.Resampling.LANCZOS).save(
        ASSETS_DIR / "splash.png", format="PNG", optimize=True
    )

    generate_windows_assets(icon_master)
    generate_section_illustrations()
    print(f"Generated assets in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
