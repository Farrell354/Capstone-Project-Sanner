"""
modules/backup_manager.py
-------------------------
One-click offline Backup & Restore for SKIP (Admin feature):
  - Exports MySQL tables (users, arsip_siup, audit_logs) as JSON +
    rekap_arsip.xlsx + evaluasi_log.csv + optional storage_arsip/ files into a ZIP.
  - Restores arsip_siup, evaluasi_log.csv, and storage_arsip/ safely from a
    SKIP backup ZIP (with path-traversal protection) and rebuilds Excel recaps.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime
from pathlib import Path

from modules.db_manager import get_connection, init_mysql_schema
from modules.excel_handler import rebuild_excel_from_records
from modules.storage_manager import STORAGE_ROOT, boks_excel_path


def _json_default(obj):
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return str(obj)


def build_full_backup_zip(
    excel_path: Path,
    eval_log_path: Path,
    storage_root: Path = STORAGE_ROOT,
    include_files: bool = True,
) -> bytes:
    """Create a complete offline SKIP backup archive (.zip) in memory."""
    init_mysql_schema()

    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, full_name, role, totp_enabled, is_active, created_at "
                "FROM users ORDER BY id ASC"
            )
            users_rows = list(cur.fetchall())

            cur.execute(
                "SELECT id, user_id, petugas, uraian_informasi, alamat, tahun, "
                "tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip, created_at "
                "FROM arsip_siup ORDER BY id ASC"
            )
            arsip_rows = list(cur.fetchall())

            cur.execute(
                "SELECT id, user_id, username, action, target, detail, created_at "
                "FROM audit_logs ORDER BY id DESC LIMIT 1000"
            )
            audit_rows = list(cur.fetchall())

    manifest = {
        "app": "SKIP - Sistem Kearsipan Internal Pegawai",
        "schema_version": 1,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "counts": {
            "users": len(users_rows),
            "arsip_siup": len(arsip_rows),
            "audit_logs": len(audit_rows),
        },
        "include_files": bool(include_files),
    }
    db_dump = {
        "users": users_rows,
        "arsip_siup": arsip_rows,
        "audit_logs": audit_rows,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "backup_manifest.json",
            json.dumps(manifest, indent=2, ensure_ascii=False, default=_json_default),
        )
        zf.writestr(
            "db_dump.json",
            json.dumps(db_dump, indent=2, ensure_ascii=False, default=_json_default),
        )
        if excel_path.exists():
            zf.write(excel_path, arcname="rekap_arsip.xlsx")
        if eval_log_path.exists():
            zf.write(eval_log_path, arcname="evaluasi_log.csv")
        if include_files and storage_root.exists() and storage_root.is_dir():
            for fp in sorted(storage_root.rglob("*")):
                if fp.is_file():
                    rel = fp.relative_to(storage_root).as_posix()
                    zf.write(fp, arcname=f"storage_arsip/{rel}")

    return buf.getvalue()


def restore_from_backup_zip(
    zip_bytes: bytes,
    excel_path: Path,
    eval_log_path: Path,
    storage_root: Path = STORAGE_ROOT,
    mode: str = "merge",
) -> tuple[bool, str]:
    """
    Restore archive records, evaluation log, and document files from a SKIP backup ZIP.

    Parameters
    ----------
    mode : "merge" (skip existing boks+berkas+uraian duplicates) or "replace" (truncate arsip_siup first)
    """
    if not zip_bytes:
        return False, "File backup kosong."

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except Exception:
        return False, "File bukan arsip ZIP yang valid."

    with zf:
        names = set(zf.namelist())
        if "db_dump.json" not in names:
            return False, "ZIP tidak mengandung 'db_dump.json' khas backup SKIP."

        try:
            db_dump = json.loads(zf.read("db_dump.json").decode("utf-8"))
        except Exception as exc:
            return False, f"Gagal membaca db_dump.json: {exc}"

        arsip_rows = db_dump.get("arsip_siup") or []
        if not isinstance(arsip_rows, list):
            return False, "Format data arsip_siup di backup tidak valid."

        init_mysql_schema()
        restored_cnt = 0
        skipped_cnt = 0

        try:
            with get_connection(use_db=True) as conn:
                with conn.cursor() as cur:
                    if mode == "replace":
                        cur.execute("DELETE FROM arsip_siup")

                    for r in arsip_rows:
                        boks = str(r.get("nomor_boks", "BOKS-01")).strip() or "BOKS-01"
                        berkas = int(r.get("nomor_berkas", 1) or 1)
                        uraian = str(r.get("uraian_informasi", "")).strip()
                        if not uraian:
                            continue

                        if mode != "replace":
                            cur.execute(
                                """
                                SELECT 1 FROM arsip_siup
                                WHERE nomor_boks = %s AND nomor_berkas = %s
                                  AND LOWER(TRIM(uraian_informasi)) = %s
                                LIMIT 1
                                """,
                                (boks, berkas, uraian.casefold()),
                            )
                            if cur.fetchone() is not None:
                                skipped_cnt += 1
                                continue

                        tingkat = str(r.get("tingkat_perkembangan", "BAIK")).upper()
                        if tingkat not in ("BAIK", "RUSAK", "SOBEK"):
                            tingkat = "BAIK"

                        cur.execute(
                            """
                            INSERT INTO arsip_siup (
                                user_id, petugas, uraian_informasi, alamat, tahun,
                                tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip
                            ) VALUES (NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                str(r.get("petugas", "")).strip(),
                                uraian,
                                str(r.get("alamat", "")).strip(),
                                str(r.get("tahun", "-") or "-").strip(),
                                tingkat,
                                max(1, int(r.get("jumlah", 1) or 1)),
                                boks,
                                berkas,
                                str(r.get("folder_arsip", "")).strip(),
                            ),
                        )
                        restored_cnt += 1
                conn.commit()
        except Exception as exc:
            return False, f"Gagal memulihkan tabel arsip_siup: {exc}"

        # Restore evaluasi_log.csv if present
        if "evaluasi_log.csv" in names:
            try:
                eval_log_path.write_bytes(zf.read("evaluasi_log.csv"))
            except Exception:
                pass

        # Safely restore storage_arsip/ files (strict path-traversal guard)
        restored_files = 0
        root_resolved = storage_root.resolve()
        for member in zf.namelist():
            if not member.startswith("storage_arsip/") or member.endswith("/"):
                continue
            rel_part = member[len("storage_arsip/") :]
            if not rel_part or rel_part.startswith("/") or ".." in Path(rel_part).parts:
                continue
            target_path = (storage_root / rel_part).resolve()
            if root_resolved not in target_path.parents:
                continue
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(zf.read(member))
            restored_files += 1

    # Rebuild master + per-boks Excel files from MySQL so everything stays synchronized
    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, user_id, petugas, uraian_informasi, alamat, tahun, "
                    "tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip "
                    "FROM arsip_siup ORDER BY id ASC"
                )
                all_rows = list(cur.fetchall())
        rebuild_excel_from_records(all_rows, excel_path)
        by_boks: dict[str, list[dict]] = {}
        for row in all_rows:
            by_boks.setdefault(str(row["nomor_boks"]), []).append(row)
        for boks_key, b_rows in by_boks.items():
            rebuild_excel_from_records(b_rows, boks_excel_path(boks_key, storage_root))
    except Exception:
        pass

    return (
        True,
        f"Restore selesai: {restored_cnt} arsip dipulihkan"
        f"{f' ({skipped_cnt} sudah ada/dilewati)' if skipped_cnt else ''}, "
        f"{restored_files} file dokumen disalin, Excel & MySQL disinkronkan.",
    )
