"""
modules/db_manager.py
---------------------
Manages connection, schema initialization, and archive CRUD on XAMPP MySQL
(database: arsip_vision, tables: users & arsip_siup).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:
    import pandas as pd

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "arsip_vision")


def _import_pymysql():
    try:
        import pymysql
        import pymysql.cursors
        return pymysql
    except ImportError as exc:
        raise RuntimeError(
            "Library 'pymysql' belum terpasang. Jalankan: pip install pymysql"
        ) from exc


@contextmanager
def get_connection(use_db: bool = True, timeout: int = 5) -> Iterator:
    """Yield a PyMySQL DictCursor connection to XAMPP MySQL."""
    pymysql = _import_pymysql()
    conn = pymysql.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE if use_db else None,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=timeout,
        autocommit=False,
    )
    try:
        yield conn
    finally:
        conn.close()


def mysql_online() -> bool:
    """Return True if XAMPP MySQL is reachable and database exists/connectable."""
    try:
        with get_connection(use_db=False, timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True
    except Exception:
        return False


def init_mysql_schema() -> None:
    """Create database arsip_vision and tables (users, arsip_siup) if missing."""
    with get_connection(use_db=False) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DATABASE}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()

    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            INT AUTO_INCREMENT PRIMARY KEY,
                    username      VARCHAR(64) NOT NULL UNIQUE,
                    full_name     VARCHAR(150) NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    role          ENUM('admin', 'petugas') NOT NULL DEFAULT 'petugas',
                    totp_secret   VARCHAR(64) NULL,
                    totp_enabled  TINYINT(1) NOT NULL DEFAULT 0,
                    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute("SHOW COLUMNS FROM users")
            existing_cols = {row["Field"] for row in cur.fetchall()}
            if "totp_secret" not in existing_cols:
                cur.execute(
                    "ALTER TABLE users ADD COLUMN totp_secret VARCHAR(64) NULL AFTER role"
                )
            if "totp_enabled" not in existing_cols:
                cur.execute(
                    "ALTER TABLE users ADD COLUMN totp_enabled TINYINT(1) NOT NULL DEFAULT 0 AFTER totp_secret"
                )
            if "is_active" not in existing_cols:
                cur.execute(
                    "ALTER TABLE users ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1 AFTER totp_enabled"
                )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS arsip_siup (
                    id                   INT AUTO_INCREMENT PRIMARY KEY,
                    user_id              INT NULL,
                    petugas              VARCHAR(150) NOT NULL,
                    uraian_informasi     TEXT NOT NULL,
                    alamat               TEXT NOT NULL,
                    tahun                VARCHAR(10) NOT NULL DEFAULT '-',
                    tingkat_perkembangan ENUM('BAIK', 'RUSAK', 'SOBEK') NOT NULL DEFAULT 'BAIK',
                    jumlah               INT NOT NULL DEFAULT 1,
                    nomor_boks           VARCHAR(64) NOT NULL,
                    nomor_berkas         INT NOT NULL,
                    folder_arsip         VARCHAR(500) NOT NULL DEFAULT '',
                    jenis_dokumen        VARCHAR(32) NOT NULL DEFAULT 'SIUP',
                    ocr_text             MEDIUMTEXT NULL,
                    file_sha256          CHAR(64) NULL,
                    created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_boks_berkas (nomor_boks, nomor_berkas),
                    INDEX idx_arsip_sha256 (file_sha256),
                    CONSTRAINT fk_arsip_user
                        FOREIGN KEY (user_id) REFERENCES users(id)
                        ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute("SHOW COLUMNS FROM arsip_siup")
            arsip_cols = {row["Field"] for row in cur.fetchall()}
            if "jenis_dokumen" not in arsip_cols:
                cur.execute(
                    "ALTER TABLE arsip_siup ADD COLUMN jenis_dokumen VARCHAR(32) NOT NULL DEFAULT 'SIUP' AFTER folder_arsip"
                )
            if "ocr_text" not in arsip_cols:
                cur.execute(
                    "ALTER TABLE arsip_siup ADD COLUMN ocr_text MEDIUMTEXT NULL AFTER jenis_dokumen"
                )
            if "file_sha256" not in arsip_cols:
                cur.execute(
                    "ALTER TABLE arsip_siup ADD COLUMN file_sha256 CHAR(64) NULL AFTER ocr_text"
                )
                cur.execute(
                    "ALTER TABLE arsip_siup ADD INDEX idx_arsip_sha256 (file_sha256)"
                )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS peminjaman_arsip (
                    id               INT AUTO_INCREMENT PRIMARY KEY,
                    arsip_id         INT NOT NULL,
                    peminjam_nama    VARCHAR(150) NOT NULL,
                    peminjam_unit    VARCHAR(150) NOT NULL DEFAULT '',
                    petugas_serah    VARCHAR(150) NOT NULL DEFAULT '',
                    tanggal_pinjam   DATE NOT NULL,
                    jatuh_tempo      DATE NOT NULL,
                    tanggal_kembali  DATE NULL,
                    status           ENUM('DIPINJAM', 'DIKEMBALIKAN') NOT NULL DEFAULT 'DIPINJAM',
                    catatan          TEXT NULL,
                    created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_pinjam_status (status, jatuh_tempo),
                    CONSTRAINT fk_pinjam_arsip
                        FOREIGN KEY (arsip_id) REFERENCES arsip_siup(id)
                        ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS user_sessions (
                    token_hash  CHAR(64) PRIMARY KEY,
                    user_id     INT NOT NULL,
                    expires_at  DATETIME NOT NULL,
                    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_sessions_user (user_id),
                    INDEX idx_sessions_expires (expires_at),
                    CONSTRAINT fk_session_user
                        FOREIGN KEY (user_id) REFERENCES users(id)
                        ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id         INT AUTO_INCREMENT PRIMARY KEY,
                    user_id    INT NULL,
                    username   VARCHAR(64) NOT NULL DEFAULT '',
                    action     VARCHAR(48) NOT NULL,
                    target     VARCHAR(160) NOT NULL DEFAULT '',
                    detail     TEXT NULL,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_audit_created (created_at),
                    INDEX idx_audit_action (action),
                    CONSTRAINT fk_audit_user
                        FOREIGN KEY (user_id) REFERENCES users(id)
                        ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
        conn.commit()


def insert_arsip_record(
    data: dict,
    user_id: int | None = None,
    jenis_dokumen: str = "SIUP",
    ocr_text: str = "",
    file_sha256: str = "",
) -> int:
    """Insert one archive row into arsip_siup and return the new row ID."""
    init_mysql_schema()
    tingkat = str(data.get("TINGKAT PERKEMBANGAN", "BAIK")).upper()
    if tingkat not in ("BAIK", "RUSAK", "SOBEK"):
        tingkat = "BAIK"
    j_doc = str(jenis_dokumen or data.get("JENIS_DOKUMEN") or "SIUP").strip()[:32] or "SIUP"
    sha_clean = str(file_sha256 or "").strip().lower()[:64] or None
    ocr_clean = str(ocr_text or "").strip() or None

    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO arsip_siup (
                    user_id, petugas, uraian_informasi, alamat, tahun,
                    tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip,
                    jenis_dokumen, ocr_text, file_sha256
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    str(data.get("PETUGAS", "")),
                    str(data.get("JENIS ARSIP / URAIAN INFORMASI", "")),
                    str(data.get("ALAMAT", "")),
                    str(data.get("TAHUN", "-") or "-"),
                    tingkat,
                    int(data.get("JUMLAH", 1)),
                    str(data.get("NOMOR BOKS", "BOKS-01")),
                    int(data.get("NOMOR BERKAS", 1)),
                    str(data.get("FOLDER_ARSIP", "")),
                    j_doc,
                    ocr_clean,
                    sha_clean,
                ),
            )
            row_id = cur.lastrowid
        conn.commit()
    return int(row_id)


def get_mysql_record_count(nomor_boks: str | None = None) -> int:
    """Return count of archive rows in arsip_siup (filtered by boks if provided)."""
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            if nomor_boks:
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM arsip_siup WHERE nomor_boks = %s",
                    (nomor_boks.strip(),),
                )
            else:
                cur.execute("SELECT COUNT(*) AS cnt FROM arsip_siup")
            row = cur.fetchone()
    return int(row["cnt"]) if row else 0


def get_mysql_next_berkas_number(nomor_boks: str) -> int:
    """Return max(nomor_berkas) + 1 in arsip_siup for *nomor_boks*, or 1 if empty."""
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(nomor_berkas), 0) AS max_no FROM arsip_siup WHERE nomor_boks = %s",
                (nomor_boks.strip(),),
            )
            row = cur.fetchone()
    max_no = int(row["max_no"]) if row and row["max_no"] is not None else 0
    return max_no + 1


def check_mysql_duplicate(nomor_boks: str, uraian: str, tahun: str) -> bool:
    """Return True if an identical (uraian, tahun) entry exists in *nomor_boks*."""
    u_norm = uraian.strip().casefold()
    t_norm = tahun.strip() or "-"
    if not u_norm:
        return False
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM arsip_siup
                WHERE nomor_boks = %s
                  AND LOWER(TRIM(uraian_informasi)) = %s
                  AND COALESCE(NULLIF(TRIM(tahun), ''), '-') = %s
                LIMIT 1
                """,
                (nomor_boks.strip(), u_norm, t_norm),
            )
            return cur.fetchone() is not None


