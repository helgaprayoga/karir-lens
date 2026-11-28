"""Skeleton loading saat filter dimuat ulang tanpa memuat ulang halaman.

Skeleton sudah ada sejak PRD-F02, tetapi hanya muncul lewat `?loading=1` di
jalur pratinjau. Saat filter mulai menerapkan dirinya sendiri lewat fetch,
daftar hasil sempat kosong tanpa indikator apa pun — terasa seperti halaman
yang rusak.
"""

from __future__ import annotations

import re

import pytest

from app import create_app
from app.config import CONFIG_MAP


@pytest.fixture(scope="module")
def ui():
    CONFIG_MAP["skel_test"] = type(
        "SkelTest", (CONFIG_MAP["testing"],), {"PREVIEW_UI": True, "WTF_CSRF_ENABLED": False}
    )
    app = create_app("skel_test")
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def klien(ui):
    return ui.test_client()


def _html(respons) -> str:
    return respons.get_data(as_text=True)


def _skrip(body: str) -> str:
    """Isi blok <script> saja, untuk memeriksa perilaku JavaScript."""
    return "\n".join(re.findall(r"<script.*?>(.*?)</script>", body, re.S))


# --- Skeleton dipakai saat filter dimuat ---------------------------------

def test_fetch_shows_skeleton_before_request(klien) -> None:
    """Skeleton ditampilkan **sebelum** fetch, bukan setelah balasan datang.

    Tanpa ini daftar hasil kosong selama permintaan berjalan — pengguna tidak
    tahu apakah filternya bekerja atau halamannya rusak.
    """
    skrip = _skrip(_html(klien.get("/jobs")))

    posisi_skel = skrip.find("tampilkanSkeleton()")
    posisi_fetch = skrip.find("fetch(url")

    assert posisi_skel != -1, "fungsi skeleton tidak dipanggil"
    assert posisi_fetch != -1, "fetch tidak ditemukan"
    assert posisi_skel < posisi_fetch, (
        "skeleton harus dipanggil sebelum fetch, bukan sesudah"
    )


def test_skeleton_matches_real_card_anatomy(klien) -> None:
    """Skeleton memakai kelas yang sama dengan kartu asli.

    Bentuk yang berbeda membuat tinggi wadah berubah saat hasil tiba, dan
    halaman "melompat".
    """
    skrip = _skrip(_html(klien.get("/jobs")))

    assert "skel-company" in skrip
    assert "skel-title" in skrip
    assert "skel-desc" in skrip
    assert "skel-pay" in skrip


def test_skeleton_count_follows_visible_cards(klien) -> None:
    """Jumlah skeleton mengikuti kartu yang sedang tampil.

    Memakai angka tetap akan mengubah tinggi halaman bila kartu yang tampil
    lebih sedikit (mis. 3 hasil pada halaman terakhir).
    """
    skrip = _skrip(_html(klien.get("/jobs")))

    assert 'querySelectorAll(".job-card").length' in skrip


def test_heading_becomes_skeleton_too(klien) -> None:
    """Judul "N Lowongan" ikut jadi skeleton.

    Angka lama yang dibiarkan tampil selama pemuatan adalah klaim yang sudah
    tidak berlaku.
    """
    skrip = _skrip(_html(klien.get("/jobs")))

    assert "skel-heading" in skrip


def test_results_marked_busy_while_loading(klien) -> None:
    """Wadah hasil membawa `aria-busy` agar pembaca layar tahu isinya berubah."""
    body = _html(klien.get("/jobs"))
    skrip = _skrip(body)

    assert "aria-busy" in skrip
    assert 'aria-live="polite"' in body


# --- Ringkasan ikut diperbarui -------------------------------------------

def test_rail_metrics_have_hooks(klien) -> None:
    """Angka ringkasan ditandai agar dapat diperbarui tanpa memuat ulang.

    Tanpa ini panel kanan tetap menampilkan jumlah lama setelah filter
    diterapkan — angka yang sudah tidak berlaku di samping hasil yang baru.
    """
    body = _html(klien.get("/jobs"))

    assert 'data-metric="total"' in body
    assert 'data-metric="filters"' in body


def test_rail_refresh_uses_response_html(klien) -> None:
    """Ringkasan dibaca dari HTML balasan, bukan dihitung ulang di klien."""
    skrip = _skrip(_html(klien.get("/jobs")))

    assert "perbaruiRingkasan(html)" in skrip


# --- Server-rendered: tidak butuh skeleton -------------------------------

@pytest.mark.parametrize(
    "path",
    ["/jobs/1", "/insights", "/companies/novatech-labs"],
)
def test_public_pages_render_their_content_inline(klien, path) -> None:
    """Halaman publik mengirim isinya di HTML, bukan menunggu fetch.

    Karena itu skeleton tidak akan pernah terlihat di sana: HTML baru sampai
    setelah server selesai menyusunnya, dan saat itu isinya sudah lengkap.
    Skeleton hanya berguna pada bagian yang diganti setelah halaman tampil —
    yaitu daftar hasil di ``/jobs``.
    """
    body = _html(klien.get(path))

    # Isi utama ada di HTML pertama, bukan disusun oleh skrip.
    assert 'id="results"' not in body
    assert "<h1>" in body
