"""Entrypoint bot Telegram: pengiriman notifikasi dan pendaftaran webhook.

Pemakaian::

    python -m telegram_bot notify        # kirim notifikasi harian
    python -m telegram_bot webhook set   # daftarkan URL webhook ke Telegram
    python -m telegram_bot webhook info  # lihat status webhook
    python -m telegram_bot webhook unset # lepas webhook

Dijalankan dari GitHub Actions (lihat ``.github/workflows/telegram.yml``), bukan
dari dalam container Render: Render Free tidur, dan pekerjaan notifikasi yang
mengirim ke banyak pelanggan bisa melewati batas waktu request.

Modul ini bebas Flask, seperti ``scraper/``.
"""

from __future__ import annotations

import argparse
import logging
import sys

from core import config as core_config

# Wajib sebelum Settings.from_env(): pipeline berjalan di luar Flask.
core_config.load_env()


def _siapkan() -> None:
    """Logging, koneksi database, dan validasi konfigurasi."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            stream=sys.stdout,
        )

    from app.config import CONFIG_MAP  # noqa: F401  - memuat .env lewat modul

    settings = core_config.Settings.from_env()
    if not settings.telegram_bot_token:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN belum diisi. Isi di environment atau .env."
        )
    if not settings.supabase_url or not settings.supabase_key:
        raise SystemExit("SUPABASE_URL dan SUPABASE_KEY wajib diisi.")

    from core import db as core_db

    core_db.configure(settings.supabase_url, settings.supabase_key)


def cmd_notify(args) -> int:
    """Kirim lowongan baru ke seluruh pelanggan aktif."""
    _siapkan()

    from core.config import Settings
    from core.external.telegram import Telegram, TelegramError
    from app.telegram import messages, service

    settings = Settings.from_env()
    klien = Telegram(settings.telegram_bot_token)

    try:
        ringkasan = service.kirim_notifikasi(
            klien,
            limit=settings.telegram_daily_limit,
            jam=args.jam,
            abaikan_batas=args.abaikan_batas,
        )
    except TelegramError as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1

    print(
        "Notifikasi selesai: "
        f"{ringkasan['subscribers']} pelanggan, "
        f"{ringkasan['sent']} pesan terkirim, "
        f"{ringkasan['failed']} gagal, "
        f"{ringkasan['jobs']} lowongan diperiksa."
    )

    if ringkasan["sent"] == 0:
        # Saat dijalankan manual, diam terlihat seperti bot rusak. Saat
        # terjadwal, diam adalah perilaku yang benar — tidak ada yang perlu
        # dikabarkan.
        alasan = (
            "batas 24 jam sudah terpakai (pakai --abaikan-batas untuk menguji)"
            if not args.abaikan_batas
            else f"tidak ada lowongan cocok dalam {args.jam} jam terakhir"
        )
        print(f"Tidak ada pesan dikirim: {alasan}")

        if args.manual and args.chat_id:
            try:
                klien.send_message(
                    args.chat_id,
                    messages.tidak_ada_lowongan(sejak_jam=args.jam)
                    + f"\n\n<i>Alasan: {alasan}.</i>",
                    parse_mode="HTML",
                )
                print(f"Pesan penjelasan dikirim ke chat {args.chat_id}.")
            except TelegramError as galat:
                print(f"Gagal mengirim penjelasan: {galat}", file=sys.stderr)

    return 0 if ringkasan["failed"] == 0 else 1


def cmd_webhook(args) -> int:
    """Kelola webhook Telegram."""
    _siapkan()

    from core.config import Settings
    from core.external.telegram import Telegram, TelegramError

    settings = Settings.from_env()
    klien = Telegram(settings.telegram_bot_token)

    try:
        if args.action == "set":
            if not args.url:
                raise SystemExit("--url wajib untuk 'webhook set'.")
            hasil = klien.set_webhook(args.url, settings.telegram_webhook_secret)
            print(f"Webhook dipasang: {args.url}")
            print(f"  {hasil}")
        elif args.action == "unset":
            print(f"Webhook dilepas: {klien.delete_webhook()}")
        else:
            info = klien._panggil("getWebhookInfo", {})
            print(f"URL          : {info.get('url') or '(belum dipasang)'}")
            print(f"Pending      : {info.get('pending_update_count', 0)}")
            if info.get("last_error_message"):
                print(f"Galat terakhir: {info.get('last_error_message')}")
    except TelegramError as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1
    return 0


def cmd_menu(args) -> int:
    """Kelola menu perintah yang muncul saat pengguna mengetik ``/``."""
    _siapkan()

    from core.config import Settings
    from core.external.telegram import Telegram, TelegramError
    from app.telegram.messages import BOT_COMMANDS

    settings = Settings.from_env()
    klien = Telegram(settings.telegram_bot_token)

    try:
        if args.action == "set":
            klien.set_my_commands(BOT_COMMANDS)
            print(f"{len(BOT_COMMANDS)} perintah didaftarkan:")
            for nama, deskripsi in BOT_COMMANDS:
                print(f"  /{nama:12s} {deskripsi}")
            print("\nBuka Telegram dan ketik '/' — menunya harus muncul.")
        else:
            terdaftar = klien.get_my_commands()
            if not terdaftar:
                print("Belum ada menu perintah. Jalankan: telegram_bot menu set")
            for item in terdaftar:
                print(f"  /{item.get('command'):12s} {item.get('description')}")
    except TelegramError as galat:
        print(f"GAGAL: {galat}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m telegram_bot",
        description="Bot Telegram KarirLens: notifikasi dan pendaftaran webhook.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    notify = sub.add_parser("notify", help="Kirim notifikasi ke pelanggan aktif.")
    notify.add_argument(
        "--jam",
        type=int,
        default=24,
        help="Jendela lowongan baru dalam jam (bawaan 24). Untuk pelanggan yang "
             "sudah pernah menerima, jendela sesungguhnya adalah sejak kiriman "
             "terakhir mereka.",
    )
    notify.add_argument(
        "--abaikan-batas",
        action="store_true",
        help="Abaikan batas harian. Hanya untuk pengujian: tanpa ini, sekali "
             "menerima 10 notifikasi, eksekusi berikutnya pada hari yang sama "
             "tidak mengirim apa pun.",
    )
    notify.add_argument(
        "--manual",
        action="store_true",
        help="Tandai sebagai eksekusi manual: kirim pesan penjelasan bila tidak "
             "ada lowongan, alih-alih diam.",
    )
    notify.add_argument(
        "--chat-id",
        type=int,
        default=None,
        help="Chat yang diberi pesan penjelasan saat --manual dan tidak ada hasil.",
    )
    notify.set_defaults(func=cmd_notify)

    webhook = sub.add_parser("webhook", help="Kelola webhook Telegram.")
    webhook.add_argument("action", choices=["set", "info", "unset"])
    webhook.add_argument(
        "--url",
        default=None,
        help="URL publik webhook, mis. https://karir-lens.onrender.com/telegram/webhook",
    )
    webhook.set_defaults(func=cmd_webhook)

    menu = sub.add_parser("menu", help="Kelola menu perintah di klien Telegram.")
    menu.add_argument("action", choices=["set", "info"])
    menu.set_defaults(func=cmd_menu)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
