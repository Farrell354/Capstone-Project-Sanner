"""
modules/auth_manager.py
-----------------------
MySQL (XAMPP / phpMyAdmin) authentication, self-registration, and offline
RFC 6238 TOTP (Microsoft Authenticator compatible) 2FA helper.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import re
import secrets
import struct
import time
from urllib.parse import quote

from modules.db_manager import get_connection, init_mysql_schema

_PBKDF2_ITERATIONS = 200_000
_USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
TOTP_ISSUER = "SKIP"


def _hash_password(password: str, salt_hex: str | None = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a per-user random salt."""
    salt = salt_hex or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash safely."""
    try:
        scheme, iter_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        actual_hex = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            iterations,
        ).hex()
        return hmac.compare_digest(actual_hex, expected_hex)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# RFC 6238 TOTP helpers (Microsoft Authenticator compatible, 100% offline)
# ---------------------------------------------------------------------------

def generate_totp_secret() -> str:
    """Generate a 160-bit Base32 secret (no padding) for Authenticator apps."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def build_totp_uri(username: str, secret: str, issuer: str = TOTP_ISSUER) -> str:
    """Build standard otpauth:// URI for Microsoft Authenticator QR scanning."""
    label = quote(f"{issuer}:{username}", safe=":")
    issuer_q = quote(issuer)
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer_q}&algorithm=SHA1&digits=6&period=30"


