"""
modules/storage_manager.py
--------------------------
Manages the physical file storage for digitized archive documents.

Folder structure:
    storage_arsip/
    └── {NOMOR_BOKS}/
        ├── [{NO:02d}] {NAMA_PERUSAHAAN} ({TAHUN})/
        │   └── {NOMOR_BOKS}_BERKAS-{NO:02d}_cover.{ext}
        └── rekap_{NOMOR_BOKS}.xlsx
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

STORAGE_ROOT = Path("storage_arsip")

# Characters illegal on Linux, Windows, and macOS filesystems
_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def sanitize(s: str, max_len: int = 80) -> str:
    """
    Remove filesystem-illegal characters from a string, collapse whitespace,
    and trim to *max_len* characters.

    Safe on Linux, Windows, and macOS.
    """
    s = _ILLEGAL_RE.sub("_", s)          # replace illegal chars with underscore
    s = re.sub(r"\s+", " ", s).strip()   # collapse multiple spaces
    s = re.sub(r"_+", "_", s)            # collapse consecutive underscores
    return s[:max_len]


def build_archive_folder(
    nomor_boks:      str,
    nomor_berkas:    int,
    nama_perusahaan: str,
    tahun:           str,
    root:            Path = STORAGE_ROOT,
) -> Path:
    """
    Return the Path object for an archive's dedicated folder (not yet created).

    Example result:
        storage_arsip/BOKS-01/[01] PT Maju Bersama Logistik (2022)

    Parameters
    ----------
    nomor_boks      : e.g. "BOKS-01"
    nomor_berkas    : integer counter, e.g. 1
    nama_perusahaan : extracted company/institution name (may be empty)
    tahun           : 4-digit year string or "-" / "" if unknown
    root            : storage root directory
    """
    boks_clean = sanitize(nomor_boks.strip()) or "BOKS-XX"

    nama_raw   = (nama_perusahaan or "").strip()
    nama_clean = (
        sanitize(nama_raw)
        if nama_raw and nama_raw not in ("-", "")
        else "Instansi_Tanpa_Nama"
    )

    tahun_s    = (tahun or "").strip()
    tahun_clean = (
        tahun_s
        if re.fullmatch(r"\d{4}", tahun_s)
        else "Tahun_Tidak_Diketahui"
    )

    folder_name = f"[{nomor_berkas:02d}] {nama_clean} ({tahun_clean})"
    return root / boks_clean / folder_name


def save_document_file(
    raw_bytes:       bytes,
    extension:       str,
    nomor_boks:      str,
    nomor_berkas:    int,
    nama_perusahaan: str,
    tahun:           str,
    root:            Path = STORAGE_ROOT,
) -> tuple[Path, Path]:
    """
    Save the scanned document to the correct folder structure.

    Creates all intermediate directories if they do not exist.

    Parameters
    ----------
    raw_bytes       : raw file content
    extension       : file extension WITHOUT leading dot, e.g. "jpg", "pdf"
    nomor_boks      : e.g. "BOKS-01"
    nomor_berkas    : integer counter, e.g. 1
    nama_perusahaan : extracted company/institution name
    tahun           : 4-digit year string or "-"
    root            : storage root directory (default: storage_arsip/)

    Returns
    -------
    (archive_folder: Path, saved_file: Path)
        archive_folder — directory that was created / already existed
        saved_file     — full path of the written file
    """
    folder = build_archive_folder(
        nomor_boks, nomor_berkas, nama_perusahaan, tahun, root
    )
    folder.mkdir(parents=True, exist_ok=True)

    ext_clean  = extension.lstrip(".").lower().strip() or "jpg"
    boks_clean = sanitize(nomor_boks.strip()) or "BOKS-XX"
    filename   = f"{boks_clean}_BERKAS-{nomor_berkas:02d}_cover.{ext_clean}"
    file_path  = folder / filename

    with open(file_path, "wb") as fh:
        fh.write(raw_bytes)

    return folder, file_path


def boks_excel_path(
    nomor_boks: str,
    root:       Path = STORAGE_ROOT,
) -> Path:
    """
    Return the path for the per-boks Excel recap file.

    Example:
        storage_arsip/BOKS-01/rekap_BOKS-01.xlsx
    """
    boks_clean = sanitize(nomor_boks.strip()) or "BOKS-XX"
    return root / boks_clean / f"rekap_{boks_clean}.xlsx"


def boks_dir_path(
    nomor_boks: str,
    root:       Path = STORAGE_ROOT,
) -> Path:
    """Return the directory path for a given boks under *root*."""
    boks_clean = sanitize(nomor_boks.strip()) or "BOKS-XX"
    return root / boks_clean


def find_saved_document(folder_path: str | Path) -> Path | None:
    """Locate the first saved image/PDF document inside an archive folder."""
    if not folder_path:
        return None
    folder = Path(folder_path)
    if not folder.exists() or not folder.is_dir():
        return None
    allowed = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".pdf"}
    for item in sorted(folder.iterdir()):
        if item.is_file() and item.suffix.lower() in allowed:
            return item
    return None


def build_boks_zip_bytes(
    nomor_boks: str,
    root:       Path = STORAGE_ROOT,
) -> bytes | None:
    """
    Package all files in *storage_arsip/{nomor_boks}/* (folders + per-boks Excel)
    into an in-memory ZIP archive ready for download.
    Returns None if the boks directory has no files.
    """
    boks_dir = boks_dir_path(nomor_boks, root)
    if not boks_dir.exists() or not boks_dir.is_dir():
        return None

    files = [p for p in sorted(boks_dir.rglob("*")) if p.is_file()]
    if not files:
        return None

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            arcname = file_path.relative_to(boks_dir.parent).as_posix()
            zf.write(file_path, arcname=arcname)
    return buf.getvalue()
