"""Penyusunan teks pesan bot.

Dipisah dari ``service`` karena format pesan adalah presentasi, bukan aturan
bisnis: ia dapat diuji tanpa database maupun Telegram.
"""

from __future__ import annotations

from urllib.parse import quote

SALARY_PERIOD = {
    "month": "bulan",
    "year": "tahun",
    "hour": "jam",
    "day": "hari",
    "project": "proyek",
}

EMPLOYMENT_LABEL = {
    "full-time": "Penuh waktu",
    "part-time": "Paruh waktu",
    "contract": "Kontrak",
    "internship": "Magang",
    "freelance": "Lepas",
    "unknown": "Tidak disebutkan",
}

SOURCE_LABEL = {
    "dealls": "Dealls",
    "kalibrr": "Kalibrr",
    "remotive": "Remotive",
}

WELCOME = """<b>KarirLens</b> — lowongan dari Dealls, Kalibrr, dan Remotive.

Saya mengirim lowongan baru sesuai kriteria Anda, maksimal {limit} per hari.

<b>Perintah</b>
/start — daftar atau aktifkan kembali
/preferensi — lihat kriteria Anda
/preferensi kata kunci: backend, data
/preferensi lokasi: Jakarta, Bandung
/preferensi tipe: full-time, magang
/preferensi sumber: remotive
/preferensi hapus kata kunci: backend
/preferensi reset — kosongkan semua
/cv — unggah CV untuk mengisi skill
/skill — lihat dan hapus skill terkonfirmasi
/stop — berhenti menerima notifikasi
/bantuan — pesan ini"""

HELP = """<b>Perintah yang tersedia</b>

/cari — cari lowongan sekarang
/cari backend
/cari data analyst jakarta
/preferensi — kriteria notifikasi harian Anda
/preferensi kata kunci: backend, data analyst
/preferensi lokasi: Jakarta, Bandung
/preferensi tipe: full-time, part-time, kontrak, magang, freelance
/preferensi sumber: dealls, kalibrr, remotive
/preferensi hapus kata kunci: backend
/preferensi reset
/cv — kirim berkas PDF atau DOCX untuk membaca skill
/skill — lihat skill yang tersimpan
/skill hapus python
/stop — berhenti menerima notifikasi
/start — daftar atau aktifkan kembali

Kriteria yang dikosongkan berarti tidak menyaring. Jadi sebelum Anda mengatur
apa pun, notifikasi tetap datang."""


# Menu perintah yang muncul di klien Telegram saat pengguna mengetik "/".
# Dikirim lewat `setMyCommands`, bukan bagian dari formatter pesan.
#
# Batas Telegram: maksimal 100 perintah, deskripsi maksimal 256 karakter.
# Nama perintah wajib huruf kecil, angka, dan garis bawah saja.
#
# Yang didaftarkan hanya perintah tingkat atas (tanpa argumen) — varian
# `/preferensi kata kunci: …` tidak muat di menu dan tetap dijelaskan /bantuan.
BOT_COMMANDS = (
    ("start", "Daftar dan aktifkan notifikasi"),
    ("cari", "Cari lowongan sekarang"),
    ("preferensi", "Atur kriteria notifikasi harian"),
    ("cv", "Unggah CV untuk membaca skill"),
    ("skill", "Lihat skill tersimpan"),
    ("stop", "Berhenti menerima notifikasi"),
    ("bantuan", "Daftar perintah"),
)

STOP = """Notifikasi dihentikan. Preferensi Anda tetap tersimpan.

Kirim /start kapan saja untuk mengaktifkan kembali."""

CV_PROMPT = """Kirim berkas CV Anda sebagai <b>dokumen</b> (PDF atau DOCX, maksimal 5 MB).

Saya akan membaca skill di dalamnya, lalu menampilkan yang perlu Anda
konfirmasi. Berkas dan teks CV tidak disimpan."""

NO_CANDIDATES = """Tidak ada skill yang dapat dikenali dari CV itu.

Kemungkinan penyebabnya: PDF hasil pindai (gambar, bukan teks), atau CV yang
memang belum menyebut teknologi apa pun."""


def _rupiah(nilai) -> str:
    try:
        angka = int(float(nilai))
    except (TypeError, ValueError):
        return str(nilai)
    return f"{angka:,}".replace(",", ".")


def format_salary(job: dict) -> str | None:
    """Baris gaji, atau ``None`` bila tidak dicantumkan."""
    bawah = job.get("salary_min")
    atas = job.get("salary_max")
    if not bawah and not atas:
        return None

    mata_uang = str(job.get("salary_currency") or "IDR").upper()
    awalan = "Rp " if mata_uang == "IDR" else f"{mata_uang} "
    periode = SALARY_PERIOD.get(str(job.get("salary_period") or "").lower(), "")
    akhiran = f" / {periode}" if periode else ""

    if bawah and atas:
        isi = f"{awalan}{_rupiah(bawah)}–{_rupiah(atas)}"
    elif bawah:
        isi = f"Mulai {awalan}{_rupiah(bawah)}"
    else:
        isi = f"Sampai {awalan}{_rupiah(atas)}"
    return f"{isi}{akhiran}"


def format_job(job: dict) -> str:
    """Satu lowongan sebagai pesan ringkas.

    Isinya mengikuti PDF perencanaan: judul, perusahaan, lokasi, tipe kerja,
    dan tautan ke sumber asli. Gaji ditambahkan bila sumber mencantumkannya —
    dan hanya bila ada, bukan "tidak disebutkan".
    """
    baris = [f"<b>{_escape(job.get('title') or 'Lowongan')}</b>"]

    perusahaan = job.get("company_name")
    lokasi = job.get("location")
    bagian_dua = " · ".join(filter(None, [_escape(perusahaan or ""), _escape(lokasi or "")]))
    if bagian_dua:
        baris.append(bagian_dua)

    meta = []
    tipe = EMPLOYMENT_LABEL.get(str(job.get("employment_type") or "").lower())
    if tipe and tipe != "Tidak disebutkan":
        meta.append(tipe)
    sumber = SOURCE_LABEL.get(str(job.get("source") or "").lower())
    if sumber:
        meta.append(sumber)
    if meta:
        baris.append(" · ".join(meta))

    gaji = format_salary(job)
    if gaji:
        baris.append(gaji)

    url = job.get("source_url")
    if url:
        baris.append(f'\n<a href="{_escape(url)}">Lihat di sumber asli</a>')

    return "\n".join(baris)


def format_jobs(jobs: list[dict], *, header: str | None = None) -> list[str]:
    """Pecah daftar lowongan menjadi pesan-pesan terpisah.

    Satu pesan per lowongan, bukan satu pesan panjang: tautan tetap dapat
    diklik, dan percakapan mudah dibaca di layar ponsel.

    Telegram membatasi ~30 pesan/detik dan chat penuh jika dikirim sekaligus,
    jadi jumlahnya dibatasi pemanggil (``TELEGRAM_DAILY_LIMIT``).
    """
    pesan: list[str] = []
    if header:
        pesan.append(header)
    pesan.extend(format_job(job) for job in jobs)
    return pesan


def _escape(nilai) -> str:
    """Escape untuk parse_mode HTML.

    Telegram menolak pesan dengan tag tidak seimbang; judul lowongan dari
    sumber luar dapat memuat ``&`` atau ``<`` yang merusak seluruh pesan.
    """
    teks = str(nilai or "")
    return (
        teks.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def search_link(keyword: str, base: str = "") -> str:
    """Tautan ke katalog web untuk sebuah kata kunci."""
    return f"{base}/jobs?q={quote(str(keyword or ''))}"
