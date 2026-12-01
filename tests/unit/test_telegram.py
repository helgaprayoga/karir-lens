"""Pengujian bot Telegram.

Seluruh test di sini berjalan tanpa jaringan, tanpa token Telegram, dan tanpa
database: parsing, pencocokan, dan format pesan adalah fungsi murni, sedangkan
service diuji dengan repository dan klien tiruan.
"""

from __future__ import annotations

import pytest

from app.telegram import matching, messages, preferences
from app.telegram.preferences import parse_preference


# --- Parsing preferensi ---------------------------------------------------


def test_parse_tanpa_argumen_berarti_lihat() -> None:
    """``/preferensi`` tanpa argumen menampilkan, bukan mengubah."""
    assert parse_preference("").action == "show"


@pytest.mark.parametrize("teks", ["reset", "RESET", "kosongkan", "hapus semua"])
def test_parse_reset(teks) -> None:
    assert parse_preference(teks).action == "reset"


def test_parse_kata_kunci() -> None:
    hasil = parse_preference("kata kunci: Backend, Data Analyst")
    assert hasil.field == "keywords"
    assert hasil.values == ["backend", "data analyst"]
    assert hasil.ok


def test_parse_lokasi() -> None:
    hasil = parse_preference("lokasi: Jakarta, Bandung")
    assert hasil.field == "locations"
    assert hasil.values == ["jakarta", "bandung"]


@pytest.mark.parametrize(
    "teks,harap",
    [
        ("tipe: full time", ["full-time"]),
        ("tipe: magang", ["internship"]),
        ("tipe: kontrak, freelance", ["contract", "freelance"]),
        ("tipe: FULL-TIME", ["full-time"]),
    ],
)
def test_parse_tipe_kerja_dinormalkan(teks, harap) -> None:
    """Ejaan pengguna dipetakan ke himpunan baku yang dipakai database."""
    hasil = parse_preference(teks)
    assert hasil.field == "employment_types"
    assert hasil.values == harap


def test_parse_tipe_tidak_dikenal_dilaporkan() -> None:
    hasil = parse_preference("tipe: paruh waktu banget")
    assert not hasil.ok
    assert hasil.values == []
    assert "paruh waktu banget" in hasil.errors[0]


def test_parse_sumber() -> None:
    hasil = parse_preference("sumber: remotive")
    assert hasil.field == "sources"
    assert hasil.values == ["remotive"]


def test_parse_sumber_asing_ditolak() -> None:
    hasil = parse_preference("sumber: jobstreet")
    assert not hasil.ok
    assert hasil.values == []


def test_parse_hapus_satu_nilai() -> None:
    hasil = parse_preference("hapus kata kunci: backend")
    assert hasil.action == "clear"
    assert hasil.field == "keywords"
    assert hasil.values == ["backend"]


def test_parse_bidang_tidak_dikenal() -> None:
    hasil = parse_preference("gaji: besar")
    assert not hasil.ok
    assert "tidak dikenal" in hasil.errors[0]


def test_parse_format_salah_dijelaskan() -> None:
    hasil = parse_preference("backend saja")
    assert not hasil.ok
    assert "Format" in hasil.errors[0]


def test_parse_tanpa_titik_dua_tetap_diterima() -> None:
    """``lokasi jakarta`` juga diterima, karena pengguna sering melewatkan titik dua."""
    hasil = parse_preference("lokasi jakarta")
    assert hasil.field == "locations"
    assert hasil.values == ["jakarta"]


def test_parse_nilai_kosong_ditolak() -> None:
    hasil = parse_preference("kata kunci:")
    assert not hasil.ok


def test_parse_membatasi_jumlah_nilai() -> None:
    banyak = ", ".join(f"skill{i}" for i in range(20))
    hasil = parse_preference(f"kata kunci: {banyak}")
    assert len(hasil.values) == preferences.MAX_VALUES_PER_FIELD
    assert any("pertama yang dipakai" in pesan for pesan in hasil.errors)


def test_parse_membuang_duplikat() -> None:
    hasil = parse_preference("kata kunci: backend, backend, sql")
    assert hasil.values == ["backend", "sql"]


def test_merge_menambah_bukan_mengganti() -> None:
    """Menambah kata kunci tidak boleh menghapus yang sudah ada."""
    hasil = preferences.merge_values(["python"], ["sql"], "set")
    assert hasil == ["python", "sql"]


