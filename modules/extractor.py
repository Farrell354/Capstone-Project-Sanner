"""
modules/extractor.py
--------------------
Entity extraction from OCR text.

Primary  : Ollama (qwen2.5:3b) — local LLM, returns strict JSON.
Fallback : Regex-based heuristics — used when Ollama is offline/unavailable.

Output schema (always a dict):
    {
        "uraian_informasi": str,
        "alamat": str,
        "tahun": str          # 4-digit year string or "-"
    }
"""

from __future__ import annotations

import json
import re
from typing import Optional


# ---------------------------------------------------------------------------
# Multi-Document Type Templates (SIUP, NIB/OSS, TDP/Akta, SK/Umum)
# ---------------------------------------------------------------------------

DOCUMENT_TYPES = {
    "SIUP": {
        "label": "SIUP (Izin Usaha Perdagangan)",
        "focus": "Surat Izin Usaha Perdagangan (SIUP): ekstrak nama perusahaan (PT/CV/UD/PD), alamat usaha lengkap, dan tahun terbit.",
    },
    "NIB": {
        "label": "NIB / OSS (Nomor Induk Berusaha)",
        "focus": "Dokumen NIB / OSS: ekstrak nama pelaku usaha/perusahaan (sertakan nomor NIB singkat bila ada), alamat usaha/domisili, dan tahun terbit.",
    },
    "TDP_AKTA": {
        "label": "TDP / Akta Perusahaan",
        "focus": "Tanda Daftar Perusahaan (TDP) atau Akta Pendirian: ekstrak nama badan usaha/perusahaan dan jenis akta, alamat kedudukan, serta tahun.",
    },
    "SK_UMUM": {
        "label": "Surat Keputusan / Dokumen Umum",
        "focus": "Surat Keputusan, Surat Dinas, atau Dokumen Internal: ekstrak nama instansi/pihak terkait beserta perihal singkat, alamat instansi/lokasi, dan tahun surat.",
    },
}


def _build_system_prompt(doc_type: str = "SIUP") -> str:
    cfg = DOCUMENT_TYPES.get(doc_type, DOCUMENT_TYPES["SIUP"])
    return (
        "Kamu adalah asisten pengindeks arsip profesional.\n"
        f"Jenis dokumen saat ini: {cfg['label']}.\n"
        f"Fokus ekstraksi: {cfg['focus']}\n\n"
        "Aturan Ekstraksi:\n"
        '- "uraian_informasi": Ambil nama instansi/perusahaan (PT, CV, UD, Dinas, dll) dan perihal/identitas singkat bila relevan.\n'
        '- "alamat": Ambil alamat lengkap (nama jalan, nomor, gedung, kelurahan, kecamatan, kabupaten/kota).\n'
        '- "tahun": Ambil 4 digit tahun dokumen (antara tahun 1970 - 2026). Jika tidak ditemukan, isi "-".\n\n'
        "Format Output HANYA JSON VALID:\n"
        '{\n  "uraian_informasi": "string",\n  "alamat": "string",\n  "tahun": "string"\n}'
    )


_OLLAMA_MODEL = "qwen2.5:3b"

_EMPTY_RESULT: dict = {
    "uraian_informasi": "",
    "alamat": "",
    "tahun": "-",
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_entities(ocr_text: str, doc_type: str = "SIUP") -> tuple[dict, str]:
    """
    Extract structured entities from OCR text, tailored to *doc_type*.

    Returns
    -------
    (result_dict, method_used)
        result_dict : {"uraian_informasi", "alamat", "tahun"}
        method_used : "ollama" | "regex" | "empty"
    """
    if not ocr_text or not ocr_text.strip():
        return _EMPTY_RESULT.copy(), "empty"

    dtype = doc_type if doc_type in DOCUMENT_TYPES else "SIUP"

    # Try Ollama first
    ollama_result = _try_ollama(ocr_text, doc_type=dtype)
    if ollama_result is not None:
        return ollama_result, "ollama"

    # Fallback to regex
    regex_result = _regex_fallback(ocr_text, doc_type=dtype)
    return regex_result, "regex"


# ---------------------------------------------------------------------------
# Ollama (LLM) extraction
# ---------------------------------------------------------------------------

def _try_ollama(ocr_text: str, doc_type: str = "SIUP") -> Optional[dict]:
    """
    Call Ollama with the extraction system prompt tailored to *doc_type*.
    Returns parsed dict on success, None on any failure.
    """
    try:
        import ollama as _ollama  # type: ignore

        user_prompt = (
            f"Berikut adalah teks OCR dari dokumen bertipe {DOCUMENT_TYPES.get(doc_type, DOCUMENT_TYPES['SIUP'])['label']}.\n"
            "Ekstrak informasi sesuai instruksi dan kembalikan HANYA JSON valid.\n\n"
            f"TEKS OCR:\n{ocr_text[:3000]}"
        )

        response = _ollama.chat(
            model=_OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": _build_system_prompt(doc_type)},
                {"role": "user",   "content": user_prompt},
            ],
            format="json",          # enforce JSON output mode
            options={"temperature": 0.0, "num_predict": 512},
        )

        raw_content: str = response["message"]["content"]
        return _parse_json_robust(raw_content)

    except Exception:
        # Ollama not running, model not found, network issue, etc.
        return None


