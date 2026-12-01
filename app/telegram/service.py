"""Aturan bisnis bot Telegram.

Lapisan ini tidak mengenal Flask dan tidak memanggil Telegram langsung: ia
menerima klien sebagai argumen, sehingga dapat diuji dengan klien tiruan.

Pembagian tugas:

- ``preferences``  — parsing teks perintah (murni)
- ``matching``     — penyaringan lowongan (murni)
- ``messages``     — penyusunan teks (murni)
- ``service``      — di sini: orkestrasi, penyimpanan, dan pemanggilan modul lain

Data milik modul lain diambil lewat **service** modul tersebut, bukan
repository-nya (ARCHITECTURE §4 aturan 2).
"""

from __future__ import annotations

import logging

from core.errors import ValidationError

from . import matching, messages, preferences, repository

logger = logging.getLogger(__name__)


# --- pendaftaran ----------------------------------------------------------


def daftar(chat_id: int, username: str | None, display_name: str | None, *,
           limit: int) -> str:
    """``/start``: daftarkan pelanggan dan kembalikan teks sambutan."""
    lama = repository.find_subscriber(chat_id)
    repository.upsert_subscriber(chat_id, username, display_name)

    # Pelanggan lama yang pernah /stop diaktifkan kembali di sini — /start
    # adalah satu-satunya cara mengaktifkan kembali.
    if lama is not None and not lama.get("is_active", True):
        repository.set_active(chat_id, True)

    return messages.sambutan(limit=limit)


def berhenti(chat_id: int) -> str:
    """``/stop``: hentikan notifikasi tanpa menghapus preferensi."""
    if repository.find_subscriber(chat_id) is None:
        return messages.BELUM_DAFTAR
    repository.set_active(chat_id, False)
    return messages.STOP


# --- preferensi -----------------------------------------------------------


def lihat_preferensi(chat_id: int) -> str:
    simpan = repository.find_preferences(chat_id)
    return "<b>Kriteria Anda</b>\n\n" + preferences.describe(simpan)


def ubah_preferensi(chat_id: int, teks: str) -> str:
    """Terapkan satu perintah ``/preferensi`` dan balas hasilnya.

    Masukan yang salah dibalas dengan penjelasan, bukan pengecualian: bot tidak
    boleh diam ketika pengguna salah format.
    """
    hasil = preferences.parse_preference(teks)

    if hasil.action == "show":
        return lihat_preferensi(chat_id)

    if hasil.action == "reset":
        kosong = {
            "keywords": [],
            "locations": [],
            "employment_types": [],
            "sources": [],
        }
        repository.save_preferences(chat_id, **kosong)
        return messages.PREFERENSI_DIHAPUS

    if not hasil.ok:
        return "<b>Belum bisa disimpan.</b>\n\n" + "\n".join(f"• {pesan}" for pesan in hasil.errors)

    sekarang = repository.find_preferences(chat_id) or {}
    nilai = preferences.merge_values(sekarang.get(hasil.field), hasil.values, hasil.action)
    repository.save_preferences(chat_id, **{hasil.field: nilai})

    judul = {
        "keywords": "Kata kunci",
        "locations": "Lokasi",
        "employment_types": "Tipe kerja",
        "sources": "Sumber",
    }[hasil.field]

    if hasil.action == "clear":
        kabar = f"Dihapus dari {judul.lower()}: <b>{', '.join(hasil.values)}</b>"
    else:
        kabar = f"{judul} diperbarui: <b>{', '.join(hasil.values)}</b>"

    catatan = ""
    if hasil.errors:
        catatan = "\n\n" + "\n".join(f"• {pesan}" for pesan in hasil.errors)

    return kabar + catatan + "\n\n<b>Kriteria sekarang</b>\n" + preferences.describe(
        repository.find_preferences(chat_id)
    )


# --- skill ----------------------------------------------------------------


def skill_terkonfirmasi(chat_id: int) -> list[str]:
    """Skill milik pelanggan: dari akun web bila tertaut, atau dari bot."""
    langganan = repository.find_subscriber(chat_id) or {}
    user_id = langganan.get("user_id")
    if not user_id:
        return []

    from app.profile import service as profile_service

    return [row["skill"] for row in profile_service.list_confirmed_skills(user_id) if row.get("skill")]


