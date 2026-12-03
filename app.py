"""
app.py — SKIP (Sistem Kearsipan Internal Pegawai)
=================================================
Workstation-grade minimalist UI — Slate Clean Dark

Alur:
  Upload/Kamera → Pre-processing → OCR → Ekstraksi AI/Regex → Form Verifikasi → Simpan Excel

Jalankan:
  streamlit run app.py
"""

from __future__ import annotations

import hashlib
import html
import io
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st
from PIL import Image

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="SKIP — Sistem Kearsipan Internal Pegawai",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Import modul internal
# ---------------------------------------------------------------------------
from modules.preprocessor    import (
    PREPROCESS_MODES,
    crop_image_margins,
    deskew_image,
    get_pdf_page_count,
    load_image_from_source,
    preprocess_image,
    render_pdf_page,
    resize_for_display,
    rotate_image,
)
from modules.ocr_engine      import get_ocr_engine, peek_available_ocr_engine, run_ocr
from modules.extractor       import DOCUMENT_TYPES, assess_extraction_confidence, extract_entities
from modules.excel_handler   import (
    append_eval_log,
    append_to_excel,
    check_duplicate_record,
    dataframe_to_excel_bytes,
    get_excel_bytes,
    get_next_berkas_number,
    get_record_count,
    get_records_df,
    rebuild_excel_from_records,
)
from modules.storage_manager import (
    STORAGE_ROOT,
    boks_excel_path,
    build_boks_zip_bytes,
    find_saved_document,
    sanitize,
    save_document_file,
)
from modules.db_manager      import (
    MYSQL_DATABASE,
    check_mysql_duplicate,
    compute_jra_status,
    create_peminjaman,
    delete_arsip_record,
    find_similar_or_file_duplicates,
    get_archive_analytics,
    get_arsip_df,
    get_arsip_records,
    get_audit_logs,
    get_mysql_next_berkas_number,
    get_mysql_record_count,
    import_excel_records,
    insert_arsip_record,
    list_peminjaman,
    log_audit,
    mark_peminjaman_returned,
    mysql_online,
    search_arsip_fulltext,
    update_arsip_record,
)
from modules.auth_manager    import (
    SESSION_TTL_DAYS,
    admin_force_logout_user,
    admin_reset_user_password,
    admin_set_user_active,
    admin_update_user_role,
    authenticate_user,
    change_user_password,
    create_user_session,
    disable_user_totp,
    enable_user_totp,
    generate_totp_qr_png,
    generate_totp_secret,
    init_auth_db,
    is_default_admin_active,
    list_users,
    list_users_with_sessions,
    register_user,
    reset_password_with_totp,
    revoke_session_token,
    update_user_profile,
    validate_session_token,
    verify_user_totp,
)
from modules.pdf_reporter    import build_berita_acara_pdf, build_boks_label_pdf
from modules.backup_manager  import build_full_backup_zip, restore_from_backup_zip
from modules.ui_alerts       import (
    SESSION_COOKIE_NAME,
    THEME_COOKIE_NAME,
    queue_cookie,
    queue_swal,
    render_pending_cookies,
    render_pending_swal,
)

# ---------------------------------------------------------------------------
# Konstanta
# ---------------------------------------------------------------------------
CSS_PATH           = Path(__file__).resolve().parent / "assets" / "styles.css"
EXCEL_PATH         = Path("rekap_arsip.xlsx")
EVAL_LOG_PATH      = Path("evaluasi_log.csv")
DEFAULT_PETUGAS    = "Rifqi Abdillah Aufa Farisadilah-Magang-Mahasiswa"
TINGKAT_OPTIONS    = ["BAIK", "RUSAK", "SOBEK"]
BOKS_CAPACITY_WARN = 70

# ---------------------------------------------------------------------------
# CSS & Theme Loader (assets/styles.css)
# ---------------------------------------------------------------------------
_LIGHT_THEME_VARS = """
:root {
    --bg-app:        #f4f6fb;
    --bg-sidebar:    #ffffff;
    --bg-card:       #ffffff;
    --bg-card-alt:   #f8fafc;
    --bg-hero:       linear-gradient(135deg, #eff6ff 0%, #ffffff 60%, #f5f3ff 100%);
    --bg-input:      #ffffff;
    --bg-disabled:   #f1f5f9;
    --code-bg:       rgba(37, 99, 235, 0.08);
    --auth-stage:    linear-gradient(145deg, #dce6ff 0%, #cddbff 55%, #dfe8ff 100%);
    --auth-mock-bg:  #ffffff;
    --auth-mock-sub: #f8fafc;
    --border:        #e2e8f0;
    --border-strong: #cbd5e1;
    --shadow-card:   0 4px 16px rgba(15, 23, 42, 0.05);
    --shadow-sm:     0 1px 3px rgba(15, 23, 42, 0.05);
    --text-bright:   #0f172a;
    --text-main:     #1e293b;
    --text-body:     #334155;
    --text-muted:    #475569;
    --text-dim:      #64748b;
    --accent:        #2563eb;
    --accent-hover:  #1d4ed8;
    --accent-active: #1e40af;
    --accent-soft:   rgba(37, 99, 235, 0.10);
    --accent-border: rgba(37, 99, 235, 0.28);
    --accent-text:   #1d4ed8;
    --success:       #10b981;
    --success-hover: #059669;
    --success-soft:  rgba(16, 185, 129, 0.14);
    --warn:          #d97706;
    --danger:        #dc2626;
    --radius-lg:     14px;
    --radius-md:     10px;
    --radius-sm:     8px;
}
"""


def _load_css(theme: str = "dark", css_path: Path = CSS_PATH) -> None:
    """Inject external CSS stylesheet plus active theme variables."""
    css_text = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    if theme == "light":
        css_text = f"{css_text}\n{_LIGHT_THEME_VARS}"
    if css_text:
        st.markdown(f"<style>{css_text}</style>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session State
# ---------------------------------------------------------------------------
_DEFAULTS = {
    "auth_user":           None,
    "auth_view":           "login",
    "pending_2fa_user":    None,
    "pending_remember_me": True,
    "session_token":       "",
    "session_checked":     False,
    "theme_restored":      False,
    "totp_setup_secret":   "",
    "active_page":         "Dashboard",
    "ui_theme":            "dark",
    "petugas":           DEFAULT_PETUGAS,
    "nomor_boks":        "BOKS-01",
    "nomor_berkas":      1,
    "berkas_synced":     False,
    "ocr_text":          "",
    "extracted":         {"uraian_informasi": "", "alamat": "", "tahun": "-"},
    "extract_method":    "",
    "image_key":         0,
    "loaded_file_sig":   "",
    "batch_queue":       [],
    "batch_index":       0,
    "batch_sig":         "",
    "orig_image":        None,
    "orig_bytes":        b"",
    "last_image":        None,
    "processed_preview": None,
    "preprocess_mode":      "otsu",
    "last_preprocess_mode": "otsu",
    "doc_type":             "SIUP",
    "rotation_deg":         0,
    "source_bytes":         b"",
    "source_ext":           "jpg",
    "pdf_page_count":       0,
    "pdf_page_index":       0,
    "pdf_ocr_all_pages":    False,
    "last_timings":         {},
    "ai_baseline":          {"uraian": "", "alamat": "", "tahun": "-"},
    "dup_warning":          False,
    "dup_detail":           "",
    "jra_active_years":     5,
    "jra_inactive_years":   10,
}
for _k, _v in _DEFAULTS.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

def _get_browser_cookie(name: str) -> str:
    """Safely read a browser cookie from Streamlit's request context."""
    try:
        return str(st.context.cookies.get(name, "") or "").strip()
    except Exception:
        return ""


if not st.session_state["theme_restored"]:
    _saved_theme = _get_browser_cookie(THEME_COOKIE_NAME)
    if _saved_theme in ("dark", "light"):
        st.session_state["ui_theme"] = _saved_theme
    st.session_state["theme_restored"] = True

_load_css(st.session_state["ui_theme"])
render_pending_cookies()
render_pending_swal(st.session_state["ui_theme"])


def _sync_berkas_for_boks(boks_name: str) -> int:
    """Read next auto-increment berkas number from Excel and MySQL."""
    boks_clean = boks_name.strip() or "BOKS-01"
    excel_next = get_next_berkas_number(boks_excel_path(boks_clean))
    try:
        mysql_next = get_mysql_next_berkas_number(boks_clean)
    except Exception:
        mysql_next = 1
    return max(excel_next, mysql_next)


if not st.session_state["berkas_synced"]:
    st.session_state["nomor_berkas"]  = _sync_berkas_for_boks(st.session_state["nomor_boks"])
    st.session_state["berkas_synced"] = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ollama_online() -> bool:
    try:
        import ollama as _ol; _ol.list(); return True
    except Exception:
        return False


def _image_to_bytes(pil_img: Image.Image, ext: str) -> bytes:
    """Encode a PIL Image back into bytes matching *ext* (for rotated images)."""
    fmt_map = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "bmp": "BMP", "tiff": "TIFF"}
    fmt = fmt_map.get(ext.lower(), "PNG")
    buf = io.BytesIO()
    img_out = pil_img.convert("RGB") if fmt == "JPEG" else pil_img
    img_out.save(buf, format=fmt)
    return buf.getvalue()


def _clear_extraction_state() -> None:
    """Reset OCR & extracted form state while keeping or switching loaded image."""
    st.session_state["ocr_text"]          = ""
    st.session_state["extracted"]         = {"uraian_informasi": "", "alamat": "", "tahun": "-"}
    st.session_state["extract_method"]    = ""
    st.session_state["processed_preview"] = None
    st.session_state["rotation_deg"]      = 0
    st.session_state["last_timings"]      = {}
    st.session_state["ai_baseline"]       = {"uraian": "", "alamat": "", "tahun": "-"}
    st.session_state["dup_warning"]       = False


def _load_doc_item_into_session(item: dict) -> bool:
    """Load one file item dict {name, bytes, ext, sig} into active preview state."""
    is_pdf = (item.get("ext", "").lower() == "pdf") or item["bytes"][:4] == b"%PDF"
    pdf_pages = get_pdf_page_count(item["bytes"]) if is_pdf else 0
    pil_preview = (
        render_pdf_page(item["bytes"], 0) if is_pdf else load_image_from_source(item["bytes"])
    )
    if pil_preview is None:
        return False
    _clear_extraction_state()
    st.session_state["loaded_file_sig"]   = item["sig"]
    st.session_state["orig_image"]        = pil_preview
    st.session_state["orig_bytes"]        = item["bytes"]
    st.session_state["last_image"]        = pil_preview
    st.session_state["source_bytes"]      = item["bytes"]
    st.session_state["source_ext"]        = "pdf" if is_pdf else item["ext"]
    st.session_state["pdf_page_count"]    = pdf_pages
    st.session_state["pdf_page_index"]    = 0
    st.session_state["pdf_ocr_all_pages"] = False
    return True


def _sync_excels_from_mysql(boks_name: str) -> None:
    """Rebuild master and per-boks Excel recaps from MySQL after edit/delete."""
    all_rows = list(reversed(get_arsip_records(None, limit=5000)))
    rebuild_excel_from_records(all_rows, EXCEL_PATH)
    boks_clean = boks_name.strip() or "BOKS-01"
    boks_rows = list(reversed(get_arsip_records(boks_clean, limit=5000)))
    rebuild_excel_from_records(boks_rows, boks_excel_path(boks_clean))


def _reset_document(clear_batch: bool = True) -> None:
    st.session_state["image_key"]        += 1
    st.session_state["loaded_file_sig"]   = ""
    st.session_state["orig_image"]        = None
    st.session_state["orig_bytes"]        = b""
    st.session_state["last_image"]        = None
    st.session_state["source_bytes"]      = b""
    st.session_state["source_ext"]        = "jpg"
    st.session_state["pdf_page_count"]    = 0
    st.session_state["pdf_page_index"]    = 0
    st.session_state["pdf_ocr_all_pages"] = False
    _clear_extraction_state()
    if clear_batch:
        st.session_state["batch_queue"] = []
        st.session_state["batch_index"] = 0
        st.session_state["batch_sig"]   = ""


# ---------------------------------------------------------------------------
# ░░  AUTHENTICATION GATE (MySQL XAMPP)  ░░
# ---------------------------------------------------------------------------
try:
    init_auth_db()
except Exception as _db_err:
    st.error(
        f"Gagal terhubung ke database MySQL XAMPP (`{MYSQL_DATABASE}`): {_db_err}. "
        "Pastikan service Apache & MySQL XAMPP sudah dijalankan (`sudo /opt/lampp/lampp start`)."
    )
    st.stop()

# Pulihkan sesi login persisten dari cookie browser (jika masih berlaku di MySQL)
if st.session_state["auth_user"] is None and not st.session_state.get("session_checked"):
    st.session_state["session_checked"] = True
    _cookie_tok = _get_browser_cookie(SESSION_COOKIE_NAME)
    if _cookie_tok:
        _restored_user = validate_session_token(_cookie_tok)
        if _restored_user is not None:
            st.session_state["auth_user"] = _restored_user
            st.session_state["session_token"] = _cookie_tok
            st.session_state["petugas"] = _restored_user["full_name"]
        else:
            queue_cookie(SESSION_COOKIE_NAME, "", max_age=0)


def _complete_login(user: dict, remember_me: bool, message: str) -> None:
    """Finalize authentication, optionally persist a 7-day MySQL session cookie."""
    st.session_state["auth_user"] = user
    st.session_state["pending_2fa_user"] = None
    st.session_state["auth_view"] = "login"
    st.session_state["petugas"] = user["full_name"]
    st.session_state["session_checked"] = True
    if remember_me:
        try:
            tok = create_user_session(user["id"], ttl_days=SESSION_TTL_DAYS)
            st.session_state["session_token"] = tok
            queue_cookie(SESSION_COOKIE_NAME, tok, max_age=SESSION_TTL_DAYS * 86400)
        except Exception:
            st.session_state["session_token"] = ""
    else:
        st.session_state["session_token"] = ""
        queue_cookie(SESSION_COOKIE_NAME, "", max_age=0)
    log_audit(
        user["id"],
        user["username"],
        "LOGIN",
        target=f"role:{user['role']}",
        detail="Masuk sistem (sesi persisten 7 hari)" if remember_me else "Masuk sistem (sesi sementara)",
    )
    queue_swal("Login Berhasil", message, "success", timer_ms=2600)


def _initials(full_name: str) -> str:
    """Return up to 2 uppercase initials for the sidebar user avatar."""
    parts = [p[0].upper() for p in (full_name or "U").split() if p]
    return "".join(parts[:2]) or "U"


def _on_theme_toggle(widget_key: str) -> None:
    """Sync ui_theme from a Streamlit toggle without extra st.rerun()."""
    new_theme = "light" if st.session_state.get(widget_key) else "dark"
    st.session_state["ui_theme"] = new_theme
    queue_cookie(THEME_COOKIE_NAME, new_theme, max_age=30 * 86400)


def _on_theme_radio(widget_key: str) -> None:
    """Sync ui_theme from the Profile radio selector without extra st.rerun()."""
    new_theme = "light" if st.session_state.get(widget_key) == "Mode Terang" else "dark"
    st.session_state["ui_theme"] = new_theme
    queue_cookie(THEME_COOKIE_NAME, new_theme, max_age=30 * 86400)