def _parse_json_robust(raw: str) -> Optional[dict]:
    """
    Parse LLM output into a dict, handling common formatting issues:
    - Markdown code fences (```json ... ```)
    - Leading/trailing whitespace
    - Partial / malformed JSON → fallback to regex field extraction
    """
    if not raw:
        return None

    # Strip markdown code fences
    cleaned = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE).strip()
    # Remove trailing fence if present
    cleaned = cleaned.replace("```", "").strip()

    # Attempt standard JSON parse
    try:
        data = json.loads(cleaned)
        return _normalise(data)
    except json.JSONDecodeError:
        pass

    # Attempt to locate JSON object inside the string
    match = re.search(r"\{.*?\}", cleaned, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group())
            return _normalise(data)
        except json.JSONDecodeError:
            pass

    # Try key-by-key regex extraction from the raw LLM text
    result = {}
    for key in ("uraian_informasi", "alamat", "tahun"):
        pattern = rf'"{key}"\s*:\s*"([^"]*)"'
        m = re.search(pattern, raw, re.IGNORECASE)
        result[key] = m.group(1).strip() if m else ""

    if any(result.values()):
        return _normalise(result)

    return None


def _normalise(data: dict) -> dict:
    """Ensure all required keys exist and are strings."""
    keys = ("uraian_informasi", "alamat", "tahun")
    result = {}
    for k in keys:
        val = data.get(k, "") or ""
        result[k] = str(val).strip()

    # Validate tahun: must be 4-digit between 1970–2026
    tahun = result.get("tahun", "")
    if not re.fullmatch(r"(19[7-9]\d|20[0-2]\d)", tahun):
        # Try to find a valid year within the value string
        m = re.search(r"(19[7-9]\d|20[0-2]\d)", tahun)
        result["tahun"] = m.group(1) if m else "-"

    return result


# ---------------------------------------------------------------------------
# Regex fallback
# ---------------------------------------------------------------------------

def _regex_fallback(ocr_text: str, doc_type: str = "SIUP") -> dict:
    """
    Heuristic regex extraction when Ollama is unavailable, with light
    document-type awareness for SIUP, NIB, TDP/Akta, and SK/Umum.
    """
    result = _EMPTY_RESULT.copy()
    lines = [l.strip() for l in ocr_text.splitlines() if l.strip()]
    text  = " ".join(lines)

    # --- Uraian Informasi ---
    if doc_type == "SK_UMUM":
        sk_match = re.search(
            r"((?:Surat\s+Keputusan|Keputusan|Perihal|Tentang)\s*[:\-]?\s*[A-Za-z0-9 ,./&()'-]{4,80})",
            text,
            re.IGNORECASE,
        )
        if sk_match:
            result["uraian_informasi"] = sk_match.group(1).strip()

    if not result["uraian_informasi"]:
        org_pattern = re.compile(
            r"((?:PT\.?|CV\.?|UD\.?|PD\.?|BUMN|Dinas|Badan|Kantor|Yayasan|"
            r"Koperasi|Perum|BUMD)\s+[A-Za-z0-9 ,./&()'-]{2,60})",
            re.IGNORECASE,
        )
        org_match = org_pattern.search(text)
        if org_match:
            result["uraian_informasi"] = org_match.group(1).strip()
        else:
            for ln in lines[:5]:
                if len(ln) >= 5:
                    result["uraian_informasi"] = ln
                    break

    if doc_type == "NIB":
        nib_m = re.search(r"\b(\d{13})\b", text)
        if nib_m and nib_m.group(1) not in result["uraian_informasi"]:
            base = result["uraian_informasi"] or "Pelaku Usaha"
            result["uraian_informasi"] = f"{base} (NIB {nib_m.group(1)})"

    # --- Alamat: address patterns ---
    addr_pattern = re.compile(
        r"((?:Jl\.|Jalan|Jln\.|Jl\b)[^,\n]{3,80}(?:,\s*[^,\n]{3,60}){0,4})",
        re.IGNORECASE,
    )
    addr_match = addr_pattern.search(text)
    if addr_match:
        result["alamat"] = addr_match.group(1).strip()
    else:
        # Secondary pattern: look for "No.", "RT", "RW", "Kel.", "Kec."
        sec_pattern = re.compile(
            r"([A-Za-z .]{3,40}No\.?\s*\d+[^,\n]{0,60})",
            re.IGNORECASE,
        )
        sec_match = sec_pattern.search(text)
        if sec_match:
            result["alamat"] = sec_match.group(1).strip()

    # --- Tahun: 4-digit year (1970–2026) ---
    year_match = re.search(r"\b(19[7-9]\d|20[0-2]\d)\b", text)
    result["tahun"] = year_match.group(1) if year_match else "-"

    return result