def get_arsip_df(nomor_boks: str | None = None, limit: int = 500) -> "pd.DataFrame":
    """Query arsip_siup into a DataFrame matching Excel COLUMNS order."""
    import pandas as pd
    from modules.excel_handler import COLUMNS

    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            base_sql = (
                "SELECT petugas AS `PETUGAS`, "
                "uraian_informasi AS `JENIS ARSIP / URAIAN INFORMASI`, "
                "alamat AS `ALAMAT`, "
                "tahun AS `TAHUN`, "
                "tingkat_perkembangan AS `TINGKAT PERKEMBANGAN`, "
                "jumlah AS `JUMLAH`, "
                "nomor_boks AS `NOMOR BOKS`, "
                "nomor_berkas AS `NOMOR BERKAS`, "
                "folder_arsip AS `FOLDER_ARSIP` "
                "FROM arsip_siup "
            )
            if nomor_boks:
                cur.execute(
                    base_sql + "WHERE nomor_boks = %s ORDER BY id ASC LIMIT %s",
                    (nomor_boks.strip(), int(limit)),
                )
            else:
                cur.execute(
                    base_sql + "ORDER BY id ASC LIMIT %s",
                    (int(limit),),
                )
            rows = cur.fetchall()
    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    return pd.DataFrame(rows, columns=COLUMNS).fillna("")