_LOGO_SVG_WHITE = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
    '<path d="M15.4 8.2C15.1 7.1 13.9 6.5 12.2 6.5C10.5 6.5 9.4 7.2 9.4 8.3C9.4 9.3 10.3 9.8 12.3 10.2L13.9 10.5C16.8 11.1 18.4 12.4 18.4 14.8C18.4 17.6 15.9 19.4 12.2 19.4C8.7 19.4 6.2 17.8 5.8 15.1H8.7C9.0 16.4 10.3 17.1 12.2 17.1C14.1 17.1 15.4 16.3 15.4 15.1C15.4 14.0 14.5 13.4 12.4 13.0L10.8 12.7C8.1 12.1 6.4 10.8 6.4 8.5C6.4 5.9 8.8 4.2 12.2 4.2C15.4 4.2 17.8 5.7 18.2 8.2H15.4Z" fill="#FFFFFF"/>'
    '<path d="M19.2 4.2L19.9 5.8L21.5 6.5L19.9 7.2L19.2 8.8L18.5 7.2L16.9 6.5L18.5 5.8L19.2 4.2Z" fill="#60A5FA"/>'
    '</svg>'
)
_LOGO_SVG_DARK = (
    '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">'
    '<path d="M15.4 8.2C15.1 7.1 13.9 6.5 12.2 6.5C10.5 6.5 9.4 7.2 9.4 8.3C9.4 9.3 10.3 9.8 12.3 10.2L13.9 10.5C16.8 11.1 18.4 12.4 18.4 14.8C18.4 17.6 15.9 19.4 12.2 19.4C8.7 19.4 6.2 17.8 5.8 15.1H8.7C9.0 16.4 10.3 17.1 12.2 17.1C14.1 17.1 15.4 16.3 15.4 15.1C15.4 14.0 14.5 13.4 12.4 13.0L10.8 12.7C8.1 12.1 6.4 10.8 6.4 8.5C6.4 5.9 8.8 4.2 12.2 4.2C15.4 4.2 17.8 5.7 18.2 8.2H15.4Z" fill="#0F172A"/>'
    '<path d="M19.2 4.2L19.9 5.8L21.5 6.5L19.9 7.2L19.2 8.8L18.5 7.2L16.9 6.5L18.5 5.8L19.2 4.2Z" fill="#2563EB"/>'
    '</svg>'
)
_ICON_FOLDER = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>'
_ICON_TABLE = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="15" x2="21" y2="15"/><line x1="9" y1="3" x2="9" y2="21"/></svg>'
_ICON_SHIELD = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>'
_ICON_BOX = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>'
_ICON_USER = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>'