def test_merge_clear_hanya_membuang_yang_disebut() -> None:
    hasil = preferences.merge_values(["python", "sql", "go"], ["sql"], "clear")
    assert hasil == ["python", "go"]


# --- Pencocokan -----------------------------------------------------------


JOB = {
    "id": 1,
    "title": "Backend Engineer (Python)",
    "company_name": "NovaTech Labs",
    "location": "Jakarta Selatan",
    "employment_type": "full-time",
    "skills": ["python", "sql"],
    "source": "dealls",
    "posted_at": "2026-11-29T00:00:00+00:00",
}


def test_cocok_tanpa_preferensi() -> None:
    """Kriteria kosong berarti tidak menyaring, bukan tidak ada hasil."""
    assert matching.saring([JOB], None) == [JOB]
    assert matching.saring([JOB], {}) == [JOB]


def test_cocok_kata_kunci_di_judul() -> None:
    assert matching.cocok_kata_kunci(JOB, ["backend"])


def test_cocok_kata_kunci_di_skill() -> None:
    assert matching.cocok_kata_kunci(JOB, ["python"])


def test_cocok_kata_kunci_frasa_semua_kata_harus_ada() -> None:
    """"data analyst" butuh dua kata itu, bukan salah satu."""
    assert not matching.cocok_kata_kunci(JOB, ["data analyst"])
    assert matching.cocok_kata_kunci(JOB, ["backend engineer"])


def test_cocok_lokasi_mengandung() -> None:
    """"jakarta" harus menemukan "Jakarta Selatan"."""
    assert matching.cocok_lokasi(JOB, ["jakarta"])
    assert not matching.cocok_lokasi(JOB, ["bandung"])


def test_lokasi_kosong_pada_job_tidak_gugur() -> None:
    """Lowongan tanpa lokasi tetap dikirim; datanya kosong, bukan tidak cocok."""
    tanpa = {**JOB, "location": None}
    assert matching.cocok_lokasi(tanpa, ["jakarta"])


def test_cocok_tipe() -> None:
    assert matching.cocok_tipe(JOB, ["full-time"])
    assert not matching.cocok_tipe(JOB, ["internship"])


def test_cocok_sumber() -> None:
    assert matching.cocok_sumber(JOB, ["dealls"])
    assert not matching.cocok_sumber(JOB, ["remotive"])


def test_saring_membuang_yang_sudah_terkirim() -> None:
    """Tanpa ini, setiap eksekusi mengirim ulang lowongan yang sama."""
    assert matching.saring([JOB], None, sent_ids={1}) == []
    assert matching.saring([JOB], None, sent_ids=set()) == [JOB]


def test_saring_menggabungkan_dimensi_dengan_dan() -> None:
    preferensi = {"keywords": ["backend"], "locations": ["bandung"]}
    assert matching.saring([JOB], preferensi) == []


def test_saring_urut_terbaru() -> None:
    lama = {**JOB, "id": 2, "posted_at": "2026-01-01T00:00:00+00:00"}
    baru = {**JOB, "id": 3, "posted_at": "2026-12-01T00:00:00+00:00"}
    hasil = matching.saring([lama, baru], None)
    assert [job["id"] for job in hasil] == [3, 2]


def test_validasi_preferensi_lama() -> None:
    """Nilai tak baku dilaporkan, bukan dibuang diam-diam."""
    masalah = matching.validasi_preferensi({"employment_types": ["ngawur"]})
    assert masalah and "ngawur" in masalah[0]


# --- Format pesan ---------------------------------------------------------


def test_format_job_lengkap() -> None:
    job = {
        **JOB,
        "salary_min": 12000000,
        "salary_max": 18000000,
        "salary_currency": "IDR",
        "salary_period": "month",
        "source_url": "https://dealls.com/loker/x",
    }
    teks = messages.format_job(job)

    assert "Backend Engineer (Python)" in teks
    assert "NovaTech Labs" in teks
    assert "Jakarta Selatan" in teks
    assert "Penuh waktu" in teks
    assert "Rp 12.000.000–18.000.000 / bulan" in teks
    assert "https://dealls.com/loker/x" in teks


def test_format_job_tanpa_gaji() -> None:
    teks = messages.format_job(JOB)
    assert "Gaji" not in teks
    assert "Rp" not in teks


def test_format_job_mata_uang_asing() -> None:
    job = {**JOB, "salary_min": 40, "salary_max": 140,
           "salary_currency": "USD", "salary_period": "hour"}
    assert "USD 40–140 / jam" in messages.format_job(job)


