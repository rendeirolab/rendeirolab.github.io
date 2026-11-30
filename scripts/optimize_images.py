# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11"]
# ///
"""Shrink images in assets/img and convert them to WebP.

- PNG/JPEG files are converted to WebP and references to them in the site
  sources (content/, templates/, config.yaml) are updated.
- Images whose long side exceeds MAX_SIDE are downscaled.
- Existing WebP files larger than REENCODE_ABOVE are re-encoded, and the new
  version is kept only if it is smaller.
- EXIF orientation is applied and metadata (incl. GPS) is dropped.

Usage: uv run scripts/optimize_images.py [--dry-run]
"""

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "assets" / "img"
SOURCES = [ROOT / "content", ROOT / "templates", ROOT / "config.yaml"]
MAX_SIDE = 2000
REENCODE_ABOVE = 400_000  # bytes
PHOTO_QUALITY = 82
FIGURE_QUALITY = 90  # for PNGs (figures, screenshots with text)
CONVERT = {".png", ".jpg", ".jpeg"}


def encode(src: Path, dst: Path, quality: int) -> None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
        if max(im.size) > MAX_SIDE:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        im.save(dst, "WEBP", quality=quality, method=6)


def source_files() -> list[Path]:
    files = []
    for s in SOURCES:
        files += [s] if s.is_file() else [p for p in s.rglob("*") if p.is_file()]
    return files


def main(dry_run: bool) -> None:
    renames: dict[str, str] = {}
    before = after = 0
    for f in sorted(IMG_DIR.iterdir()):
        ext = f.suffix.lower()
        if ext not in CONVERT | {".webp"}:
            continue
        size = f.stat().st_size
        with Image.open(f) as im:
            big = max(im.size) > MAX_SIDE
        if ext == ".webp" and size <= REENCODE_ABOVE and not big:
            continue
        quality = FIGURE_QUALITY if ext == ".png" else PHOTO_QUALITY
        out = f.with_suffix(".webp")
        if ext in CONVERT and out.exists():
            print(f"skip {f.name}: {out.name} already exists")
            continue
        tmp = f.with_name(f.stem + ".tmp.webp")
        encode(f, tmp, quality)
        new = tmp.stat().st_size
        if ext == ".webp" and new >= size:
            tmp.unlink()
            continue
        print(f"{f.name}: {size / 1e6:.2f} MB -> {out.name}: {new / 1e6:.2f} MB")
        before += size
        after += new
        if dry_run:
            tmp.unlink()
            continue
        tmp.rename(out)
        if out != f:
            subprocess.run(["git", "rm", "-q", "--cached", "--ignore-unmatch", str(f)], cwd=ROOT, check=True)
            f.unlink()
            renames[f.name] = out.name

    for p in source_files():
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        new_text = text
        for old, new in renames.items():
            new_text = new_text.replace(old, new)
        if new_text != text:
            print(f"updated references in {p.relative_to(ROOT)}")
            if not dry_run:
                p.write_text(new_text)

    print(f"total: {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")


if __name__ == "__main__":
    main(dry_run="--dry-run" in sys.argv)
