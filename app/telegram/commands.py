"""Penerjemah update Telegram menjadi aksi bot.

Modul ini **tidak** memanggil Telegram dan tidak menyentuh database: ia
menerima satu update (dict), memanggil ``service``, lalu mengembalikan daftar
balasan yang harus dikirim. Pemisahan ini membuat seluruh perilaku perintah
dapat diuji dengan klien tiruan.

Bentuk update Telegram yang ditangani:

- ``message.text`` berawalan ``/`` → perintah
- ``message.document`` → unggahan CV
- ``callback_query`` → tombol inline
"""

from __future__ import annotations

import logging

from . import messages, service

logger = logging.getLogger(__name__)

# Batas Telegram: bot hanya boleh mengunduh berkas sampai 20 MB lewat Bot API,
# tetapi KarirLens membatasi CV ke 5 MB lebih awal.
MAX_CV_BYTES = 5 * 1024 * 1024


def _perintah(teks: str) -> tuple[str, str]:
    """Pisahkan ``/perintah@NamaBot argumen`` menjadi (perintah, argumen).

    Telegram menyertakan nama bot pada perintah di grup (``/start@KarirLensBot``).
    Tanpa pemisahan ini, perintah di grup tidak dikenali sama sekali.
    """
    teks = (teks or "").strip()
    if not teks.startswith("/"):
        return "", ""
    bagian = teks[1:]
    nama, _, argumen = bagian.partition(" ")
    nama = nama.split("@", 1)[0].lower()
    return nama, argumen.strip()


def handle_update(update: dict, klien, *, limit: int) -> list[dict]:
    """Proses satu update; kembalikan balasan yang perlu dikirim.

    Setiap balasan berbentuk ``{"chat_id": id, "text": str, "parse_mode": "HTML"}``.
    Kembalian berupa list karena satu perintah bisa menghasilkan satu balasan
    saja, tetapi bentuk ini menyisakan ruang untuk balasan ganda tanpa
    mengubah kontrak.
    """
    pesan = update.get("message")
    callback = update.get("callback_query")

    if callback:
        return _tangani_callback(callback, klien, limit=limit)

    if not pesan:
        return []

    chat = pesan.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return []

    # Dokumen: unggahan CV.
    if pesan.get("document"):
        return _tangani_dokumen(pesan, klien, chat_id, limit=limit)

    teks = pesan.get("text") or ""
    nama, argumen = _perintah(teks)

    if not nama:
        return [
            {
                "chat_id": chat_id,
                "text": "Saya hanya menanggapi perintah. Kirim /bantuan untuk daftarnya.",
                "parse_mode": "HTML",
            }
        ]

    balasan = _tangani_perintah(nama, argumen, chat, chat_id, klien, limit=limit)
    if balasan is None:
        return []

    # `/cari` mengembalikan beberapa pesan (pembuka + satu per lowongan), jadi
    # bentuknya list. Perintah lain mengembalikan satu string.
    if isinstance(balasan, list):
        return balasan

    return [{"chat_id": chat_id, "text": balasan, "parse_mode": "HTML"}]


def _tangani_perintah(nama: str, argumen: str, chat: dict, chat_id: int,
                      klien, *, limit: int):
    """Kembalikan teks balasan, daftar balasan, atau ``None``."""
    username = chat.get("username")
    display = " ".join(
        filter(None, [chat.get("first_name"), chat.get("last_name")])
    ) or username

    if nama in {"start", "mulai"}:
        return service.daftar(chat_id, username, display, limit=limit)

    if nama in {"bantuan", "help"}:
        return messages.bantuan()

    if nama in {"cari", "search"}:
        # Pencarian langsung: pembuka, lalu satu pesan per lowongan.
        pembuka, items = service.cari_lowongan(chat_id, argumen)
        balasan = [{"chat_id": chat_id, "text": pembuka, "parse_mode": "HTML"}]
        balasan.extend(
            {
                "chat_id": chat_id,
                "text": messages.format_job(job),
                "parse_mode": "HTML",
            }
            for job in items
        )
        return balasan

    if nama in {"stop", "berhenti"}:
        return service.berhenti(chat_id)

    if nama in {"preferensi", "preference", "pref"}:
        return service.ubah_preferensi(chat_id, argumen) if argumen else service.lihat_preferensi(chat_id)

    if nama in {"cv"}:
        return messages.CV_PROMPT

    if nama in {"konfirmasi", "confirm"}:
        return service.konfirmasi_skill(chat_id, argumen)

    if nama == "skill":
        if argumen.lower().startswith(("hapus ", "buang ")):
            nama_skill = argumen.split(" ", 1)[1] if " " in argumen else ""
            return service.hapus_skill(chat_id, nama_skill)
        return service.lihat_skill(chat_id)

    if nama in {"tautkan", "link"}:
        bagian = argumen.split()
        if len(bagian) < 2:
            return (
                "Format: <code>/tautkan email password</code>\n\n"
                "Dipakai supaya skill dari CV tersimpan di akun Anda dan ikut "
                "menghitung rekomendasi di situs."
            )
        return service.tautkan_akun(chat_id, bagian[0], bagian[1])

    if nama in {"id"}:
        return f"Chat ID Anda: <code>{chat_id}</code>"

    return (
        f"Perintah <code>/{nama}</code> tidak dikenal.\n\nKirim /bantuan untuk daftarnya."
    )


