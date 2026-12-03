"""
modules/ocr_engine.py
---------------------
Wraps PaddleOCR (primary, supports v2 & v3/PaddleX APIs) and EasyOCR (fallback)
behind a unified interface.
Model loading is cached with @st.cache_resource so it only happens once.
"""

from __future__ import annotations

import importlib.util
import inspect

import numpy as np
import streamlit as st
from PIL import Image


def peek_available_ocr_engine() -> str:
    """Return expected OCR engine label without loading model weights."""
    if importlib.util.find_spec("paddleocr") is not None and importlib.util.find_spec("paddlepaddle" if False else "paddle") is not None:
        return "PaddleOCR"
    if importlib.util.find_spec("easyocr") is not None:
        return "EasyOCR (Fallback)"
    return "Tidak Tersedia"


# ---------------------------------------------------------------------------
# Engine loader — cached so model is loaded only once per session
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner="Memuat model OCR (hanya sekali)...")
def get_ocr_engine() -> dict:
    """
    Try to load PaddleOCR; fall back to EasyOCR if unavailable.

    Returns a dict:
        {"engine": "paddle"|"easyocr", "label": str, "api": "v2"|"v3"|"easy", "model": <model_object>}
    """
    paddle_err: Exception | None = None

    # --- Attempt 1: PaddleOCR ---
    try:
        from paddleocr import PaddleOCR

        sig_params = inspect.signature(PaddleOCR.__init__).parameters
        if "device" in sig_params or "use_textline_orientation" in sig_params:
            # PaddleOCR 3.x (PaddleX backend)
            kwargs: dict = {"lang": "en", "device": "cpu"}
            if "use_textline_orientation" in sig_params:
                kwargs["use_textline_orientation"] = True
            model = None
            if "ocr_version" in sig_params:
                for ver in ("PP-OCRv6", "PP-OCRv5", None):
                    try:
                        try_kw = dict(kwargs)
                        if ver is not None:
                            try_kw["ocr_version"] = ver
                        model = PaddleOCR(**try_kw)
                        label = f"PaddleOCR ({ver})" if ver else "PaddleOCR"
                        return {"engine": "paddle", "label": label, "api": "v3", "model": model}
                    except Exception as ver_err:
                        paddle_err = ver_err
                        continue
            if model is None:
                model = PaddleOCR(**kwargs)
                return {"engine": "paddle", "label": "PaddleOCR", "api": "v3", "model": model}
        else:
            # PaddleOCR 2.x legacy API
            model = PaddleOCR(
                use_angle_cls=True,
                lang="en",
                use_gpu=False,
                show_log=False,
            )
            return {"engine": "paddle", "label": "PaddleOCR", "api": "v2", "model": model}
    except Exception as err:
        paddle_err = err
        st.warning(
            f"PaddleOCR tidak dapat dimuat ({paddle_err}). "
            "Mencoba EasyOCR sebagai fallback..."
        )

    # --- Attempt 2: EasyOCR ---
    try:
        import easyocr

        model = easyocr.Reader(["id", "en"], gpu=False, verbose=False)
        return {"engine": "easyocr", "label": "EasyOCR (Fallback)", "api": "easy", "model": model}
    except Exception as easy_err:
        raise RuntimeError(
            f"Tidak ada OCR engine yang berhasil dimuat.\n"
            f"  PaddleOCR error: {paddle_err}\n"
            f"  EasyOCR error:   {easy_err}"
        )


# ---------------------------------------------------------------------------
# Unified OCR runner
# ---------------------------------------------------------------------------

def run_ocr(pil_img: Image.Image) -> str:
    """
    Run OCR on a PIL Image and return all detected text as a single string.
    """
    engine_info = get_ocr_engine()
    engine = engine_info["engine"]
    api    = engine_info.get("api", "v2")
    model  = engine_info["model"]

    img_arr = np.array(pil_img.convert("RGB"))

    if engine == "paddle":
        return _run_paddle(model, img_arr, api=api)
    return _run_easyocr(model, img_arr)


def _run_paddle(model, img_arr: np.ndarray, api: str = "v2") -> str:
    """Extract text using PaddleOCR (supports v3 predict() and v2 ocr())."""
    lines: list[str] = []

    if api == "v3" and hasattr(model, "predict"):
        result = model.predict(img_arr)
        if result is None:
            return ""
        for res in result:
            rec_texts  = res.get("rec_texts", []) if isinstance(res, dict) else getattr(res, "rec_texts", [])
            rec_scores = res.get("rec_scores", []) if isinstance(res, dict) else getattr(res, "rec_scores", [])
            if rec_texts:
                for idx, txt in enumerate(rec_texts):
                    conf = rec_scores[idx] if idx < len(rec_scores) else 1.0
                    if conf > 0.3 and str(txt).strip():
                        lines.append(str(txt).strip())
        return "\n".join(lines)

    # v2 fallback
    result = model.ocr(img_arr, cls=True)
    if result is None:
        return ""
    for page in result:
        if page is None:
            continue
        for item in page:
            try:
                text, conf = item[1]
                if conf > 0.3:
                    lines.append(text.strip())
            except (IndexError, TypeError):
                continue
    return "\n".join(lines)


def _run_easyocr(model, img_arr: np.ndarray) -> str:
    """Extract text using EasyOCR."""
    result = model.readtext(img_arr, detail=1)
    lines: list[str] = []

    for (_bbox, text, conf) in result:
        if conf > 0.3:
            lines.append(text.strip())

    return "\n".join(lines)