def generate_totp_code(secret: str, for_time: float | None = None) -> str:
    """Compute the current 6-digit RFC 6238 TOTP code for *secret*."""
    cleaned = secret.strip().upper().replace(" ", "")
    padded = cleaned + "=" * ((8 - len(cleaned) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((time.time() if for_time is None else for_time) // 30)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code_int % 1_000_000:06d}"


def verify_totp_code(
    secret: str,
    code: str,
    window: int = 1,
    for_time: float | None = None,
) -> bool:
    """Verify a 6-digit TOTP code allowing ±window (30s) clock drift."""
    clean_code = re.sub(r"[\s-]+", "", (code or "").strip())
    if not (len(clean_code) == 6 and clean_code.isdigit()):
        return False
    base_t = time.time() if for_time is None else for_time
    try:
        for step in range(-window, window + 1):
            expected = generate_totp_code(secret, for_time=base_t + step * 30)
            if hmac.compare_digest(clean_code, expected):
                return True
    except Exception:
        return False
    return False


def generate_totp_qr_png(username: str, secret: str) -> bytes | None:
    """Render an otpauth:// QR code as PNG bytes, or None if qrcode is unavailable."""
    try:
        import qrcode
    except ImportError:
        return None
    uri = build_totp_uri(username, secret)
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# User account CRUD & 2FA persistence
# ---------------------------------------------------------------------------

def init_auth_db() -> None:
    """Ensure MySQL schema exists and seed default 'admin' account if empty."""
    init_mysql_schema()
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM users")
            row = cur.fetchone()
            if row and row["cnt"] == 0:
                cur.execute(
                    """
                    INSERT INTO users (username, full_name, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    """,
                    ("admin", "Administrator", _hash_password("admin123"), "admin"),
                )
        conn.commit()


def is_default_admin_active() -> bool:
    """Return True if the seeded 'admin' account still uses its initial password."""
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT password_hash FROM users WHERE username = 'admin' LIMIT 1"
                )
                row = cur.fetchone()
        if row is None:
            return False
        return _verify_password("admin123", row["password_hash"])
    except Exception:
        return False


def register_user(
    username: str,
    full_name: str,
    password: str,
    confirm_password: str,
) -> tuple[bool, str]:
    """Validate and register a new 'petugas' account into MySQL users table."""
    uname = username.strip().lower()
    fname = " ".join(full_name.split()).strip()

    if not _USERNAME_RE.fullmatch(uname):
        return (
            False,
            "Username harus 3–32 karakter (hanya huruf, angka, titik, garis bawah, atau tanda hubung).",
        )
    if len(fname) < 2:
        return False, "Nama lengkap petugas minimal 2 karakter."
    if len(password) < 6:
        return False, "Password minimal 6 karakter."
    if password != confirm_password:
        return False, "Konfirmasi password tidak cocok."

    try:
        init_auth_db()
        import pymysql

        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (username, full_name, password_hash, role)
                    VALUES (%s, %s, %s, 'petugas')
                    """,
                    (uname, fname, _hash_password(password)),
                )
            conn.commit()
    except pymysql.err.IntegrityError:
        return False, f"Username '{uname}' sudah terdaftar. Gunakan username lain."
    except Exception as exc:
        return False, f"Gagal terhubung ke MySQL XAMPP: {exc}"

    return True, f"Akun '{uname}' berhasil didaftarkan ke MySQL. Silakan masuk melalui tab Login."


def authenticate_user(username: str, password: str) -> tuple[bool, dict | None, str]:
    """Authenticate username/password and return user info including totp_enabled."""
    uname = username.strip().lower()
    if not uname or not password:
        return False, None, "Username dan password wajib diisi."

    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, full_name, password_hash, role, totp_enabled, is_active "
                    "FROM users WHERE username = %s LIMIT 1",
                    (uname,),
                )
                row = cur.fetchone()
    except Exception as exc:
        return False, None, f"Gagal terhubung ke MySQL XAMPP: {exc}"

    if row is None or not _verify_password(password, row["password_hash"]):
        return False, None, "Username atau password salah."

    if not bool(row.get("is_active", 1)):
        return False, None, "Akun Anda sedang dinonaktifkan oleh Admin."

    user = {
        "id": int(row["id"]),
        "username": row["username"],
        "full_name": row["full_name"],
        "role": row["role"],
        "totp_enabled": bool(row.get("totp_enabled", 0)),
    }
    return True, user, f"Selamat datang, {row['full_name']}."


def verify_user_totp(user_id: int, code: str) -> tuple[bool, str]:
    """Verify a 6-digit Microsoft Authenticator code for *user_id*."""
    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT totp_secret, totp_enabled FROM users WHERE id = %s LIMIT 1",
                    (int(user_id),),
                )
                row = cur.fetchone()
    except Exception as exc:
        return False, f"Gagal memeriksa 2FA di MySQL: {exc}"

    if row is None or not row["totp_enabled"] or not row["totp_secret"]:
        return False, "2FA tidak aktif pada akun ini."

    if verify_totp_code(row["totp_secret"], code):
        return True, "Verifikasi Microsoft Authenticator berhasil."
    return False, "Kode 6 digit salah atau sudah kedaluwarsa. Coba kode terbaru dari aplikasi."


def enable_user_totp(user_id: int, secret: str, code: str) -> tuple[bool, str]:
    """Verify *code* against *secret* and persist TOTP activation for *user_id*."""
    if not verify_totp_code(secret, code):
        return False, "Kode verifikasi tidak cocok. Pastikan QR sudah di-scan dan waktu HP akurat."

    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET totp_secret = %s, totp_enabled = 1 WHERE id = %s",
                    (secret.strip().upper(), int(user_id)),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal menyimpan pengaturan 2FA ke MySQL: {exc}"

    return True, "Verifikasi Microsoft Authenticator berhasil diaktifkan!"


def disable_user_totp(user_id: int, password: str) -> tuple[bool, str]:
    """Disable TOTP 2FA after verifying the user's current password."""
    if not password:
        return False, "Masukkan password Anda saat ini untuk menonaktifkan 2FA."

    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT password_hash FROM users WHERE id = %s LIMIT 1",
                    (int(user_id),),
                )
                row = cur.fetchone()
                if row is None or not _verify_password(password, row["password_hash"]):
                    return False, "Password tidak sesuai."
                cur.execute(
                    "UPDATE users SET totp_secret = NULL, totp_enabled = 0 WHERE id = %s",
                    (int(user_id),),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal menonaktifkan 2FA di MySQL: {exc}"

    return True, "Verifikasi Microsoft Authenticator dinonaktifkan."


def reset_password_with_totp(
    username: str,
    totp_code: str,
    new_password: str,
    confirm_password: str,
) -> tuple[bool, str]:
    """Reset a user's password after verifying their 6-digit Authenticator code."""
    uname = username.strip().lower()
    if not uname:
        return False, "Username wajib diisi."
    if len(new_password) < 6:
        return False, "Password baru minimal 6 karakter."
    if new_password != confirm_password:
        return False, "Konfirmasi password baru tidak cocok."

    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, totp_secret, totp_enabled FROM users WHERE username = %s LIMIT 1",
                    (uname,),
                )
                row = cur.fetchone()
                if row is None:
                    return False, f"Username '{uname}' tidak ditemukan."
                if not row["totp_enabled"] or not row["totp_secret"]:
                    return (
                        False,
                        "Akun ini belum mengaktifkan 2FA Microsoft Authenticator. "
                        "Hubungi Admin untuk reset password.",
                    )
                if not verify_totp_code(row["totp_secret"], totp_code):
                    return (
                        False,
                        "Kode 6 digit Microsoft Authenticator salah atau sudah kedaluwarsa.",
                    )
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (_hash_password(new_password), int(row["id"])),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mereset password di MySQL XAMPP: {exc}"

    return True, f"Password untuk '{uname}' berhasil diperbarui. Silakan masuk melalui tab Login."


def list_users() -> list[dict]:
    """Return all registered users ordered by role and username (for Admin tools)."""
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, full_name, role, totp_enabled "
                    "FROM users ORDER BY role ASC, username ASC"
                )
                rows = cur.fetchall()
        return [
            {
                "id": int(r["id"]),
                "username": r["username"],
                "full_name": r["full_name"],
                "role": r["role"],
                "totp_enabled": bool(r.get("totp_enabled", 0)),
            }
            for r in rows
        ]
    except Exception:
        return []