def get_arsip_records(nomor_boks: str | None = None, limit: int = 500) -> list[dict]:
    """Return archive rows (including primary key id & metadata) ordered newest first."""
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            base_sql = (
                "SELECT id, user_id, petugas, uraian_informasi, alamat, tahun, "
                "tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip, "
                "jenis_dokumen, ocr_text, file_sha256, created_at "
                "FROM arsip_siup "
            )
            if nomor_boks:
                cur.execute(
                    base_sql + "WHERE nomor_boks = %s ORDER BY id DESC LIMIT %s",
                    (nomor_boks.strip(), int(limit)),
                )
            else:
                cur.execute(
                    base_sql + "ORDER BY id DESC LIMIT %s",
                    (int(limit),),
                )
            return list(cur.fetchall())


def get_arsip_by_id(record_id: int) -> dict | None:
    """Return one archive record by ID, or None if not found."""
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, petugas, uraian_informasi, alamat, tahun, "
                "tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, folder_arsip, "
                "jenis_dokumen, ocr_text, file_sha256, created_at "
                "FROM arsip_siup WHERE id = %s LIMIT 1",
                (int(record_id),),
            )
            return cur.fetchone()


def update_arsip_record(record_id: int, data: dict) -> tuple[bool, str]:
    """Update editable fields of an existing arsip_siup record."""
    uraian = str(data.get("uraian_informasi", "")).strip()
    tahun = str(data.get("tahun", "-") or "-").strip() or "-"
    if not uraian:
        return False, "Uraian Informasi tidak boleh kosong."
    if tahun != "-" and not (tahun.isdigit() and len(tahun) == 4):
        return False, "Tahun harus berupa angka 4 digit atau '-'."

    tingkat = str(data.get("tingkat_perkembangan", "BAIK")).upper()
    if tingkat not in ("BAIK", "RUSAK", "SOBEK"):
        tingkat = "BAIK"

    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE arsip_siup
                    SET petugas = %s,
                        uraian_informasi = %s,
                        alamat = %s,
                        tahun = %s,
                        tingkat_perkembangan = %s,
                        jumlah = %s
                    WHERE id = %s
                    """,
                    (
                        str(data.get("petugas", "")).strip(),
                        uraian,
                        str(data.get("alamat", "")).strip(),
                        tahun,
                        tingkat,
                        max(1, int(data.get("jumlah", 1))),
                        int(record_id),
                    ),
                )
                if cur.rowcount == 0:
                    return False, "Data arsip tidak ditemukan."
            conn.commit()
    except Exception as exc:
        return False, f"Gagal memperbarui arsip di MySQL: {exc}"

    return True, "Data arsip berhasil diperbarui dan disinkronkan ke Excel."


def delete_arsip_record(record_id: int) -> tuple[bool, dict | None, str]:
    """Delete an arsip_siup row by ID and return the deleted record metadata."""
    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, nomor_boks, nomor_berkas, uraian_informasi, folder_arsip "
                    "FROM arsip_siup WHERE id = %s LIMIT 1",
                    (int(record_id),),
                )
                row = cur.fetchone()
                if row is None:
                    return False, None, "Data arsip tidak ditemukan."
                cur.execute("DELETE FROM arsip_siup WHERE id = %s", (int(record_id),))
            conn.commit()
    except Exception as exc:
        return False, None, f"Gagal menghapus arsip dari MySQL: {exc}"

    return True, row, f"Arsip #{row['nomor_berkas']} ({row['uraian_informasi']}) berhasil dihapus."


# ---------------------------------------------------------------------------
# Audit Trail (audit_logs table) & Archive Analytics
# ---------------------------------------------------------------------------

def log_audit(
    user_id: int | None,
    username: str,
    action: str,
    target: str = "",
    detail: str = "",
) -> None:
    """Record an employee/admin activity event into MySQL audit_logs (best-effort)."""
    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO audit_logs (user_id, username, action, target, detail)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        int(user_id) if user_id is not None else None,
                        str(username or "").strip()[:64],
                        str(action or "EVENT").strip().upper()[:48],
                        str(target or "").strip()[:160],
                        str(detail or "").strip()[:1000],
                    ),
                )
            conn.commit()
    except Exception:
        pass


def get_audit_logs(limit: int = 120, action_filter: str | None = None) -> list[dict]:
    """Return latest audit trail rows ordered newest first."""
    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                if action_filter and action_filter != "SEMUA":
                    cur.execute(
                        """
                        SELECT id, username, action, target, detail, created_at
                        FROM audit_logs
                        WHERE action = %s
                        ORDER BY id DESC LIMIT %s
                        """,
                        (action_filter.strip().upper(), int(limit)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, username, action, target, detail, created_at
                        FROM audit_logs
                        ORDER BY id DESC LIMIT %s
                        """,
                        (int(limit),),
                    )
                return list(cur.fetchall())
    except Exception:
        return []


