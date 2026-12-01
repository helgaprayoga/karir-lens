"""Blueprint bot Telegram.

Menyediakan satu endpoint webhook yang dipanggil Telegram. Blueprint hanya
didaftar bila ``TELEGRAM_BOT_TOKEN`` terisi, sehingga aplikasi tanpa bot tidak
punya route mati yang membalas 404 membingungkan.

**Kenapa ``routes`` diimpor di dalam fungsi.** Worker notifikasi
(``python -m telegram_bot``) memakai ``service``, ``matching``,
``preferences``, dan ``messages`` tanpa Flask. Kalau modul ini mengimpor
``routes`` di tingkat atas, worker yang mengimpor ``app.telegram`` ikut
menyeret Flask beserta konfigurasi web yang tidak dipakainya.

``register_routes()`` dipanggil sekali oleh ``create_app`` pada kondisi token
tersedia.
"""

from __future__ import annotations

from flask import Blueprint

bp = Blueprint("telegram", __name__, url_prefix="/telegram")


def register_routes() -> None:
    """Muat modul route sehingga endpointnya terdaftar pada ``bp``.

    Dipanggil ``create_app`` **sebelum** ``register_blueprint``: route harus
    sudah menempel pada blueprint saat aplikasi mendaftarkannya.
    """
    from . import routes  # noqa: F401  - efek samping: decorator @bp.post