def admin_reset_user_password(
    admin_user_id: int,
    target_username: str,
    new_password: str,
    confirm_password: str,
) -> tuple[bool, str]:
    """Allow a verified admin account to reset another user's password."""
    target = target_username.strip().lower()
    if not target:
        return False, "Pilih akun yang ingin direset."
    if len(new_password) < 6:
        return False, "Password baru minimal 6 karakter."
    if new_password != confirm_password:
        return False, "Konfirmasi password baru tidak cocok."

    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT role FROM users WHERE id = %s LIMIT 1",
                    (int(admin_user_id),),
                )
                admin_row = cur.fetchone()
                if admin_row is None or admin_row["role"] != "admin":
                    return False, "Akses ditolak: hanya Admin yang dapat mereset password."

                cur.execute(
                    "SELECT id FROM users WHERE username = %s LIMIT 1",
                    (target,),
                )
                target_row = cur.fetchone()
                if target_row is None:
                    return False, f"Akun '{target}' tidak ditemukan."

                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (_hash_password(new_password), int(target_row["id"])),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mereset password di MySQL XAMPP: {exc}"

    return True, f"Password akun '@{target}' berhasil direset."


def update_user_profile(user_id: int, full_name: str) -> tuple[bool, str, str]:
    """Update a user's display full_name in MySQL users table."""
    fname = " ".join(full_name.split()).strip()
    if len(fname) < 2:
        return False, "", "Nama lengkap petugas minimal 2 karakter."

    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET full_name = %s WHERE id = %s",
                    (fname, int(user_id)),
                )
            conn.commit()
    except Exception as exc:
        return False, "", f"Gagal memperbarui profil di MySQL XAMPP: {exc}"

    return True, fname, "Nama profil berhasil diperbarui."