def get_archive_analytics(
    active_years: int = 5,
    inactive_years: int = 10,
) -> dict:
    """Aggregate archive distribution by boks, condition, year, petugas, JRA & loans."""
    summary = {
        "total": 0,
        "by_boks": [],
        "by_condition": {"BAIK": 0, "RUSAK": 0, "SOBEK": 0},
        "by_year": [],
        "by_petugas": [],
        "by_jra": {"AKTIF": 0, "INAKTIF": 0, "USUL MUSNAH": 0, "TIDAK DIKETAHUI": 0},
        "loans": {"dipinjam": 0, "terlambat": 0},
    }
    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS cnt FROM arsip_siup")
                row = cur.fetchone()
                summary["total"] = int(row["cnt"]) if row else 0

                cur.execute(
                    "SELECT nomor_boks AS label, COUNT(*) AS cnt "
                    "FROM arsip_siup GROUP BY nomor_boks ORDER BY cnt DESC LIMIT 6"
                )
                summary["by_boks"] = [
                    {"label": str(r["label"]), "cnt": int(r["cnt"])} for r in cur.fetchall()
                ]

                cur.execute(
                    "SELECT tingkat_perkembangan AS label, COUNT(*) AS cnt "
                    "FROM arsip_siup GROUP BY tingkat_perkembangan"
                )
                for r in cur.fetchall():
                    k = str(r["label"]).upper()
                    if k in summary["by_condition"]:
                        summary["by_condition"][k] = int(r["cnt"])

                cur.execute(
                    "SELECT COALESCE(NULLIF(TRIM(tahun), ''), '-') AS label, COUNT(*) AS cnt "
                    "FROM arsip_siup GROUP BY label ORDER BY cnt DESC LIMIT 6"
                )
                summary["by_year"] = [
                    {"label": str(r["label"]), "cnt": int(r["cnt"])} for r in cur.fetchall()
                ]

                cur.execute(
                    "SELECT COALESCE(NULLIF(TRIM(petugas), ''), '-') AS label, COUNT(*) AS cnt "
                    "FROM arsip_siup GROUP BY label ORDER BY cnt DESC LIMIT 5"
                )
                summary["by_petugas"] = [
                    {"label": str(r["label"]), "cnt": int(r["cnt"])} for r in cur.fetchall()
                ]

                cur.execute("SELECT tahun FROM arsip_siup")
                for r in cur.fetchall():
                    j_status, _ = compute_jra_status(
                        r.get("tahun", "-"),
                        active_years=active_years,
                        inactive_years=inactive_years,
                    )
                    summary["by_jra"][j_status] = summary["by_jra"].get(j_status, 0) + 1

                cur.execute(
                    """
                    SELECT
                        SUM(CASE WHEN status = 'DIPINJAM' THEN 1 ELSE 0 END) AS dipinjam,
                        SUM(CASE WHEN status = 'DIPINJAM' AND jatuh_tempo < CURDATE() THEN 1 ELSE 0 END) AS terlambat
                    FROM peminjaman_arsip
                    """
                )
                lrow = cur.fetchone()
                if lrow:
                    summary["loans"]["dipinjam"] = int(lrow.get("dipinjam") or 0)
                    summary["loans"]["terlambat"] = int(lrow.get("terlambat") or 0)
    except Exception:
        pass
    return summary


