"""Route webhook Telegram.

Lapisan HTTP saja: verifikasi rahasia, serahkan update ke ``commands``, balas
200. Tidak ada aturan bisnis dan tidak ada query di sini (ARCHITECTURE §4
aturan 8).

**Kenapa webhook, bukan polling.** Render Free tidur setelah 15 menit idle.
Polling dari GitHub Actions akan tertunda sampai jadwal berikutnya; webhook
dikirim Telegram begitu ada pesan, dan Telegram mengulang kiriman yang gagal
saat container sedang bangun. Jadi perintah tidak hilang, hanya sesekali
terlambat pada pesan pertama setelah tidur.
"""

from __future__ import annotations

import hmac
import logging

from flask import abort, current_app, jsonify, request

from app.extensions import csrf
from core.external.telegram import Telegram, TelegramError

from . import bp, commands

logger = logging.getLogger(__name__)

# Telegram mengirim header ini bila `secret_token` dipasang saat setWebhook.
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@bp.post("/webhook")
@csrf.exempt
def webhook():
    """Terima update Telegram.

    Dua pengaman, keduanya wajib:

    1. **Rahasia webhook.** Tanpa ini, siapa pun yang menemukan URL dapat
       mengirim update palsu dan memicu pesan ke pelanggan.
    2. **CSRF di-exempt.** Telegram tidak mengirim token CSRF, dan
       ``CSRFProtect`` global akan menolak POST ini dengan 400 sebelum route
       ini berjalan.

    Selalu balas 200 untuk update yang sah, termasuk yang gagal diproses.
    Membalas non-200 membuat Telegram mengirim ulang update yang sama terus
    menerus — dan kegagalan pemrosesan biasanya bukan kesalahan pengirim.
    """
    rahasia = current_app.config.get("TELEGRAM_WEBHOOK_SECRET") or ""
    diterima = request.headers.get(SECRET_HEADER, "")
    if rahasia and not hmac.compare_digest(diterima, rahasia):
        # 403 supaya upaya penyalahgunaan terlihat, bukan didiamkan.
        abort(403)

    update = request.get_json(silent=True) or {}
    if not update:
        return jsonify({"ok": True})

    klien = Telegram(current_app.config["TELEGRAM_BOT_TOKEN"])
    limit = current_app.config.get("TELEGRAM_DAILY_LIMIT", 10)

    try:
        balasan = commands.handle_update(update, klien, limit=limit)
    except Exception as galat:  # noqa: BLE001 - webhook tidak boleh 500
        logger.exception("Update Telegram gagal diproses (%s).", type(galat).__name__)
        return jsonify({"ok": True})

    for pesan in balasan:
        try:
            klien.send_message(
                pesan["chat_id"],
                pesan["text"],
                parse_mode=pesan.get("parse_mode"),
                reply_markup=pesan.get("reply_markup"),
            )
        except TelegramError as galat:
            # Penerima memblokir bot atau chat hilang: bukan alasan membalas
            # non-200 dan membuat Telegram mengulang seluruh update.
            logger.warning("Balasan gagal dikirim: %s", galat)

    return jsonify({"ok": True})