def lihat_skill(chat_id: int) -> str:
    langganan = repository.find_subscriber(chat_id) or {}
    if not langganan.get("user_id"):
        return messages.BELUM_TAUT

    skill = skill_terkonfirmasi(chat_id)
    if not skill:
        return messages.BELUM_ADA_SKILL

    baris = "\n".join(f"• {nama}" for nama in skill)
    return (
        f"<b>Skill terkonfirmasi</b> ({len(skill)})\n\n{baris}\n\n"
        "Hapus satu dengan <code>/skill hapus nama_skill</code>."
    )


def hapus_skill(chat_id: int, nama: str) -> str:
    langganan = repository.find_subscriber(chat_id) or {}
    user_id = langganan.get("user_id")
    if not user_id:
        return messages.BELUM_ADA_SKILL

    from app.profile import service as profile_service

    target = str(nama or "").strip().lower()
    for row in profile_service.list_confirmed_skills(user_id):
        if str(row.get("skill") or "").lower() == target:
            profile_service.remove_skill(user_id, row["id"])
            return f"<b>{target}</b> dihapus dari skill Anda."

    return f"<b>{target}</b> tidak ada di daftar skill Anda."


# --- CV -------------------------------------------------------------------


def proses_cv(chat_id: int, nama_berkas: str, isi: bytes) -> str:
    """Baca skill dari berkas CV, simpan kandidat, kembalikan ringkasannya.

    Ekstraksi memakai jalur yang sama dengan web (``app/cv/service``), sehingga
    aturan privasi dan kamus skill berlaku identik: berkas sementara dihapus,
    teks tidak dicatat ke log.
    """
    from app.cv import service as cv_service

    class _Berkas:
        """Pembungkus kecil agar FileStorage-nya Flask bisa dipakai ulang.

        ``cv_service.validate_upload`` membaca `filename` dan `mimetype`, lalu
        `save()` menulis ke path tujuan. Itu tiga hal yang dibutuhkan.
        """

        def __init__(self, filename: str, content: bytes) -> None:
            self.filename = filename
            self.content = content
            self.mimetype = _mimetype(filename)

        def save(self, path: str) -> None:
            with open(path, "wb") as berkas:
                berkas.write(self.content)

    try:
        hasil = cv_service.extract_and_suggest(_Berkas(nama_berkas, isi))
    except ValidationError as galat:
        return f"<b>CV tidak dapat dibaca.</b>\n\n{galat.message}"

    kandidat = hasil.get("skills") or []
    repository.replace_candidates(chat_id, kandidat)

    if not kandidat:
        return messages.NO_CANDIDATES

    baris = "\n".join(f"• {nama}" for nama in kandidat)
    return (
        f"<b>{len(kandidat)} skill terbaca dari CV Anda</b>\n\n{baris}\n\n"
        "Balas <code>/konfirmasi semua</code> untuk menyimpan semuanya, atau "
        "<code>/konfirmasi python, sql</code> untuk memilih sebagian."
    )


def konfirmasi_skill(chat_id: int, pilihan: str) -> str:
    """Simpan skill yang dipilih dari kandidat CV."""
    langganan = repository.find_subscriber(chat_id) or {}
    user_id = langganan.get("user_id")
    if not user_id:
        return messages.KONFIRMASI_BUTUH_AKUN

    kandidat = repository.find_candidates(chat_id)
    if not kandidat:
        return messages.BELUM_ADA_SKILL

    teks = str(pilihan or "").strip().lower()
    if teks in {"semua", "all"}:
        dipilih = kandidat
    else:
        diminta = {bagian.strip() for bagian in teks.replace(";", ",").split(",") if bagian.strip()}
        dipilih = [nama for nama in kandidat if nama in diminta]
        if not dipilih:
            return (
                "Tidak ada nama yang cocok dengan kandidat.\n\n"
                "Kandidat: " + ", ".join(kandidat)
            )

    from app.profile import service as profile_service

    profile_service.confirm_skills(user_id, dipilih, source="cv")
    for nama in dipilih:
        repository.remove_candidate(chat_id, nama)

    return f"<b>{len(dipilih)} skill disimpan.</b>\n\n" + "\n".join(f"• {n}" for n in dipilih)


