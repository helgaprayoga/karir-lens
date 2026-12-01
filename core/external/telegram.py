"""Klien Bot API Telegram.

Diletakkan di ``core/external/`` bersama klien DeepSeek: dipakai dua entrypoint
(webhook Flask dan worker notifikasi) dan harus dapat diganti stub saat
pengujian tanpa memanggil jaringan.

**Kenapa ``requests``, bukan pustaka bot.** Yang dibutuhkan hanya empat operasi
— kirim pesan, kirim dokumen, jawab callback, pasang webhook — dan semuanya
satu panggilan HTTP. Pustaka bot pihak ketiga menambah dependensi yang harus
dipahami tanpa menyelesaikan masalah yang nyata di proyek ini, sama seperti
alasan ``scraper`` memakai ``requests`` langsung.

**Batas keamanan.** Token tidak pernah dicatat ke log; pesan galat hanya memuat
kode status dan ``description`` dari Telegram, bukan URL yang memuat token.
"""

from __future__ import annotations

import logging
from typing import Protocol

logger = logging.getLogger(__name__)

BASE_URL = "https://api.telegram.org"
DEFAULT_TIMEOUT = 15.0

# Batas Telegram: 4096 karakter per pesan. Pesan yang lebih panjang dipotong,
# bukan ditolak, supaya notifikasi tetap sampai.
MAX_MESSAGE_LENGTH = 4096

# Batas laju sopan per chat. Telegram mengizinkan ~30 pesan/detik secara global,
# tetapi 1 pesan/detik per chat menghindari 429 saat mengirim ke banyak
# pelanggan berturut-turut.
MIN_SEND_INTERVAL = 1.0


class TelegramError(Exception):
    """Kegagalan Bot API dengan pesan yang aman ditampilkan ke pengguna.

    Pesan asli Telegram tidak memuat token, tetapi dapat memuat id chat; yang
    disimpan hanya kode status dan deskripsi singkatnya.
    """


class TelegramClient(Protocol):
    """Kontrak klien yang dipakai modul ``telegram``."""

    def send_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> dict:
        ...

    def send_document(self, chat_id: int | str, filename: str, content: bytes,
                      *, caption: str | None = None) -> dict:
        ...


def _potong(teks: str) -> str:
    """Potong pesan ke batas Telegram pada batas baris terdekat."""
    if len(teks) <= MAX_MESSAGE_LENGTH:
        return teks
    potongan = teks[: MAX_MESSAGE_LENGTH - 20]
    batas = potongan.rfind("\n")
    if batas > MAX_MESSAGE_LENGTH // 2:
        potongan = potongan[:batas]
    return potongan.rstrip() + "\n\n…"


class Telegram:
    """Implementasi HTTP ke Bot API."""

    def __init__(self, token: str, base_url: str = BASE_URL, session=None) -> None:
        if not token:
            raise TelegramError("TELEGRAM_BOT_TOKEN belum diisi.")
        self.token = token
        self.base_url = base_url.rstrip("/")
        self._session = session

    def _session_atau_buat(self):
        if self._session is not None:
            return self._session
        import requests

        self._session = requests.Session()
        return self._session

    def _panggil(self, method: str, payload: dict, *, files=None) -> dict:
        """Panggil satu method Bot API; kembalikan ``result`` atau lempar galat.

        Token hanya muncul di URL yang dibentuk di sini, dan URL itu tidak
        pernah masuk ke pesan galat maupun log.
        """
        url = f"{self.base_url}/bot{self.token}/{method}"
        try:
            respons = self._session_atau_buat().post(
                url, data=payload, files=files, timeout=DEFAULT_TIMEOUT
            )
        except Exception as exc:  # noqa: BLE001 - pustaka HTTP melempar beda-beda
            logger.warning("Telegram %s gagal jaringan (%s).", method, type(exc).__name__)
            raise TelegramError("Bot Telegram tidak dapat dihubungi.") from None

        try:
            isi = respons.json()
        except ValueError:
            logger.warning("Telegram %s mengembalikan non-JSON (%s).", method, respons.status_code)
            raise TelegramError("Bot Telegram memberi jawaban yang tidak dikenali.") from None

        if not isi.get("ok"):
            # `description` aman: tidak memuat token, hanya alasan penolakan.
            alasan = str(isi.get("description") or "tanpa keterangan")
            logger.warning("Telegram %s ditolak: %s", method, alasan[:120])
            raise TelegramError(f"Telegram menolak permintaan: {alasan}")

        return isi.get("result") or {}

    def send_message(
        self,
        chat_id: int | str,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> dict:
        payload: dict = {"chat_id": chat_id, "text": _potong(text)}
        if reply_markup:
            import json

            payload["reply_markup"] = json.dumps(reply_markup)
        if parse_mode:
            payload["parse_mode"] = parse_mode
        return self._panggil("sendMessage", payload)

    def send_document(self, chat_id: int | str, filename: str, content: bytes,
                      *, caption: str | None = None) -> dict:
        payload: dict = {"chat_id": chat_id}
        if caption:
            payload["caption"] = caption[:1024]
        return self._panggil(
            "sendDocument",
            payload,
            files={"document": (filename, content)},
        )

    def answer_callback(self, callback_id: str, text: str | None = None) -> dict:
        """Tutup loading state pada tombol inline."""
        payload: dict = {"callback_query_id": callback_id}
        if text:
            payload["text"] = text
        return self._panggil("answerCallbackQuery", payload)

    def set_my_commands(self, commands) -> dict:
        """Daftarkan menu perintah yang muncul saat pengguna mengetik ``/``.

        ``commands`` berupa pasangan ``(nama, deskripsi)``. Telegram menolak
        nama yang memuat huruf besar atau spasi, dan deskripsi di atas 256
        karakter — pemanggil yang bertanggung jawab atas isinya.
        """
        import json

        payload = {
            "commands": json.dumps(
                [{"command": nama, "description": deskripsi} for nama, deskripsi in commands]
            )
        }
        return self._panggil("setMyCommands", payload)

    def get_my_commands(self) -> list:
        return self._panggil("getMyCommands", {})

    def set_webhook(self, url: str, secret_token: str | None = None) -> dict:
        """Daftarkan webhook. Dipanggil sekali dari skrip, bukan per request."""
        payload: dict = {
            "url": url,
            # Telegram mengirim ulang update yang gagal; `drop_pending_updates`
            # sengaja False supaya perintah yang masuk saat Render tidur tidak
            # hilang.
            "allowed_updates": '["message","callback_query"]',
        }
        if secret_token:
            payload["secret_token"] = secret_token
        return self._panggil("setWebhook", payload)

    def delete_webhook(self) -> dict:
        return self._panggil("deleteWebhook", {})


def from_settings(settings) -> Telegram:
    """Bangun klien dari ``core.config.Settings``."""
    return Telegram(settings.telegram_bot_token or "")
