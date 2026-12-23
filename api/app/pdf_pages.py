"""Convert a PDF to page images. Runs as its own process, so a hostile file can only crash or stall this one.

    python -m app.pdf_pages INPUT OUT_DIR MAX_PAGES LONG_EDGE

Exit codes: 0 done, 3 unreadable, 4 too many pages.
"""
import sys

import pypdfium2


def main(path: str, out_dir: str, max_pages: int, long_edge: int) -> int:
    try:
        pdf = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError:
        return 3
    if len(pdf) > max_pages:
        return 4
    for i, page in enumerate(pdf, 1):
        page.render(scale=long_edge / max(page.get_size())).to_pil().save(f"{out_dir}/p-{i}.png")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