def tautkan_akun(chat_id: int, email: str, password: str) -> str:
    """Tautkan chat ini ke akun web, supaya skill CV dipakai untuk rekomendasi."""
    from app.auth import service as auth_service

    try:
        pengguna = auth_service.authenticate(email, password)
    except ValidationError as galat:
        return f"<b>Gagal menautkan.</b>\n\n{galat.message}"

    if pengguna is None:
        return "<b>Gagal menautkan.</b>\n\nEmail atau password salah."

    # `authenticate` mengembalikan objek User Flask-Login, bukan dict.
    repository.link_user(chat_id, pengguna.id)
    return (
        f"Akun <b>{pengguna.email}</b> tertaut.\n\n"
        "Skill dari CV Anda sekarang dipakai menyusun notifikasi."
    )


# --- notifikasi -----------------------------------------------------------


def cari_lowongan(chat_id: int, kata: str, *, batas: int = 5) -> tuple[str, list[dict]]:
    """``/cari``: pencarian manual, atau pratinjau kriteria bila tanpa kata.

    Dua perilaku, dipilih dari ada tidaknya argumen:

    - ``/cari backend`` — pencarian manual. Kata pengguna yang menentukan;
      preferensi dan skill **tidak** diberlakukan, karena ia sedang meminta
      hasil untuk "backend", bukan untuk gabungan kriterianya.
    - ``/cari`` — **pratinjau**: apa yang akan dikirim notifikasi hari ini,
      memakai preferensi + skill. Berguna untuk memeriksa apakah kriteria sudah
      benar tanpa menunggu jadwal.

    Kembalian ``(pesan_pembuka, daftar_lowongan)``. Pemisahan ini perlu karena
    tiap lowongan dikirim sebagai pesan tersendiri — lihat ``messages.format_job``.
    """
    from app.jobs import service as jobs_service

    kata = " ".join(str(kata or "").split())

    if not kata:
        return _pratinjau(chat_id, batas=batas)

    hasil = jobs_service.search_jobs(q=kata, per_page=batas)
    items = hasil.get("items") or []
    total = (hasil.get("meta") or {}).get("total", len(items))

    if not items:
        return (
            f"Tidak ada lowongan yang cocok dengan <b>{messages.escape(kata)}</b>.\n\n"
            "Coba kata yang lebih umum, atau kirim /cari tanpa kata untuk "
            "melihat hasil sesuai kriteria Anda.",
            [],
        )

    pembuka = (
        f"<b>{total} lowongan</b> cocok dengan “{messages.escape(kata)}”.\n"
        f"Menampilkan {len(items)} teratas."
    )
    return pembuka, items


def _pratinjau(chat_id: int, *, batas: int) -> tuple[str, list[dict]]:
    """Hasil yang akan dikirim notifikasi hari ini, tanpa mengirim/mencatat."""
    from app.jobs import service as jobs_service

    langganan = repository.find_subscriber(chat_id) or {}
    preferensi = repository.find_preferences(chat_id)
    skill = skill_terkonfirmasi(chat_id)

    if not preferensi and not skill:
        return messages.PREFERENSI_KOSONG, []

    lowongan = jobs_service.lowongan_terbaru(days=2)
    sudah = repository.sent_job_ids(chat_id)
    cocok = matching.saring(
        lowongan, preferensi, skills=skill, sent_ids=sudah
    )
    pilihan = cocok[:batas]

    istilah = matching.istilah_pencarian(preferensi, skill)
    ringkas = []
    if istilah:
        ringkas.append("istilah: " + ", ".join(istilah[:6]))
    if preferensi and preferensi.get("locations"):
        ringkas.append("lokasi: " + ", ".join(preferensi["locations"]))
    if preferensi and preferensi.get("employment_types"):
        ringkas.append("tipe: " + ", ".join(preferensi["employment_types"]))

    kepala = "<b>Pratinjau notifikasi</b>\n" + "\n".join(f"• {r}" for r in ringkas)

    if not pilihan:
        return (
            kepala + "\n\nTidak ada lowongan baru yang cocok saat ini. "
            "Coba longgarkan kriteria dengan /preferensi reset.",
            [],
        )

    return (
        kepala + f"\n\n<b>{len(cocok)} lowongan</b> cocok; menampilkan {len(pilihan)} teratas.",
        pilihan,
    )


