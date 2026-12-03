# Arsip Vision

**On-Premise Intelligent Document Processing (IDP) System for SIUP Archive Digitization**

![Python](https://img.shields.io/badge/Python-3.12-111827?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.64+-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![OCR](https://img.shields.io/badge/OCR-PP--OCRv6-0F172A?style=flat-square)
![SLM](https://img.shields.io/badge/Local_SLM-Qwen2.5--3B-1E293B?style=flat-square)
![Deployment](https://img.shields.io/badge/Deployment-On--Premise_%2F_Offline-047857?style=flat-square)

**Arsip Vision** adalah sistem informasi berbasis web untuk mengotomatisasi digitalisasi dan inventarisasi arsip fisik **Surat Izin Usaha Perdagangan (SIUP)**. Sistem ini menggabungkan pra-pemrosesan citra digital, pengenalan karakter optik (*Optical Character Recognition*), dan ekstraksi entitas berbasis *Small Language Model* (SLM) lokal yang berjalan sepenuhnya secara luring (*zero-cloud computing*) guna menjaga kerahasiaan dokumen legalitas instansi.

---

## Arsitektur Pemrosesan

```text
[Akuisisi Citra] ---> [Pra-pemrosesan OpenCV] ---> [OCR Engine] ---> [Entity Extraction] ---> [Verifikasi HITL] ---> [Penyimpanan Lokal]
 Scan / Upload         Grayscale, CLAHE,            PP-OCRv6          Qwen2.5-3B (JSON)         Koreksi Interaktif     Excel (.xlsx) &
 & PDF Page 1          Gaussian Blur, Otsu          (Fallback:        (Fallback: Regex)         Split-View UI          Folder Hierarkis
                                                    EasyOCR)