def change_user_password(
    user_id: int,
    current_password: str,
    new_password: str,
    confirm_password: str,
) -> tuple[bool, str]:
    """Allow a logged-in user to change their own password."""
    if not current_password:
        return False, "Password saat ini wajib diisi."
    if len(new_password) < 6:
        return False, "Password baru minimal 6 karakter."
    if new_password != confirm_password:
        return False, "Konfirmasi password baru tidak cocok."

    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT password_hash FROM users WHERE id = %s LIMIT 1",
                    (int(user_id),),
                )
                row = cur.fetchone()
                if row is None or not _verify_password(current_password, row["password_hash"]):
                    return False, "Password saat ini salah."
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (_hash_password(new_password), int(user_id)),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mengubah password di MySQL XAMPP: {exc}"

    return True, "Password berhasil diubah."


# ---------------------------------------------------------------------------
# Persistent Login Sessions (MySQL user_sessions table, SHA-256 token hashes)
# ---------------------------------------------------------------------------

SESSION_TTL_DAYS = 7


def _hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_user_session(user_id: int, ttl_days: int = SESSION_TTL_DAYS) -> str:
    """Create a persistent DB-backed login session and return the raw cookie token."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_session_token(raw_token)
    days = max(1, int(ttl_days))

    init_auth_db()
    with get_connection(use_db=True) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_sessions WHERE expires_at < NOW()")
            cur.execute(
                """
                INSERT INTO user_sessions (token_hash, user_id, expires_at)
                VALUES (%s, %s, DATE_ADD(NOW(), INTERVAL %s DAY))
                """,
                (token_hash, int(user_id), days),
            )
        conn.commit()
    return raw_token


def validate_session_token(raw_token: str) -> dict | None:
    """Validate a raw session cookie token against MySQL and return the user dict."""
    token = (raw_token or "").strip()
    if len(token) < 16:
        return None

    token_hash = _hash_session_token(token)
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT u.id, u.username, u.full_name, u.role, u.totp_enabled, u.is_active
                    FROM user_sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.token_hash = %s AND s.expires_at > NOW() AND u.is_active = 1
                    LIMIT 1
                    """,
                    (token_hash,),
                )
                row = cur.fetchone()
    except Exception:
        return None

    if not row:
        return None
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "full_name": row["full_name"],
        "role": row["role"],
        "totp_enabled": bool(row["totp_enabled"]),
    }


def revoke_session_token(raw_token: str) -> None:
    """Revoke (delete) a single session token from MySQL."""
    token = (raw_token or "").strip()
    if not token:
        return
    token_hash = _hash_session_token(token)
    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM user_sessions WHERE token_hash = %s",
                    (token_hash,),
                )
            conn.commit()
    except Exception:
        pass


def revoke_all_user_sessions(user_id: int) -> None:
    """Revoke all active sessions for a given user."""
    try:
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM user_sessions WHERE user_id = %s",
                    (int(user_id),),
                )
            conn.commit()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Admin User Governance (Role, Active Status, Session Control)
# ---------------------------------------------------------------------------