def _tangani_dokumen(pesan: dict, klien, chat_id: int, *, limit: int) -> list[dict]:
    """Unduh dokumen dari Telegram lalu baca skill-nya."""
    dokumen = pesan.get("document") or {}
    nama = dokumen.get("file_name") or "cv"
    ukuran = dokumen.get("file_size") or 0
    file_id = dokumen.get("file_id")

    def balas(teks: str) -> list[dict]:
        return [{"chat_id": chat_id, "text": teks, "parse_mode": "HTML"}]

    if not file_id:
        return balas("Berkas tidak dapat dibaca.")

    if ukuran and ukuran > MAX_CV_BYTES:
        return balas(
            f"Berkas {ukuran / 1048576:.1f} MB melebihi batas "
            f"{MAX_CV_BYTES // 1048576} MB."
        )

    if not str(nama).lower().endswith((".pdf", ".docx")):
        return balas("Format harus PDF atau DOCX.")

    isi = _unduh(klien, file_id)
    if isi is None:
        return balas(
            "Berkas gagal diunduh dari Telegram. Coba kirim ulang, atau unggah "
            "lewat halaman CV di situs."
        )

    return balas(service.proses_cv(chat_id, nama, isi))


def _unduh(klien, file_id: str) -> bytes | None:
    """Ambil isi berkas lewat Bot API.

    Metode ini bukan bagian dari protokol kecil di ``core/external/telegram``
    (yang hanya mengirim), jadi dipanggil langsung. Ia tetap memakai klien yang
    sama supaya sesi HTTP dan token tidak diduplikasi.
    """
    try:
        info = klien._panggil("getFile", {"file_id": file_id})
        path = info.get("file_path")
        if not path:
            return None
        url = f"{klien.base_url}/file/bot{klien.token}/{path}"
        respons = klien._session_atau_buat().get(url, timeout=30)
        if respons.status_code != 200:
            logger.warning("Unduh berkas Telegram gagal (%s).", respons.status_code)
            return None
        return respons.content
    except Exception as galat:  # noqa: BLE001
        logger.warning("Unduh berkas Telegram gagal (%s).", type(galat).__name__)
        return None


def _tangani_callback(callback: dict, klien, *, limit: int) -> list[dict]:
    """Tangani tombol inline.

    Saat ini tombol hanya dipakai untuk konfirmasi cepat; Telegram tetap harus
    mendapat ``answerCallbackQuery`` supaya ikon loading di klien menghilang.
    """
    callback_id = callback.get("id")
    data = str(callback.get("data") or "")
    pesan = callback.get("message") or {}
    chat_id = (pesan.get("chat") or {}).get("id")

    if callback_id:
        try:
            klien.answer_callback(callback_id)
        except Exception as galat:  # noqa: BLE001
            logger.warning("answerCallbackQuery gagal (%s).", type(galat).__name__)

    if chat_id is None:
        return []

    if data == "skip":
        return []

    if data.startswith("confirm:"):
        return [
            {
                "chat_id": chat_id,
                "text": service.konfirmasi_skill(chat_id, data.split(":", 1)[1]),
                "parse_mode": "HTML",
            }
        ]

    return []
