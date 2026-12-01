"""Entrypoint bot Telegram KarirLens.

Paket ini adalah pembungkus tipis di sekitar ``app/telegram`` supaya worker
dapat dijalankan sebagai modul (``python -m telegram_bot notify``) tanpa Flask
maupun server web.

Kenapa modul terpisah, bukan skrip di dalam ``app/``: ``app/`` adalah aplikasi
web, dan mengimpor ``app/`` dari GitHub Actions akan ikut memuat Flask beserta
konfigurasi web-nya. ``telegram_bot/`` hanya menyeret bagian yang benar-benar
dipakai.
"""

__all__ = ["main"]


def main(argv: list[str] | None = None) -> int:
    from .__main__ import main as _main

    return _main(argv)
