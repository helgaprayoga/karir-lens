"""Penyusunan teks pesan bot.

Dipisah dari ``service`` karena format pesan adalah presentasi, bukan aturan
bisnis: ia dapat diuji tanpa database maupun Telegram.

**Satu sumber untuk daftar perintah.** ``PERINTAH`` di bawah adalah daftar
tunggal yang dipakai tiga hal: teks sambutan ``/start``, teks ``/bantuan``, dan
menu ``setMyCommands``. Sebelumnya ketiganya ditulis terpisah, dan ``/cari``
pernah ditambahkan ke dua tempat tetapi lupa di yang ketiga — sehingga
pengguna melihat menu yang tidak memuat /cari. Sekarang tidak mungkin lagi.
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

# Satu daftar perintah. Urutan di sini menentukan urutan di semua tempat.
#
# Kolom:
#   nama    — tanpa garis miring, dipakai menu Telegram dan teks bantuan
#   ringkas — satu baris untuk menu `setMyCommands` (maks 256 karakter)
#   detail  — kalimat lengkap untuk /bantuan; jatuh ke `ringkas` bila kosong
#   contoh  — bentuk pakai; ditampilkan di /bantuan saja
#   menu    — True bila muncul di menu "/" Telegram
#
# `menu` sengaja eksplisit, bukan disimpulkan dari ada-tidaknya `contoh`.
# /cari punya contoh ("/cari backend") tetapi tetap harus ada di menu —
# menyimpulkannya pernah membuat /cari hilang dari menu sama sekali.
PERINTAH = (
    {
        "nama": "start",
        "ringkas": "Daftar dan aktifkan notifikasi",
        "detail": "Daftar sebagai penerima notifikasi, atau aktifkan kembali setelah /stop",
        "singkat": "Daftar atau aktifkan kembali",
        "menu": True,
    },
    {
        "nama": "cari",
        "ringkas": "Cari lowongan sekarang",
        "detail": "Cari lowongan saat ini juga. Tanpa kata, menampilkan pratinjau "
                  "notifikasi sesuai kriteria Anda",
        "singkat": "Cari lowongan sekarang",
        "contoh": ("/cari backend", "/cari data analyst jakarta", "/cari"),
        "menu": True,
    },
    {
        "nama": "preferensi",
        "ringkas": "Atur kriteria notifikasi",
        "detail": "Lihat atau ubah kriteria notifikasi harian",
        "singkat": "Atur kriteria notifikasi",
        "contoh": (
            "/preferensi kata kunci: backend, data analyst",
            "/preferensi lokasi: Jakarta, Bandung",
            "/preferensi tipe: full-time, magang",
            "/preferensi sumber: dealls, remotive",
            "/preferensi hapus kata kunci: backend",
            "/preferensi reset",
        ),
        "menu": True,
    },
    {
        "nama": "cv",
        "ringkas": "Unggah CV untuk membaca skill",
        "detail": "Kirim berkas PDF atau DOCX sebagai dokumen untuk membaca skill. "
                  "Skill yang dikonfirmasi ikut menyaring notifikasi",
        "singkat": "Unggah CV untuk membaca skill",
        "menu": True,
    },
    {
        "nama": "skill",
        "ringkas": "Lihat skill tersimpan",
        "detail": "Lihat skill yang tersimpan, atau hapus satu",
        "singkat": "Lihat skill tersimpan",
        "contoh": ("/skill hapus python",),
        "menu": True,
    },
    {
        "nama": "stop",
        "ringkas": "Berhenti menerima notifikasi",
        "detail": "Hentikan notifikasi. Kriteria dan skill Anda tetap tersimpan",
        "singkat": "Berhenti menerima notifikasi",
        "menu": True,
    },
    {
        "nama": "bantuan",
        "ringkas": "Daftar perintah",
        "detail": "Tampilkan pesan ini",
        "singkat": "Daftar perintah",
        "menu": True,
    },
)


def _baris_perintah(p: dict, *, pakai_contoh: bool, ringkas: bool = False) -> list[str]:
    """Baris teks untuk satu perintah.

    ``ringkas`` memakai kalimat pendek (``singkat``) untuk /start; bentuk
    panjang (``detail``) dipakai /bantuan.
    """
    if ringkas:
        isi = p.get("singkat") or p["ringkas"]
    else:
        isi = p.get("detail") or p["ringkas"]

    baris = [f"/{p['nama']} — {isi}"]

    if pakai_contoh:
        baris.extend(f"    {contoh}" for contoh in p.get("contoh") or ())

    return baris


def daftar_perintah(*, rinci: bool) -> str:
    """Daftar perintah siap kirim.

    ``rinci=False`` untuk /start: kalimat pendek tanpa contoh — tujuannya
    menyambut, bukan menjadi manual.
    ``rinci=True`` untuk /bantuan: kalimat lengkap beserta contoh pakainya.
    """
    baris: list[str] = []
    for p in PERINTAH:
        baris.extend(
            _baris_perintah(p, pakai_contoh=rinci, ringkas=not rinci)
        )
        if rinci and p.get("contoh"):
            baris.append("")
    return "\n".join(baris).rstrip()


def menu_perintah() -> tuple[tuple[str, str], ...]:
    """Pasangan ``(nama, deskripsi)`` untuk ``setMyCommands``.

    Hanya perintah bertanda ``menu``: deskripsinya satu baris, karena menu
    Telegram tidak punya tempat untuk kalimat panjang.
    """
    return tuple(
        (p["nama"], p["ringkas"]) for p in PERINTAH if p.get("menu")
    )


def sambutan(*, limit: int) -> str:
    """Teks /start."""
    return f"""<b>KarirLens</b> — lowongan dari Dealls, Kalibrr, dan Remotive.

