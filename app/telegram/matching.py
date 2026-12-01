"""Pencocokan lowongan dengan preferensi pelanggan.

Seluruh fungsi di sini **murni**: menerima list dict, mengembalikan list dict.
Tidak ada database, jaringan, atau klien Telegram — sehingga aturan penyaringan
dapat diuji dengan fixture kecil yang deterministik.

Aturan penyaringan (semuanya AND antar dimensi, OR di dalam dimensi):

- **Kata kunci**: cocok bila salah satu kata muncul di judul, skill, atau nama
  perusahaan. Dicocokkan per kata, bukan per frasa, supaya "data analyst"
  menemukan "Data Analyst" maupun "Analyst, Data".
- **Lokasi**: cocok bila salah satu nilai terkandung di `location` (tanpa peduli
  huruf besar/kecil). "jakarta" menemukan "Jakarta Selatan".
- **Tipe kerja**: harus salah satu nilai baku.
- **Sumber**: harus salah satu dari dealls/kalibrr/remotive.

Dimensi yang kosong berarti **tidak menyaring** — bukan "tidak ada hasil".
Ini yang membuat pelanggan baru tetap menerima lowongan sebelum mengatur apa pun.
"""

from __future__ import annotations

from .preferences import EMPLOYMENT_TYPES, SOURCES

# Kata yang dibuang saat memecah kata kunci: terlalu umum untuk membedakan apa pun.
KATA_UMUM = frozenset({
    "dan", "atau", "di", "ke", "dari", "untuk", "dengan", "yang", "the", "and",
    "or", "of", "in", "at", "a", "an", "staff", "level", "kerja",
})


def _teks(value) -> str:
    return " ".join(str(value or "").lower().split())


def _token(kata_kunci: str) -> list[str]:
    """Pecah satu kata kunci menjadi kata bermakna."""
    return [
        bagian
        for bagian in _teks(kata_kunci).replace("/", " ").replace("-", " ").split()
        if len(bagian) >= 3 and bagian not in KATA_UMUM
    ]


def cocok_kata_kunci(job: dict, keywords: list[str] | None) -> bool:
    """True bila salah satu kata kunci muncul di judul, skill, atau perusahaan."""
    if not keywords:
        return True

    # Bidang yang dicari, digabung sekali agar tidak berulang per kata kunci.
    judul = _teks(job.get("title"))
    perusahaan = _teks(job.get("company_name"))
    skills = " ".join(_teks(s) for s in (job.get("skills") or []))
    gabungan = f"{judul} {perusahaan} {skills}"

    for kata_kunci in keywords:
        token = _token(kata_kunci)
        if not token:
            continue
        if all(bagian in gabungan for bagian in token):
            return True
    return False


def cocok_lokasi(job: dict, locations: list[str] | None) -> bool:
    """True bila kota lowongan mengandung salah satu lokasi yang diminta."""
    if not locations:
        return True

    lokasi_job = _teks(job.get("location"))
    if not lokasi_job:
        # Lowongan tanpa lokasi tidak boleh gugur hanya karena datanya kosong;
        # menyembunyikannya membuat pelanggan kehilangan lowongan yang sah.
        return True
    return any(_teks(kota) in lokasi_job for kota in locations if _teks(kota))


def cocok_tipe(job: dict, employment_types: list[str] | None) -> bool:
    """True bila tipe kerja lowongan termasuk yang diminta."""
    if not employment_types:
        return True
    tipe = _teks(job.get("employment_type"))
    if not tipe or tipe == "unknown":
        return True
    return tipe in {_teks(t) for t in employment_types}


def cocok_sumber(job: dict, sources: list[str] | None) -> bool:
    if not sources:
        return True
    return _teks(job.get("source")) in {_teks(s) for s in sources}


def saring(
    jobs: list[dict],
    preferences: dict | None,
    *,
    sent_ids: set[int] | None = None,
) -> list[dict]:
    """Lowongan yang cocok dengan preferensi dan belum pernah dikirim.

    ``sent_ids`` mencegah pengiriman ulang: tanpa itu, setiap eksekusi
    notifikasi mengirim lowongan yang sama, dan pelanggan menerima pesan
    berulang setiap hari.
    """
    preferences = preferences or {}
    kata = preferences.get("keywords") or []
    lokasi = preferences.get("locations") or []
    tipe = preferences.get("employment_types") or []
    sumber = preferences.get("sources") or []
    sudah = sent_ids or set()

    hasil = [
        job
        for job in jobs
        if job.get("id") not in sudah
        and cocok_kata_kunci(job, kata)
        and cocok_lokasi(job, lokasi)
        and cocok_tipe(job, tipe)
        and cocok_sumber(job, sumber)
    ]

    # Terbaru lebih dulu; `posted_at` bisa None, jadi yang kosong ditaruh akhir.
    hasil.sort(key=lambda job: str(job.get("posted_at") or ""), reverse=True)
    return hasil


def validasi_preferensi(preferences: dict | None) -> list[str]:
    """Masalah pada preferensi tersimpan, untuk ditampilkan saat eksekusi.

    Data lama dapat memuat nilai yang sudah tidak baku (mis. tipe kerja yang
    salah tulis sebelum ada validasi). Dilaporkan, bukan dibuang diam-diam.
    """
    if not preferences:
        return []

    masalah: list[str] = []
    tipe = preferences.get("employment_types") or []
    salah_tipe = [t for t in tipe if t not in EMPLOYMENT_TYPES]
    if salah_tipe:
        masalah.append(f"Tipe kerja tidak dikenal: {', '.join(salah_tipe)}")

    sumber = preferences.get("sources") or []
    salah_sumber = [s for s in sumber if s not in SOURCES]
    if salah_sumber:
        masalah.append(f"Sumber tidak dikenal: {', '.join(salah_sumber)}")

    return masalah
