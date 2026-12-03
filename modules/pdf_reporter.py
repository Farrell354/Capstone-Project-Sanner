"""
modules/pdf_reporter.py
-----------------------
Generates print-ready A4 PDF reports for physical archive boxes (Boks):
  - Cut-out Box Spine & Front Label (with offline QR identity code)
  - Complete Archive Contents Table (Daftar Isi Boks) with auto-pagination
100% offline using PyMuPDF (pymupdf) + qrcode.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Sequence

import pymupdf


def _make_qr_png(payload: str) -> bytes | None:
    try:
        import qrcode

        qr = qrcode.QRCode(box_size=6, border=1)
        qr.add_data(payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


def _truncate(text: str, max_len: int) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "..."


def build_boks_label_pdf(
    nomor_boks: str,
    records: Sequence[dict],
    petugas_default: str = "",
) -> bytes:
    """
    Build a print-ready A4 PDF containing:
      1. Cut-out physical box label with QR code, year range, counts, and condition summary
      2. Structured table of all archive entries in *nomor_boks*

    Parameters
    ----------
    nomor_boks      : str — box identifier (e.g. "BOKS-01")
    records         : sequence of dicts from MySQL arsip_siup (or Excel rows)
    petugas_default : str — fallback officer name when records are empty
    """
    boks = (nomor_boks or "BOKS-01").strip()
    rows = list(records or [])
    # Sort ascending by nomor_berkas for physical filing order
    rows.sort(
        key=lambda r: int(r.get("nomor_berkas", r.get("NOMOR BERKAS", 0)) or 0)
    )

    years = sorted(
        {
            str(r.get("tahun", r.get("TAHUN", ""))).strip()
            for r in rows
            if str(r.get("tahun", r.get("TAHUN", ""))).strip().isdigit()
        }
    )
    if not years:
        year_range = "-"
    elif len(years) == 1:
        year_range = years[0]
    else:
        year_range = f"{years[0]} - {years[-1]}"

    cond_counts = {"BAIK": 0, "RUSAK": 0, "SOBEK": 0}
    petugas_set = []
    for r in rows:
        t = str(r.get("tingkat_perkembangan", r.get("TINGKAT PERKEMBANGAN", "BAIK"))).upper()
        if t in cond_counts:
            cond_counts[t] += 1
        p = str(r.get("petugas", r.get("PETUGAS", ""))).strip()
        if p and p not in petugas_set:
            petugas_set.append(p)

    petugas_label = ", ".join(petugas_set[:2]) if petugas_set else (petugas_default or "-")
    if len(petugas_set) > 2:
        petugas_label += f" (+{len(petugas_set) - 2})"

    printed_at = datetime.now().strftime("%d/%m/%Y %H:%M")

    doc = pymupdf.open()
    page_w, page_h = 595.0, 842.0  # A4 portrait (pt)
    margin = 36.0

    # Palette (RGB 0..1)
    c_navy = (0.075, 0.118, 0.220)
    c_accent = (0.145, 0.388, 0.922)
    c_slate = (0.28, 0.33, 0.41)
    c_muted = (0.45, 0.50, 0.58)
    c_border = (0.78, 0.82, 0.88)
    c_row_alt = (0.96, 0.97, 0.99)
    c_white = (1.0, 1.0, 1.0)

    page = doc.new_page(width=page_w, height=page_h)

    # ── 1. CUT-OUT BOX LABEL CARD (Top of Page 1) ──────────────────────────
    label_rect = pymupdf.Rect(margin, margin, page_w - margin, margin + 178)
    page.draw_rect(label_rect, color=c_navy, width=1.4, dashes="[4 3]")

    inner = pymupdf.Rect(margin + 6, margin + 6, page_w - margin - 6, margin + 172)
    header_band = pymupdf.Rect(inner.x0, inner.y0, inner.x1, inner.y0 + 34)
    page.draw_rect(header_band, fill=c_navy, color=c_navy)

    page.insert_text(
        (inner.x0 + 12, inner.y0 + 15),
        "SKIP - SISTEM KEARSIPAN INTERNAL PEGAWAI",
        fontsize=8.5,
        fontname="helv",
        color=(0.75, 0.84, 0.99),
    )
    page.insert_text(
        (inner.x0 + 12, inner.y0 + 27),
        "LABEL IDENTITAS BOKS ARSIP FISIK (SIUP)",
        fontsize=10.5,
        fontname="hebo",
        color=c_white,
    )
    page.insert_text(
        (inner.x1 - 125, inner.y0 + 21),
        f"Dicetak: {printed_at}",
        fontsize=8,
        fontname="helv",
        color=(0.82, 0.87, 0.94),
    )

    # Big Box Title + Metadata on left; QR Code on right
    body_top = header_band.y1 + 14
    page.insert_text(
        (inner.x0 + 14, body_top + 22),
        boks,
        fontsize=28,
        fontname="hebo",
        color=c_navy,
    )
    page.insert_text(
        (inner.x0 + 14, body_top + 42),
        f"Rentang Tahun : {year_range}",
        fontsize=10,
        fontname="hebo",
        color=c_accent,
    )
    page.insert_text(
        (inner.x0 + 14, body_top + 60),
        f"Total Berkas  : {len(rows)} berkas  "
        f"(Baik: {cond_counts['BAIK']} | Rusak: {cond_counts['RUSAK']} | Sobek: {cond_counts['SOBEK']})",
        fontsize=9.2,
        fontname="helv",
        color=c_slate,
    )
    page.insert_text(
        (inner.x0 + 14, body_top + 77),
        f"Petugas       : {_truncate(petugas_label, 52)}",
        fontsize=9.2,
        fontname="helv",
        color=c_slate,
    )
    page.insert_text(
        (inner.x0 + 14, body_top + 96),
        "Gunting mengikuti garis putus-putus untuk ditempel pada punggung/depan boks arsip.",
        fontsize=7.5,
        fontname="helv",
        color=c_muted,
    )

    qr_payload = f"SKIP|BOKS:{boks}|BERKAS:{len(rows)}|TAHUN:{year_range}|CETAK:{printed_at}"
    qr_png = _make_qr_png(qr_payload)
    if qr_png:
        qr_rect = pymupdf.Rect(inner.x1 - 106, body_top - 4, inner.x1 - 12, body_top + 90)
        page.draw_rect(qr_rect, color=c_border, width=0.8)
        page.insert_image(
            pymupdf.Rect(qr_rect.x0 + 3, qr_rect.y0 + 3, qr_rect.x1 - 3, qr_rect.y1 - 3),
            stream=qr_png,
        )
        page.insert_text(
            (qr_rect.x0 + 17, qr_rect.y1 + 10),
            "QR IDENTITAS",
            fontsize=7,
            fontname="hebo",
            color=c_muted,
        )

    # ── 2. DAFTAR ISI BERKAS TABLE ──────────────────────────────────────────
    table_y = label_rect.y1 + 26
    page.insert_text(
        (margin, table_y),
        f"DAFTAR ISI ARSIP - {boks}",
        fontsize=12,
        fontname="hebo",
        color=c_navy,
    )
    page.insert_text(
        (margin, table_y + 13),
        "Rekap berkas terverifikasi (sinkron Excel & Database MySQL arsip_vision).",
        fontsize=8.2,
        fontname="helv",
        color=c_muted,
    )

    cols = [
        ("No.", 36),
        ("Uraian Informasi / Perusahaan", 195),
        ("Alamat", 132),
        ("Tahun", 40),
        ("Kondisi", 50),
        ("Petugas", 70),
    ]
    col_x = [margin]
    for _, w in cols:
        col_x.append(col_x[-1] + w)
    table_right = col_x[-1]

    def _draw_table_header(p: pymupdf.Page, y_top: float) -> float:
        h_rect = pymupdf.Rect(margin, y_top, table_right, y_top + 22)
        p.draw_rect(h_rect, fill=c_navy, color=c_navy)
        for idx, (label, _) in enumerate(cols):
            p.insert_text(
                (col_x[idx] + 4, y_top + 14.5),
                label,
                fontsize=8,
                fontname="hebo",
                color=c_white,
            )
        return y_top + 22

    cur_y = _draw_table_header(page, table_y + 22)
    row_h = 21.0

    if not rows:
        empty_rect = pymupdf.Rect(margin, cur_y, table_right, cur_y + 30)
        page.draw_rect(empty_rect, color=c_border, width=0.6)
        page.insert_text(
            (margin + 10, cur_y + 18),
            "Belum ada arsip tersimpan di boks ini. Gunakan label di atas sebagai penanda boks aktif.",
            fontsize=8.5,
            fontname="helv",
            color=c_muted,
        )
    else:
        for idx, r in enumerate(rows):
            if cur_y + row_h > page_h - 46:
                page = doc.new_page(width=page_w, height=page_h)
                page.insert_text(
                    (margin, margin + 8),
                    f"DAFTAR ISI ARSIP - {boks} (Lanjutan)",
                    fontsize=10.5,
                    fontname="hebo",
                    color=c_navy,
                )
                cur_y = _draw_table_header(page, margin + 18)

            r_rect = pymupdf.Rect(margin, cur_y, table_right, cur_y + row_h)
            if idx % 2 == 1:
                page.draw_rect(r_rect, fill=c_row_alt, color=c_border, width=0.5)
            else:
                page.draw_rect(r_rect, color=c_border, width=0.5)

            vals = [
                f"#{r.get('nomor_berkas', r.get('NOMOR BERKAS', idx + 1))}",
                _truncate(r.get("uraian_informasi", r.get("JENIS ARSIP / URAIAN INFORMASI", "-")), 38),
                _truncate(r.get("alamat", r.get("ALAMAT", "-")), 26),
                str(r.get("tahun", r.get("TAHUN", "-")) or "-"),
                str(r.get("tingkat_perkembangan", r.get("TINGKAT PERKEMBANGAN", "BAIK"))),
                _truncate(r.get("petugas", r.get("PETUGAS", "-")), 13),
            ]
            for c_i, val in enumerate(vals):
                page.insert_text(
                    (col_x[c_i] + 4, cur_y + 13.8),
                    val,
                    fontsize=7.8,
                    fontname="hebo" if c_i == 0 else "helv",
                    color=c_navy if c_i in (0, 1) else c_slate,
                )
            cur_y += row_h

    # Footer on every page
    total_pages = len(doc)
    for p_idx in range(total_pages):
        p = doc[p_idx]
        p.draw_line(
            (margin, page_h - 30),
            (page_w - margin, page_h - 30),
            color=c_border,
            width=0.6,
        )
        p.insert_text(
            (margin, page_h - 18),
            f"SKIP (Sistem Kearsipan Internal Pegawai) · {boks} · Dicetak {printed_at}",
            fontsize=7.2,
            fontname="helv",
            color=c_muted,
        )
        p.insert_text(
            (page_w - margin - 62, page_h - 18),
            f"Halaman {p_idx + 1}/{total_pages}",
            fontsize=7.2,
            fontname="helv",
            color=c_muted,
        )

    out_bytes = doc.tobytes(deflate=True)
    doc.close()
    return out_bytes


def build_berita_acara_pdf(
    scope_label: str,
    records: Sequence[dict],
    petugas_nama: str,
    pejabat_nama: str = "Kepala Unit Kearsipan",
    pejabat_jabatan: str = "Kepala Unit Kearsipan Internal",
    unit_kerja: str = "Unit Kearsipan Internal Pegawai",
    nomor_ba: str = "",
    active_years: int = 5,
    inactive_years: int = 10,
) -> bytes:
    """
    Generate an official Indonesian institutional Berita Acara Inventarisasi &
    Digitalisasi Arsip PDF (A4 portrait) with summary stats, itemized attachment
    table, and two-column signature block.
    """
    from modules.db_manager import compute_jra_status

    rows = list(records or [])
    rows.sort(
        key=lambda r: (
            str(r.get("nomor_boks", r.get("NOMOR BOKS", ""))),
            int(r.get("nomor_berkas", r.get("NOMOR BERKAS", 0)) or 0),
        )
    )

    now = datetime.now()
    bulan_id = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember",
    ]
    tgl_panjang = f"{now.day} {bulan_id[now.month - 1]} {now.year}"
    ba_no = (nomor_ba or "").strip() or f"BA/SKIP/{now.strftime('%Y%m%d')}/001"

    cond = {"BAIK": 0, "RUSAK": 0, "SOBEK": 0}
    jra_cnt = {"AKTIF": 0, "INAKTIF": 0, "USUL MUSNAH": 0, "TIDAK DIKETAHUI": 0}
    for r in rows:
        t = str(r.get("tingkat_perkembangan", r.get("TINGKAT PERKEMBANGAN", "BAIK"))).upper()
        if t in cond:
            cond[t] += 1
        j_st, _ = compute_jra_status(
            r.get("tahun", r.get("TAHUN", "-")),
            active_years=active_years,
            inactive_years=inactive_years,
        )
        jra_cnt[j_st] = jra_cnt.get(j_st, 0) + 1

    doc = pymupdf.open()
    page_w, page_h = 595.0, 842.0
    margin = 42.0

    c_navy = (0.075, 0.118, 0.220)
    c_slate = (0.22, 0.27, 0.34)
    c_muted = (0.45, 0.50, 0.58)
    c_border = (0.76, 0.80, 0.86)
    c_alt = (0.96, 0.97, 0.99)
    c_white = (1.0, 1.0, 1.0)

    page = doc.new_page(width=page_w, height=page_h)

    # ── KOP RESMI ───────────────────────────────────────────────────────────
    page.insert_text(
        (margin, margin + 12),
        "SISTEM KEARSIPAN INTERNAL PEGAWAI (SKIP)",
        fontsize=12.5,
        fontname="hebo",
        color=c_navy,
    )
    page.insert_text(
        (margin, margin + 26),
        unit_kerja.strip() or "Unit Kearsipan Internal Pegawai",
        fontsize=9.2,
        fontname="helv",
        color=c_slate,
    )
    page.draw_line((margin, margin + 35), (page_w - margin, margin + 35), color=c_navy, width=1.8)
    page.draw_line((margin, margin + 38), (page_w - margin, margin + 38), color=c_navy, width=0.6)

    # ── JUDUL BERITA ACARA ──────────────────────────────────────────────────
    y = margin + 62
    title = "BERITA ACARA INVENTARISASI & DIGITALISASI ARSIP"
    page.insert_text((margin + 62, y), title, fontsize=12.2, fontname="hebo", color=c_navy)
    page.insert_text((margin + 150, y + 16), f"Nomor: {ba_no}", fontsize=9.2, fontname="helv", color=c_slate)

    # ── PARAGRAF PEMBUKA ────────────────────────────────────────────────────
    y += 38
    intro_lines = [
        f"Pada hari ini, tanggal {tgl_panjang}, telah dilaksanakan kegiatan inventarisasi, verifikasi",
        f"metadata, dan digitalisasi arsip fisik pada cakupan {scope_label} menggunakan sistem SKIP",
        "(Sistem Kearsipan Internal Pegawai) dengan rincian hasil sebagai berikut:",
    ]
    for ln in intro_lines:
        page.insert_text((margin, y), ln, fontsize=9.2, fontname="helv", color=c_slate)
        y += 14

    # ── RINGKASAN STATISTIK ─────────────────────────────────────────────────
    y += 6
    box_rect = pymupdf.Rect(margin, y, page_w - margin, y + 58)
    page.draw_rect(box_rect, fill=c_alt, color=c_border, width=0.8)
    page.insert_text((margin + 12, y + 18), f"Cakupan Arsip     : {scope_label}", fontsize=8.8, fontname="hebo", color=c_navy)
    page.insert_text((margin + 12, y + 34), f"Total Berkas      : {len(rows)} berkas  (Baik: {cond['BAIK']} | Rusak: {cond['RUSAK']} | Sobek: {cond['SOBEK']})", fontsize=8.6, fontname="helv", color=c_slate)
    page.insert_text((margin + 12, y + 49), f"Status Retensi    : Aktif: {jra_cnt['AKTIF']} | Inaktif: {jra_cnt['INAKTIF']} | Usul Musnah: {jra_cnt['USUL MUSNAH']} | Lainnya: {jra_cnt['TIDAK DIKETAHUI']}", fontsize=8.6, fontname="helv", color=c_slate)

    # ── TABEL LAMPIRAN DAFTAR ARSIP ─────────────────────────────────────────
    y = box_rect.y1 + 22
    page.insert_text((margin, y), "LAMPIRAN DAFTAR ARSIP TERVERIFIKASI", fontsize=10, fontname="hebo", color=c_navy)
    y += 10

    cols = [
        ("Boks/#", 64),
        ("Jenis", 46),
        ("Uraian Informasi / Perusahaan", 205),
        ("Tahun", 40),
        ("Retensi JRA", 78),
        ("Kondisi", 78),
    ]
    col_x = [margin]
    for _, w in cols:
        col_x.append(col_x[-1] + w)
    t_right = col_x[-1]

    def _draw_ba_header(p: pymupdf.Page, y_top: float) -> float:
        p.draw_rect(pymupdf.Rect(margin, y_top, t_right, y_top + 20), fill=c_navy, color=c_navy)
        for i, (lbl, _) in enumerate(cols):
            p.insert_text((col_x[i] + 4, y_top + 13.5), lbl, fontsize=7.8, fontname="hebo", color=c_white)
        return y_top + 20

    cur_y = _draw_ba_header(page, y)
    row_h = 19.5
    if not rows:
        page.draw_rect(pymupdf.Rect(margin, cur_y, t_right, cur_y + 26), color=c_border, width=0.5)
        page.insert_text((margin + 8, cur_y + 16), "Tidak ada berkas arsip pada cakupan ini.", fontsize=8.3, fontname="helv", color=c_muted)
        cur_y += 26
    else:
        for idx, r in enumerate(rows):
            if cur_y + row_h > page_h - 60:
                page = doc.new_page(width=page_w, height=page_h)
                cur_y = _draw_ba_header(page, margin)
            rr = pymupdf.Rect(margin, cur_y, t_right, cur_y + row_h)
            page.draw_rect(rr, fill=c_alt if idx % 2 == 1 else None, color=c_border, width=0.45)
            j_st, _ = compute_jra_status(r.get("tahun", "-"), active_years, inactive_years)
            boks_code = f"{_truncate(r.get('nomor_boks', ''), 8)} #{r.get('nomor_berkas', idx + 1)}"
            vals = [
                boks_code,
                _truncate(r.get("jenis_dokumen", "SIUP"), 8),
                _truncate(r.get("uraian_informasi", "-"), 40),
                str(r.get("tahun", "-") or "-"),
                j_st,
                str(r.get("tingkat_perkembangan", "BAIK")),
            ]
            for c_i, val in enumerate(vals):
                page.insert_text(
                    (col_x[c_i] + 4, cur_y + 13),
                    val,
                    fontsize=7.5,
                    fontname="hebo" if c_i == 0 else "helv",
                    color=c_navy if c_i in (0, 2) else c_slate,
                )
            cur_y += row_h

    # ── BLOK TANDA TANGAN DUA KOLOM ─────────────────────────────────────────
    if cur_y + 135 > page_h - 40:
        page = doc.new_page(width=page_w, height=page_h)
        cur_y = margin + 10
    else:
        cur_y += 24

    page.insert_text(
        (margin, cur_y),
        "Demikian Berita Acara ini dibuat dengan sebenar-benarnya untuk dipergunakan sebagaimana mestinya.",
        fontsize=8.8,
        fontname="helv",
        color=c_slate,
    )
    sig_y = cur_y + 24
    left_x = margin + 20
    right_x = page_w - margin - 200

    page.insert_text((left_x, sig_y), "Petugas Pelaksana,", fontsize=8.8, fontname="helv", color=c_slate)
    page.insert_text((right_x, sig_y), f"Mengetahui, {tgl_panjang}", fontsize=8.8, fontname="helv", color=c_slate)
    page.insert_text((right_x, sig_y + 13), _truncate(pejabat_jabatan, 36), fontsize=8.8, fontname="hebo", color=c_navy)

    line_y = sig_y + 72
    page.draw_line((left_x, line_y), (left_x + 170, line_y), color=c_navy, width=0.8)
    page.draw_line((right_x, line_y), (right_x + 180, line_y), color=c_navy, width=0.8)
    page.insert_text((left_x, line_y + 13), _truncate(petugas_nama or "Petugas Arsip", 32), fontsize=9, fontname="hebo", color=c_navy)
    page.insert_text((right_x, line_y + 13), _truncate(pejabat_nama or "Kepala Unit", 34), fontsize=9, fontname="hebo", color=c_navy)

    # Footer on every page
    total_pages = len(doc)
    for p_idx in range(total_pages):
        p = doc[p_idx]
        p.draw_line((margin, page_h - 28), (page_w - margin, page_h - 28), color=c_border, width=0.5)
        p.insert_text((margin, page_h - 17), f"SKIP · {ba_no} · {tgl_panjang}", fontsize=7.2, fontname="helv", color=c_muted)
        p.insert_text((page_w - margin - 60, page_h - 17), f"Halaman {p_idx + 1}/{total_pages}", fontsize=7.2, fontname="helv", color=c_muted)

    out_bytes = doc.tobytes(deflate=True)
    doc.close()
    return out_bytes
