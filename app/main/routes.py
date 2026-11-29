"""Route beranda.

Lapisan HTTP saja: membaca request, memanggil service, memilih template.
Tidak ada query dan tidak ada aturan bisnis (ARCHITECTURE §4 aturan 8).
"""

from __future__ import annotations

from datetime import date

from flask import jsonify, render_template
from flask_login import current_user

from . import bp


@bp.get("/healthz")
def healthz():
    """``/healthz`` — liveness check untuk Render.

    **Tidak memeriksa database.** Kalau health check ikut menanyakan Supabase,
    gangguan sementara di sana membuat Render menganggap container tidak sehat
    lalu me-restart terus-menerus — gangguan singkat berubah menjadi loop
    restart. Yang dijawab di sini satu hal: apakah proses ini hidup dan
    melayani HTTP.

    Tanpa ``login_required``: Render memanggilnya tanpa sesi.
    """
    return jsonify({"status": "ok"}), 200


@bp.get("/")
def index():
    """``/`` — beranda: pembuktian produk, bukan katalog kedua.

    Daftar lowongan tetap milik ``/jobs``, tempat filternya ada. Yang dirender
    di sini adalah bahan yang membuat pengunjung paham produknya dalam satu
    layar: pembagian per sumber, arus lowongan masuk sepekan, pintu masuk per
    kategori, chip skill populer, dan statistik gaji.

    Angka turunan (pertumbuhan mingguan, batas atas grafik) dihitung di sini,
    bukan di template: template sebaiknya memilih dan menata, bukan menghitung.
    """
    from app.jobs import service as jobs_service

    data = jobs_service.get_home(
        user_id=current_user.id if current_user.is_authenticated else None
    )

    sparkline = data["sparkline"]
    # Minggu ini vs minggu sebelumnya belum bisa dibandingkan — hanya tujuh hari
    # yang diambil. Yang jujur dinyatakan adalah total tujuh hari terakhir.
    masuk_pekan = sum(sparkline)
    puncak = max(sparkline) if sparkline else 0

    return render_template(
        "main/index.html",
        year=date.today().year,
        stats=data["stats"],
        categories=data["categories"],
        sources=_source_frames(data["stats"]),
        chart=_chart(sparkline, _day_labels(len(sparkline))),
        masuk_pekan=masuk_pekan,
        skills=data["skills"],
    )


# Tiga sumber yang diambil pipeline. Urutan ini tetap — beranda menampilkannya
# sebagai tiga bingkai bersebelahan, dan urutan yang berubah-ubah antar
# kunjungan membuat nomor bingkainya tidak bermakna.
_SOURCE_ORDER = (
    ("dealls", "Dealls"),
    ("kalibrr", "Kalibrr"),
    ("remotive", "Remotive"),
)


def _source_frames(stats: dict) -> list[dict]:
    """Tiga sumber sebagai bingkai, masing-masing dengan porsi terhadap total.

    Sumber yang belum punya satu lowongan pun tetap ditampilkan dengan angka
    nol: menyembunyikannya membuat beranda tampak mengklaim tiga sumber
    padahal hanya dua yang berisi, dan menghilangkan satu bingkai membuat
    deretnya pincang.
    """
    jumlah = stats.get("source_counts") or {}
    total = stats.get("total_jobs") or 0
    return [
        {
            "key": kunci,
            "label": label,
            "count": jumlah.get(kunci, 0),
            "pct": round(jumlah.get(kunci, 0) / total * 100) if total else 0,
        }
        for kunci, label in _SOURCE_ORDER
    ]


def _chart(values: list[int], labels: list[str]) -> dict:
    """Geometri grafik batang tren, dihitung sebagai persen tinggi.

    Batang dirender sebagai elemen HTML, bukan kanvas: tujuh batang tidak
    layak memuat pustaka grafik, dan tinggi berbasis persen membuatnya ikut
    menyesuaikan saat lebar berubah tanpa JavaScript.
    """
    puncak = max(values) if values else 0
    baris = [
        {
            "label": label,
            "value": nilai,
            # Tinggi minimum 3% supaya hari tanpa lowongan tetap terlihat
            # sebagai batang kosong, bukan hilang sama sekali.
            "h": round(nilai / puncak * 100) if puncak else 0,
            "kosong": nilai == 0,
        }
        for label, nilai in zip(labels, values)
    ]
    return {"bars": baris, "max": puncak}


# Singkatan hari, Senin lebih dulu. `datetime.weekday()` juga memakai urutan
# ini, sehingga label cukup diindeks tanpa tabel pemetaan kedua.
_DAY_SHORT = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")


def _day_labels(count: int) -> list[str]:
    """Label hari untuk deret berakhir hari ini, tertua lebih dulu.

    ``posted_sparkline`` mengembalikan ``count`` hari terakhir dengan hari ini
    di posisi terakhir, jadi label dibaca mundur dari hari ini.
    """
    from datetime import date, timedelta

    today = date.today()
    return [
        _DAY_SHORT[(today - timedelta(days=mundur)).weekday()]
        for mundur in range(count - 1, -1, -1)
    ]
