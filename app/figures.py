"""Charts and images in PDFs, described by a local vision model so they become searchable.

Text extraction (pypdf/OCR) sees only text; a bar chart's values live in pixels or vector
paths. During processing, each page is checked for
  - embedded images (photos, scanned charts), and
  - clusters of vector drawings (charts drawn with lines and shapes, very common in reports).
Each figure is rendered and sent to an Ollama vision model, and its description is added to
that page's text as "[Figure N on page P] ...", so search, the reranker and citations
treat it like any other passage.

Runs only in the background worker. The vision model is large (qwen2.5vl:3b is about 3 GB), so
it is asked to unload soon after use (VISION_KEEP_ALIVE) to give memory back to chat.
"""

import base64
import os

import pymupdf
import requests

VISION_ENABLED = os.getenv("VISION_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
VISION_MODEL = os.getenv("VISION_MODEL", "qwen2.5vl:3b")
VISION_KEEP_ALIVE = os.getenv("VISION_KEEP_ALIVE", "2m")
MAX_FIGURES = int(os.getenv("MAX_FIGURES_PER_DOCUMENT", "12"))
MIN_IMAGE_SIDE = 120            # pixels: smaller images are icons or bullets
MIN_FIGURE_AREA_RATIO = 0.04    # fraction of the page: smaller drawings are rules and borders
MIN_PATHS_FOR_CHART = 12        # a chart has axes, ticks and bars; a box or underline has a few
RENDER_ZOOM = 2.0
DECORATIVE = "DECORATIVE"

PROMPT = """You are reading one figure cut from a page of a PDF document.
- If it is a chart, graph or table: give its title, what the axes or columns show, every labelled value you can read, and the main trend.
- If it is a diagram, screenshot or photo: describe what it shows and transcribe any visible text.
- If it is decorative (a logo, divider, border or background), reply with exactly: DECORATIVE
Be factual and concise. Never guess a value you cannot read."""


def _png(pixmap: pymupdf.Pixmap) -> bytes:
    if pixmap.n - pixmap.alpha >= 4:  # CMYK and similar
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    if pixmap.alpha:
        pixmap = pymupdf.Pixmap(pixmap, 0)
    return pixmap.tobytes("png")


def find_figures(pdf: pymupdf.Document, max_figures: int = MAX_FIGURES) -> list[tuple[int, bytes]]:
    """Return (page_number, png_bytes) for each figure worth describing, in reading order."""
    figures: list[tuple[int, bytes]] = []
    seen_xrefs: set[int] = set()
    for page in pdf:
        page_area = abs(page.rect)
        claimed: list[pymupdf.Rect] = []
        for info in page.get_images(full=True):
            xref = info[0]
            if xref in seen_xrefs:  # the same logo repeated on every page
                continue
            seen_xrefs.add(xref)
            rects = page.get_image_rects(xref)
            if not rects:
                continue
            pixmap = pymupdf.Pixmap(pdf, xref)
            if min(pixmap.width, pixmap.height) < MIN_IMAGE_SIDE:
                continue
            claimed.extend(rects)
            figures.append((page.number + 1, _png(pixmap)))
            if len(figures) >= max_figures:
                return figures
        try:
            clusters = page.cluster_drawings()
        except Exception:
            clusters = []
        for rect in clusters:
            if abs(rect) / page_area < MIN_FIGURE_AREA_RATIO:
                continue
            if any(rect.intersects(other) for other in claimed):
                continue
            # One drawing can hold many shapes (a whole chart drawn in one go), so count its items.
            shapes = sum(len(d.get("items", [])) for d in page.get_drawings()
                         if pymupdf.Rect(d["rect"]).intersects(rect))
            if shapes < MIN_PATHS_FOR_CHART:
                continue
            clip = rect + (-12, -12, 12, 12)  # keep titles and axis labels next to the shapes
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM), clip=clip & page.rect)
            claimed.append(rect)
            figures.append((page.number + 1, pixmap.tobytes("png")))
            if len(figures) >= max_figures:
                return figures
    return figures


def describe_figure(png: bytes, ollama_url: str) -> str | None:
    """One vision call. Returns None for decorative images or on failure (processing continues)."""
    try:
        response = requests.post(
            f"{ollama_url}/api/chat",
            json={
                "model": VISION_MODEL,
                "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(png).decode()]}],
                "stream": False,
                "keep_alive": VISION_KEEP_ALIVE,
                "options": {"temperature": 0},
            },
            timeout=(5, 600),
        )
        response.raise_for_status()
        text = response.json().get("message", {}).get("content", "").strip()
    except (requests.RequestException, ValueError) as exc:
        print(f"Figure description failed ({VISION_MODEL}): {type(exc).__name__}: {exc}")
        return None
    if not text or text.upper().startswith(DECORATIVE):
        return None
    return " ".join(text.split())


def figure_texts(pdf_bytes: bytes, page_count: int, ollama_url: str) -> list[str]:
    """Per-page text to append: one "[Figure N on page P] ..." line per described figure."""
    extra = [""] * page_count
    if not VISION_ENABLED:
        return extra
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        figures = find_figures(pdf)
    if figures:
        print(f"Describing {len(figures)} figure(s) with {VISION_MODEL}")
    for number, (page, png) in enumerate(figures, start=1):
        description = describe_figure(png, ollama_url)
        if description and 1 <= page <= page_count:
            extra[page - 1] += f"\n[Figure {number} on page {page}] {description}"
    return extra