def kirim_notifikasi(
    klien,
    *,
    limit: int,
    jam: int = 24,
    abaikan_batas: bool = False,
    batas_total: int = 150,
) -> dict:
    """Kirim lowongan baru ke seluruh pelanggan aktif.

    **Jendela waktu, bukan hari kalender.** Lowongan yang dikirim adalah yang
    terbit **setelah kiriman terakhir ke chat itu**, dibatasi paling jauh
    ``jam`` ke belakang. Dengan begitu:

    - Jadwal pukul 07:00 mengirim lowongan sejak 07:00 kemarin sampai 07:00
      hari ini — bukan hanya 00:00–07:00.
    - Jadwal yang diubah-ubah (07:00, lalu 21:00) tetap mengirim rentang yang
      bersambung; tidak ada lowongan yang terlewat maupun terkirim dua kali.

    ``sent_ids`` tetap dipakai sebagai pengaman terakhir: kalau jendela
    tumpang tindih, lowongan yang sudah pernah dikirim tidak dikirim lagi.

    ``abaikan_batas`` mematikan batas harian per pelanggan. Disediakan **hanya**
    untuk pengujian manual (``--abaikan-batas``): tanpa itu, sekali menerima
    10 notifikasi, eksekusi berikutnya pada hari yang sama akan diam, dan itu
    terlihat seperti bot rusak.

    ``batas_total`` membatasi jumlah pesan dalam **satu eksekusi**, lintas
    pelanggan. ``limit`` hanya membatasi per pelanggan; tanpa batas total, 100
    pelanggan berarti 1000 pesan berturut-turut dan Telegram membalas 429
    lalu memblokir bot untuk sementara. Pelanggan yang belum terlayani akan
    mendapatkannya pada eksekusi berikutnya, karena ``sent_ids`` membuat
    pengiriman bersifat melanjutkan.

    Kembalian berupa ringkasan untuk dicetak ke log Actions.
    """
    from app.jobs import service as jobs_service

    pelanggan = repository.active_subscribers()
    if not pelanggan:
        logger.info("Notifikasi: tidak ada pelanggan aktif.")
        return {"subscribers": 0, "sent": 0, "failed": 0, "jobs": 0, "kosong": True}

    # Kandidat diambil sekali untuk semua pelanggan, memakai jendela terlebar.
    # Penyaringan per pelanggan memakai batas waktunya sendiri di bawah.
    lowongan = jobs_service.lowongan_terbaru(jam=jam)
    logger.info("Notifikasi: %d lowongan terbit dalam %d jam terakhir.", len(lowongan), jam)

    terkirim = 0
    gagal = 0
    ada_yang_kirim = False
    dipotong = False

    for langganan in pelanggan:
        chat_id = langganan["chat_id"]

        if terkirim >= batas_total:
            # Kuota eksekusi habis. Pelanggan berikutnya dilayani pada eksekusi
            # selanjutnya; `sent_ids` membuat pengiriman bersifat melanjutkan.
            dipotong = True
            logger.warning(
                "Batas total %d pesan per eksekusi tercapai; pelanggan berikutnya "
                "dilayani pada eksekusi selanjutnya.",
                batas_total,
            )
            break

        try:
            sudah = repository.sent_job_ids(chat_id)

            if not abaikan_batas:
                terpakai = repository.count_sent_today(chat_id)
                sisa_jatah = max(0, limit - terpakai)
                if sisa_jatah == 0:
                    logger.info(
                        "Chat %s: batas %d/24 jam sudah terpakai, dilewati.", chat_id, limit
                    )
                    continue
            else:
                sisa_jatah = limit

            # Batasi juga oleh sisa kuota total eksekusi ini. Bila kuota
            # memotong jatah, catat sekarang: pelanggan ini kehilangan
            # sebagian hasilnya.
            sisa_kuota = batas_total - terkirim
            if sisa_jatah > sisa_kuota:
                sisa_jatah = sisa_kuota
                dipotong = True

            # Awal jendela: kiriman terakhir ke chat ini. Pelanggan baru
            # memakai seluruh jendela.
            awal = repository.terakhir_kirim(chat_id)
            kandidat = _sejak(lowongan, awal) if awal else lowongan

            cocok = matching.saring(
                kandidat,
                langganan.get("preferences"),
                skills=skill_terkonfirmasi(chat_id),
                sent_ids=sudah,
            )
            pilihan = cocok[:sisa_jatah]

            if not pilihan:
                continue

            # Pembuka lebih dulu, supaya daftar di bawahnya punya konteks.
            klien.send_message(
                chat_id,
                messages.header_notifikasi(len(pilihan), sejak_jam=jam),
                parse_mode="HTML",
            )

            for job in pilihan:
                klien.send_message(chat_id, messages.format_job(job), parse_mode="HTML")
                terkirim += 1

            repository.mark_sent(chat_id, [job["id"] for job in pilihan])
            ada_yang_kirim = True
        except Exception as galat:  # noqa: BLE001 - satu penerima gagal tidak boleh menghentikan sisanya
            gagal += 1
            logger.warning(
                "Notifikasi ke chat %s gagal (%s).", chat_id, type(galat).__name__
            )

    ringkasan = {
        "subscribers": len(pelanggan),
        "sent": terkirim,
        "failed": gagal,
        "jobs": len(lowongan),
        "kosong": not ada_yang_kirim,
        "dipotong": dipotong,
    }
    logger.info(
        "Notifikasi selesai: %d pelanggan, %d pesan terkirim, %d gagal.",
        ringkasan["subscribers"], ringkasan["sent"], ringkasan["failed"],
    )
    return ringkasan


