"""Tombol Cari: animasi tekan, lebar kolom, dan saring daftar kota.

Tiga hal dari data dan laporan nyata:

- `.btn:active { transform: scale(0.98) }` menimpa `translateY(-50%)` tombol
  Cari sehingga tombol melompat turun saat ditekan, bukan mengecil di tempat.
- `--search-w` 236px hanya cukup untuk "Posisi, perusah…".
- Daftar kota dibatasi 10 dari 107 lokasi unik, sehingga Surabaya dan
  Yogyakarta tidak pernah bisa dipilih.
"""

from __future__ import annotations

import re

import pytest

from app import create_app
from app.config import CONFIG_MAP
from app.jobs import repository as jobs_repo


@pytest.fixture(scope="module")
def ui():
    CONFIG_MAP["cari_test"] = type(
        "CariTest", (CONFIG_MAP["testing"],), {"PREVIEW_UI": True, "WTF_CSRF_ENABLED": False}
    )
    app = create_app("cari_test")
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def klien(ui):
    return ui.test_client()


def _css() -> str:
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    return (root / "static" / "css" / "components.css").read_text(encoding="utf-8")


# --- Animasi tombol Cari -------------------------------------------------

def test_search_submit_keeps_its_centering_when_pressed() -> None:
    """Saat ditekan, tombol Cari mengecil **tanpa** kehilangan pemusatan.

    `.btn:active` menetapkan `transform: scale(0.98)`, yang menimpa
    `translateY(-50%)`. Hasilnya tombol melompat turun separuh tingginya —
    bukan animasi, melainkan bug tata letak.
    """
    css = _css()

    aturan = re.search(
        r"\.search-field \.btn\.search-submit:active\s*\{([^}]*)\}", css
    )
    assert aturan, "aturan :active untuk tombol Cari tidak ada"

    isi = aturan.group(1)
    assert "translateY(-50%)" in isi, "pemusatan vertikal hilang saat ditekan"
    assert "scale(0.98)" in isi, "efek tekan harus sama dengan tombol lain"


def test_search_submit_has_no_spinner() -> None:
    """Tombol Cari tidak menampilkan spinner.

    Hasil dimuat tanpa memuat ulang halaman, dan keadaan sibuk ditandai pada
    daftar hasil — spinner di tombol hanya menambah gerak tanpa informasi.
    """
    css = _css()

    assert '.search-field .btn.search-submit[aria-busy="true"]::after' in css


# --- Lebar kolom pencarian ----------------------------------------------

def test_catalog_search_is_wider_than_header(klien) -> None:
    """Kolom pencarian di halaman katalog lebih lebar dari bawaan 236px.

    Header memakai `--search-w` agar tidak mendorong navigasi; halaman katalog
    memakai lebar sendiri karena seluruh halaman itu tentang mencari.
    """
    css = _css()

    aturan = re.search(r"\.page-actions \.search-field\s*\{([^}]*)\}", css)
    assert aturan, "aturan lebar pencarian katalog tidak ada"
    assert "min(100%, 420px)" in aturan.group(1)


# --- Daftar kota ---------------------------------------------------------

def test_location_limit_covers_real_data() -> None:
    """Batas lokasi mencakup **semua** nilai, bukan 10.

    Data nyata berisi 107 lokasi unik. Dengan batas 10, kota seperti Surabaya
    dan Yogyakarta tidak pernah muncul dan tidak dapat dipilih sama sekali.
    `limit=0` berarti tanpa batas.
    """
    import inspect

    bawaan = inspect.signature(jobs_repo.distinct_locations).parameters["limit"].default
    assert bawaan == 0, f"bawaan harus tanpa batas, dapat {bawaan}"


@pytest.fixture
def kota(monkeypatch):
    """Fixture tidak punya data lokasi; beri beberapa agar dropdown terisi."""
    monkeypatch.setattr(
        jobs_repo, "distinct_locations",
        lambda limit=0: ["Jakarta Selatan", "Surabaya", "Yogyakarta"],
    )
    return None


def test_city_dropdown_has_search_box(klien, kota) -> None:
    """Dropdown kota punya kotak saring, karena isinya puluhan nilai."""
    body = klien.get("/jobs").get_data(as_text=True)

    assert 'data-filter-search="city"' in body
    assert 'placeholder="Cari kota' in body


def test_city_rows_carry_search_labels(klien, kota) -> None:
    """Setiap baris kota membawa `data-label` untuk disaring."""
    body = klien.get("/jobs").get_data(as_text=True)

    blok = re.search(r'data-dimension="city".*?</details>', body, re.S)
    assert blok, "dropdown kota tidak ditemukan"
    assert "data-label=" in blok.group(0)
    assert 'data-label="surabaya"' in blok.group(0)


def test_filtered_rows_are_hidden_not_removed() -> None:
    """Baris yang disaring disembunyikan, bukan dihapus.

    Nilai yang sudah tercentang tetap terkirim walau sedang tidak tampil —
    kalau barisnya dihapus dari DOM, centangnya hilang tanpa disadari.
    """
    css = _css()

    assert ".filter-option[hidden]" in css
    assert re.search(r"\.filter-option\[hidden\]\s*\{[^}]*display:\s*none", css)
