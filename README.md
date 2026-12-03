# Arsip Vision

**On-Premise Intelligent Document Processing (IDP) System for SIUP Archive Digitization**

![Python](https://img.shields.io/badge/Python-3.12-111827?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.64+-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![OCR](https://img.shields.io/badge/OCR-PP--OCRv6-0F172A?style=flat-square)
![SLM](https://img.shields.io/badge/Local_SLM-Qwen2.5--3B-1E293B?style=flat-square)
![Deployment](https://img.shields.io/badge/Deployment-On--Premise_%2F_Offline-047857?style=flat-square)

**Arsip Vision** adalah sistem informasi berbasis web untuk mengotomatisasi digitalisasi dan inventarisasi arsip fisik **Surat Izin Usaha Perdagangan (SIUP)**. Sistem ini mengintegrasikan pra-pemrosesan citra digital, pengenalan karakter optik (*Optical Character Recognition*), dan ekstraksi entitas berbasis *Small Language Model* (SLM) lokal yang beroperasi sepenuhnya secara luring (*zero-cloud computing*) guna menjaga kerahasiaan dokumen legalitas instansi.

---

## Arsitektur Pemrosesan

```text
[Akuisisi Citra] ---> [Pra-pemrosesan OpenCV] ---> [OCR Engine] ---> [Entity Extraction] ---> [Verifikasi HITL] ---> [Penyimpanan Lokal]
 Scan / Upload         Grayscale, CLAHE,            PP-OCRv6          Qwen2.5-3B (JSON)         Koreksi Interaktif     Excel (.xlsx) &
 & PDF Page 1          Gaussian Blur, Otsu          (Fallback:        (Fallback: Regex)         Split-View UI          Folder Hierarkis
                                                    EasyOCR)
```

---

## Fitur Utama

* **Zero-Cloud & On-Premise Execution:** Seluruh siklus pemrosesan citra, inferensi model AI, dan penyimpanan berkas berjalan secara lokal tanpa memerlukan koneksi internet maupun API eksternal.
* **Adaptive Document Pre-processing:** Meningkatkan keterbacaan dokumen historis yang menguning, memudar, atau tertimpa stempel basah melalui tahapan *Grayscale*, *CLAHE*, *Gaussian Denoising*, dan *Otsu Thresholding*, dilengkapi fitur rotasi citra 90 derajat.
* **Resilient Hybrid AI Pipeline:** Menggunakan **PaddleOCR (PP-OCRv6)** untuk deteksi serta pengenalan teks dan **Qwen2.5-3B** (via Ollama) untuk ekstraksi entitas terstruktur (*Nama Perusahaan*, *Alamat*, dan *Tahun Penerbitan*), lengkap dengan mekanisme *fallback* otomatis ke **EasyOCR** dan **Regular Expression**.
* **Human-in-the-Loop (HITL) Verification:** Antarmuka layar terbagi dua (*split-view*) yang menampilkan pratinjau dokumen berdampingan dengan formulir hasil ekstraksi untuk validasi cepat sebelum penyimpanan permanen, disertai deteksi duplikasi entri.
* **Auto-Increment & Hierarchical Archiving:** Penomoran berkas otomatis per sesi boks yang tersinkronisasi dengan catatan terakhir, pengarsipan salinan citra ke struktur direktori terstandar, dan ekspor simultan ke berkas rekapitulasi induk maupun per boks.

---

## Struktur Direktori

```text
scanner/
├── assets/                     # Aset visual dan sumber daya antarmuka
├── modules/
│   ├── preprocessor.py         # Akuisisi gambar/PDF & pipeline peningkatan citra OpenCV
│   ├── ocr_engine.py           # Wrapper mesin OCR (PP-OCRv6 & fallback EasyOCR)
│   ├── extractor.py            # Ekstraksi entitas JSON via Ollama & fallback Regex
│   ├── storage_manager.py      # Sanitasi nama & pembuatan direktori arsip hierarkis
│   └── excel_handler.py        # Otomatisasi penulisan & pemformatan rekapitulasi .xlsx
├── app.py                      # Aplikasi utama Streamlit & antarmuka verifikasi HITL
├── requirements.txt            # Daftar dependensi paket Python
└── .gitignore                  # Pengecualian environment, data lokal, dan berkas arsip
```

---

## Teknologi yang Digunakan

| Komponen | Teknologi / Pustaka | Peran dalam Sistem |
| :--- | :--- | :--- |
| **Bahasa & Runtime** | Python 3.12, `uv` | Lingkungan eksekusi utama dan manajemen paket |
| **Antarmuka Web** | Streamlit | Penyajian antarmuka *split-view* dan kontrol sesi boks |
| **Computer Vision** | OpenCV, Pillow, PyMuPDF | Prapemrosesan citra dan konversi halaman pertama PDF |
| **Mesin OCR** | PaddleOCR (`PP-OCRv6`), EasyOCR | Deteksi kotak teks, klasifikasi arah, dan pengenalan karakter |
| **Ekstraksi Entitas** | Ollama (`qwen2.5:3b`), `re` | Pemetaan teks mentah menjadi atribut terstruktur berformat JSON |
| **Manajemen Data** | Pandas, OpenPyXL, `pathlib` | Penataan direktori lokal dan ekspor lembar kerja Microsoft Excel |

---

## Instalasi dan Penggunaan

### 1. Prasyarat Sistem
* Sistem operasi Linux (Ubuntu) atau Windows 10/11 (64-bit) dengan RAM minimal 8 GB (direkomendasikan 16 GB).
* **Python 3.12** dan pengelola paket **uv**.
* **Ollama** terpasang secara lokal dengan model `qwen2.5:3b`:
  ```bash
  ollama pull qwen2.5:3b
  ```

### 2. Konfigurasi Lingkungan
```bash
git clone [https://github.com/farrell354/scanner.git](https://github.com/farrell354/scanner.git)
cd scanner

uv venv --python 3.12 venv
uv pip install --python venv/bin/python -r requirements.txt
uv pip install --python venv/bin/python paddlepaddle paddleocr
```

### 3. Menjalankan Aplikasi
```bash
venv/bin/streamlit run app.py
```
Aplikasi dapat diakses secara lokal melalui peramban web pada alamat `http://localhost:8501`.

---

## Format Luaran Sistem

Setiap berkas yang telah diverifikasi akan menghasilkan dua luaran secara otomatis:

1. **Direktori Arsip Digital:**
   ```text
   storage_arsip/
   └── BOKS-01/
       ├── [01] PT Maju Bersama (2022)/
       │   └── BOKS-01_BERKAS-01_cover.jpg
       └── rekap_BOKS-01.xlsx
   ```
2. **Rekapitulasi Microsoft Excel (`rekap_arsip.xlsx`):**
   Mencatat 9 kolom metadata terstruktur: `PETUGAS`, `JENIS ARSIP / URAIAN INFORMASI`, `ALAMAT`, `TAHUN`, `TINGKAT PERKEMBANGAN`, `JUMLAH`, `NOMOR BOKS`, `NOMOR BERKAS`, dan `FOLDER_ARSIP`.

---

## Tim Pengembang

**Program Studi Sarjana Sistem Informasi — Universitas Telkom Surabaya (2026)**

* **Farrel Mario Prasetyo** (1204230049)
* **Muhammad Alfidian Aqilamir** (1204230075)
* **Rifqi Abdillah Aufa F** (1204230092)
* **Ayundha Claudia Rappan** (1204230117)