# ---------------------------------------------------------------------------
# JRA (Jadwal Retensi Arsip)
# ---------------------------------------------------------------------------

def compute_jra_status(
    tahun: str | int | None,
    active_years: int = 5,
    inactive_years: int = 10,
) -> tuple[str, int | None]:
    """
    Compute archival retention status from document year:
      - age <= active_years                  -> 'AKTIF'
      - active_years < age <= inactive_years -> 'INAKTIF'
      - age > inactive_years                 -> 'USUL MUSNAH'
    """
    from datetime import datetime

    t_str = str(tahun or "").strip()
    if not (t_str.isdigit() and len(t_str) == 4):
        return "TIDAK DIKETAHUI", None
    yr = int(t_str)
    cur_yr = datetime.now().year
    age = max(0, cur_yr - yr)
    act = max(1, int(active_years))
    inact = max(act + 1, int(inactive_years))
    if age <= act:
        return "AKTIF", age
    if age <= inact:
        return "INAKTIF", age
    return "USUL MUSNAH", age


# ---------------------------------------------------------------------------
# Fuzzy Duplicate & File SHA-256 Detection
# ---------------------------------------------------------------------------

def _norm_company(text: str) -> str:
    import re

    cleaned = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower())
    return " ".join(cleaned.split())


def find_similar_or_file_duplicates(
    uraian: str,
    tahun: str,
    file_sha256: str = "",
    threshold: float = 0.84,
) -> list[dict]:
    """
    Detect either:
      1. Exact file fingerprint match (SHA-256) across all boxes, OR
      2. Fuzzy company/title similarity (>= *threshold*) with same year (or unknown year).
    """
    from difflib import SequenceMatcher

    matches: list[dict] = []
    seen_ids: set[int] = set()
    sha = (file_sha256 or "").strip().lower()
    norm_u = _norm_company(uraian)
    norm_t = (str(tahun or "-").strip() or "-")

    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                if sha:
                    cur.execute(
                        "SELECT id, nomor_boks, nomor_berkas, uraian_informasi, tahun "
                        "FROM arsip_siup WHERE file_sha256 = %s LIMIT 3",
                        (sha,),
                    )
                    for r in cur.fetchall():
                        rid = int(r["id"])
                        seen_ids.add(rid)
                        matches.append(
                            {
                                "type": "file_exact",
                                "similarity": 100,
                                "id": rid,
                                "nomor_boks": r["nomor_boks"],
                                "nomor_berkas": int(r["nomor_berkas"]),
                                "uraian_informasi": r["uraian_informasi"],
                                "tahun": r["tahun"],
                            }
                        )

                if norm_u and len(norm_u) >= 4:
                    cur.execute(
                        "SELECT id, nomor_boks, nomor_berkas, uraian_informasi, tahun "
                        "FROM arsip_siup ORDER BY id DESC LIMIT 1000"
                    )
                    for r in cur.fetchall():
                        rid = int(r["id"])
                        if rid in seen_ids:
                            continue
                        r_t = str(r.get("tahun", "-") or "-").strip() or "-"
                        if norm_t != "-" and r_t != "-" and norm_t != r_t:
                            continue
                        r_norm = _norm_company(str(r.get("uraian_informasi", "")))
                        if not r_norm:
                            continue
                        ratio = SequenceMatcher(None, norm_u, r_norm).ratio()
                        if ratio >= threshold:
                            seen_ids.add(rid)
                            matches.append(
                                {
                                    "type": "fuzzy_name",
                                    "similarity": int(round(ratio * 100)),
                                    "id": rid,
                                    "nomor_boks": r["nomor_boks"],
                                    "nomor_berkas": int(r["nomor_berkas"]),
                                    "uraian_informasi": r["uraian_informasi"],
                                    "tahun": r_t,
                                }
                            )
                            if len(matches) >= 5:
                                break
    except Exception:
        pass
    return matches