def _sejak(lowongan: list[dict], awal: str) -> list[dict]:
    """Lowongan yang **terbit** setelah ``awal`` (string ISO).

    Memakai ``posted_at``, bukan ``scraped_at``: yang dimaksud "baru" adalah
    kapan lowongan itu terbit di sumbernya, bukan kapan KarirLens mengambilnya.
    Pipeline ``--replace`` menyegarkan ``scraped_at`` untuk seluruh daftar,
    termasuk lowongan berumur berbulan-bulan.

    Perbandingan memakai ``datetime``, bukan teks ISO: bentuknya bisa berbeda
    (``+00:00`` vs ``Z``) dan perbandingan teks akan salah pada kasus itu.
    """
    from datetime import datetime, timezone

    try:
        batas = datetime.fromisoformat(str(awal).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return lowongan

    if batas.tzinfo is None:
        batas = batas.replace(tzinfo=timezone.utc)

    hasil = []
    for job in lowongan:
        teks = job.get("posted_at")
        if not teks:
            # Tanpa tanggal terbit, tidak ada dasar menyaring; ikutkan dan
            # biarkan `sent_ids` yang mencegah duplikat.
            hasil.append(job)
            continue
        try:
            waktu = datetime.fromisoformat(str(teks).replace("Z", "+00:00"))
        except ValueError:
            hasil.append(job)
            continue
        if waktu.tzinfo is None:
            waktu = waktu.replace(tzinfo=timezone.utc)
        if waktu > batas:
            hasil.append(job)

    return hasil


def _mimetype(nama: str) -> str:
    """Tebak MIME dari ekstensi; None bila tidak dikenal.

    ``validate_upload`` menerima MIME kosong selama ekstensinya sah, jadi
    nilai kosong aman untuk nama berkas tanpa ekstensi yang dikenal.
    """
    nama = str(nama or "").lower()
    if nama.endswith(".pdf"):
        return "application/pdf"
    if nama.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return ""
