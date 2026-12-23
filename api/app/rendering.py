"""Turn an uploaded PDF, TIFF, PNG or JPEG into page images."""
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 60_000_000

# Claude resizes anything larger than this, which would shift the box coordinates
# it returns. Pages are stored at a size that fits, so coordinates map directly.
MAX_EDGE = 2576
MAX_TOKENS = 4784


class UnreadableDocument(Exception):
    """The file itself is the problem, so retrying won't help."""


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    return None


def fit_size(width: int, height: int) -> tuple[int, int]:
    def fits(w, h):
        cols, rows = math.ceil(w / 28), math.ceil(h / 28)
        return cols * 28 <= MAX_EDGE and rows * 28 <= MAX_EDGE and cols * rows <= MAX_TOKENS

    if fits(width, height):
        return width, height
    if height > width:
        h, w = fit_size(height, width)
        return w, h
    aspect = width / height
    lo, hi = 1, width
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


def render(original: Path, content_type: str, out_dir: Path, max_pages: int) -> list[dict]:
    """Write page-1.png, page-2.png, ... and return their sizes."""
    too_long = UnreadableDocument(f"This document has more than {max_pages} pages.")
    sizes = []

    def save(image: Image.Image):
        image = ImageOps.exif_transpose(image).convert("RGB")
        size = fit_size(*image.size)
        if size != image.size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        sizes.append({"width": size[0], "height": size[1]})
        image.save(out_dir / f"page-{len(sizes)}.png")

    if content_type == "application/pdf":
        with tempfile.TemporaryDirectory() as tmp:
            try:
                code = subprocess.run([sys.executable, "-m", "app.pdf_pages", str(original), tmp, str(max_pages), "2200"],
                                      capture_output=True, timeout=120).returncode
            except subprocess.TimeoutExpired as e:
                raise UnreadableDocument("This PDF took too long to open.") from e
            if code == 4:
                raise too_long
            if code != 0:
                raise UnreadableDocument("This PDF is damaged or password-protected.")
            for path in sorted(Path(tmp).glob("p-*.png"), key=lambda p: int(p.stem[2:])):
                with Image.open(path) as image:
                    save(image)
    else:
        try:
            with Image.open(original) as image:
                if getattr(image, "n_frames", 1) > max_pages:
                    raise too_long
                for frame in ImageSequence.Iterator(image):
                    save(frame)
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
            raise UnreadableDocument("This image is damaged or too large.") from e
    if not sizes:
        raise UnreadableDocument("This document has no pages.")
    return sizes
