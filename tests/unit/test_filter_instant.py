"""Filter menerapkan dirinya sendiri, dan dropdown berjudul + bisa direset.

Perilaku yang dijaga:

- Tidak ada tombol "Terapkan" — memilih opsi langsung memuat ulang daftar.
- Server mengirim **fragmen** hasil untuk permintaan `X-Partial`, bukan seluruh
  halaman. Tanpa ini filter akan memuat ulang halaman dan posisi gulir hilang.
- Setiap dropdown berjudul dimensinya sendiri, dan "Reset" hanya muncul saat
  dimensi itu punya pilihan aktif — reset per dimensi, bukan semua sekaligus.
- "Urutkan" berisi pilihan langsung (radio), bukan `<select>` di dalam dropdown.
"""

from __future__ import annotations

import re

import pytest

from app import create_app
from app.config import CONFIG_MAP


@pytest.fixture(scope="module")
def ui():
    CONFIG_MAP["filter_test"] = type(
        "FilterTest", (CONFIG_MAP["testing"],), {"PREVIEW_UI": True, "WTF_CSRF_ENABLED": False}
    )
    app = create_app("filter_test")
    app.config.update(TESTING=True)
    return app


@pytest.fixture
def klien(ui):
    return ui.test_client()


def _html(respons) -> str:
    return respons.get_data(as_text=True)


# --- Tidak ada tombol Terapkan -------------------------------------------

def test_no_apply_button(klien) -> None:
    """Filter tidak punya tombol "Terapkan" — perubahan langsung dimuat."""
    body = _html(klien.get("/jobs"))

    form = re.search(r"<form class=\"filter-bar\".*?</form>", body, re.S)
    assert form, "form filter tidak ditemukan"
    assert ">Terapkan<" not in form.group(0)


def test_form_is_hooked_for_ajax(klien) -> None:
    """Form dan wadah hasil membawa hook yang dipakai skrip."""
    body = _html(klien.get("/jobs"))

    assert "data-filter-form" in body
    assert 'id="results"' in body
    assert 'aria-live="polite"' in body


# --- Fragmen hasil -------------------------------------------------------

def test_partial_request_returns_fragment_only(klien) -> None:
    """`X-Partial` mengembalikan daftar hasil saja, tanpa kerangka halaman."""
    penuh = _html(klien.get("/jobs"))
    fragmen = _html(klien.get("/jobs", headers={"X-Partial": "1"}))

    # Fragmen jauh lebih kecil dan tidak memuat header/nav.
    assert len(fragmen) < len(penuh) / 2
    assert "<!DOCTYPE html>" not in fragmen
    assert 'class="nav-pill"' not in fragmen
    assert 'id="results"' not in fragmen

    # Isi yang memang harus ada tetap ada.
    assert 'class="job-card"' in fragmen or "Tidak ada lowongan" in fragmen


def test_partial_respects_filters(klien) -> None:
    """Fragmen memakai filter yang dikirim, sama seperti halaman penuh.

    Diperiksa dari penanda filter aktif: fragmen tanpa filter tidak punya
    blok itu, fragmen dengan `?city=` punya. (Chip-nya sendiri tidak muncul di
    fixture karena fixture tidak punya daftar kota; yang dibuktikan di sini
    adalah filter sampai ke service dan terhitung.)
    """
    tanpa = _html(klien.get("/jobs", headers={"X-Partial": "1"}))
    dengan = _html(klien.get("/jobs?city=Bandung", headers={"X-Partial": "1"}))

    assert "active-filters" not in tanpa
    assert "active-filters" in dengan


# --- Judul dan Reset per dimensi -----------------------------------------

def test_each_dropdown_has_its_own_title(klien) -> None:
    """Setiap panel dropdown berjudul dimensinya sendiri."""
    body = _html(klien.get("/jobs"))

    for judul in ("Kota", "Tipe kerja", "Sumber", "Urutkan"):
        blok = re.search(
            r"<div class=\"filter-drop-head\">\s*<h3>[^<]*" + re.escape(judul),
            body,
        )
        assert blok, f"dropdown {judul} tidak punya judul di panelnya"


def test_reset_hidden_when_dimension_empty(klien) -> None:
    """Tanpa pilihan aktif, tombol Reset disembunyikan."""
    body = _html(klien.get("/jobs"))

    kota = re.search(r'data-reset="city"([^>]*)>', body)
    assert kota and "hidden" in kota.group(1)


def test_reset_shown_when_dimension_active(klien) -> None:
    """Dengan pilihan aktif, Reset untuk dimensi itu muncul."""
    body = _html(klien.get("/jobs?city=Bandung"))

    kota = re.search(r'data-reset="city"([^>]*)>', body)
    assert kota and "hidden" not in kota.group(1)


def test_reset_is_per_dimension_not_global(klien) -> None:
    """Reset satu dimensi tidak menyentuh dimensi lain.

    "Hapus semua" terpisah dari tombol Reset: pengguna yang hanya ingin
    membatalkan filter kota tidak boleh kehilangan filter sumbernya.
    """
    body = _html(klien.get("/jobs?city=Bandung&source=dealls"))

    assert re.search(r'data-reset="city"[^>]*>', body)
    assert re.search(r'data-reset="source"[^>]*>', body)
    assert "data-reset-all" in body


# --- Urutkan tanpa kontrol bersarang -------------------------------------

def test_sort_dropdown_has_radio_options(klien) -> None:
    """Urutkan berisi pilihan langsung, bukan `<select>` di dalam dropdown."""
    body = _html(klien.get("/jobs"))

    sort_drop = re.search(
        r'<details class="filter-drop filter-drop-sort".*?</details>', body, re.S
    )
    assert sort_drop, "dropdown urutkan tidak ditemukan"
    isi = sort_drop.group(0)

    assert "<select" not in isi, "dropdown urutkan tidak boleh berisi select"
    for nama in ("posted_desc", "posted_asc", "relevance"):
        assert f'value="{nama}"' in isi
    for label in ("Terbaru", "Terlama", "Relevansi"):
        assert label in isi


def test_default_sort_is_checked(klien) -> None:
    """Tanpa `?sort=`, "Terbaru" terpilih."""
    body = _html(klien.get("/jobs"))
    sort_drop = re.search(
        r'<details class="filter-drop filter-drop-sort".*?</details>', body, re.S
    ).group(0)

    terbaru = re.search(r'value="posted_desc"([^>]*)>', sort_drop)
    assert terbaru and "checked" in terbaru.group(1)