def _render_auth_gate() -> None:
    """Render modern Aivox-inspired split-screen Login / Register / Forgot / 2FA UI."""
    st.markdown(
        "<style>[data-testid='stSidebar'] { display: none !important; }</style>",
        unsafe_allow_html=True,
    )

    left_col, right_col = st.columns([1, 1.15], gap="large")

    # ── LEFT COLUMN: Clean Auth Form ────────────────────────────────────────
    with left_col:
        _, t_col = st.columns([1.8, 1])
        with t_col:
            st.session_state["auth_theme_toggle"] = (
                st.session_state.get("ui_theme", "dark") == "light"
            )
            st.toggle(
                "Mode Terang",
                key="auth_theme_toggle",
                on_change=_on_theme_toggle,
                args=("auth_theme_toggle",),
            )

        pending_user = st.session_state.get("pending_2fa_user")
        auth_view = st.session_state.get("auth_view", "login")

        if pending_user is not None:
            _title_html = 'Verifikasi <span class="auth-brand-accent">Authenticator</span>'
            _sub_html = (
                f"Masukkan kode 6 digit dari Microsoft Authenticator untuk akun "
                f"<strong>@{html.escape(pending_user['username'])}</strong>."
            )
        elif auth_view == "register":
            _title_html = 'Buat Akun <span class="auth-brand-accent">SKIP</span>'
            _sub_html = "Sistem Kearsipan Internal Pegawai · Daftarkan akun pegawai baru untuk mulai mengelola arsip."
        elif auth_view == "forgot":
            _title_html = 'Reset <span class="auth-brand-accent">Password</span>'
            _sub_html = (
                "Gunakan kode 6 digit Microsoft Authenticator untuk mengatur ulang sandi, "
                "atau hubungi Admin jika 2FA belum aktif."
            )
        else:
            _title_html = 'Selamat datang di <span class="auth-brand-accent">SKIP</span>'
            _sub_html = "Sistem Kearsipan Internal Pegawai · Masuk menggunakan akun pegawai Anda, atau buat akun baru."

        st.markdown(
            f"""
            <div class="auth-brand">
                <div class="auth-logo">{_LOGO_SVG_WHITE}</div>
                <div class="auth-brand-title">{_title_html}</div>
                <div class="auth-brand-sub">{_sub_html}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            if pending_user is not None:
                with st.form("totp_verify_form"):
                    otp_input = st.text_input(
                        "Kode 6 Digit Microsoft Authenticator",
                        max_chars=6,
                        placeholder="Masukkan 6 digit kode",
                    )
                    otp_submit = st.form_submit_button("Verifikasi & Masuk", use_container_width=True)

                if otp_submit:
                    ok_otp, msg_otp = verify_user_totp(pending_user["id"], otp_input)
                    if ok_otp:
                        _complete_login(
                            pending_user,
                            bool(st.session_state.get("pending_remember_me", True)),
                            f"Selamat datang, {pending_user['full_name']}.",
                        )
                        st.rerun()
                    else:
                        queue_swal("Verifikasi Gagal", msg_otp, "error")
                        st.rerun()

                if st.button("Kembali ke Halaman Masuk", type="secondary", use_container_width=True):
                    st.session_state["pending_2fa_user"] = None
                    st.rerun()

            elif auth_view == "register":
                with st.form("register_form"):
                    reg_fullname = st.text_input(
                        "Nama Lengkap Petugas",
                        placeholder="Nama lengkap untuk rekap arsip",
                    )
                    reg_username = st.text_input(
                        "Username",
                        placeholder="Minimal 3 karakter (huruf/angka/._-)",
                    )
                    reg_pass = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Minimal 6 karakter",
                    )
                    reg_confirm = st.text_input(
                        "Konfirmasi Password",
                        type="password",
                        placeholder="Ulangi password",
                    )
                    reg_submit = st.form_submit_button("Daftar Sekarang", use_container_width=True)

                if reg_submit:
                    ok, msg = register_user(reg_username, reg_fullname, reg_pass, reg_confirm)
                    if ok:
                        st.session_state["auth_view"] = "login"
                        queue_swal("Registrasi Berhasil", msg, "success")
                        st.rerun()
                    else:
                        queue_swal("Registrasi Gagal", msg, "error")
                        st.rerun()

                st.markdown('<div class="auth-divider">Sudah memiliki akun?</div>', unsafe_allow_html=True)
                if st.button("Kembali ke Halaman Masuk", type="secondary", use_container_width=True):
                    st.session_state["auth_view"] = "login"
                    st.rerun()

            elif auth_view == "forgot":
                with st.form("forgot_password_form"):
                    fp_username = st.text_input(
                        "Username",
                        placeholder="Masukkan username akun Anda",
                    )
                    fp_totp = st.text_input(
                        "Kode 6 Digit Microsoft Authenticator",
                        max_chars=6,
                        placeholder="123456",
                    )
                    fp_new_pass = st.text_input(
                        "Password Baru",
                        type="password",
                        key="fp_new_pass",
                        placeholder="Minimal 6 karakter",
                    )
                    fp_confirm = st.text_input(
                        "Konfirmasi Password Baru",
                        type="password",
                        key="fp_confirm",
                        placeholder="Ulangi password baru",
                    )
                    fp_submit = st.form_submit_button("Reset Password", use_container_width=True)

                if fp_submit:
                    ok_fp, msg_fp = reset_password_with_totp(
                        fp_username, fp_totp, fp_new_pass, fp_confirm
                    )
                    if ok_fp:
                        st.session_state["auth_view"] = "login"
                        queue_swal("Password Direset", msg_fp, "success")
                        st.rerun()
                    else:
                        queue_swal("Reset Gagal", msg_fp, "error")
                        st.rerun()

                st.markdown('<div class="auth-divider">Ingat sandi Anda?</div>', unsafe_allow_html=True)
                if st.button("Kembali ke Halaman Masuk", type="secondary", use_container_width=True):
                    st.session_state["auth_view"] = "login"
                    st.rerun()

            else:
                with st.form("login_form"):
                    login_user = st.text_input(
                        "Username",
                        placeholder="Masukkan username Anda",
                    )
                    login_pass = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Masukkan password Anda",
                    )
                    remember_me = st.checkbox(
                        "Ingat sesi saya (7 hari)",
                        value=True,
                    )
                    login_submit = st.form_submit_button("Masuk Sekarang", use_container_width=True)

                if login_submit:
                    ok, user, msg = authenticate_user(login_user, login_pass)
                    if ok and user is not None:
                        if user.get("totp_enabled"):
                            st.session_state["pending_2fa_user"] = user
                            st.session_state["pending_remember_me"] = bool(remember_me)
                            st.rerun()
                        else:
                            _complete_login(user, bool(remember_me), msg)
                            st.rerun()
                    else:
                        queue_swal("Login Gagal", msg, "error")
                        st.rerun()

                st.markdown('<div class="auth-divider">atau</div>', unsafe_allow_html=True)
                act1, act2 = st.columns(2)
                with act1:
                    if st.button("Buat Akun Baru", type="secondary", use_container_width=True):
                        st.session_state["auth_view"] = "register"
                        st.rerun()
                with act2:
                    if st.button("Lupa Password", type="secondary", use_container_width=True):
                        st.session_state["auth_view"] = "forgot"
                        st.rerun()

                if is_default_admin_active():
                    st.caption(
                        f"Akun demo bawaan: `admin` / `admin123` · Database `{MYSQL_DATABASE}`"
                    )

    # ── RIGHT COLUMN: Visual Product Showcase (Aivox-inspired) ──────────────
    with right_col:
        st.markdown(
            f"""
            <div class="auth-showcase">
                <div class="mock-float-logo">{_LOGO_SVG_DARK}</div>
                <div class="mock-window">
                    <div class="mock-topbar">
                        <div class="mock-brand-row">
                            <span style="display:inline-flex;width:18px;height:18px;border-radius:5px;
                                         background:#0f172a;align-items:center;justify-content:center;">
                                <svg width="11" height="11" viewBox="0 0 24 24" fill="none">
                                    <path d="M15.4 8.2C15.1 7.1 13.9 6.5 12.2 6.5C10.5 6.5 9.4 7.2 9.4 8.3C9.4 9.3 10.3 9.8 12.3 10.2L13.9 10.5C16.8 11.1 18.4 12.4 18.4 14.8C18.4 17.6 15.9 19.4 12.2 19.4C8.7 19.4 6.2 17.8 5.8 15.1H8.7C9.0 16.4 10.3 17.1 12.2 17.1C14.1 17.1 15.4 16.3 15.4 15.1C15.4 14.0 14.5 13.4 12.4 13.0L10.8 12.7C8.1 12.1 6.4 10.8 6.4 8.5C6.4 5.9 8.8 4.2 12.2 4.2C15.4 4.2 17.8 5.7 18.2 8.2H15.4Z" fill="#fff"/>
                                </svg>
                            </span>
                            <span>SKIP</span>
                        </div>
                        <span class="mock-pill">Kearsipan Internal</span>
                    </div>
                    <div class="mock-body">
                        <div class="mock-sidebar">
                            <div class="mock-nav active">Beranda</div>
                            <div class="mock-nav">Scan Arsip</div>
                            <div class="mock-nav">Rekap Excel</div>
                            <div class="mock-nav">Database</div>
                            <div class="mock-nav">Keamanan 2FA</div>
                        </div>
                        <div class="mock-main">
                            <div class="mock-kpis">
                                <div class="mock-kpi">
                                    <div class="mock-kpi-l">Total Arsip</div>
                                    <div class="mock-kpi-v">1.240</div>
                                </div>
                                <div class="mock-kpi">
                                    <div class="mock-kpi-l">OCR Engine</div>
                                    <div class="mock-kpi-v">PP-OCRv6</div>
                                </div>
                                <div class="mock-kpi">
                                    <div class="mock-kpi-l">Ekstraksi</div>
                                    <div class="mock-kpi-v">Qwen2.5</div>
                                </div>
                            </div>
                            <div class="mock-chart-box">
                                <div class="mock-chart-title">
                                    <span>Progres Digitalisasi Boks SIUP</span>
                                    <span>Luring 100%</span>
                                </div>
                                <div class="mock-bars">
                                    <div class="mock-bar" style="height:42%;"></div>
                                    <div class="mock-bar" style="height:58%;"></div>
                                    <div class="mock-bar" style="height:50%;"></div>
                                    <div class="mock-bar hi" style="height:88%;"></div>
                                    <div class="mock-bar" style="height:66%;"></div>
                                    <div class="mock-bar" style="height:74%;"></div>
                                    <div class="mock-bar hi" style="height:95%;"></div>
                                </div>
                            </div>
                            <div class="mock-table">
                                <div class="mock-row">
                                    <span>PT Nusantara Logistik · 2024</span>
                                    <span class="mock-tag">Terverifikasi</span>
                                </div>
                                <div class="mock-row">
                                    <span>CV Karya Mandiri Jaya · 2023</span>
                                    <span class="mock-tag">Terverifikasi</span>
                                </div>
                                <div class="mock-row">
                                    <span>UD Sumber Makmur · 2022</span>
                                    <span class="mock-tag">Terverifikasi</span>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
                <div class="mock-float-stat">
                    <div class="mock-float-stat-l">Keamanan Data</div>
                    <div class="mock-float-stat-v">Zero-Cloud</div>
                    <div class="mock-float-stat-s">Excel + MySQL + 2FA Aktif</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.stop()


if st.session_state.get("auth_user") is None:
    _render_auth_gate()

_current_user = st.session_state["auth_user"]


# ---------------------------------------------------------------------------
# ░░  SIDEBAR — MODERN & SEDERHANA  ░░
# ---------------------------------------------------------------------------
with st.sidebar:

    # 1. Brand Header
    st.markdown(
        f"""
        <div class="sb-brand">
            <div class="sb-logo">{_LOGO_SVG_WHITE}</div>
            <div>
                <div class="sb-brand-name">SKIP</div>
                <div class="sb-brand-sub">Kearsipan Internal Pegawai</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. Navigasi Utama (native primary/secondary active indicator)
    st.markdown('<div class="sb-label">Menu</div>', unsafe_allow_html=True)
    _cur_page = st.session_state.get("active_page", "Dashboard")
    for _nav_key, _nav_label in [
        ("Dashboard", "Beranda"),
        ("Scanner",   "Scan Arsip"),
        ("Kearsipan", "Kearsipan & Layanan"),
        ("Profil",    "Profil & Keamanan"),
    ]:
        _btn_type = "primary" if _cur_page == _nav_key else "secondary"
        if st.button(_nav_label, key=f"nav_btn_{_nav_key}", type=_btn_type, use_container_width=True):
            if _cur_page != _nav_key:
                st.session_state["active_page"] = _nav_key
                st.rerun()

    st.divider()

    # 3. Sesi Boks Aktif
    st.markdown('<div class="sb-label">Sesi Boks</div>', unsafe_allow_html=True)
    prev_boks = st.session_state["nomor_boks"]
    new_boks = st.text_input(
        "Nomor Boks",
        value=prev_boks,
        label_visibility="collapsed",
        placeholder="BOKS-01",
        help="Ubah saat pindah boks (per ±70 arsip). Nomor berkas otomatis menyesuaikan.",
    ).strip() or prev_boks

    if new_boks != prev_boks:
        st.session_state["nomor_boks"]   = new_boks
        st.session_state["nomor_berkas"] = _sync_berkas_for_boks(new_boks)
        st.session_state["dup_warning"]  = False
        st.rerun()

    try:
        db_boks_cnt  = get_mysql_record_count(st.session_state["nomor_boks"])
        db_total_cnt = get_mysql_record_count()
    except Exception:
        db_boks_cnt, db_total_cnt = 0, 0
    boks_count  = max(get_record_count(boks_excel_path(st.session_state["nomor_boks"])), db_boks_cnt)
    total_arsip = max(get_record_count(EXCEL_PATH), db_total_cnt)

    st.markdown(
        f"""
        <div class="sb-box-card">
            <div class="sb-box-row">
                <span style="font-size:0.72rem;color:var(--text-dim);font-weight:600;">BERKAS AKTIF</span>
                <span class="sb-box-num">#{st.session_state['nomor_berkas']}</span>
            </div>
            <div class="sb-box-meta">
                {boks_count} arsip di <strong>{html.escape(st.session_state['nomor_boks'])}</strong> · {total_arsip} total
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if boks_count >= BOKS_CAPACITY_WARN:
        st.warning(f"Boks {st.session_state['nomor_boks']} sudah ≥ {BOKS_CAPACITY_WARN} arsip.")

    if EXCEL_PATH.exists():
        excel_bytes = get_excel_bytes(EXCEL_PATH)
        if excel_bytes:
            st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
            st.download_button(
                label="Unduh Rekap Excel",
                data=excel_bytes,
                file_name="rekap_arsip.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )

    _boks_slug = sanitize(st.session_state["nomor_boks"]) or "BOKS"
    try:
        _boks_records_pdf = get_arsip_records(st.session_state["nomor_boks"], limit=500)
    except Exception:
        _boks_records_pdf = []
    try:
        _label_pdf_bytes = build_boks_label_pdf(
            st.session_state["nomor_boks"],
            _boks_records_pdf,
            petugas_default=_current_user["full_name"],
        )
    except Exception:
        _label_pdf_bytes = None
    if _label_pdf_bytes:
        st.download_button(
            label=f"Cetak Label {st.session_state['nomor_boks']} (PDF)",
            data=_label_pdf_bytes,
            file_name=f"label_daftar_isi_{_boks_slug}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )

    _boks_zip = build_boks_zip_bytes(st.session_state["nomor_boks"])
    if _boks_zip:
        st.download_button(
            label=f"Unduh Paket {st.session_state['nomor_boks']} (.zip)",
            data=_boks_zip,
            file_name=f"paket_{_boks_slug}.zip",
            mime="application/zip",
            use_container_width=True,
        )

    if EVAL_LOG_PATH.exists():
        st.download_button(
            label="Unduh Log Evaluasi",
            data=EVAL_LOG_PATH.read_bytes(),
            file_name="evaluasi_log.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.divider()

    # 4. Status Sistem Ringkas (2x2 Chips)
    ollama_ok   = _ollama_online()
    db_ok       = mysql_online()
    ocr_loaded  = st.session_state.get("ocr_engine_info")
    ocr_label   = ocr_loaded or peek_available_ocr_engine()
    is_paddle   = "paddle" in ocr_label.lower()
    totp_on     = bool(_current_user.get("totp_enabled"))

    st.markdown(
        f"""
        <div class="sb-label" style="margin-top:0;">Status Sistem</div>
        <div class="health-grid">
            <div class="health-chip"><span class="dot {'dot-ok' if is_paddle else 'dot-warn'}"></span>OCR</div>
            <div class="health-chip"><span class="dot {'dot-ok' if ollama_ok else 'dot-warn'}"></span>{'Ollama' if ollama_ok else 'Regex'}</div>
            <div class="health-chip"><span class="dot {'dot-ok' if db_ok else 'dot-err'}"></span>MySQL</div>
            <div class="health-chip"><span class="dot {'dot-ok' if totp_on else 'dot-warn'}"></span>2FA</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.divider()

    # 5. Akun Aktif, Tema & Logout
    st.markdown(
        f"""
        <div class="user-card">
            <div class="user-avatar">{html.escape(_initials(_current_user['full_name']))}</div>
            <div style="min-width:0;">
                <div class="user-name">{html.escape(_current_user['full_name'])}</div>
                <div class="user-sub">@{html.escape(_current_user['username'])} · {_current_user['role'].upper()}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.session_state["sb_theme_toggle"] = (
        st.session_state.get("ui_theme", "dark") == "light"
    )
    st.toggle(
        "Mode Terang",
        key="sb_theme_toggle",
        on_change=_on_theme_toggle,
        args=("sb_theme_toggle",),
    )

    if st.button("Keluar", type="secondary", use_container_width=True):
        log_audit(_current_user["id"], _current_user["username"], "LOGOUT", detail="Keluar dari sistem")
        _active_tok = st.session_state.get("session_token") or _get_browser_cookie(SESSION_COOKIE_NAME)
        if _active_tok:
            revoke_session_token(_active_tok)
        _reset_document()
        st.session_state["auth_user"] = None
        st.session_state["session_token"] = ""
        st.session_state["session_checked"] = True
        st.session_state["pending_2fa_user"] = None
        st.session_state["totp_setup_secret"] = ""
        st.session_state["active_page"] = "Dashboard"
        st.session_state["petugas"] = DEFAULT_PETUGAS
        queue_cookie(SESSION_COOKIE_NAME, "", max_age=0)
        queue_swal("Berhasil Keluar", "Sesi Anda telah diakhiri dengan aman.", "info", timer_ms=2200)
        st.rerun()

# ---------------------------------------------------------------------------
# ░░  DASHBOARD BERANDA (PENGERTIAN PROYEK)  ░░
# ---------------------------------------------------------------------------
def _render_dashboard() -> None:
    """Render modern, simple overview dashboard right after login."""
    _totp_state = "2FA Aktif" if _current_user.get("totp_enabled") else "2FA Nonaktif"
    _ai_state = "Qwen2.5-3B Online" if ollama_ok else "Regex Fallback"
    _db_state = f"MySQL ({MYSQL_DATABASE})" if db_ok else "MySQL Offline"

    st.markdown(
        f"""
        <div class="hero-card">
            <div class="hero-pill">Sistem Kearsipan Internal Pegawai · On-Premise</div>
            <div class="hero-title">Halo, {html.escape(_current_user['full_name'])}</div>
            <p class="hero-desc">
                <strong>SKIP (Sistem Kearsipan Internal Pegawai)</strong> membantu digitalisasi arsip fisik
                <strong>SIUP</strong> secara luring (<em>zero-cloud</em>) menggunakan
                pra-pemrosesan citra, <strong>PaddleOCR / EasyOCR</strong>, serta ekstraksi entitas
                <strong>Qwen2.5-3B</strong> agar data <em>Nama Perusahaan</em>, <em>Alamat</em>, dan
                <em>Tahun</em> siap diverifikasi lalu disimpan otomatis ke Excel, Folder, dan MySQL.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    cta1, cta2, _ = st.columns([1.05, 0.95, 2.5])
    with cta1:
        if st.button("Mulai Scan Arsip", type="primary", use_container_width=True):
            st.session_state["active_page"] = "Scanner"
            st.rerun()
    with cta2:
        if st.button("Pengaturan Profil", type="secondary", use_container_width=True):
            st.session_state["active_page"] = "Profil"
            st.rerun()

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="stat-card">
                <div class="stat-label">Total Arsip</div>
                <div class="stat-value">{total_arsip}</div>
                <div class="stat-sub">Sinkron Excel &amp; MySQL</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Boks Aktif</div>
                <div class="stat-value">{boks_count} berkas</div>
                <div class="stat-sub">{html.escape(st.session_state['nomor_boks'])} · Urutan #{st.session_state['nomor_berkas']}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Mesin OCR &amp; AI</div>
                <div class="stat-value">{html.escape(ocr_label)}</div>
                <div class="stat-sub">{html.escape(_ai_state)}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Database &amp; 2FA</div>
                <div class="stat-value">{'Online' if db_ok else 'Offline'}</div>
                <div class="stat-sub">{html.escape(_db_state)} · {_totp_state}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Analitik Arsip & Evaluasi OCR/HITL ──────────────────────────────────
    _an = get_archive_analytics(
        active_years=int(st.session_state.get("jra_active_years", 5)),
        inactive_years=int(st.session_state.get("jra_inactive_years", 10)),
    )
    _an_total = max(1, int(_an.get("total", 0)))
    _boks_rows_html = ""
    if _an["by_boks"]:
        _max_b = max(r["cnt"] for r in _an["by_boks"]) or 1
        for r in _an["by_boks"]:
            _pct = max(8, int(round(r["cnt"] * 100 / _max_b)))
            _boks_rows_html += (
                f'<div class="an-bar-row">'
                f'<div class="an-bar-label" title="{html.escape(r["label"])}">{html.escape(r["label"])}</div>'
                f'<div class="an-bar-track"><div class="an-bar-fill" style="width:{_pct}%;"></div></div>'
                f'<div class="an-bar-val">{r["cnt"]}</div>'
                f'</div>'
            )
    else:
        _boks_rows_html = '<div style="font-size:0.76rem;color:var(--text-dim);">Belum ada data boks tersimpan.</div>'

    _cond = _an["by_condition"]
    _cond_html = ""
    for _ck, _cls in (("BAIK", "ok"), ("RUSAK", "warn"), ("SOBEK", "err")):
        _cv = int(_cond.get(_ck, 0))
        _cp = int(round(_cv * 100 / _an_total)) if _an["total"] > 0 else 0
        _cond_html += (
            f'<div class="an-bar-row">'
            f'<div class="an-bar-label">{_ck}</div>'
            f'<div class="an-bar-track"><div class="an-bar-fill {_cls}" style="width:{_cp}%;"></div></div>'
            f'<div class="an-bar-val">{_cv}</div>'
            f'</div>'
        )

    # Evaluasi OCR & HITL dari evaluasi_log.csv
    _ev_count = 0
    _ev_avg_s = "-"
    _ev_zero_edit = "-"
    _ev_detail_html = '<div style="font-size:0.76rem;color:var(--text-dim);">Belum ada catatan di <code>evaluasi_log.csv</code>. Simpan arsip hasil ekstraksi untuk melihat metrik kinerja OCR &amp; HITL.</div>'
    if EVAL_LOG_PATH.exists():
        try:
            import pandas as _pd

            _ev_df = _pd.read_csv(EVAL_LOG_PATH, encoding="utf-8")
            if not _ev_df.empty:
                _ev_count = len(_ev_df)
                if "total_s" in _ev_df.columns:
                    _ts = _pd.to_numeric(_ev_df["total_s"], errors="coerce").dropna()
                    if not _ts.empty:
                        _ev_avg_s = f"{_ts.mean():.2f} dtk"
                if "fields_edited_count" in _ev_df.columns:
                    _fc = _pd.to_numeric(_ev_df["fields_edited_count"], errors="coerce").dropna()
                    if not _fc.empty:
                        _zero_pct = int(round((_fc == 0).mean() * 100))
                        _ev_zero_edit = f"{_zero_pct}%"
                _ocr_s_num = _pd.to_numeric(_ev_df.get("ocr_s", _pd.Series(dtype=float)), errors="coerce").dropna()
                _ext_s_num = _pd.to_numeric(_ev_df.get("extract_s", _pd.Series(dtype=float)), errors="coerce").dropna()
                _pre_s_num = _pd.to_numeric(_ev_df.get("preprocess_s", _pd.Series(dtype=float)), errors="coerce").dropna()
                _ev_detail_html = (
                    f'<div class="an-bar-row"><div class="an-bar-label">Rata Pre-proc</div>'
                    f'<div class="an-bar-track"><div class="an-bar-fill ok" style="width:28%;"></div></div>'
                    f'<div class="an-bar-val">{(_pre_s_num.mean() if not _pre_s_num.empty else 0):.2f}s</div></div>'
                    f'<div class="an-bar-row"><div class="an-bar-label">Rata OCR</div>'
                    f'<div class="an-bar-track"><div class="an-bar-fill" style="width:65%;"></div></div>'
                    f'<div class="an-bar-val">{(_ocr_s_num.mean() if not _ocr_s_num.empty else 0):.2f}s</div></div>'
                    f'<div class="an-bar-row"><div class="an-bar-label">Rata Ekstrak</div>'
                    f'<div class="an-bar-track"><div class="an-bar-fill warn" style="width:48%;"></div></div>'
                    f'<div class="an-bar-val">{(_ext_s_num.mean() if not _ext_s_num.empty else 0):.2f}s</div></div>'
                )
        except Exception:
            pass

    _jra_an = _an.get("by_jra", {})
    _loan_an = _an.get("loans", {})
    _jra_loan_line = (
        f'<div class="an-mini-stats" style="margin-top:0.55rem;margin-bottom:0;">'
        f'<div class="an-mini"><div class="an-mini-l">JRA Aktif</div><div class="an-mini-v">{_jra_an.get("AKTIF", 0)}</div></div>'
        f'<div class="an-mini"><div class="an-mini-l">Usul Musnah</div><div class="an-mini-v">{_jra_an.get("USUL MUSNAH", 0)}</div></div>'
        f'<div class="an-mini"><div class="an-mini-l">Dipinjam / Telat</div><div class="an-mini-v">{_loan_an.get("dipinjam", 0)} / {_loan_an.get("terlambat", 0)}</div></div>'
        f'</div>'
    )

    st.markdown(
        f"""
        <div class="panel-card">
            <div class="section-head">
                <span class="section-title">Analitik Arsip &amp; Evaluasi OCR</span>
                <span class="section-badge">Realtime · Luring</span>
            </div>
            <div class="analytics-grid">
                <div class="an-box">
                    <div class="an-subhead">Distribusi Arsip per Boks &amp; Kondisi Fisik</div>
                    {_boks_rows_html}
                    <div style="height:0.55rem;"></div>
                    <div class="an-subhead">Proporsi Kondisi Berkas</div>
                    {_cond_html}
                </div>
                <div class="an-box">
                    <div class="an-subhead">Kinerja Pipeline OCR &amp; Koreksi HITL</div>
                    <div class="an-mini-stats">
                        <div class="an-mini">
                            <div class="an-mini-l">Sampel Log</div>
                            <div class="an-mini-v">{_ev_count}</div>
                        </div>
                        <div class="an-mini">
                            <div class="an-mini-l">Rata Total</div>
                            <div class="an-mini-v">{_ev_avg_s}</div>
                        </div>
                        <div class="an-mini">
                            <div class="an-mini-l">Tanpa Koreksi</div>
                            <div class="an-mini-v">{_ev_zero_edit}</div>
                        </div>
                    </div>
                    {_ev_detail_html}
                    {_jra_loan_line}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="panel-card">
            <div class="section-head">
                <span class="section-title">Alur Kerja Singkat</span>
                <span class="section-badge">5 Langkah</span>
            </div>
            <div class="stepper-grid">
                <div class="step-box">
                    <div class="step-num">1</div>
                    <div class="step-title">Input Dokumen</div>
                    <div class="step-desc">Unggah foto/PDF atau ambil langsung dari kamera, putar bila miring.</div>
                </div>
                <div class="step-box">
                    <div class="step-num">2</div>
                    <div class="step-title">Olah Citra</div>
                    <div class="step-desc">Grayscale, CLAHE, Gaussian Blur, dan Otsu untuk teks pudar.</div>
                </div>
                <div class="step-box">
                    <div class="step-num">3</div>
                    <div class="step-title">OCR &amp; Ekstraksi</div>
                    <div class="step-desc">PaddleOCR membaca teks, Qwen2.5-3B / Regex memetakan entitas.</div>
                </div>
                <div class="step-box">
                    <div class="step-num">4</div>
                    <div class="step-title">Verifikasi HITL</div>
                    <div class="step-desc">Petugas memeriksa hasil ekstraksi &amp; cek peringatan duplikat.</div>
                </div>
                <div class="step-box">
                    <div class="step-num">5</div>
                    <div class="step-title">Simpan Otomatis</div>
                    <div class="step-desc">Arsip masuk folder boks, Excel 9 kolom, dan MySQL serentak.</div>
                </div>
            </div>
        </div>
        <div class="panel-card">
            <div class="section-head">
                <span class="section-title">Luaran &amp; Keamanan Sistem</span>
                <span class="section-badge">On-Premise</span>
            </div>
            <div class="feature-item"><span class="svg-icon">{_ICON_FOLDER}</span><div><strong>Folder Hierarkis Lokal:</strong> File disimpan rapi ke <code>storage_arsip/{{BOKS}}/[No] Nama (Tahun)/</code>.</div></div>
            <div class="feature-item"><span class="svg-icon">{_ICON_TABLE}</span><div><strong>Rekap Excel &amp; MySQL:</strong> Pencatatan ganda ke <code>rekap_arsip.xlsx</code>, rekap per-boks, dan tabel <code>arsip_siup</code> di phpMyAdmin.</div></div>
            <div class="feature-item"><span class="svg-icon">{_ICON_SHIELD}</span><div><strong>Keamanan Akses:</strong> Login PBKDF2, verifikasi 2FA <strong>Microsoft Authenticator</strong> luring, serta pemulihan sandi.</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# ░░  HALAMAN PENGATURAN PROFIL, TEMA & KEAMANAN 2FA  ░░
# ---------------------------------------------------------------------------
def _render_profile_page() -> None:
    """Render clean Profile Settings, Theme Selector, Password Change, and 2FA/Admin tools."""
    prof_left, prof_right = st.columns(2, gap="large")

    # ── Kolom Kiri: Profil, Tema & Ganti Password ────────────────────────────
    with prof_left:
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="section-head">
                    <span class="section-title">Profil &amp; Tampilan</span>
                    <span class="section-badge">{_current_user['role'].upper()}</span>
                </div>
                <div class="profile-meta-pill">
                    <span class="svg-icon">{_ICON_USER}</span>
                    <strong>@{html.escape(_current_user['username'])}</strong>
                    <span>· Role: {_current_user['role'].upper()}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            with st.form("update_profile_form"):
                new_fullname = st.text_input(
                    "Nama Lengkap Petugas",
                    value=_current_user["full_name"],
                    placeholder="Nama lengkap untuk rekap arsip",
                )
                save_prof_btn = st.form_submit_button("Simpan Nama Profil", use_container_width=True)

            if save_prof_btn:
                ok_p, clean_name, msg_p = update_user_profile(_current_user["id"], new_fullname)
                if ok_p:
                    st.session_state["auth_user"]["full_name"] = clean_name
                    st.session_state["petugas"] = clean_name
                    queue_swal("Profil Diperbarui", msg_p, "success", timer_ms=2400)
                    st.rerun()
                else:
                    queue_swal("Gagal Memperbarui", msg_p, "error")
                    st.rerun()

            st.session_state["prof_theme_radio"] = (
                "Mode Terang"
                if st.session_state.get("ui_theme", "dark") == "light"
                else "Mode Gelap"
            )
            st.radio(
                "Tema Antarmuka",
                options=["Mode Gelap", "Mode Terang"],
                horizontal=True,
                key="prof_theme_radio",
                on_change=_on_theme_radio,
                args=("prof_theme_radio",),
            )

        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

        with st.container(border=True):
            st.markdown(
                """
                <div class="section-head">
                    <span class="section-title">Ubah Password</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.form("change_pwd_form"):
                cur_pw = st.text_input("Password Saat Ini", type="password", key="chg_cur_pw")
                new_pw = st.text_input("Password Baru", type="password", key="chg_new_pw", placeholder="Minimal 6 karakter")
                cfm_pw = st.text_input("Konfirmasi Password Baru", type="password", key="chg_cfm_pw")
                chg_btn = st.form_submit_button("Perbarui Password", use_container_width=True)

            if chg_btn:
                ok_c, msg_c = change_user_password(_current_user["id"], cur_pw, new_pw, cfm_pw)
                if ok_c:
                    queue_swal("Password Diubah", msg_c, "success", timer_ms=2600)
                    st.rerun()
                else:
                    queue_swal("Gagal Ubah Password", msg_c, "error")
                    st.rerun()

    # ── Kolom Kanan: 2FA Microsoft Authenticator & Panel Admin ───────────────
    with prof_right:
        with st.container(border=True):
            _is_2fa = bool(_current_user.get("totp_enabled"))
            st.markdown(
                f"""
                <div class="section-head">
                    <span class="section-title">Authenticator (2FA)</span>
                    <span class="section-badge">{'Aktif' if _is_2fa else 'Nonaktif'}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if _is_2fa:
                st.success("Verifikasi 2FA aktif untuk akun ini.")
                with st.form("disable_2fa_form"):
                    cur_pwd_2fa = st.text_input(
                        "Password Saat Ini",
                        type="password",
                        key="dis_2fa_pwd",
                        placeholder="Konfirmasi password untuk menonaktifkan",
                    )
                    dis_btn = st.form_submit_button("Nonaktifkan 2FA", use_container_width=True)
                if dis_btn:
                    ok_dis, msg_dis = disable_user_totp(_current_user["id"], cur_pwd_2fa)
                    if ok_dis:
                        st.session_state["auth_user"]["totp_enabled"] = False
                        st.session_state["totp_setup_secret"] = ""
                        queue_swal("2FA Dinonaktifkan", msg_dis, "info", timer_ms=2600)
                        st.rerun()
                    else:
                        queue_swal("Gagal Menonaktifkan", msg_dis, "error")
                        st.rerun()
            else:
                st.caption(
                    "Aktifkan kode 6 digit luring dengan **Microsoft Authenticator** "
                    "untuk keamanan login & pemulihan sandi mandiri."
                )
                if not st.session_state.get("totp_setup_secret"):
                    if st.button("Siapkan QR Authenticator", type="primary", use_container_width=True):
                        st.session_state["totp_setup_secret"] = generate_totp_secret()
                        st.rerun()
                else:
                    setup_sec = st.session_state["totp_setup_secret"]
                    qr_png = generate_totp_qr_png(_current_user["username"], setup_sec)
                    if qr_png:
                        st.image(qr_png, caption="Scan di Microsoft Authenticator", width=210)
                    st.caption("Kunci rahasia manual (Akun lain → Masukkan kode):")
                    st.code(setup_sec, language=None)
                    with st.form("enable_2fa_form"):
                        test_otp = st.text_input(
                            "Masukkan Kode 6 Digit",
                            max_chars=6,
                            key="en_2fa_otp",
                            placeholder="123456",
                        )
                        en_btn = st.form_submit_button("Verifikasi & Aktifkan 2FA", use_container_width=True)
                    if en_btn:
                        ok_en, msg_en = enable_user_totp(
                            _current_user["id"], setup_sec, test_otp
                        )
                        if ok_en:
                            st.session_state["auth_user"]["totp_enabled"] = True
                            st.session_state["totp_setup_secret"] = ""
                            queue_swal("2FA Aktif", msg_en, "success", timer_ms=2800)
                            st.rerun()
                        else:
                            queue_swal("Kode Tidak Cocok", msg_en, "error")
                            st.rerun()
                    if st.button("Batal", type="secondary", use_container_width=True):
                        st.session_state["totp_setup_secret"] = ""
                        st.rerun()

    # ── Panel Administrasi & Tata Kelola (Full-Width, Khusus Admin) ─────────
    if _current_user.get("role") == "admin":
        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(
                """
                <div class="section-head">
                    <span class="section-title">Panel Administrasi &amp; Tata Kelola</span>
                    <span class="section-badge">Admin</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            adm_t1, adm_t2, adm_t3, adm_t4 = st.tabs(
                [
                    "Kelola Pengguna",
                    "Reset Password",
                    "Log Aktivitas (Audit)",
                    "Backup & Restore",
                ]
            )

            # Tab 1: Manajemen Pengguna, Peran, Status Aktif & Force Logout
            with adm_t1:
                users_full = list_users_with_sessions()
                if not users_full:
                    st.caption("Tidak ada data akun.")
                else:
                    import pandas as _pd_u

                    u_table = _pd_u.DataFrame(
                        [
                            {
                                "Username": f"@{u['username']}",
                                "Nama Lengkap": u["full_name"],
                                "Peran": u["role"].upper(),
                                "Status": "AKTIF" if u["is_active"] else "NONAKTIF",
                                "2FA": "Aktif" if u["totp_enabled"] else "Nonaktif",
                                "Sesi Aktif": u["active_sessions"],
                            }
                            for u in users_full
                        ]
                    )
                    st.dataframe(u_table, use_container_width=True, hide_index=True)

                    u_labels = {
                        u["username"]: (
                            f"@{u['username']} — {u['full_name']} "
                            f"({u['role'].upper()} · {'Aktif' if u['is_active'] else 'Nonaktif'})"
                        )
                        for u in users_full
                    }
                    sel_u = st.selectbox(
                        "Pilih Pengguna untuk Dikelola",
                        options=list(u_labels.keys()),
                        format_func=lambda k: u_labels[k],
                        key="adm_manage_user_select",
                    )
                    sel_u_obj = next((u for u in users_full if u["username"] == sel_u), None)
                    if sel_u_obj is not None:
                        mc1, mc2, mc3 = st.columns(3)
                        with mc1:
                            new_role_opt = st.selectbox(
                                "Peran Akun",
                                options=["petugas", "admin"],
                                index=1 if sel_u_obj["role"] == "admin" else 0,
                                key=f"adm_role_{sel_u}",
                            )
                            if st.button("Simpan Peran", type="secondary", use_container_width=True, key=f"btn_role_{sel_u}"):
                                ok_r, msg_r = admin_update_user_role(_current_user["id"], sel_u, new_role_opt)
                                if ok_r:
                                    log_audit(_current_user["id"], _current_user["username"], "UPDATE_ROLE", target=sel_u, detail=f"Ubah peran ke {new_role_opt}")
                                    queue_swal("Peran Diperbarui", msg_r, "success", timer_ms=2400)
                                else:
                                    queue_swal("Gagal Ubah Peran", msg_r, "error")
                                st.rerun()
                        with mc2:
                            is_act = bool(sel_u_obj["is_active"])
                            st.caption("Status Akses Akun")
                            if st.button(
                                "Nonaktifkan Akun" if is_act else "Aktifkan Kembali",
                                type="secondary",
                                use_container_width=True,
                                key=f"btn_act_{sel_u}",
                            ):
                                ok_a, msg_a = admin_set_user_active(_current_user["id"], sel_u, not is_act)
                                if ok_a:
                                    log_audit(_current_user["id"], _current_user["username"], "TOGGLE_ACTIVE", target=sel_u, detail="Aktifkan" if not is_act else "Nonaktifkan")
                                    queue_swal("Status Diperbarui", msg_a, "success", timer_ms=2400)
                                else:
                                    queue_swal("Gagal Ubah Status", msg_a, "error")
                                st.rerun()
                        with mc3:
                            st.caption(f"Sesi aktif: {sel_u_obj['active_sessions']}")
                            if st.button(
                                "Force Logout Sesi",
                                type="secondary",
                                disabled=(sel_u_obj["active_sessions"] == 0),
                                use_container_width=True,
                                key=f"btn_fl_{sel_u}",
                            ):
                                ok_f, msg_f = admin_force_logout_user(_current_user["id"], sel_u)
                                if ok_f:
                                    log_audit(_current_user["id"], _current_user["username"], "FORCE_LOGOUT", target=sel_u, detail=msg_f)
                                    queue_swal("Sesi Dicabut", msg_f, "info", timer_ms=2400)
                                else:
                                    queue_swal("Gagal Force Logout", msg_f, "error")
                                st.rerun()

            # Tab 2: Reset Password Akun
            with adm_t2:
                all_users = list_users()
                if not all_users:
                    st.caption("Tidak ada data akun.")
                else:
                    labels = {
                        u["username"]: f"@{u['username']} — {u['full_name']} ({u['role']})"
                        for u in all_users
                    }
                    target_uname = st.selectbox(
                        "Pilih Akun",
                        options=list(labels.keys()),
                        format_func=lambda k: labels[k],
                        key="adm_target_select",
                    )
                    with st.form("admin_reset_pwd_form"):
                        adm_new_pwd = st.text_input(
                            "Password Baru",
                            type="password",
                            key="adm_new_pwd",
                            placeholder="Minimal 6 karakter",
                        )
                        adm_confirm = st.text_input(
                            "Konfirmasi Password Baru",
                            type="password",
                            key="adm_confirm",
                            placeholder="Ulangi password baru",
                        )
                        adm_submit = st.form_submit_button("Reset Password Akun", use_container_width=True)

                    if adm_submit:
                        ok_adm, msg_adm = admin_reset_user_password(
                            _current_user["id"],
                            target_uname,
                            adm_new_pwd,
                            adm_confirm,
                        )
                        if ok_adm:
                            log_audit(_current_user["id"], _current_user["username"], "RESET_PASSWORD", target=target_uname, detail="Reset password oleh Admin")
                            queue_swal("Password Direset", msg_adm, "success", timer_ms=2600)
                            st.rerun()
                        else:
                            queue_swal("Reset Gagal", msg_adm, "error")
                            st.rerun()

            # Tab 3: Log Aktivitas Pegawai (Audit Trail)
            with adm_t3:
                _act_opts = [
                    "SEMUA", "LOGIN", "LOGOUT", "SAVE_ARSIP", "EDIT_ARSIP", "DELETE_ARSIP",
                    "RESET_PASSWORD", "UPDATE_ROLE", "TOGGLE_ACTIVE", "FORCE_LOGOUT",
                    "BACKUP_RESTORE",
                ]
                ac1, ac2 = st.columns([1.2, 1])
                with ac1:
                    _act_filter = st.selectbox("Filter Jenis Aktivitas", options=_act_opts, key="audit_action_filter")
                _audit_rows = get_audit_logs(limit=150, action_filter=_act_filter)
                if not _audit_rows:
                    st.caption("Belum ada catatan log aktivitas pada filter ini.")
                else:
                    import pandas as _pd_a

                    _aud_df = _pd_a.DataFrame(_audit_rows)
                    _aud_df = _aud_df.rename(
                        columns={
                            "created_at": "Waktu",
                            "username": "Pengguna",
                            "action": "Aksi",
                            "target": "Target",
                            "detail": "Keterangan",
                        }
                    )[["Waktu", "Pengguna", "Aksi", "Target", "Keterangan"]]
                    with ac2:
                        st.markdown("<div style='height:1.45rem;'></div>", unsafe_allow_html=True)
                        st.download_button(
                            label="Unduh Log Audit (.csv)",
                            data=_aud_df.to_csv(index=False).encode("utf-8"),
                            file_name="audit_log_skip.csv",
                            mime="text/csv",
                            use_container_width=True,
                        )
                    st.dataframe(_aud_df, use_container_width=True, hide_index=True)

            # Tab 4: Backup & Restore Sekali Klik
            with adm_t4:
                bk_left, bk_right = st.columns(2, gap="large")
                with bk_left:
                    st.markdown('<div class="sb-label" style="margin-top:0;">Ekspor Backup Lengkap</div>', unsafe_allow_html=True)
                    st.caption(
                        "Mencakup dump data MySQL (users, arsip_siup, audit_logs), "
                        "rekap_arsip.xlsx, evaluasi_log.csv, dan salinan folder storage_arsip/."
                    )
                    inc_files = st.checkbox("Sertakan file scan dokumen fisik (storage_arsip/)", value=True, key="bk_include_files")
                    try:
                        _bk_bytes = build_full_backup_zip(
                            EXCEL_PATH,
                            EVAL_LOG_PATH,
                            STORAGE_ROOT,
                            include_files=inc_files,
                        )
                    except Exception as _bk_err:
                        _bk_bytes = None
                        st.warning(f"Gagal menyusun paket backup: {_bk_err}")
                    if _bk_bytes:
                        _bk_name = f"backup_skip_{datetime.now().strftime('%Y%m%d_%H%M')}.zip"
                        st.download_button(
                            label="Unduh Paket Backup (.zip)",
                            data=_bk_bytes,
                            file_name=_bk_name,
                            mime="application/zip",
                            use_container_width=True,
                        )
                with bk_right:
                    st.markdown('<div class="sb-label" style="margin-top:0;">Restore dari Backup (.zip)</div>', unsafe_allow_html=True)
                    rs_file = st.file_uploader(
                        "Unggah file backup_skip_*.zip",
                        type=["zip"],
                        key="adm_restore_uploader",
                        label_visibility="collapsed",
                    )
                    rs_mode = st.radio(
                        "Mode Restore",
                        options=["merge", "replace"],
                        format_func=lambda m: "Gabung (Lewati duplikat)" if m == "merge" else "Ganti Total (Timpa arsip_siup)",
                        horizontal=True,
                        key="adm_restore_mode",
                    )
                    rs_confirm = st.checkbox("Saya yakin ingin memulihkan data dari paket backup ini", value=False, key="adm_restore_confirm")
                    if st.button(
                        "Jalankan Restore Backup",
                        type="primary",
                        disabled=(rs_file is None or not rs_confirm),
                        use_container_width=True,
                    ):
                        ok_rs, msg_rs = restore_from_backup_zip(
                            rs_file.getvalue(),
                            EXCEL_PATH,
                            EVAL_LOG_PATH,
                            STORAGE_ROOT,
                            mode=rs_mode,
                        )
                        if ok_rs:
                            log_audit(_current_user["id"], _current_user["username"], "BACKUP_RESTORE", target=rs_mode, detail=msg_rs)
                            st.session_state["nomor_berkas"] = _sync_berkas_for_boks(st.session_state["nomor_boks"])
                            queue_swal("Restore Berhasil", msg_rs, "success", timer_ms=3200)
                        else:
                            queue_swal("Restore Gagal", msg_rs, "error")
                        st.rerun()


# ---------------------------------------------------------------------------
# ░░  HALAMAN KEARSIPAN & LAYANAN (JRA, PEMINJAMAN, BERITA ACARA, IMPOR)  ░░
# ---------------------------------------------------------------------------
def _render_kearsipan_page() -> None:
    """Unified institutional archive lifecycle hub (4 clean tabs)."""
    with st.container(border=True):
        st.markdown(
            """
            <div class="section-head">
                <span class="section-title">Layanan &amp; Tata Kelola Kearsipan</span>
                <span class="section-badge">Siklus Hidup Arsip</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        kt1, kt2, kt3, kt4 = st.tabs(
            [
                "Retensi Arsip (JRA)",
                "Peminjaman Berkas Fisik",
                "Berita Acara Resmi (PDF)",
                "Impor Excel Lama",
            ]
        )

        all_rec = get_arsip_records(None, limit=1000)

        # ── Tab 1: Jadwal Retensi Arsip (JRA) ────────────────────────────────
        with kt1:
            jc1, jc2, jc3 = st.columns([1, 1, 1.4])
            with jc1:
                act_y = st.number_input(
                    "Batas Retensi Aktif (Tahun)",
                    min_value=1,
                    max_value=25,
                    value=int(st.session_state.get("jra_active_years", 5)),
                    step=1,
                    key="jra_act_in",
                )
                st.session_state["jra_active_years"] = int(act_y)
            with jc2:
                inact_y = st.number_input(
                    "Batas Retensi Inaktif (Tahun)",
                    min_value=int(act_y) + 1,
                    max_value=50,
                    value=max(int(act_y) + 1, int(st.session_state.get("jra_inactive_years", 10))),
                    step=1,
                    key="jra_inact_in",
                )
                st.session_state["jra_inactive_years"] = int(inact_y)
            with jc3:
                jra_filter = st.selectbox(
                    "Filter Status Retensi",
                    options=["Semua", "AKTIF", "INAKTIF", "USUL MUSNAH", "TIDAK DIKETAHUI"],
                    key="jra_status_filter",
                )

            jra_counts = {"AKTIF": 0, "INAKTIF": 0, "USUL MUSNAH": 0, "TIDAK DIKETAHUI": 0}
            jra_rows = []
            for r in all_rec:
                j_st, age = compute_jra_status(r.get("tahun", "-"), int(act_y), int(inact_y))
                jra_counts[j_st] = jra_counts.get(j_st, 0) + 1
                if jra_filter != "Semua" and j_st != jra_filter:
                    continue
                jra_rows.append(
                    {
                        "Boks": r.get("nomor_boks", ""),
                        "Berkas": f"#{r.get('nomor_berkas', '')}",
                        "Jenis": r.get("jenis_dokumen", "SIUP"),
                        "Uraian Informasi": r.get("uraian_informasi", ""),
                        "Tahun": r.get("tahun", "-"),
                        "Umur (Thn)": "-" if age is None else age,
                        "Status JRA": j_st,
                        "Kondisi": r.get("tingkat_perkembangan", "BAIK"),
                    }
                )

            st.markdown(
                f"""
                <div class="kpi-grid" style="margin-top:0.35rem;">
                    <div class="stat-card">
                        <div class="stat-label">Arsip Aktif (≤ {act_y} thn)</div>
                        <div class="stat-value">{jra_counts['AKTIF']}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Arsip Inaktif ({act_y + 1}–{inact_y} thn)</div>
                        <div class="stat-value">{jra_counts['INAKTIF']}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Usul Musnah (&gt; {inact_y} thn)</div>
                        <div class="stat-value">{jra_counts['USUL MUSNAH']}</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Tahun Belum Diisi</div>
                        <div class="stat-value">{jra_counts['TIDAK DIKETAHUI']}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if not jra_rows:
                st.caption("Belum ada arsip yang sesuai filter status retensi ini.")
            else:
                import pandas as _pd_jra

                jra_df = _pd_jra.DataFrame(jra_rows)
                st.dataframe(jra_df, use_container_width=True, hide_index=True)
                st.download_button(
                    label="Unduh Daftar Retensi JRA (.csv)",
                    data=jra_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"daftar_retensi_jra_{datetime.now().strftime('%Y%m%d')}.csv",
                    mime="text/csv",
                    use_container_width=False,
                )

        # ── Tab 2: Peminjaman & Pengembalian Berkas Fisik ───────────────────
        with kt2:
            loans_all = list_peminjaman(None, limit=200)
            active_loans = [l for l in loans_all if l["status"] == "DIPINJAM"]
            overdue_cnt = sum(1 for l in active_loans if l["status_display"] == "TERLAMBAT")

            st.markdown(
                f"""
                <div class="kpi-grid" style="margin-top:0.2rem;">
                    <div class="stat-card">
                        <div class="stat-label">Sedang Dipinjam</div>
                        <div class="stat-value">{len(active_loans)}</div>
                        <div class="stat-sub">Berkas fisik di luar boks</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Terlambat Kembali</div>
                        <div class="stat-value">{overdue_cnt}</div>
                        <div class="stat-sub">Melewati tanggal jatuh tempo</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">Total Riwayat Pinjam</div>
                        <div class="stat-value">{len(loans_all)}</div>
                        <div class="stat-sub">Tercatat di MySQL</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            lp_left, lp_right = st.columns([1, 1.35], gap="large")
            with lp_left:
                st.markdown('<div class="sb-label" style="margin-top:0;">Catat Peminjaman Baru</div>', unsafe_allow_html=True)
                if not all_rec:
                    st.caption("Belum ada arsip tersimpan untuk dipinjam.")
                else:
                    rec_map = {
                        int(r["id"]): (
                            f"{r['nomor_boks']} #{r['nomor_berkas']} · "
                            f"{str(r['uraian_informasi'])[:42]} ({r['tahun']})"
                        )
                        for r in all_rec
                    }
                    with st.form("loan_create_form"):
                        l_arsip_id = st.selectbox(
                            "Pilih Berkas Arsip",
                            options=list(rec_map.keys()),
                            format_func=lambda rid: rec_map[rid],
                        )
                        l_nama = st.text_input("Nama Peminjam", placeholder="Nama pegawai / peminjam")
                        l_unit = st.text_input("Unit / Bagian", placeholder="Contoh: Subbag Umum / Keuangan")
                        l_due = st.date_input(
                            "Tanggal Jatuh Tempo Kembali",
                            value=date.today() + timedelta(days=7),
                            min_value=date.today(),
                        )
                        l_note = st.text_input("Keperluan / Catatan", placeholder="Opsional")
                        l_sub = st.form_submit_button("Catat Peminjaman Berkas", use_container_width=True)

                    if l_sub:
                        ok_l, msg_l = create_peminjaman(
                            l_arsip_id,
                            l_nama,
                            l_unit,
                            _current_user["full_name"],
                            l_due.isoformat(),
                            l_note,
                        )
                        if ok_l:
                            log_audit(_current_user["id"], _current_user["username"], "LOAN_OUT", target=rec_map.get(l_arsip_id, ""), detail=f"Peminjam: {l_nama} ({l_unit}), tempo {l_due}")
                            queue_swal("Peminjaman Dicatat", msg_l, "success", timer_ms=2600)
                        else:
                            queue_swal("Peminjaman Gagal", msg_l, "warning")
                        st.rerun()

            with lp_right:
                st.markdown('<div class="sb-label" style="margin-top:0;">Daftar Peminjaman &amp; Pengembalian</div>', unsafe_allow_html=True)
                if not loans_all:
                    st.caption("Belum ada catatan peminjaman berkas fisik.")
                else:
                    import pandas as _pd_ln

                    ln_df = _pd_ln.DataFrame(
                        [
                            {
                                "ID": l["id"],
                                "Berkas": f"{l['nomor_boks']} #{l['nomor_berkas']} · {str(l['uraian_informasi'])[:28]}",
                                "Peminjam": f"{l['peminjam_nama']} ({l['peminjam_unit'] or '-'})",
                                "Pinjam": str(l["tanggal_pinjam"]),
                                "Tempo": str(l["jatuh_tempo"]),
                                "Kembali": str(l["tanggal_kembali"] or "-"),
                                "Status": l["status_display"],
                            }
                            for l in loans_all
                        ]
                    )
                    st.dataframe(ln_df, use_container_width=True, hide_index=True)

                    if active_loans:
                        ret_map = {
                            int(l["id"]): (
                                f"#{l['id']} · {l['nomor_boks']} #{l['nomor_berkas']} — "
                                f"{l['peminjam_nama']} ({l['status_display']})"
                            )
                            for l in active_loans
                        }
                        sel_ret = st.selectbox(
                            "Pilih Peminjaman untuk Dikembalikan",
                            options=list(ret_map.keys()),
                            format_func=lambda lid: ret_map[lid],
                            key="loan_return_select",
                        )
                        if st.button("Tandai Berkas Sudah Dikembalikan", type="primary", use_container_width=True):
                            ok_rt, msg_rt = mark_peminjaman_returned(sel_ret)
                            if ok_rt:
                                log_audit(_current_user["id"], _current_user["username"], "LOAN_RETURN", target=ret_map.get(sel_ret, ""), detail="Berkas dikembalikan")
                                queue_swal("Berkas Dikembalikan", msg_rt, "success", timer_ms=2400)
                            else:
                                queue_swal("Gagal", msg_rt, "error")
                            st.rerun()

        # ── Tab 3: Berita Acara Resmi (PDF Bertanda Tangan) ─────────────────
        with kt3:
            boks_choices = sorted({str(r["nomor_boks"]) for r in all_rec if r.get("nomor_boks")})
            if st.session_state["nomor_boks"] not in boks_choices:
                boks_choices.insert(0, st.session_state["nomor_boks"])
            ba_scope_opts = ["Semua Boks"] + boks_choices

            bc1, bc2 = st.columns(2, gap="large")
            with bc1:
                ba_scope = st.selectbox("Cakupan Berita Acara", options=ba_scope_opts, index=min(1, len(ba_scope_opts) - 1), key="ba_scope_sel")
                ba_nomor = st.text_input(
                    "Nomor Berita Acara",
                    value=f"BA/SKIP/{datetime.now().strftime('%Y%m%d')}/001",
                    key="ba_nomor_in",
                )
                ba_unit = st.text_input(
                    "Nama Unit Kerja / Instansi",
                    value="Unit Kearsipan Internal Pegawai",
                    key="ba_unit_in",
                )
            with bc2:
                ba_petugas = st.text_input(
                    "Nama Petugas Pelaksana",
                    value=_current_user["full_name"],
                    key="ba_petugas_in",
                )
                ba_pejabat = st.text_input(
                    "Nama Pejabat / Atasan Penandatangan",
                    value="Kepala Bagian Umum & Kearsipan",
                    key="ba_pejabat_in",
                )
                ba_jabatan = st.text_input(
                    "Jabatan Penandatangan",
                    value="Kepala Unit Kearsipan Internal",
                    key="ba_jabatan_in",
                )

            ba_rows = all_rec if ba_scope == "Semua Boks" else [r for r in all_rec if str(r.get("nomor_boks")) == ba_scope]
            st.caption(f"Lampiran mencakup **{len(ba_rows)} berkas arsip** pada cakupan **{ba_scope}**.")
            try:
                ba_pdf = build_berita_acara_pdf(
                    scope_label=ba_scope,
                    records=ba_rows,
                    petugas_nama=ba_petugas,
                    pejabat_nama=ba_pejabat,
                    pejabat_jabatan=ba_jabatan,
                    unit_kerja=ba_unit,
                    nomor_ba=ba_nomor,
                    active_years=int(st.session_state.get("jra_active_years", 5)),
                    inactive_years=int(st.session_state.get("jra_inactive_years", 10)),
                )
            except Exception as ba_err:
                ba_pdf = None
                st.error(f"Gagal menyusun PDF Berita Acara: {ba_err}")

            if ba_pdf:
                ba_slug = sanitize(ba_scope) or "SEMUA"
                st.download_button(
                    label="Unduh Berita Acara Resmi (PDF)",
                    data=ba_pdf,
                    file_name=f"berita_acara_{ba_slug}_{datetime.now().strftime('%Y%m%d')}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )

        # ── Tab 4: Impor Massal Excel Lama (Bulk Import .xlsx) ──────────────
        with kt4:
            st.caption(
                "Unggah file `.xlsx` rekap arsip lama (kolom fleksibel: `URAIAN INFORMASI` / `NAMA PERUSAHAAN`, "
                "`ALAMAT`, `TAHUN`, `KONDISI`, `NOMOR BOKS`, `NOMOR BERKAS`, `PETUGAS`). "
                "Baris duplikat pada boks & tahun yang sama otomatis dilewati."
            )
            ic1, ic2 = st.columns(2)
            with ic1:
                imp_boks = st.text_input("Boks Default (jika kolom Boks kosong)", value=st.session_state["nomor_boks"], key="imp_def_boks")
            with ic2:
                imp_dtype = st.selectbox(
                    "Jenis Dokumen Default",
                    options=list(DOCUMENT_TYPES.keys()),
                    format_func=lambda k: DOCUMENT_TYPES[k]["label"],
                    key="imp_def_dtype",
                )
            imp_file = st.file_uploader(
                "Pilih file Excel (.xlsx)",
                type=["xlsx"],
                key="bulk_excel_uploader",
            )
            if imp_file is not None:
                if st.button("Mulai Impor ke MySQL & Sinkron Excel", type="primary", use_container_width=True):
                    ok_i, ins_n, skip_n, msg_i = import_excel_records(
                        imp_file.getvalue(),
                        user_id=_current_user["id"],
                        default_petugas=_current_user["full_name"],
                        default_boks=imp_boks,
                        default_doc_type=imp_dtype,
                    )
                    if ok_i:
                        try:
                            _sync_excels_from_mysql(imp_boks)
                        except Exception:
                            pass
                        log_audit(_current_user["id"], _current_user["username"], "BULK_IMPORT", target=imp_file.name, detail=msg_i)
                        st.session_state["nomor_berkas"] = _sync_berkas_for_boks(st.session_state["nomor_boks"])
                        queue_swal("Impor Excel Selesai", msg_i, "success", timer_ms=3200)
                    else:
                        queue_swal("Impor Gagal", msg_i, "error")
                    st.rerun()


# ---------------------------------------------------------------------------
# ░░  CONTEXT-AWARE PAGE HEADER  ░░
# ---------------------------------------------------------------------------
_active_page = st.session_state.get("active_page", "Dashboard")
_page_meta = {
    "Dashboard": ("Beranda", "Ringkasan sistem digitalisasi arsip SIUP & status operasional"),
    "Scanner":   ("Scan & Verifikasi Arsip", "Unggah dokumen, jalankan OCR/AI, lalu verifikasi sebelum disimpan"),
    "Kearsipan": ("Kearsipan & Layanan", "Jadwal retensi (JRA), peminjaman berkas fisik, berita acara resmi, dan impor Excel"),
    "Profil":    ("Profil & Keamanan", "Kelola akun petugas, tema antarmuka, kata sandi, 2FA, dan administrasi"),
}
_p_title, _p_sub = _page_meta.get(_active_page, _page_meta["Dashboard"])

st.markdown(
    f"""
    <div class="page-header">
        <div>
            <div class="page-title">{_p_title}</div>
            <div class="page-sub">{_p_sub}</div>
        </div>
        <div class="header-pill">
            <span class="svg-icon">{_ICON_BOX}</span>
            <strong>{html.escape(st.session_state['nomor_boks'])}</strong>
            <span>· Berkas #{st.session_state['nomor_berkas']}</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if _active_page == "Dashboard":
    _render_dashboard()
    st.stop()
elif _active_page == "Kearsipan":
    _render_kearsipan_page()
    st.stop()
elif _active_page == "Profil":
    _render_profile_page()
    st.stop()

# ---------------------------------------------------------------------------
# ░░  MAIN WORKSPACE — 2 KOLOM  ░░
# ---------------------------------------------------------------------------
col_left, col_right = st.columns([10, 11], gap="large")

# ═══════════════════════════════════════════════════
# KOLOM KIRI — Input Dokumen & Pratinjau
# ═══════════════════════════════════════════════════
with col_left:

    with st.container(border=True):
        st.markdown(
            """
            <div class="section-head">
                <span class="section-title">1 · Input Dokumen</span>
                <span class="section-badge">Step 1</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        tab_upload, tab_camera = st.tabs(["Unggah Berkas", "Kamera"])

        camera_source = None

        with tab_upload:
            uploaded_files = st.file_uploader(
                "Pilih satu atau beberapa file",
                type=["jpg", "jpeg", "png", "bmp", "tiff", "pdf"],
                accept_multiple_files=True,
                key=f"upload_{st.session_state['image_key']}",
                label_visibility="collapsed",
                help="Dapat mengunggah 1 atau banyak file sekaligus (Batch Queue). PDF multi-halaman: halaman pertama diproses.",
            )
            if uploaded_files:
                items = []
                for uf in uploaded_files:
                    raw_b = uf.getvalue()
                    if not raw_b:
                        continue
                    fname = getattr(uf, "name", "dokumen.jpg")
                    items.append(
                        {
                            "name": fname,
                            "bytes": raw_b,
                            "ext": Path(fname).suffix.lstrip(".").lower() or "jpg",
                            "sig": f"{fname}:{len(raw_b)}",
                        }
                    )
                new_batch_sig = "|".join(it["sig"] for it in items)
                if items and new_batch_sig != st.session_state.get("batch_sig", ""):
                    st.session_state["batch_queue"] = items
                    st.session_state["batch_index"] = 0
                    st.session_state["batch_sig"]   = new_batch_sig
                    if not _load_doc_item_into_session(items[0]):
                        st.error(f"Gagal memuat file '{items[0]['name']}'. Pastikan format valid.")

        with tab_camera:
            camera_snap = st.camera_input(
                "Foto",
                key=f"cam_{st.session_state['image_key']}",
                label_visibility="collapsed",
            )
            if camera_snap is not None:
                camera_source = camera_snap

        if camera_source is not None and hasattr(camera_source, "getvalue"):
            raw = camera_source.getvalue()
            fname = getattr(camera_source, "name", "photo.jpg")
            file_sig = f"cam:{fname}:{len(raw)}"
            if raw and file_sig != st.session_state.get("loaded_file_sig", ""):
                st.session_state["batch_queue"] = []
                st.session_state["batch_index"] = 0
                st.session_state["batch_sig"]   = ""
                cam_item = {
                    "name": fname,
                    "bytes": raw,
                    "ext": Path(fname).suffix.lstrip(".").lower() or "jpg",
                    "sig": file_sig,
                }
                if not _load_doc_item_into_session(cam_item):
                    st.error("Gagal memuat foto kamera.")

        # Kontrol Antrean Batch (jika lebih dari 1 berkas diunggah sekaligus)
        _b_queue = st.session_state.get("batch_queue") or []
        _b_idx = int(st.session_state.get("batch_index", 0))
        if len(_b_queue) > 1 and 0 <= _b_idx < len(_b_queue):
            _cur_item = _b_queue[_b_idx]
            st.markdown(
                f"""
                <div class="batch-bar">
                    <span><strong>Antrean Batch</strong> · Dokumen {_b_idx + 1} dari {len(_b_queue)}</span>
                    <span style="opacity:0.85;">{html.escape(_cur_item['name'])}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            bq1, bq2 = st.columns(2)
            with bq1:
                if st.button(
                    "Sebelumnya",
                    type="secondary",
                    disabled=(_b_idx <= 0),
                    key="batch_prev_btn",
                    use_container_width=True,
                ):
                    st.session_state["batch_index"] = _b_idx - 1
                    _load_doc_item_into_session(_b_queue[_b_idx - 1])
                    st.rerun()
            with bq2:
                if st.button(
                    "Lewati Berikutnya",
                    type="secondary",
                    disabled=(_b_idx >= len(_b_queue) - 1),
                    key="batch_next_btn",
                    use_container_width=True,
                ):
                    st.session_state["batch_index"] = _b_idx + 1
                    _load_doc_item_into_session(_b_queue[_b_idx + 1])
                    st.rerun()

        # Tampilkan preview + kontrol PDF multi-halaman, rotasi, auto-deskew & crop
        preview_img = st.session_state.get("last_image")
        if preview_img is not None:
            _pdf_cnt = int(st.session_state.get("pdf_page_count", 0))
            if st.session_state.get("source_ext") == "pdf" and _pdf_cnt > 1:
                pc1, pc2 = st.columns([1, 1.35])
                with pc1:
                    _cur_p = int(st.session_state.get("pdf_page_index", 0))
                    _new_p = st.selectbox(
                        f"Halaman PDF ({_pdf_cnt} hal.)",
                        options=list(range(_pdf_cnt)),
                        index=min(_cur_p, _pdf_cnt - 1),
                        format_func=lambda i: f"Halaman {i + 1} dari {_pdf_cnt}",
                        key="pdf_page_select",
                    )
                    if _new_p != _cur_p:
                        _rendered_p = render_pdf_page(st.session_state["orig_bytes"], _new_p)
                        if _rendered_p is not None:
                            st.session_state["pdf_page_index"]    = _new_p
                            st.session_state["orig_image"]        = _rendered_p
                            st.session_state["last_image"]        = _rendered_p
                            st.session_state["processed_preview"] = None
                            st.session_state["rotation_deg"]      = 0
                            st.rerun()
                with pc2:
                    st.markdown("<div style='height:1.45rem;'></div>", unsafe_allow_html=True)
                    st.session_state["pdf_ocr_all_pages"] = st.checkbox(
                        "Gabung OCR semua halaman (maks. 5)",
                        value=bool(st.session_state.get("pdf_ocr_all_pages", False)),
                        key="pdf_ocr_all_chk",
                    )

            st.image(
                resize_for_display(preview_img, max_width=680),
                use_container_width=True,
            )
            rot_c1, rot_c2, rot_c3 = st.columns(3)
            with rot_c1:
                if st.button("Putar 90°", type="secondary", use_container_width=True):
                    rotated = rotate_image(preview_img, 90)
                    st.session_state["last_image"]        = rotated
                    st.session_state["processed_preview"] = None
                    st.session_state["rotation_deg"]      = (st.session_state["rotation_deg"] + 90) % 360
                    if st.session_state["source_ext"] != "pdf":
                        st.session_state["source_bytes"] = _image_to_bytes(rotated, st.session_state["source_ext"])
                    st.rerun()
            with rot_c2:
                if st.button("Auto-Deskew", type="secondary", use_container_width=True):
                    deskewed, deg = deskew_image(preview_img)
                    if abs(deg) >= 0.4:
                        st.session_state["last_image"]        = deskewed
                        st.session_state["processed_preview"] = None
                        if st.session_state["source_ext"] != "pdf":
                            st.session_state["source_bytes"] = _image_to_bytes(deskewed, st.session_state["source_ext"])
                        queue_swal("Auto-Deskew Selesai", f"Kemiringan dokumen diluruskan ({deg:+.1f}°).", "success", timer_ms=2200)
                    else:
                        queue_swal("Orientasi Sudah Lurus", "Tidak terdeteksi kemiringan signifikan pada dokumen.", "info", timer_ms=2000)
                    st.rerun()
            with rot_c3:
                if st.button(
                    "Reset Citra",
                    type="secondary",
                    use_container_width=True,
                ):
                    st.session_state["last_image"]        = st.session_state["orig_image"]
                    st.session_state["source_bytes"]      = st.session_state["orig_bytes"]
                    st.session_state["processed_preview"] = None
                    st.session_state["rotation_deg"]      = 0
                    st.rerun()

            with st.expander("Potong Area Dokumen (Crop Margin)"):
                cr1, cr2 = st.columns(2)
                with cr1:
                    c_left = st.slider("Kiri (%)", 0, 35, 0, key="crop_l")
                    c_top  = st.slider("Atas (%)", 0, 35, 0, key="crop_t")
                with cr2:
                    c_right  = st.slider("Kanan (%)", 0, 35, 0, key="crop_r")
                    c_bottom = st.slider("Bawah (%)", 0, 35, 0, key="crop_b")
                if st.button(
                    "Terapkan Crop",
                    type="secondary",
                    disabled=(c_left == 0 and c_right == 0 and c_top == 0 and c_bottom == 0),
                    use_container_width=True,
                ):
                    cropped = crop_image_margins(preview_img, c_left, c_right, c_top, c_bottom)
                    st.session_state["last_image"]        = cropped
                    st.session_state["processed_preview"] = None
                    if st.session_state["source_ext"] != "pdf":
                        st.session_state["source_bytes"] = _image_to_bytes(cropped, st.session_state["source_ext"])
                    queue_swal("Crop Diterapkan", f"Area dokumen dipotong ({cropped.size[0]}×{cropped.size[1]} px).", "success", timer_ms=2000)
                    st.rerun()
        else:
            _ico_scan_doc = (
                '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" '
                'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
                '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
                '<polyline points="14 2 14 8 20 8"/>'
                '<line x1="8" y1="13" x2="16" y2="13"/>'
                '<line x1="8" y1="17" x2="13" y2="17"/>'
                '</svg>'
            )
            st.markdown(
                f"""
                <div class="doc-placeholder">
                    <div class="doc-placeholder-icon">{_ico_scan_doc}</div>
                    <div class="doc-placeholder-title">Pratinjau Dokumen SIUP</div>
                    <div class="doc-placeholder-sub">
                        Unggah 1 atau beberapa berkas (Batch Queue), atau foto lewat tab Kamera.
                    </div>
                    <div class="doc-placeholder-tags">
                        <span class="doc-tag">JPG · PNG · PDF</span>
                        <span class="doc-tag">Multi-File Batch</span>
                        <span class="doc-tag">Rotasi 90°</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        has_doc = preview_img is not None
        process_btn = st.button(
            "Ekstrak Data Arsip",
            type="primary",
            disabled=not has_doc,
            use_container_width=True,
        )

    # Kartu 2 Kolom Kiri — Pengaturan Pra-pemrosesan & Panduan Cepat
    with st.container(border=True):
        st.markdown(
            """
            <div class="section-head">
                <span class="section-title">Pengaturan Pemrosesan</span>
                <span class="section-badge">Pra-OCR</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        _mode_keys = list(PREPROCESS_MODES.keys())
        _cur_mode = st.session_state.get("preprocess_mode", "otsu")
        if _cur_mode not in PREPROCESS_MODES:
            _cur_mode = "otsu"
        _dtype_keys = list(DOCUMENT_TYPES.keys())
        _cur_dtype = st.session_state.get("doc_type", "SIUP")
        if _cur_dtype not in DOCUMENT_TYPES:
            _cur_dtype = "SIUP"

        pm_c1, pm_c2 = st.columns(2)
        with pm_c1:
            _sel_dtype = st.selectbox(
                "Jenis Dokumen",
                options=_dtype_keys,
                index=_dtype_keys.index(_cur_dtype),
                format_func=lambda k: DOCUMENT_TYPES[k]["label"],
                key="doc_type_select",
            )
            st.session_state["doc_type"] = _sel_dtype
        with pm_c2:
            _sel_mode = st.selectbox(
                "Mode Pra-pemrosesan",
                options=_mode_keys,
                index=_mode_keys.index(_cur_mode),
                format_func=lambda m: PREPROCESS_MODES[m]["label"],
                key="preprocess_mode_select",
            )
            st.session_state["preprocess_mode"] = _sel_mode

        _mode_desc = PREPROCESS_MODES[_sel_mode]["desc"]
        _ai_engine_lbl = "Qwen2.5-3B (Lokal)" if ollama_ok else "Regex Fallback"
        _ico_chk = (
            '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
            '<polyline points="20 6 9 17 4 12"/></svg>'
        )
        st.markdown(
            f"""
            <div class="prep-hint">{html.escape(_mode_desc)}</div>
            <div class="pipe-mini-grid">
                <div class="pipe-mini-card">
                    <div class="pipe-mini-label">Mesin OCR</div>
                    <div class="pipe-mini-val">{html.escape(ocr_label)}</div>
                </div>
                <div class="pipe-mini-card">
                    <div class="pipe-mini-label">Ekstraksi Entitas</div>
                    <div class="pipe-mini-val">{html.escape(_ai_engine_lbl)}</div>
                </div>
            </div>
            <div class="scan-tips">
                <div class="scan-tip-row">
                    <span class="scan-tip-ico">{_ico_chk}</span>
                    <span>Gunakan <strong>Putar 90°</strong> bila posisi miring, atau mode <strong>Ringan (CLAHE)</strong> untuk teks berstempel.</span>
                </div>
                <div class="scan-tip-row">
                    <span class="scan-tip-ico">{_ico_chk}</span>
                    <span>Unggah banyak file sekaligus untuk memproses <strong>Antrean Batch</strong> secara beruntun.</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Timing badge (jika baru selesai ekstrak)
    timings = st.session_state.get("last_timings") or {}
    if timings:
        st.caption(
            f"Total: {timings['total']:.2f} dtk · "
            f"Pre-process: {timings['pre']:.2f} dtk · "
            f"OCR: {timings['ocr']:.2f} dtk · "
            f"Ekstrak: {timings['ext']:.2f} dtk"
        )

    # Pratinjau Before vs After Pra-pemrosesan
    proc_img = st.session_state.get("processed_preview")
    if preview_img is not None and proc_img is not None:
        _last_mode = st.session_state.get("last_preprocess_mode", "otsu")
        _after_cap = PREPROCESS_MODES.get(_last_mode, PREPROCESS_MODES["otsu"])["short"]
        with st.expander("Pratinjau Hasil Pra-pemrosesan (Before vs After)"):
            b_col, a_col = st.columns(2)
            with b_col:
                st.caption("Citra Asli")
                st.image(resize_for_display(preview_img, max_width=400), use_container_width=True)
            with a_col:
                st.caption(_after_cap)
                st.image(resize_for_display(proc_img, max_width=400), use_container_width=True)

    # OCR text expander
    if st.session_state["ocr_text"]:
        method = st.session_state.get("extract_method", "")
        method_label = {
            "ollama": "AI · qwen2.5:3b",
            "regex":  "Regex fallback",
            "empty":  "Tidak ada teks",
        }.get(method, method)

        with st.expander(f"Teks OCR mentah  ·  Metode: {method_label}"):
            st.text_area(
                "raw",
                value=st.session_state["ocr_text"],
                height=160,
                disabled=True,
                label_visibility="collapsed",
            )

# ---------------------------------------------------------------------------
# PIPELINE — dijalankan saat tombol Ekstrak ditekan
# ---------------------------------------------------------------------------
if process_btn:
    source = st.session_state.get("last_image")
    if source is None:
        st.error("Tidak ada gambar.")
    else:
        bar = st.progress(0, text="Pre-processing…")
        try:
            t_start = time.perf_counter()

            # 1. Pre-process (sesuai mode pilihan pegawai) + dukungan PDF multi-halaman
            active_prep_mode = st.session_state.get("preprocess_mode", "otsu")
            is_multi_pdf = (
                st.session_state.get("source_ext") == "pdf"
                and int(st.session_state.get("pdf_page_count", 0)) > 1
                and bool(st.session_state.get("pdf_ocr_all_pages", False))
            )
            pages_to_ocr: list[Image.Image] = []
            if is_multi_pdf:
                max_p = min(5, int(st.session_state.get("pdf_page_count", 1)))
                for p_i in range(max_p):
                    p_img = render_pdf_page(st.session_state["orig_bytes"], p_i)
                    if p_img is not None:
                        pages_to_ocr.append(preprocess_image(p_img, mode=active_prep_mode))
            if not pages_to_ocr:
                pages_to_ocr = [preprocess_image(source, mode=active_prep_mode)]

            processed = pages_to_ocr[0]
            t_pre = time.perf_counter() - t_start
            st.session_state["processed_preview"]    = processed
            st.session_state["last_preprocess_mode"] = active_prep_mode
            bar.progress(30, text=f"OCR berjalan ({len(pages_to_ocr)} halaman)…")

            # 2. OCR
            t_ocr_start = time.perf_counter()
            eng = get_ocr_engine()
            st.session_state["ocr_engine_info"] = eng.get("label", eng["engine"].upper())
            if len(pages_to_ocr) == 1:
                ocr_text = run_ocr(pages_to_ocr[0])
            else:
                chunks = []
                for idx_p, pg_img in enumerate(pages_to_ocr, start=1):
                    txt_p = run_ocr(pg_img).strip()
                    if txt_p:
                        chunks.append(f"--- Halaman {idx_p} ---\n{txt_p}")
                ocr_text = "\n\n".join(chunks)
            t_ocr = time.perf_counter() - t_ocr_start
            st.session_state["ocr_text"] = ocr_text
            bar.progress(65, text="Mengekstrak entitas…")

            if not ocr_text.strip():
                st.warning("OCR tidak menemukan teks. Coba gambar dengan resolusi lebih tinggi atau putar orientasi gambar.")

            # 3. Entity extraction (menyesuaikan Jenis Dokumen terpilih)
            t_ext_start = time.perf_counter()
            entities, method = extract_entities(
                ocr_text,
                doc_type=st.session_state.get("doc_type", "SIUP"),
            )
            t_ext = time.perf_counter() - t_ext_start

            st.session_state["extracted"]      = entities
            st.session_state["extract_method"] = method
            st.session_state["ai_baseline"]    = {
                "uraian": entities.get("uraian_informasi", ""),
                "alamat": entities.get("alamat", ""),
                "tahun":  entities.get("tahun", "-"),
            }
            st.session_state["last_timings"]   = {
                "pre":   round(t_pre, 3),
                "ocr":   round(t_ocr, 3),
                "ext":   round(t_ext, 3),
                "total": round(time.perf_counter() - t_start, 3),
            }
            st.session_state["dup_warning"]    = False
            bar.progress(100, text="Selesai.")

        except Exception as exc:
            bar.empty()
            st.error(f"Pipeline error: {exc}")
            st.stop()

        time.sleep(0.25)
        bar.empty()
        queue_swal(
            "Ekstraksi Selesai",
            "Data berhasil dibaca. Silakan periksa form verifikasi di sebelah kanan.",
            "success",
            timer_ms=2600,
        )
        st.rerun()

# ═══════════════════════════════════════════════════
# KOLOM KANAN — Form Verifikasi & Simpan
# ═══════════════════════════════════════════════════
with col_right:

    with st.container(border=True):
        st.markdown(
            """
            <div class="section-head">
                <span class="section-title">2 · Verifikasi &amp; Simpan</span>
                <span class="section-badge">HITL</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        extracted = st.session_state["extracted"]

        # Indikator Kepercayaan (Confidence) & Highlight Kolom Ragu setelah OCR/Ekstraksi
        if st.session_state.get("extract_method") or st.session_state.get("ocr_text"):
            _conf = assess_extraction_confidence(
                extracted,
                st.session_state.get("ocr_text", ""),
                st.session_state.get("extract_method", ""),
            )
            _f_u = _conf["fields"]["uraian"]
            _f_a = _conf["fields"]["alamat"]
            _f_t = _conf["fields"]["tahun"]
            _warn_html = ""
            if _conf["warnings"]:
                _warn_html = (
                    f'<div class="conf-warn-line">'
                    f'{html.escape(" · ".join(_conf["warnings"][:2]))}'
                    f'</div>'
                )
            st.markdown(
                f"""
                <div class="conf-banner conf-{_conf['overall']}">
                    <div class="conf-head">
                        <span class="conf-title">Indikator Kepercayaan Ekstraksi</span>
                        <span class="conf-score {_conf['overall']}">{_conf['score']}% · {html.escape(_conf['overall_label'])}</span>
                    </div>
                    <div class="conf-chips">
                        <span class="conf-chip {_f_u['level']}">Uraian: {html.escape(_f_u['note'])}</span>
                        <span class="conf-chip {_f_a['level']}">Alamat: {html.escape(_f_a['note'])}</span>
                        <span class="conf-chip {_f_t['level']}">Tahun: {html.escape(_f_t['note'])}</span>
                    </div>
                    {_warn_html}
                </div>
                """,
                unsafe_allow_html=True,
            )

        # Baris 1: Petugas (full width)
        form_petugas = st.text_input(
            "Petugas",
            value=st.session_state["petugas"],
            placeholder="Nama lengkap petugas",
        )

        # Baris 2: Jenis Arsip / Uraian Informasi
        form_uraian = st.text_area(
            "Jenis Arsip / Uraian Informasi",
            value=extracted.get("uraian_informasi", ""),
            height=78,
            placeholder="Nama instansi / perihal dokumen…",
        )

        # Baris 3: Alamat
        form_alamat = st.text_area(
            "Alamat",
            value=extracted.get("alamat", ""),
            height=78,
            placeholder="Jl. … No. … Kec. … Kab/Kota …",
        )

        # Baris 4: Tahun | Jumlah  (2 kolom rapi)
        c1, c2 = st.columns(2)
        with c1:
            raw_tahun  = extracted.get("tahun", "-")
            form_tahun = st.text_input(
                "Tahun",
                value="" if raw_tahun == "-" else raw_tahun,
                max_chars=4,
                placeholder="2024",
            )
        with c2:
            form_jumlah = st.number_input(
                "Jumlah",
                min_value=1,
                value=1,
                step=1,
            )

        # Baris 5: Nomor Boks | Nomor Berkas  (2 kolom rapi)
        c3, c5 = st.columns(2)
        with c3:
            form_boks = st.text_input(
                "Nomor Boks",
                value=st.session_state["nomor_boks"],
                placeholder="BOKS-01",
            )
        with c5:
            st.number_input(
                "Nomor Berkas",
                value=st.session_state["nomor_berkas"],
                disabled=True,
                step=1,
                help="Auto-increment setiap simpan.",
            )

        # Baris 6: Tingkat Perkembangan (full width)
        form_tingkat = st.radio(
            "Tingkat Perkembangan",
            options=TINGKAT_OPTIONS,
            index=0,
            horizontal=True,
        )

        # ── Peringatan duplikat (Exact, Fuzzy Name, atau File SHA-256) ──
        allow_duplicate = False
        if st.session_state.get("dup_warning"):
            st.warning(
                st.session_state.get("dup_detail")
                or "Entri dengan nama instansi dan tahun yang sama sudah ada. "
                "Centang konfirmasi di bawah jika berkas ini memang berbeda."
            )
            allow_duplicate = st.checkbox("Tetap simpan meskipun terdeteksi duplikat", value=False)

        # ── Tombol Simpan & Reset ──
        save_col, reset_col = st.columns([1.8, 1])
        with save_col:
            save_btn = st.button("Simpan Arsip", type="primary", use_container_width=True)
        with reset_col:
            reset_btn = st.button("Reset", type="secondary", use_container_width=True)

    # ---------- SIMPAN ----------
    if save_btn:
        err_list = []
        if not form_uraian.strip():
            err_list.append("Uraian Informasi tidak boleh kosong.")
        if form_tahun.strip() and not form_tahun.strip().isdigit():
            err_list.append("Tahun harus berupa angka 4 digit.")

        if err_list:
            queue_swal("Data Belum Valid", " ".join(err_list), "warning")
            st.rerun()
        else:
            berkas_no = st.session_state["nomor_berkas"]
            boks_str  = form_boks.strip() or st.session_state["nomor_boks"]
            nama_str  = form_uraian.strip()
            tahun_str = form_tahun.strip() or "-"
            boks_xl   = boks_excel_path(boks_str)
            raw_bytes = st.session_state.get("source_bytes", b"")
            file_sha  = hashlib.sha256(raw_bytes).hexdigest() if raw_bytes else ""

            # ── 0. Cek duplikat (Exact Excel/MySQL + Fuzzy Name + File SHA-256) ─
            try:
                dup_mysql = check_mysql_duplicate(boks_str, nama_str, tahun_str)
                similar_hits = find_similar_or_file_duplicates(nama_str, tahun_str, file_sha256=file_sha)
            except Exception:
                dup_mysql = False
                similar_hits = []

            if not allow_duplicate and (
                check_duplicate_record(boks_xl, nama_str, tahun_str) or dup_mysql or similar_hits
            ):
                if similar_hits:
                    top = similar_hits[0]
                    if top["type"] == "file_exact":
                        dup_msg = (
                            f"File identik (SHA-256 sama persis) sudah tersimpan di {top['nomor_boks']} "
                            f"Berkas #{top['nomor_berkas']} ({top['uraian_informasi']})."
                        )
                    else:
                        dup_msg = (
                            f"Kemiripan {top['similarity']}% dengan entri di {top['nomor_boks']} "
                            f"Berkas #{top['nomor_berkas']}: '{top['uraian_informasi']}' ({top['tahun']})."
                        )
                else:
                    dup_msg = f"Entri '{nama_str}' ({tahun_str}) sudah ada di {boks_str}."

                st.session_state["dup_warning"] = True
                st.session_state["dup_detail"] = (
                    dup_msg + " Centang konfirmasi di bawah jika berkas ini memang berbeda."
                )
                queue_swal("Potensi Duplikat Terdeteksi", dup_msg, "warning")
                st.rerun()

            # ── 1. Simpan file fisik ke storage_arsip/ ──────────────────────
            source_ext  = st.session_state.get("source_ext", "jpg")
            folder_path = ""

            if raw_bytes:
                try:
                    archive_folder, saved_file = save_document_file(
                        raw_bytes       = raw_bytes,
                        extension       = source_ext,
                        nomor_boks      = boks_str,
                        nomor_berkas    = berkas_no,
                        nama_perusahaan = nama_str,
                        tahun           = tahun_str,
                    )
                    folder_path = str(archive_folder)
                except Exception as fe:
                    st.warning(f"File fisik gagal disimpan: {fe}. Data tetap dicatat ke Excel & MySQL.")
            else:
                st.info("Tidak ada file terlampir — data dicatat tanpa salinan dokumen.")

            # ── 2. Susun baris data (termasuk FOLDER_ARSIP) ─────────────────
            data_row = {
                "PETUGAS":                        form_petugas.strip(),
                "JENIS ARSIP / URAIAN INFORMASI": nama_str,
                "ALAMAT":                         form_alamat.strip(),
                "TAHUN":                          tahun_str,
                "TINGKAT PERKEMBANGAN":           form_tingkat,
                "JUMLAH":                         int(form_jumlah),
                "NOMOR BOKS":                     boks_str,
                "NOMOR BERKAS":                   berkas_no,
                "FOLDER_ARSIP":                   folder_path,
            }

            try:
                # ── 3. Tulis ke master Excel, rekap per-boks, & MySQL XAMPP ─
                append_to_excel(data_row, EXCEL_PATH)
                append_to_excel(data_row, boks_xl)
                insert_arsip_record(
                    data_row,
                    user_id=_current_user["id"],
                    jenis_dokumen=st.session_state.get("doc_type", "SIUP"),
                    ocr_text=st.session_state.get("ocr_text", ""),
                    file_sha256=file_sha,
                )
                st.session_state["dup_detail"] = ""
                log_audit(
                    _current_user["id"],
                    _current_user["username"],
                    "SAVE_ARSIP",
                    target=f"{boks_str} #{berkas_no}",
                    detail=f"{nama_str} ({tahun_str}) · {form_tingkat}",
                )

                # ── 4. Catat metrik evaluasi waktu & koreksi HITL ────────────
                base = st.session_state.get("ai_baseline", {})
                u_edit = nama_str != str(base.get("uraian", "")).strip()
                a_edit = form_alamat.strip() != str(base.get("alamat", "")).strip()
                t_edit = tahun_str != (str(base.get("tahun", "-")).strip() or "-")
                tm = st.session_state.get("last_timings") or {}
                append_eval_log(
                    {
                        "timestamp":           datetime.now().isoformat(timespec="seconds"),
                        "nomor_boks":          boks_str,
                        "nomor_berkas":        berkas_no,
                        "ocr_engine":          st.session_state.get("ocr_engine_info") or peek_available_ocr_engine(),
                        "preprocess_mode":     st.session_state.get("last_preprocess_mode", "otsu"),
                        "extract_method":      st.session_state.get("extract_method", ""),
                        "preprocess_s":        tm.get("pre", ""),
                        "ocr_s":               tm.get("ocr", ""),
                        "extract_s":           tm.get("ext", ""),
                        "total_s":             tm.get("total", ""),
                        "uraian_edited":       u_edit,
                        "alamat_edited":       a_edit,
                        "tahun_edited":        t_edit,
                        "fields_edited_count": int(u_edit) + int(a_edit) + int(t_edit),
                    },
                    EVAL_LOG_PATH,
                )

                # ── 5. Update session state, nomor berkas & lanjut antrean ───
                st.session_state["nomor_boks"]   = boks_str
                st.session_state["petugas"]      = form_petugas.strip()
                st.session_state["nomor_berkas"] = max(berkas_no + 1, _sync_berkas_for_boks(boks_str))

                _q_list = st.session_state.get("batch_queue") or []
                _q_pos = int(st.session_state.get("batch_index", 0))
                if len(_q_list) > 1 and (_q_pos + 1) < len(_q_list):
                    next_pos = _q_pos + 1
                    st.session_state["batch_index"] = next_pos
                    _load_doc_item_into_session(_q_list[next_pos])
                    queue_swal(
                        "Arsip Disimpan · Lanjut Antrean",
                        f"Arsip #{berkas_no} ({nama_str}) tersimpan. "
                        f"Siap memproses dokumen {next_pos + 1} dari {len(_q_list)} ({_q_list[next_pos]['name']}).",
                        "success",
                        timer_ms=3000,
                    )
                else:
                    was_batch = len(_q_list) > 1
                    _reset_document(clear_batch=True)
                    if was_batch:
                        detail_msg = (
                            f"Seluruh {len(_q_list)} dokumen dalam antrean telah diproses. "
                            f"Terakhir disimpan: Arsip #{berkas_no} ({nama_str})."
                        )
                        queue_swal("Antrean Batch Selesai", detail_msg, "success", timer_ms=3400)
                    else:
                        detail_msg = (
                            f"Arsip #{berkas_no} ({nama_str}) tersimpan ke Excel, MySQL & folder {folder_path}."
                            if folder_path
                            else f"Arsip #{berkas_no} ({nama_str}) tersimpan ke Excel & MySQL."
                        )
                        queue_swal("Arsip Berhasil Disimpan", detail_msg, "success", timer_ms=3200)
                st.rerun()

            except Exception as exc:
                queue_swal("Gagal Menyimpan", str(exc), "error")
                st.rerun()

    # ---------- RESET ----------
    if reset_btn:
        _reset_document()
        queue_swal("Form Direset", "Gambar dan isian form telah dikosongkan.", "info", timer_ms=2000)
        st.rerun()

# ---------------------------------------------------------------------------
# ░░  RIWAYAT ARSIP TERSIMPAN & PENCARIAN CEPAT  ░░
# ---------------------------------------------------------------------------
st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
with st.container(border=True):
    st.markdown(
        """
        <div class="section-head">
            <span class="section-title">Riwayat Arsip Tersimpan</span>
            <span class="section-badge">Pencarian Cepat</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    hist_c1, hist_c2, hist_c3 = st.columns([1, 1.8, 1.05])
    with hist_c1:
        hist_scope = st.radio(
            "Cakupan Data",
            options=["Boks Aktif", "Semua Boks"],
            horizontal=True,
            label_visibility="collapsed",
        )
    with hist_c2:
        hist_query = st.text_input(
            "Cari arsip",
            placeholder="Cari nama perusahaan, alamat, tahun, atau kata di isi dokumen...",
            label_visibility="collapsed",
        )
    with hist_c3:
        hist_fulltext = st.checkbox(
            "Cari Isi Teks OCR",
            value=False,
            key="hist_fulltext_chk",
            help="Cari kata kunci hingga ke dalam seluruh teks OCR dokumen yang tersimpan di MySQL.",
        )

    if hist_fulltext and hist_query.strip():
        _ft_rows = search_arsip_fulltext(
            hist_query.strip(),
            nomor_boks=st.session_state["nomor_boks"] if hist_scope == "Boks Aktif" else None,
            limit=100,
        )
        if not _ft_rows:
            st.caption("Tidak ditemukan kecocokan kata kunci di metadata maupun isi teks OCR.")
        else:
            import pandas as _pd_ft

            st.caption(f"Pencarian Full-Text OCR menemukan {len(_ft_rows)} berkas.")
            _ft_df = _pd_ft.DataFrame(
                [
                    {
                        "Boks": r["nomor_boks"],
                        "Berkas": f"#{r['nomor_berkas']}",
                        "Jenis": r.get("jenis_dokumen", "SIUP"),
                        "Uraian Informasi": r["uraian_informasi"],
                        "Tahun": r["tahun"],
                        "Cuplikan Isi OCR": r.get("ocr_snippet") or "(cocok pada metadata)",
                    }
                    for r in _ft_rows
                ]
            )
            st.dataframe(_ft_df, use_container_width=True, hide_index=True)

    target_hist_path = (
        boks_excel_path(st.session_state["nomor_boks"])
        if hist_scope == "Boks Aktif"
        else EXCEL_PATH
    )
    try:
        hist_df = get_arsip_df(
            st.session_state["nomor_boks"] if hist_scope == "Boks Aktif" else None
        )
        if hist_df.empty:
            hist_df = get_records_df(target_hist_path)
    except Exception:
        hist_df = get_records_df(target_hist_path)

    if hist_df.empty:
        st.caption("Belum ada arsip tersimpan pada cakupan ini.")
    elif not (hist_fulltext and hist_query.strip()):
        total_scope_rows = len(hist_df)
        _act_y = int(st.session_state.get("jra_active_years", 5))
        _inact_y = int(st.session_state.get("jra_inactive_years", 10))
        hist_df = hist_df.copy()
        hist_df["STATUS JRA"] = [
            compute_jra_status(y, _act_y, _inact_y)[0] for y in hist_df["TAHUN"].tolist()
        ]
        # Filter Lanjutan (Kondisi, Petugas, Tahun, JRA)
        with st.expander("Filter Lanjutan & Ekspor Hasil Filter"):
            fc1, fc2, fc3, fc4 = st.columns(4)
            with fc1:
                _cond_filter = st.selectbox(
                    "Kondisi Fisik",
                    options=["Semua", "BAIK", "RUSAK", "SOBEK"],
                    key="hist_cond_filter",
                )
            with fc2:
                _pet_opts = ["Semua"] + sorted(
                    {str(p).strip() for p in hist_df["PETUGAS"].tolist() if str(p).strip()}
                )
                _pet_filter = st.selectbox(
                    "Petugas Penginput",
                    options=_pet_opts,
                    key="hist_petugas_filter",
                )
            with fc3:
                _yr_opts = ["Semua"] + sorted(
                    {str(y).strip() for y in hist_df["TAHUN"].tolist() if str(y).strip()},
                    reverse=True,
                )
                _yr_filter = st.selectbox(
                    "Tahun Dokumen",
                    options=_yr_opts,
                    key="hist_year_filter",
                )
            with fc4:
                _jra_f = st.selectbox(
                    "Status Retensi (JRA)",
                    options=["Semua", "AKTIF", "INAKTIF", "USUL MUSNAH", "TIDAK DIKETAHUI"],
                    key="hist_jra_filter",
                )

        if hist_query.strip():
            q = hist_query.strip().casefold()
            mask = (
                hist_df["JENIS ARSIP / URAIAN INFORMASI"].astype(str).str.casefold().str.contains(q, regex=False)
                | hist_df["ALAMAT"].astype(str).str.casefold().str.contains(q, regex=False)
                | hist_df["TAHUN"].astype(str).str.casefold().str.contains(q, regex=False)
                | hist_df["NOMOR BOKS"].astype(str).str.casefold().str.contains(q, regex=False)
            )
            hist_df = hist_df[mask]
        if _cond_filter != "Semua":
            hist_df = hist_df[hist_df["TINGKAT PERKEMBANGAN"].astype(str).str.upper() == _cond_filter]
        if _pet_filter != "Semua":
            hist_df = hist_df[hist_df["PETUGAS"].astype(str).str.strip() == _pet_filter]
        if _yr_filter != "Semua":
            hist_df = hist_df[hist_df["TAHUN"].astype(str).str.strip() == _yr_filter]
        if _jra_f != "Semua":
            hist_df = hist_df[hist_df["STATUS JRA"].astype(str) == _jra_f]

        res_c1, res_c2 = st.columns([2.2, 1])
        with res_c1:
            st.caption(f"Menampilkan {len(hist_df)} dari {total_scope_rows} arsip.")
        with res_c2:
            if not hist_df.empty:
                st.download_button(
                    label=f"Ekspor Filter ({len(hist_df)} baris · .xlsx)",
                    data=dataframe_to_excel_bytes(hist_df),
                    file_name=f"rekap_filter_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_filtered_excel",
                    use_container_width=True,
                )

        st.dataframe(
            hist_df.iloc[::-1].head(50),
            use_container_width=True,
            hide_index=True,
        )

    # ── CRUD Kelola Arsip: Pratinjau Dokumen Asli, Edit, dan Hapus ──────────
    try:
        _manage_rows = get_arsip_records(
            st.session_state["nomor_boks"] if hist_scope == "Boks Aktif" else None,
            limit=200,
        )
    except Exception:
        _manage_rows = []

    if _manage_rows:
        st.markdown("<div style='height:0.45rem;'></div>", unsafe_allow_html=True)
        with st.expander("Kelola Arsip Tersimpan (Pratinjau / Edit / Hapus)"):
            _row_map = {int(r["id"]): r for r in _manage_rows}
            _sel_id = st.selectbox(
                "Pilih Arsip untuk Dikelola",
                options=list(_row_map.keys()),
                format_func=lambda rid: (
                    f"#{_row_map[rid]['nomor_berkas']} · {_row_map[rid]['uraian_informasi'][:55]} "
                    f"({_row_map[rid]['tahun']}) — {_row_map[rid]['nomor_boks']}"
                ),
                key="manage_arsip_select",
            )
            _sel = _row_map[_sel_id]

            m_left, m_right = st.columns([1, 1.25], gap="large")
            with m_left:
                st.markdown('<div class="sb-label" style="margin-top:0;">Pratinjau Dokumen Asli</div>', unsafe_allow_html=True)
                _saved_doc = find_saved_document(_sel.get("folder_arsip", ""))
                if _saved_doc is not None:
                    _doc_bytes = _saved_doc.read_bytes()
                    _doc_img = load_image_from_source(_doc_bytes)
                    if _doc_img is not None:
                        st.image(
                            resize_for_display(_doc_img, max_width=520),
                            caption=_saved_doc.name,
                            use_container_width=True,
                        )
                    st.download_button(
                        label="Unduh Dokumen Asli",
                        data=_doc_bytes,
                        file_name=_saved_doc.name,
                        key=f"dl_orig_{_sel_id}",
                        use_container_width=True,
                    )
                else:
                    st.caption("Tidak ada salinan dokumen fisik untuk entri ini.")
                if _sel.get("folder_arsip"):
                    st.caption(f"Folder: `{_sel['folder_arsip']}`")

            with m_right:
                st.markdown('<div class="sb-label" style="margin-top:0;">Edit Data Arsip</div>', unsafe_allow_html=True)
                with st.form(f"edit_arsip_form_{_sel_id}"):
                    ed_petugas = st.text_input("Petugas", value=str(_sel.get("petugas", "")))
                    ed_uraian = st.text_area(
                        "Jenis Arsip / Uraian Informasi",
                        value=str(_sel.get("uraian_informasi", "")),
                        height=72,
                    )
                    ed_alamat = st.text_area(
                        "Alamat",
                        value=str(_sel.get("alamat", "")),
                        height=72,
                    )
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        ed_tahun = st.text_input(
                            "Tahun",
                            value="" if str(_sel.get("tahun", "-")) == "-" else str(_sel.get("tahun", "")),
                            max_chars=4,
                            placeholder="2024",
                        )
                    with ec2:
                        ed_jumlah = st.number_input(
                            "Jumlah",
                            min_value=1,
                            value=max(1, int(_sel.get("jumlah", 1))),
                            step=1,
                        )
                    _cur_tk = str(_sel.get("tingkat_perkembangan", "BAIK")).upper()
                    _tk_idx = TINGKAT_OPTIONS.index(_cur_tk) if _cur_tk in TINGKAT_OPTIONS else 0
                    ed_tingkat = st.radio(
                        "Tingkat Perkembangan",
                        options=TINGKAT_OPTIONS,
                        index=_tk_idx,
                        horizontal=True,
                    )
                    ed_submit = st.form_submit_button("Simpan Perubahan", use_container_width=True)

                if ed_submit:
                    ok_ed, msg_ed = update_arsip_record(
                        _sel_id,
                        {
                            "petugas": ed_petugas,
                            "uraian_informasi": ed_uraian,
                            "alamat": ed_alamat,
                            "tahun": ed_tahun.strip() or "-",
                            "tingkat_perkembangan": ed_tingkat,
                            "jumlah": int(ed_jumlah),
                        },
                    )
                    if ok_ed:
                        try:
                            _sync_excels_from_mysql(str(_sel.get("nomor_boks", "BOKS-01")))
                        except Exception:
                            pass
                        log_audit(
                            _current_user["id"],
                            _current_user["username"],
                            "EDIT_ARSIP",
                            target=f"{_sel.get('nomor_boks', '')} #{_sel.get('nomor_berkas', '')}",
                            detail=f"Update: {ed_uraian.strip()} ({ed_tahun.strip() or '-'})",
                        )
                        queue_swal("Arsip Diperbarui", msg_ed, "success", timer_ms=2600)
                        st.rerun()
                    else:
                        queue_swal("Gagal Memperbarui", msg_ed, "error")
                        st.rerun()

                st.divider()
                _del_confirm = st.checkbox(
                    "Konfirmasi hapus entri arsip ini dari Database & Excel",
                    value=False,
                    key=f"confirm_del_{_sel_id}",
                )
                if st.button(
                    "Hapus Arsip",
                    type="secondary",
                    disabled=not _del_confirm,
                    key=f"btn_del_{_sel_id}",
                    use_container_width=True,
                ):
                    ok_del, del_meta, msg_del = delete_arsip_record(_sel_id)
                    if ok_del and del_meta is not None:
                        try:
                            _sync_excels_from_mysql(str(del_meta.get("nomor_boks", "BOKS-01")))
                        except Exception:
                            pass
                        log_audit(
                            _current_user["id"],
                            _current_user["username"],
                            "DELETE_ARSIP",
                            target=f"{del_meta.get('nomor_boks', '')} #{del_meta.get('nomor_berkas', '')}",
                            detail=f"Hapus: {del_meta.get('uraian_informasi', '')}",
                        )
                        st.session_state["nomor_berkas"] = _sync_berkas_for_boks(st.session_state["nomor_boks"])
                        queue_swal("Arsip Dihapus", msg_del, "info", timer_ms=2600)
                        st.rerun()
                    else:
                        queue_swal("Gagal Menghapus", msg_del, "error")
                        st.rerun()

# ---------------------------------------------------------------------------
# ░░  STATUS BAR (bawah)  ░░
# ---------------------------------------------------------------------------
st.markdown(
    f"""
    <div class="status-bar">
        <span class="status-path">{EXCEL_PATH.resolve()}</span>
        <span class="status-item">Boks: <strong>{st.session_state['nomor_boks']}</strong></span>
        <span class="status-item">Berkas aktif: <strong>#{st.session_state['nomor_berkas']}</strong></span>
        <span class="status-item">MySQL: <strong>{MYSQL_DATABASE}</strong></span>
        <span class="status-item">Total tersimpan: <strong>{total_arsip}</strong></span>
    </div>
    """,
    unsafe_allow_html=True,
)