# ---------------------------------------------------------------------------
# Extraction Confidence Assessment (HITL review hints)
# ---------------------------------------------------------------------------

def assess_extraction_confidence(
    extracted: dict | None,
    ocr_text: str,
    extract_method: str = "",
) -> dict:
    """
    Evaluate confidence of extracted SIUP entities and highlight fields that
    require officer attention during Human-in-the-Loop (HITL) verification.
    """
    from datetime import datetime

    data = extracted or {}
    uraian = str(data.get("uraian_informasi", "") or "").strip()
    alamat = str(data.get("alamat", "") or "").strip()
    tahun = str(data.get("tahun", "-") or "-").strip() or "-"
    clean_ocr = " ".join((ocr_text or "").split())

    warnings: list[str] = []
    fields: dict[str, dict] = {}
    score = 100

    # 1. Uraian Informasi / Nama Perusahaan
    if not uraian or uraian == "-":
        fields["uraian"] = {"level": "low", "note": "Kosong — wajib diisi manual"}
        warnings.append("Nama perusahaan / uraian belum terbaca.")
        score -= 35
    elif len(uraian) < 4:
        fields["uraian"] = {"level": "medium", "note": "Terlalu singkat — mohon periksa"}
        warnings.append("Uraian informasi sangat singkat, pastikan nama instansi lengkap.")
        score -= 15
    else:
        fields["uraian"] = {"level": "high", "note": "Terbaca jelas"}

    # 2. Alamat
    addr_cues = ("jl", "jalan", "jln", "kec", "kab", "kota", "rt", "rw", "no", "kel", "desa")
    has_addr_cue = any(cue in alamat.lower() for cue in addr_cues)
    if not alamat or alamat == "-":
        fields["alamat"] = {"level": "low", "note": "Alamat belum terbaca"}
        warnings.append("Alamat perusahaan belum terbaca.")
        score -= 25
    elif len(alamat) < 10 or not has_addr_cue:
        fields["alamat"] = {"level": "medium", "note": "Periksa kelengkapan alamat"}
        warnings.append("Format alamat kurang lengkap, verifikasi jalan/kecamatan.")
        score -= 12
    else:
        fields["alamat"] = {"level": "high", "note": "Format alamat wajar"}

    # 3. Tahun
    max_yr = datetime.now().year + 1
    if tahun == "-" or not (tahun.isdigit() and len(tahun) == 4):
        fields["tahun"] = {"level": "low", "note": "Tahun tidak terdeteksi"}
        warnings.append("Tahun dokumen tidak terdeteksi (4 digit).")
        score -= 20
    elif not (1950 <= int(tahun) <= max_yr):
        fields["tahun"] = {"level": "medium", "note": f"Tahun ({tahun}) di luar rentang wajar"}
        warnings.append(f"Tahun {tahun} di luar rentang 1950–{max_yr}.")
        score -= 15
    else:
        fields["tahun"] = {"level": "high", "note": f"Valid ({tahun})"}

    # 4. OCR & method quality check
    if len(clean_ocr) < 35:
        warnings.append("Teks OCR sangat sedikit — coba Putar 90°, Auto-Deskew, atau mode Ringan (CLAHE).")
        score -= 15
    if extract_method == "regex":
        warnings.append("Menggunakan Regex fallback (Ollama tidak aktif) — teliti kembali hasil ekstraksi.")
        score -= 8

    score = max(0, min(100, score))
    if score >= 80 and all(f["level"] == "high" for f in fields.values()):
        overall = "high"
        overall_label = "Tinggi · Siap Verifikasi"
    elif score >= 55:
        overall = "medium"
        overall_label = "Sedang · Periksa Kolom Bertanda"
    else:
        overall = "low"
        overall_label = "Rendah · Perlu Koreksi Manual"

    return {
        "overall": overall,
        "overall_label": overall_label,
        "score": score,
        "fields": fields,
        "warnings": warnings,
    }
