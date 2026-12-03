"""
modules/preprocessor.py
-----------------------
Handles image loading from various sources (uploaded file, camera, PDF)
and applies pre-processing pipeline to improve OCR accuracy.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageEnhance


# ---------------------------------------------------------------------------
# Source loading
# ---------------------------------------------------------------------------

def load_image_from_source(source) -> Optional[Image.Image]:
    """
    Accept a Streamlit UploadedFile object (or raw bytes) and return a
    PIL Image.  For multi-page PDFs only the first page is rendered.

    Parameters
    ----------
    source : UploadedFile | bytes | None

    Returns
    -------
    PIL.Image.Image or None if source is invalid.
    """
    if source is None:
        return None

    # Get raw bytes regardless of input type
    if hasattr(source, "read"):
        raw = source.read()
        name = getattr(source, "name", "").lower()
    elif isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
        name = ""
    else:
        return None

    # --- PDF: render only the first page ---
    if name.endswith(".pdf") or raw[:4] == b"%PDF":
        return _pdf_first_page(raw)

    # --- Image formats ---
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        return img
    except Exception:
        return None


def get_pdf_page_count(raw: bytes) -> int:
    """Return total number of pages for a PDF byte payload (0 if not a valid PDF)."""
    if not raw or raw[:4] != b"%PDF":
        return 0
    try:
        import pymupdf

        doc = pymupdf.open(stream=raw, filetype="pdf")
        cnt = len(doc)
        doc.close()
        return cnt
    except Exception:
        return 0


def render_pdf_page(raw: bytes, page_index: int = 0) -> Optional[Image.Image]:
    """Render a specific 0-based page of a PDF as an RGB PIL Image at 2x DPI."""
    if not raw or raw[:4] != b"%PDF":
        return None
    try:
        import pymupdf

        doc = pymupdf.open(stream=raw, filetype="pdf")
        if len(doc) == 0:
            doc.close()
            return None
        idx = max(0, min(int(page_index), len(doc) - 1))
        page = doc.load_page(idx)
        mat = pymupdf.Matrix(2.0, 2.0)
        pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        doc.close()
        return img
    except ImportError:
        try:
            from pdf2image import convert_from_bytes

            p_num = max(1, int(page_index) + 1)
            pages = convert_from_bytes(raw, dpi=200, first_page=p_num, last_page=p_num)
            return pages[0].convert("RGB") if pages else None
        except Exception:
            return None
    except Exception:
        return None


def _pdf_first_page(raw: bytes) -> Optional[Image.Image]:
    """Render the first page of a PDF as a PIL Image using PyMuPDF."""
    return render_pdf_page(raw, page_index=0)


# ---------------------------------------------------------------------------
# Pre-processing pipeline
# ---------------------------------------------------------------------------

PREPROCESS_MODES = {
    "otsu": {
        "label": "Otomatis (CLAHE + Gaussian + Otsu)",
        "short": "CLAHE + Gaussian + Otsu",
        "desc": "Optimal untuk kertas buram, teks pudar, dan pencahayaan tidak merata.",
    },
    "clahe": {
        "label": "Ringan (Grayscale + CLAHE)",
        "short": "Grayscale + CLAHE",
        "desc": "Ramah untuk tinta tipis atau teks perusahaan yang tertimpa stempel basah.",
    },
    "original": {
        "label": "Tanpa Olah (Citra RGB Asli)",
        "short": "Citra RGB Asli",
        "desc": "Cocok untuk hasil scan digital yang sudah bersih atau uji ablasi.",
    },
}


def preprocess_image(pil_img: Image.Image, mode: str = "otsu") -> Image.Image:
    """
    Apply image enhancement optimised for OCR on document scans / photos.

    Modes
    -----
    - ``"otsu"`` (default): Grayscale -> CLAHE -> Gaussian Blur -> Otsu binarisation
    - ``"clahe"``: Grayscale -> CLAHE contrast enhancement (keeps soft strokes / stamps)
    - ``"original"``: Raw RGB image without binarisation or contrast filtering

    Parameters
    ----------
    pil_img : PIL.Image.Image  — original colour image
    mode    : str              — one of ``"otsu"``, ``"clahe"``, ``"original"``

    Returns
    -------
    PIL.Image.Image  — RGB PIL Image compatible with OCR engines
    """
    if pil_img is None:
        raise ValueError("preprocess_image received None.")

    mode_key = (mode or "otsu").strip().lower()
    if mode_key not in PREPROCESS_MODES:
        mode_key = "otsu"

    rgb_img = pil_img.convert("RGB")
    if mode_key == "original":
        return rgb_img.copy()

    # Step 1: Grayscale via numpy / OpenCV
    arr = np.array(rgb_img)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    # Step 2: CLAHE — improve local contrast (good for low-light photos)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)

    if mode_key == "clahe":
        return Image.fromarray(enhanced).convert("RGB")

    # Step 3: Gaussian blur to reduce noise before thresholding
    blurred = cv2.GaussianBlur(enhanced, (3, 3), 0)

    # Step 4: Adaptive (Otsu) binarisation
    _, binary = cv2.threshold(
        blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    # Convert back to PIL RGB for OCR engine compatibility
    result = Image.fromarray(binary).convert("RGB")
    return result


def rotate_image(pil_img: Image.Image, angle_cw: int = 90) -> Image.Image:
    """Rotate image clockwise by *angle_cw* degrees (e.g. 90, 180, 270)."""
    if pil_img is None:
        raise ValueError("rotate_image received None.")
    return pil_img.rotate(-angle_cw, expand=True)


def deskew_image(pil_img: Image.Image, max_angle: float = 15.0) -> tuple[Image.Image, float]:
    """
    Detect and correct small document tilt (within ±*max_angle* degrees)
    using horizontal text-line orientation via OpenCV minAreaRect on dark text pixels.
    Returns (corrected_image, applied_angle_deg).
    """
    if pil_img is None:
        raise ValueError("deskew_image received None.")

    rgb = np.array(pil_img.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Dilate horizontally to connect characters into text lines
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(thresh, kernel, iterations=1)
    coords = cv2.findNonZero(dilated)
    if coords is None or len(coords) < 50:
        return pil_img.copy(), 0.0

    rect = cv2.minAreaRect(coords)
    angle = float(rect[-1])
    if angle < -45.0:
        angle = 90.0 + angle
    elif angle > 45.0:
        angle = angle - 90.0

    # Ignore negligible jitter (< 0.4 deg) or extreme false angles (> max_angle)
    if abs(angle) < 0.4 or abs(angle) > max_angle:
        return pil_img.copy(), 0.0

    h, w = rgb.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        rgb,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )
    return Image.fromarray(rotated).convert("RGB"), round(angle, 2)


def crop_image_margins(
    pil_img: Image.Image,
    left_pct: int = 0,
    right_pct: int = 0,
    top_pct: int = 0,
    bottom_pct: int = 0,
) -> Image.Image:
    """
    Crop percentage margins from each edge of *pil_img*, safely clamping so
    at least 20% of width and height always remain.
    """
    if pil_img is None:
        raise ValueError("crop_image_margins received None.")
    w, h = pil_img.size
    lp = max(0, min(40, int(left_pct)))
    rp = max(0, min(40, int(right_pct)))
    tp = max(0, min(40, int(top_pct)))
    bp = max(0, min(40, int(bottom_pct)))
    if lp + rp >= 80:
        rp = max(0, 79 - lp)
    if tp + bp >= 80:
        bp = max(0, 79 - tp)

    x0 = int(round(w * lp / 100.0))
    x1 = max(x0 + 10, int(round(w * (100 - rp) / 100.0)))
    y0 = int(round(h * tp / 100.0))
    y1 = max(y0 + 10, int(round(h * (100 - bp) / 100.0)))
    return pil_img.crop((x0, y0, x1, y1))


def resize_for_display(pil_img: Image.Image, max_width: int = 800) -> Image.Image:
    """Resize image proportionally for UI preview (does NOT affect OCR input)."""
    w, h = pil_img.size
    if w <= max_width:
        return pil_img
    ratio = max_width / w
    return pil_img.resize((max_width, int(h * ratio)), Image.LANCZOS)