# ---------------------------------------------------------------------------
# Full-Text OCR Search
# ---------------------------------------------------------------------------

def search_arsip_fulltext(
    keyword: str,
    nomor_boks: str | None = None,
    limit: int = 100,
) -> list[dict]:
    """Search archive metadata AND stored full OCR text in MySQL."""
    q = (keyword or "").strip()
    if not q:
        return []
    like_pat = f"%{q}%"
    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                sql = (
                    "SELECT id, petugas, uraian_informasi, alamat, tahun, "
                    "tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas, "
                    "folder_arsip, jenis_dokumen, ocr_text "
                    "FROM arsip_siup WHERE ("
                    "uraian_informasi LIKE %s OR alamat LIKE %s OR tahun LIKE %s "
                    "OR nomor_boks LIKE %s OR jenis_dokumen LIKE %s OR ocr_text LIKE %s"
                    ") "
                )
                params: list = [like_pat, like_pat, like_pat, like_pat, like_pat, like_pat]
                if nomor_boks:
                    sql += "AND nomor_boks = %s "
                    params.append(nomor_boks.strip())
                sql += "ORDER BY id DESC LIMIT %s"
                params.append(int(limit))
                cur.execute(sql, tuple(params))
                rows = list(cur.fetchall())
    except Exception:
        return []

    q_low = q.lower()
    for r in rows:
        raw_ocr = " ".join(str(r.get("ocr_text") or "").split())
        snippet = ""
        if raw_ocr and q_low in raw_ocr.lower():
            idx = raw_ocr.lower().find(q_low)
            start = max(0, idx - 40)
            end = min(len(raw_ocr), idx + len(q) + 60)
            snippet = ("..." if start > 0 else "") + raw_ocr[start:end] + ("..." if end < len(raw_ocr) else "")
        r["ocr_snippet"] = snippet
    return rows


# ---------------------------------------------------------------------------
# Peminjaman & Pengembalian Berkas Fisik (Checkout / Return Tracking)
# ---------------------------------------------------------------------------