def test_format_job_meng_escape_html() -> None:
    """Judul dari sumber luar dapat memuat < atau & yang merusak pesan."""
    job = {**JOB, "title": "Backend <script> & Co"}
    teks = messages.format_job(job)
    assert "&lt;script&gt;" in teks
    assert "&amp;" in teks
    assert "<script>" not in teks


def test_describe_preferensi_kosong() -> None:
    assert "Belum ada preferensi" in preferences.describe(None)


def test_describe_preferensi_terisi() -> None:
    teks = preferences.describe(
        {"keywords": ["backend"], "locations": [], "employment_types": [], "sources": []}
    )
    assert "backend" in teks
    assert "semua" in teks


# --- Handler perintah -----------------------------------------------------


class FakeClient:
    """Klien Telegram tiruan: mencatat pesan, tidak mengirim apa pun."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.answered: list[str] = []
        self.base_url = "https://api.telegram.org"
        self.token = "test-token"

    def send_message(self, chat_id, text, *, reply_markup=None, parse_mode=None) -> dict:
        self.sent.append({"chat_id": chat_id, "text": text, "parse_mode": parse_mode})
        return {}

    def answer_callback(self, callback_id, text=None) -> dict:
        self.answered.append(callback_id)
        return {}


def update_for(text: str, chat_id: int = 42) -> dict:
    return {
        "message": {
            "chat": {"id": chat_id, "username": "uji", "first_name": "Uji"},
            "text": text,
        }
    }


def test_handler_perintah_tidak_dikenal(monkeypatch) -> None:
    """Perintah asing dijelaskan, bukan didiamkan."""
    from app.telegram import commands, service

    monkeypatch.setattr(service, "lihat_preferensi", lambda chat_id: "x")
    balasan = commands.handle_update(update_for("/ngawur"), FakeClient(), limit=10)
    assert balasan and "tidak dikenal" in balasan[0]["text"]


def test_handler_teks_biasa() -> None:
    from app.telegram import commands

    balasan = commands.handle_update(update_for("halo"), FakeClient(), limit=10)
    assert balasan and "/bantuan" in balasan[0]["text"]


def test_handler_perintah_dengan_nama_bot(monkeypatch) -> None:
    """Di grup, Telegram mengirim ``/bantuan@NamaBot``."""
    from app.telegram import commands

    balasan = commands.handle_update(update_for("/bantuan@KarirLensBot"), FakeClient(), limit=10)
    assert balasan and "Perintah yang tersedia" in balasan[0]["text"]


def test_handler_preferensi_tanpa_argumen_menampilkan(monkeypatch) -> None:
    from app.telegram import commands, service

    dipanggil = {}
    monkeypatch.setattr(
        service, "lihat_preferensi", lambda chat_id: dipanggil.setdefault("x", chat_id) and "daftar"
    )
    balasan = commands.handle_update(update_for("/preferensi"), FakeClient(), limit=10)
    assert balasan[0]["text"] == "daftar"
    assert dipanggil["x"] == 42


def test_handler_dokumen_bukan_cv() -> None:
    from app.telegram import commands

    update = {
        "message": {
            "chat": {"id": 7},
            "document": {"file_id": "abc", "file_name": "foto.jpg", "file_size": 1000},
        }
    }
    balasan = commands.handle_update(update, FakeClient(), limit=10)
    assert "PDF atau DOCX" in balasan[0]["text"]


def test_handler_dokumen_terlalu_besar() -> None:
    from app.telegram import commands

    update = {
        "message": {
            "chat": {"id": 7},
            "document": {"file_id": "abc", "file_name": "cv.pdf", "file_size": 9 * 1024 * 1024},
        }
    }
    balasan = commands.handle_update(update, FakeClient(), limit=10)
    assert "melebihi batas" in balasan[0]["text"]


def test_handler_callback_selalu_dijawab() -> None:
    """Tanpa answerCallbackQuery, ikon loading di klien tidak hilang."""
    from app.telegram import commands

    klien = FakeClient()
    update = {"callback_query": {"id": "cb1", "data": "skip",
                                 "message": {"chat": {"id": 5}}}}
    commands.handle_update(update, klien, limit=10)
    assert klien.answered == ["cb1"]


# --- Batas harian ---------------------------------------------------------


class FakeRepo:
    """Repository tiruan untuk menguji ``kirim_notifikasi`` tanpa database."""

    def __init__(self, *, sent_ids=None, sent_today=0, preferences=None):
        self._sent = set(sent_ids or [])
        self._today = sent_today
        self._prefs = preferences or {}
        self.marked: list[tuple[int, list[int]]] = []

    def active_subscribers(self):
        return [{"chat_id": 1, "preferences": self._prefs}]

    def sent_job_ids(self, chat_id):
        return set(self._sent)

    def count_sent_today(self, chat_id):
        return self._today

    def mark_sent(self, chat_id, job_ids):
        self.marked.append((chat_id, list(job_ids)))
        self._sent.update(job_ids)


def _job(i):
    return {"id": i, "title": f"Job {i}", "company_name": "X", "location": "Jakarta",
            "employment_type": "full-time", "skills": ["python"], "source": "dealls",
            "posted_at": "2026-12-01T00:00:00+00:00"}


def _pasang(monkeypatch, repo, jumlah_job: int):
    """Arahkan service ke repository tiruan dan daftar lowongan tiruan."""
    from app.jobs import service as jobs_service
    from app.telegram import service

    monkeypatch.setattr(service, "repository", repo)
    monkeypatch.setattr(
        jobs_service,
        "lowongan_terbaru",
        lambda days=1, limit=500: [_job(i) for i in range(jumlah_job)],
    )
    return service


def test_batas_harian_bukan_per_eksekusi(monkeypatch) -> None:
    """Batas 10 adalah **per hari**, bukan per eksekusi.

    Tanpa ini, dispatch cron-job.org ditambah jadwal cadangan di workflow
    membuat pelanggan menerima 20 lowongan sehari.
    """
    repo = FakeRepo(sent_today=10)
    service = _pasang(monkeypatch, repo, 5)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10, hari=1)

    assert ringkasan["sent"] == 0
    assert klien.sent == []
    assert repo.marked == []


def test_batas_harian_mengurangi_sisa_jatah(monkeypatch) -> None:
    """Bila sudah terkirim 7 dari 10, eksekusi ini hanya boleh mengirim 3."""
    repo = FakeRepo(sent_today=7)
    service = _pasang(monkeypatch, repo, 10)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10, hari=1)

    assert ringkasan["sent"] == 3
    assert len(klien.sent) == 3


def test_anti_duplikat_tidak_mengirim_job_yang_sama(monkeypatch) -> None:
    """``telegram_sent`` mencegah lowongan yang sama dikirim dua kali."""
    repo = FakeRepo(sent_ids={0, 1})
    service = _pasang(monkeypatch, repo, 4)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10, hari=1)

    assert ringkasan["sent"] == 2
    terkirim = {job_id for _, job_ids in repo.marked for job_id in job_ids}
    assert terkirim == {2, 3}


# --- Batas arsitektur -----------------------------------------------------


def test_shared_modules_tidak_menyeret_routes() -> None:
    """``app/telegram/__init__`` tidak boleh memuat route di tingkat modul.

    ``app/__init__.py`` mengimpor Flask di tingkat atas, jadi mengimpor apa pun
    dari ``app.*`` selalu menyeret Flask — itu sifat seluruh proyek dan bukan
    yang diuji di sini. Yang diuji: modul bersama bot tidak ikut memuat
    ``routes`` beserta ``flask_wtf`` (CSRF) dan seluruh blueprint lain.

    ``register_routes()`` dipanggil ``create_app`` saat token tersedia, bukan
    saat modul diimpor. Dengan begitu worker notifikasi tidak membayar biaya
    memuat jalur web yang tidak dipakainya.
    """
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    kode = (
        "import sys;"
        "import app.telegram.preferences, app.telegram.matching, app.telegram.messages;"
        "print('app.telegram.routes' in sys.modules)"
    )
    hasil = subprocess.run(
        [sys.executable, "-c", kode],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert hasil.returncode == 0, hasil.stderr
    assert hasil.stdout.strip() == "False", "routes tidak boleh dimuat di tingkat modul"


def test_modul_murni_tanpa_impor_berat() -> None:
    """``matching``, ``preferences``, dan ``messages`` hanya boleh memakai stdlib.

    Ketiganya adalah bagian yang diuji tanpa database dan tanpa jaringan; satu
    impor ``core.db`` di sini akan memaksa tes menyiapkan klien Supabase.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for nama in ("matching.py", "preferences.py", "messages.py"):
        sumber = (root / "app" / "telegram" / nama).read_text(encoding="utf-8")
        for terlarang in ("import flask", "from flask", "import supabase", "core import db"):
            assert terlarang not in sumber, f"{nama} memuat {terlarang!r}"