def list_users_with_sessions() -> list[dict]:
    """Return all users with is_active flag and count of currently valid sessions."""
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT u.id, u.username, u.full_name, u.role, u.totp_enabled,
                           u.is_active, u.created_at,
                           COUNT(s.token_hash) AS active_sessions
                    FROM users u
                    LEFT JOIN user_sessions s
                           ON s.user_id = u.id AND s.expires_at > NOW()
                    GROUP BY u.id
                    ORDER BY u.role ASC, u.username ASC
                    """
                )
                rows = list(cur.fetchall())
                for r in rows:
                    r["id"] = int(r["id"])
                    r["totp_enabled"] = bool(r.get("totp_enabled", 0))
                    r["is_active"] = bool(r.get("is_active", 1))
                    r["active_sessions"] = int(r.get("active_sessions", 0) or 0)
                return rows
    except Exception:
        return []


def admin_update_user_role(
    admin_user_id: int,
    target_username: str,
    new_role: str,
) -> tuple[bool, str]:
    """Allow an Admin to switch a user's role ('admin' or 'petugas')."""
    role_clean = (new_role or "").strip().lower()
    if role_clean not in ("admin", "petugas"):
        return False, "Peran harus 'admin' atau 'petugas'."

    target = (target_username or "").strip().lower()
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT role FROM users WHERE id = %s LIMIT 1", (int(admin_user_id),))
                adm = cur.fetchone()
                if not adm or adm["role"] != "admin":
                    return False, "Akses ditolak. Hanya Admin yang dapat mengubah peran."

                cur.execute("SELECT id, role FROM users WHERE username = %s LIMIT 1", (target,))
                tgt = cur.fetchone()
                if not tgt:
                    return False, f"Akun '@{target}' tidak ditemukan."

                if tgt["role"] == "admin" and role_clean == "petugas":
                    cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND is_active = 1")
                    cnt_row = cur.fetchone()
                    if cnt_row and int(cnt_row["cnt"]) <= 1:
                        return False, "Tidak dapat menurunkan peran Admin aktif terakhir."

                cur.execute(
                    "UPDATE users SET role = %s WHERE id = %s",
                    (role_clean, int(tgt["id"])),
                )
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mengubah peran: {exc}"

    return True, f"Peran '@{target}' berhasil diubah menjadi {role_clean.upper()}."


def admin_set_user_active(
    admin_user_id: int,
    target_username: str,
    is_active: bool,
) -> tuple[bool, str]:
    """Enable or disable a user account; disabling immediately revokes active sessions."""
    target = (target_username or "").strip().lower()
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT role FROM users WHERE id = %s LIMIT 1", (int(admin_user_id),))
                adm = cur.fetchone()
                if not adm or adm["role"] != "admin":
                    return False, "Akses ditolak. Hanya Admin yang dapat mengubah status akun."

                cur.execute("SELECT id, role FROM users WHERE username = %s LIMIT 1", (target,))
                tgt = cur.fetchone()
                if not tgt:
                    return False, f"Akun '@{target}' tidak ditemukan."

                if int(tgt["id"]) == int(admin_user_id) and not is_active:
                    return False, "Anda tidak dapat menonaktifkan akun Anda sendiri."

                cur.execute(
                    "UPDATE users SET is_active = %s WHERE id = %s",
                    (1 if is_active else 0, int(tgt["id"])),
                )
                if not is_active:
                    cur.execute("DELETE FROM user_sessions WHERE user_id = %s", (int(tgt["id"]),))
            conn.commit()
    except Exception as exc:
        return False, f"Gagal memperbarui status akun: {exc}"

    state_txt = "diaktifkan" if is_active else "dinonaktifkan dan seluruh sesinya dicabut"
    return True, f"Akun '@{target}' berhasil {state_txt}."


def admin_force_logout_user(admin_user_id: int, target_username: str) -> tuple[bool, str]:
    """Revoke all active login sessions for *target_username*."""
    target = (target_username or "").strip().lower()
    try:
        init_auth_db()
        with get_connection(use_db=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT role FROM users WHERE id = %s LIMIT 1", (int(admin_user_id),))
                adm = cur.fetchone()
                if not adm or adm["role"] != "admin":
                    return False, "Akses ditolak."
                cur.execute("SELECT id FROM users WHERE username = %s LIMIT 1", (target,))
                tgt = cur.fetchone()
                if not tgt:
                    return False, f"Akun '@{target}' tidak ditemukan."
                cur.execute("DELETE FROM user_sessions WHERE user_id = %s", (int(tgt["id"]),))
                revoked = cur.rowcount
            conn.commit()
    except Exception as exc:
        return False, f"Gagal mencabut sesi: {exc}"

    return True, f"{revoked} sesi aktif milik '@{target}' berhasil dicabut (Force Logout)."