def create_peminjaman(
    arsip_id: int,
    peminjam_nama: str,
    peminjam_unit: str,
    petugas_serah: str,
    jatuh_tempo: str,
    catatan: str = "",
) -> tuple[bool, str]:
    """Record a physical archive checkout."""
    from datetime import date

    nama = " ".join((peminjam_nama or "").split()).strip()
    if len(nama) < 2:
        return False, "Nama peminjam wajib diisi (minimal 2 karakter)."

    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM peminjaman_arsip WHERE arsip_id = %s AND status = 'DIPINJAM' LIMIT 1",
                    (int(arsip_id),),
                )
                if cur.fetchone() is not None:
                    return False, "Berkas ini sedang berstatus DIPINJAM. Tandai kembali terlebih dahulu."

                cur.execute(
                    """
                    INSERT INTO peminjaman_arsip (
                        arsip_id, peminjam_nama, peminjam_unit, petugas_serah,
                        tanggal_pinjam, jatuh_tempo, status, catatan
                    ) VALUES (%s, %s, %s, %s, %s, %s, 'DIPINJAM', %s)
                    """,
                    (
                        int(arsip_id),
                        nama,
                        str(peminjam_unit or "").strip()[:150],
                        str(petugas_serah or "").strip()[:150],
                        date.today().isoformat(),
                        str(jatuh_tempo),
                        str(catatan or "").strip()[:500],
                    ),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mencatat peminjaman: {exc}"

    return True, f"Peminjaman berkas atas nama '{nama}' berhasil dicatat."


def list_peminjaman(status_filter: str | None = None, limit: int = 200) -> list[dict]:
    """Return physical archive loan records joined with archive identity."""
    from datetime import date

    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                sql = (
                    "SELECT p.id, p.arsip_id, p.peminjam_nama, p.peminjam_unit, p.petugas_serah, "
                    "p.tanggal_pinjam, p.jatuh_tempo, p.tanggal_kembali, p.status, p.catatan, "
                    "a.nomor_boks, a.nomor_berkas, a.uraian_informasi, a.tahun "
                    "FROM peminjaman_arsip p "
                    "JOIN arsip_siup a ON a.id = p.arsip_id "
                )
                params: list = []
                if status_filter in ("DIPINJAM", "DIKEMBALIKAN"):
                    sql += "WHERE p.status = %s "
                    params.append(status_filter)
                sql += "ORDER BY p.id DESC LIMIT %s"
                params.append(int(limit))
                cur.execute(sql, tuple(params))
                rows = list(cur.fetchall())
    except Exception:
        return []

    today = date.today()
    for r in rows:
        jt = r.get("jatuh_tempo")
        overdue = False
        if r.get("status") == "DIPINJAM" and jt is not None:
            try:
                jt_date = jt if isinstance(jt, date) else date.fromisoformat(str(jt)[:10])
                overdue = jt_date < today
            except Exception:
                overdue = False
        r["status_display"] = "TERLAMBAT" if overdue else str(r.get("status", "DIPINJAM"))
    return rows


def mark_peminjaman_returned(loan_id: int) -> tuple[bool, str]:
    """Mark an active physical loan as returned today."""
    from datetime import date

    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE peminjaman_arsip
                    SET status = 'DIKEMBALIKAN', tanggal_kembali = %s
                    WHERE id = %s AND status = 'DIPINJAM'
                    """,
                    (date.today().isoformat(), int(loan_id)),
                )
                if cur.rowcount == 0:
                    return False, "Catatan peminjaman tidak ditemukan atau sudah dikembalikan."
            conn.commit()
    except Exception as exc:
        return False, f"Gagal memperbarui status pengembalian: {exc}"

    return True, "Berkas berhasil ditandai DIKEMBALIKAN."


# ---------------------------------------------------------------------------
# Bulk Legacy Excel Import (.xlsx -> MySQL arsip_siup)
# ---------------------------------------------------------------------------

def import_excel_records(
    excel_bytes: bytes,
    user_id: int | None = None,
    default_petugas: str = "",
    default_boks: str = "BOKS-01",
    default_doc_type: str = "SIUP",
) -> tuple[bool, int, int, str]:
    """
    Bulk-import legacy archive rows from an .xlsx byte payload into MySQL arsip_siup.
    Maps standard SKIP headers as well as common legacy aliases and skips exact duplicates.
    """
    import io
    import pandas as pd

    if not excel_bytes:
        return False, 0, 0, "File Excel kosong."

    try:
        df = pd.read_excel(io.BytesIO(excel_bytes), engine="openpyxl", dtype=str).fillna("")
    except Exception as exc:
        return False, 0, 0, f"Gagal membaca file Excel: {exc}"

    if df.empty:
        return False, 0, 0, "Sheet Excel tidak memiliki baris data."

    # Normalize column lookup map (case-insensitive)
    col_map = {str(c).strip().upper(): c for c in df.columns}

    def _pick(row_dict: dict, candidates: tuple[str, ...], fallback: str = "") -> str:
        for cand in candidates:
            if cand in col_map:
                v = str(row_dict.get(col_map[cand], "")).strip()
                if v:
                    return v
        return fallback

    inserted = 0
    skipped = 0
    try:
        init_mysql_schema()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                # Track next berkas per boks dynamically
                next_berkas_cache: dict[str, int] = {}

                for _, row in df.iterrows():
                    rd = row.to_dict()
                    uraian = _pick(
                        rd,
                        (
                            "JENIS ARSIP / URAIAN INFORMASI",
                            "URAIAN INFORMASI",
                            "URAIAN",
                            "NAMA PERUSAHAAN",
                            "PERUSAHAAN",
                            "JUDUL",
                        ),
                    )
                    if not uraian:
                        skipped += 1
                        continue

                    boks = _pick(rd, ("NOMOR BOKS", "NO BOKS", "BOKS"), default_boks.strip() or "BOKS-01")
                    tahun_raw = _pick(rd, ("TAHUN", "THN", "YEAR"), "-")
                    tahun = tahun_raw[:4] if tahun_raw[:4].isdigit() else "-"
                    alamat = _pick(rd, ("ALAMAT", "LOKASI", "ADDRESS"), "")
                    petugas = _pick(rd, ("PETUGAS", "OPERATOR", "PEGAWAI"), default_petugas)
                    tingkat = _pick(rd, ("TINGKAT PERKEMBANGAN", "KONDISI", "STATUS FISIK"), "BAIK").upper()
                    if tingkat not in ("BAIK", "RUSAK", "SOBEK"):
                        tingkat = "BAIK"
                    jml_str = _pick(rd, ("JUMLAH", "JML", "QTY"), "1")
                    try:
                        jumlah = max(1, int(float(jml_str)))
                    except Exception:
                        jumlah = 1

                    # Duplicate check in same boks
                    cur.execute(
                        """
                        SELECT 1 FROM arsip_siup
                        WHERE nomor_boks = %s
                          AND LOWER(TRIM(uraian_informasi)) = %s
                          AND COALESCE(NULLIF(TRIM(tahun), ''), '-') = %s
                        LIMIT 1
                        """,
                        (boks, uraian.casefold(), tahun),
                    )
                    if cur.fetchone() is not None:
                        skipped += 1
                        continue

                    berkas_str = _pick(rd, ("NOMOR BERKAS", "NO BERKAS", "BERKAS", "NO"), "")
                    try:
                        berkas_no = int(float(berkas_str)) if berkas_str else 0
                    except Exception:
                        berkas_no = 0
                    if berkas_no <= 0:
                        if boks not in next_berkas_cache:
                            cur.execute(
                                "SELECT COALESCE(MAX(nomor_berkas), 0) AS mx FROM arsip_siup WHERE nomor_boks = %s",
                                (boks,),
                            )
                            mx_r = cur.fetchone()
                            next_berkas_cache[boks] = int(mx_r["mx"] or 0) + 1
                        berkas_no = next_berkas_cache[boks]
                        next_berkas_cache[boks] += 1

                    cur.execute(
                        """
                        INSERT INTO arsip_siup (
                            user_id, petugas, uraian_informasi, alamat, tahun,
                            tingkat_perkembangan, jumlah, nomor_boks, nomor_berkas,
                            folder_arsip, jenis_dokumen
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            user_id,
                            petugas,
                            uraian,
                            alamat,
                            tahun,
                            tingkat,
                            jumlah,
                            boks,
                            berkas_no,
                            _pick(rd, ("FOLDER_ARSIP", "FOLDER"), ""),
                            default_doc_type,
                        ),
                    )
                    inserted += 1
            conn.commit()
    except Exception as exc:
        return False, inserted, skipped, f"Gagal mengimpor Excel ke MySQL: {exc}"

    return (
        True,
        inserted,
        skipped,
        f"Impor selesai: {inserted} arsip ditambahkan ke MySQL ({skipped} baris kosong/duplikat dilewati).",
    )