Saya mengirim lowongan baru sesuai kriteria Anda, maksimal {limit} per hari.

<b>Perintah</b>
{daftar_perintah(rinci=False)}

Ketik /bantuan untuk bentuk pakai lengkap."""


def bantuan() -> str:
    """Teks /bantuan."""
    return f"""<b>Perintah yang tersedia</b>

{daftar_perintah(rinci=True)}

<b>Cara penyaringan bekerja</b>
Kata kunci dan skill dari CV Anda digabung: lowongan lolos bila menyebut
salah satunya. Lokasi dan tipe kerja harus cocok semua.

Kriteria yang dikosongkan berarti tidak menyaring — sebelum Anda mengatur
apa pun, notifikasi tetap datang."""


# Menu untuk `setMyCommands`. Dihitung dari PERINTAH, bukan ditulis ulang.
BOT_COMMANDS = menu_perintah()


STOP = """Notifikasi dihentikan. Kriteria dan skill Anda tetap tersimpan.

Kirim /start kapan saja untuk mengaktifkan kembali."""

CV_PROMPT = """Kirim berkas CV Anda sebagai <b>dokumen</b> (PDF atau DOCX, maksimal 5 MB).

Saya membaca skill di dalamnya, lalu menampilkan yang perlu Anda konfirmasi.
Berkas dan teks CV tidak disimpan.

Skill yang Anda konfirmasi ikut dipakai menyaring notifikasi harian."""

NO_CANDIDATES = """Tidak ada skill yang dapat dikenali dari CV itu.

Kemungkinan penyebabnya: PDF hasil pindai (gambar, bukan teks), atau CV yang
memang belum menyebut teknologi apa pun."""

# --- pesan keadaan --------------------------------------------------------

BELUM_DAFTAR = "Anda belum terdaftar. Kirim /start untuk mulai."

PREFERENSI_KOSONG = """Belum ada kriteria. Notifikasi saat ini mengirim <b>semua</b> lowongan baru.

Atur dengan /preferensi kata kunci: backend, atau unggah CV lewat /cv.

Untuk mencari sesuatu sekarang, tulis misalnya /cari backend."""

PREFERENSI_DIHAPUS = """<b>Kriteria dikosongkan.</b>

Kriteria kosong berarti tidak menyaring — Anda akan menerima semua lowongan baru."""

BELUM_TAUT = """Belum ada skill tersimpan.

Unggah CV lewat /cv, atau tautkan akun web dengan
<code>/tautkan email password</code> bila Anda sudah pernah mengunggahnya di situs."""

BELUM_ADA_SKILL = "Belum ada skill tersimpan. Kirim /cv lalu unggah CV Anda."

KONFIRMASI_BUTUH_AKUN = """Langkah terakhir butuh akun web.

Daftar di situs, lalu tautkan: <code>/tautkan email password</code>.

Skill disimpan atas nama akun supaya rekomendasi di situs ikut memakainya."""


def header_notifikasi(jumlah: int, *, sejak_jam: int) -> str:
    """Pembuka sebelum daftar lowongan.

    Dikirim lebih dulu supaya pengguna tahu apa yang akan muncul di bawahnya —
    tanpa ini, rangkaian notifikasi terasa seperti pesan acak tanpa konteks.

    ``sejak_jam`` menyebut jendela waktu yang dipakai, sehingga pengguna
    memahami bahwa yang dikirim adalah lowongan sejak notifikasi sebelumnya,
    bukan "hari ini" menurut kalender.
    """
    satuan = f"{sejak_jam} jam terakhir" if sejak_jam != 24 else "24 jam terakhir"
    return (
        f"<b>{jumlah} lowongan baru</b> untuk Anda\n"
        f"<i>Masuk dalam {satuan}.</i>"
    )


def tidak_ada_lowongan(*, sejak_jam: int) -> str:
    """Dikirim hanya saat eksekusi manual, bukan notifikasi terjadwal.

    Notifikasi harian yang kosong sebaiknya diam: mengirim "tidak ada
    lowongan" setiap hari hanya menambah derau. Tetapi saat pengguna menguji
    atau memicu manual, diam membuatnya mengira botnya rusak.
    """
    return (
        f"Tidak ada lowongan baru dalam {sejak_jam} jam terakhir.\n\n"
        "Kalau ini lebih sedikit dari yang Anda harapkan, periksa kriteria "
        "dengan /preferensi, atau pratinjau hasilnya dengan /cari."
    )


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


def escape(nilai) -> str:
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


# Nama lama dipertahankan: dipakai internal di modul ini dan di service.
_escape = escape


def search_link(keyword: str, base: str = "") -> str:
    """Tautan ke katalog web untuk sebuah kata kunci."""
    return f"{base}/jobs?q={quote(str(keyword or ''))}"
