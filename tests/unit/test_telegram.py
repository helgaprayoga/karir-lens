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


# --- Penggabungan skill dengan kata kunci --------------------------------


def test_istilah_menggabungkan_kata_kunci_dan_skill() -> None:
    """Kata kunci dan skill adalah dimensi yang sama: istilah yang dicari."""
    hasil = matching.istilah_pencarian(
        {"keywords": ["data analyst"]}, ["python", "sql"]
    )
    assert hasil == ["data analyst", "python", "sql"]


def test_istilah_membuang_duplikat() -> None:
    """Skill yang juga ditulis sebagai kata kunci tidak dihitung dua kali."""
    hasil = matching.istilah_pencarian({"keywords": ["python"]}, ["python", "sql"])
    assert hasil == ["python", "sql"]


def test_istilah_kosong_berarti_tidak_menyaring() -> None:
    """Tanpa kata kunci dan tanpa skill, semua lowongan lolos."""
    assert matching.istilah_pencarian({}, []) == []
    assert matching.istilah_pencarian(None, None) == []


def test_skill_saja_sudah_menyaring_notifikasi() -> None:
    """Inti perubahan: skill dari CV kini dipakai notifikasi harian.

    Sebelumnya hanya kata kunci yang dipakai, sehingga mengunggah CV tidak
    mengubah apa pun yang diterima pelanggan.
    """
    backend = {**JOB, "id": 10, "title": "Backend Engineer", "skills": ["python"]}
    desain = {**JOB, "id": 11, "title": "Product Designer", "skills": ["figma"]}

    hasil = matching.saring([backend, desain], {}, skills=["python"])
    assert [j["id"] for j in hasil] == [10]


def test_skill_dan_kata_kunci_digabung_dengan_atau() -> None:
    """Skill python DAN kata kunci "designer" menerima lowongan keduanya.

    Memakai AND akan memberi nol hasil: tidak ada lowongan yang sekaligus
    meminta python dan berjudul designer. OR adalah satu-satunya arti yang
    masuk akal untuk dua sumber istilah.
    """
    backend = {**JOB, "id": 20, "title": "Backend Engineer", "skills": ["python"]}
    desain = {**JOB, "id": 21, "title": "Product Designer", "skills": ["figma"]}
    lain = {**JOB, "id": 22, "title": "Accountant", "skills": ["excel"]}

    hasil = matching.saring(
        [backend, desain, lain],
        {"keywords": ["designer"]},
        skills=["python"],
    )
    assert {j["id"] for j in hasil} == {20, 21}


def test_lokasi_tetap_dan_terhadap_istilah() -> None:
    """Istilah OR di dalam dimensinya, tetapi lokasi tetap AND."""
    jakarta = {**JOB, "id": 30, "title": "Backend Engineer", "location": "Jakarta"}
    bandung = {**JOB, "id": 31, "title": "Backend Engineer", "location": "Bandung"}

    hasil = matching.saring(
        [jakarta, bandung], {"locations": ["jakarta"]}, skills=["python"]
    )
    assert [j["id"] for j in hasil] == [30]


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

    def __init__(self, *, sent_ids=None, sent_today=0, preferences=None,
                 terakhir=None):
        self._sent = set(sent_ids or [])
        self._today = sent_today
        self._prefs = preferences or {}
        self._terakhir = terakhir
        self.marked: list[tuple[int, list[int]]] = []

    def active_subscribers(self):
        return [{"chat_id": 1, "user_id": None, "preferences": self._prefs}]

    def find_subscriber(self, chat_id):
        return {"chat_id": chat_id, "user_id": None, "is_active": True}

    def sent_job_ids(self, chat_id):
        return set(self._sent)

    def count_sent_today(self, chat_id):
        return self._today

    def terakhir_kirim(self, chat_id):
        return self._terakhir

    def mark_sent(self, chat_id, job_ids):
        self.marked.append((chat_id, list(job_ids)))
        self._sent.update(job_ids)


def _job(i):
    return {"id": i, "title": f"Job {i}", "company_name": "X", "location": "Jakarta",
            "employment_type": "full-time", "skills": ["python"], "source": "dealls",
            "posted_at": "2026-12-01T00:00:00+00:00",
            "scraped_at": "2026-12-01T00:00:00+00:00"}


def _pasang(monkeypatch, repo, jumlah_job: int):
    """Arahkan service ke repository tiruan dan daftar lowongan tiruan."""
    from app.jobs import service as jobs_service
    from app.telegram import service

    monkeypatch.setattr(service, "repository", repo)
    monkeypatch.setattr(
        jobs_service,
        "lowongan_terbaru",
        lambda jam=24, limit=500: [_job(i) for i in range(jumlah_job)],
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
    ringkasan = service.kirim_notifikasi(klien, limit=10)

    assert ringkasan["sent"] == 0
    assert klien.sent == []
    assert repo.marked == []


def test_batas_harian_mengurangi_sisa_jatah(monkeypatch) -> None:
    """Bila sudah terkirim 7 dari 10, eksekusi ini hanya boleh mengirim 3."""
    repo = FakeRepo(sent_today=7)
    service = _pasang(monkeypatch, repo, 10)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10)

    assert ringkasan["sent"] == 3


def test_abaikan_batas_untuk_pengujian(monkeypatch) -> None:
    """``--abaikan-batas`` membuat jatah penuh meski sudah terpakai.

    Tanpa opsi ini, sekali menerima 10 notifikasi, semua eksekusi berikutnya
    pada hari yang sama akan diam — dan itu terlihat seperti bot rusak saat
    pengguna sedang menguji.
    """
    repo = FakeRepo(sent_today=10)
    service = _pasang(monkeypatch, repo, 5)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10, abaikan_batas=True)

    assert ringkasan["sent"] == 5


def test_header_dikirim_sebelum_daftar_lowongan(monkeypatch) -> None:
    """Pembuka mendahului lowongan, supaya daftar punya konteks."""
    repo = FakeRepo()
    service = _pasang(monkeypatch, repo, 2)

    klien = FakeClient()
    service.kirim_notifikasi(klien, limit=10)

    assert len(klien.sent) == 3, "satu pembuka + dua lowongan"
    pertama = klien.sent[0]["text"]
    assert "lowongan baru" in pertama
    assert "24 jam terakhir" in pertama


def test_jendela_sejak_kiriman_terakhir(monkeypatch) -> None:
    """Lowongan yang terbit sebelum kiriman terakhir tidak dikirim lagi.

    Inilah yang membuat jadwal yang diubah-ubah tetap bersambung: bukan
    "hari kalender", tetapi "sejak saya terakhir menerima".
    """
    from app.telegram import service as tg_service

    lama = {**_job(1), "posted_at": "2026-11-30T00:00:00+00:00"}
    baru = {**_job(2), "posted_at": "2026-12-01T06:00:00+00:00"}

    hasil = tg_service._sejak([lama, baru], "2026-12-01T05:00:00+00:00")
    assert [j["id"] for j in hasil] == [2]


def test_jendela_memakai_posted_bukan_scraped() -> None:
    """``scraped_at`` yang baru tidak boleh membuat lowongan lama terlihat baru.

    Pipeline berjalan dengan ``--replace`` dan mengambil ulang seluruh daftar,
    jadi ``scraped_at`` semua baris di-refresh setiap hari. Memakainya sebagai
    dasar jendela membuat lowongan berumur sebulan ikut terkirim.

    Terukur 1 Des 2026: 269 baris ber-``scraped_at`` kurang dari 6 jam, tetapi
    hanya 63 yang benar-benar terbit hari itu.
    """
    from app.telegram import service as tg_service

    # Diambil baru saja, tetapi terbit sebulan lalu.
    lama = {
        **_job(1),
        "scraped_at": "2026-12-01T16:00:00+00:00",
        "posted_at": "2026-11-01T00:00:00+00:00",
    }
    baru = {
        **_job(2),
        "scraped_at": "2026-12-01T16:00:00+00:00",
        "posted_at": "2026-12-01T06:00:00+00:00",
    }

    hasil = tg_service._sejak([lama, baru], "2026-12-01T05:00:00+00:00")
    assert [j["id"] for j in hasil] == [2], "lowongan sebulan lalu ikut terkirim"


def test_jendela_menangani_bentuk_tanggal_berbeda(monkeypatch) -> None:
    """``Z`` dan ``+00:00`` harus dibandingkan sebagai waktu, bukan teks."""
    from app.telegram import service as tg_service

    job = {**_job(1), "posted_at": "2026-12-01T06:00:00Z"}
    hasil = tg_service._sejak([job], "2026-12-01T05:00:00+00:00")
    assert [j["id"] for j in hasil] == [1]


def test_batas_total_per_eksekusi(monkeypatch) -> None:
    """Batas total mencegah 100 pelanggan mengirim 1000 pesan sekaligus.

    Telegram membalas 429 lalu memblokir bot sementara. Yang tidak terlayani
    mendapatkannya pada eksekusi berikutnya, karena ``sent_ids`` membuat
    pengiriman bersifat melanjutkan.

    Kuota dipakai berurutan per pelanggan, jadi dengan jatah 10 dan batas total
    12, pelanggan pertama menghabiskan 10 dan pelanggan kedua hanya kebagian 2.
    """
    from app.telegram import service as tg_service

    class BanyakRepo(FakeRepo):
        def active_subscribers(self):
            return [
                {"chat_id": i, "user_id": None, "preferences": {}}
                for i in range(1, 6)
            ]

    repo = BanyakRepo()
    monkeypatch.setattr(tg_service, "repository", repo)
    monkeypatch.setattr(
        "app.jobs.service.lowongan_terbaru",
        lambda jam=24, limit=500: [_job(i) for i in range(20)],
    )

    klien = FakeClient()
    ringkasan = tg_service.kirim_notifikasi(klien, limit=10, batas_total=12)

    assert ringkasan["dipotong"] is True
    assert ringkasan["sent"] == 12, "10 dari pelanggan pertama + 2 dari kedua"
    assert len(repo.active_subscribers()) == 5, "tidak semua pelanggan terlayani"


def test_anti_duplikat_tidak_mengirim_job_yang_sama(monkeypatch) -> None:
    """``telegram_sent`` mencegah lowongan yang sama dikirim dua kali."""
    repo = FakeRepo(sent_ids={0, 1})
    service = _pasang(monkeypatch, repo, 4)

    klien = FakeClient()
    ringkasan = service.kirim_notifikasi(klien, limit=10)

    assert ringkasan["sent"] == 2
    terkirim = {job_id for _, job_ids in repo.marked for job_id in job_ids}
    assert terkirim == {2, 3}


# --- Menu perintah --------------------------------------------------------


def test_menu_perintah_valid_untuk_telegram() -> None:
    """Nama perintah harus huruf kecil/angka/garis bawah, deskripsi ≤256.

    Telegram menolak seluruh panggilan setMyCommands bila satu entri tidak sah,
    sehingga satu salah tulis membuat menu tidak muncul sama sekali.
    """
    import re

    from app.telegram.messages import BOT_COMMANDS

    assert BOT_COMMANDS, "menu tidak boleh kosong"
    for nama, deskripsi in BOT_COMMANDS:
        assert re.fullmatch(r"[a-z0-9_]{1,32}", nama), f"nama tidak sah: {nama!r}"
        assert 3 <= len(deskripsi) <= 256, f"deskripsi tidak sah: {nama}"


def test_menu_memuat_perintah_cari() -> None:
    """/cari adalah fitur baru dan harus muncul di menu."""
    from app.telegram.messages import BOT_COMMANDS

    nama = {n for n, _ in BOT_COMMANDS}
    assert "cari" in nama
    assert {"start", "preferensi", "cv", "skill", "stop", "bantuan"} <= nama


def test_start_dan_bantuan_memuat_semua_perintah() -> None:
    """Teks /start, /bantuan, dan menu tidak boleh berbeda isinya.

    Ini yang sebelumnya rusak: /cari ditambahkan ke /bantuan dan menu, tetapi
    lupa di /start — sehingga pengguna baru tidak pernah tahu /cari ada.
    """
    from app.telegram import messages

    semua = {p["nama"] for p in messages.PERINTAH}
    menu = {nama for nama, _ in messages.BOT_COMMANDS}

    teks_start = messages.sambutan(limit=10)
    teks_bantuan = messages.bantuan()

    for nama in semua:
        assert f"/{nama}" in teks_start, f"/{nama} hilang dari /start"
        assert f"/{nama}" in teks_bantuan, f"/{nama} hilang dari /bantuan"

    # Menu boleh lebih sedikit (tidak semua perintah perlu di menu), tetapi
    # setiap perintah di menu harus ada di daftar.
    assert menu <= semua


def test_sambutan_menyebut_batas_harian() -> None:
    """Batas harian diambil dari konfigurasi, bukan ditulis 10 di teks."""
    from app.telegram import messages

    assert "maksimal 7 per hari" in messages.sambutan(limit=7)
    assert "maksimal 15 per hari" in messages.sambutan(limit=15)


def test_set_my_commands_mengirim_bentuk_yang_benar() -> None:
    """Klien membungkus daftar menjadi JSON sesuai kontrak Bot API."""
    import json

    from core.external.telegram import Telegram

    terkirim = {}

    class FakeSession:
        def post(self, url, data=None, files=None, timeout=None):
            terkirim.update(data or {})

            class R:
                status_code = 200

                @staticmethod
                def json():
                    return {"ok": True, "result": True}

            return R()

    klien = Telegram("123:abc", session=FakeSession())
    klien.set_my_commands([("cari", "Cari lowongan")])

    payload = json.loads(terkirim["commands"])
    assert payload == [{"command": "cari", "description": "Cari lowongan"}]


# --- /cari ----------------------------------------------------------------


def test_cari_tanpa_kata_menjadi_pratinjau(monkeypatch) -> None:
    """``/cari`` tanpa kata mempratinjau kriteria, bukan mengajari format.

    Pengguna bisa memeriksa apa yang akan dikirim notifikasi hari ini tanpa
    menunggu jadwal — dan tanpa menambah sintaks perintah baru.
    """
    from app.jobs import service as jobs_service
    from app.telegram import service

    class Repo(FakeRepo):
        def find_preferences(self, chat_id):
            return {"chat_id": chat_id, "keywords": ["backend"],
                    "locations": [], "employment_types": [], "sources": []}

    monkeypatch.setattr(service, "repository", Repo())
    monkeypatch.setattr(
        jobs_service,
        "lowongan_terbaru",
        lambda days=2, limit=500: [
            {"id": 1, "title": "Backend Engineer", "company_name": "X",
             "location": "Jakarta", "employment_type": "full-time",
             "skills": ["python"], "source": "dealls",
             "posted_at": "2026-12-01T00:00:00+00:00"},
        ],
    )

    pesan, items = service.cari_lowongan(1, "")
    assert "Pratinjau" in pesan
    assert "istilah: backend" in pesan
    assert len(items) == 1


def test_cari_pratinjau_tanpa_kriteria_dijelaskan(monkeypatch) -> None:
    from app.telegram import service

    class Repo(FakeRepo):
        def find_preferences(self, chat_id):
            return None

    monkeypatch.setattr(service, "repository", Repo())
    pesan, items = service.cari_lowongan(1, "")
    assert items == []
    assert "Belum ada kriteria" in pesan


def test_cari_memakai_kata_dari_pengguna_bukan_preferensi(monkeypatch) -> None:
    """Pencarian langsung memakai kata saat itu, bukan kriteria tersimpan.

    Kalau preferensi ikut diberlakukan, `/cari backend` bisa mengembalikan
    nol hasil karena lokasi tersimpan pengguna tidak cocok — padahal ia hanya
    ingin mencari "backend" saat itu.
    """
    from app.jobs import service as jobs_service
    from app.telegram import service

    ditangkap = {}

    def search_jobs(**kwargs):
        ditangkap.update(kwargs)
        return {
            "items": [{"id": 1, "title": "Backend Engineer"}],
            "meta": {"total": 1},
        }

    monkeypatch.setattr(jobs_service, "search_jobs", search_jobs)
    pesan, items = service.cari_lowongan(1, "backend")

    assert ditangkap["q"] == "backend"
    # Preferensi tidak boleh ikut: hanya `q`, `per_page`, dan parameter bawaan.
    assert "city" not in ditangkap or not ditangkap["city"]
    assert len(items) == 1
    assert "cocok" in pesan


def test_cari_tanpa_hasil_dijelaskan(monkeypatch) -> None:
    from app.jobs import service as jobs_service
    from app.telegram import service

    monkeypatch.setattr(
        jobs_service,
        "search_jobs",
        lambda **k: {"items": [], "meta": {"total": 0}},
    )
    pesan, items = service.cari_lowongan(1, "tidakadayangcocok")
    assert items == []
    assert "Tidak ada lowongan" in pesan


def test_cari_mengembalikan_beberapa_pesan(monkeypatch) -> None:
    """/cari mengirim pembuka + satu pesan per lowongan."""
    from app.jobs import service as jobs_service
    from app.telegram import commands, service

    monkeypatch.setattr(
        jobs_service,
        "search_jobs",
        lambda **k: {
            "items": [
                {"id": 1, "title": "A", "company_name": "X"},
                {"id": 2, "title": "B", "company_name": "Y"},
            ],
            "meta": {"total": 2},
        },
    )

    balasan = commands.handle_update(update_for("/cari backend"), FakeClient(), limit=10)

    assert len(balasan) == 3, "pembuka + dua lowongan"
    assert "cocok" in balasan[0]["text"]
    assert "A" in balasan[1]["text"]
    assert "B" in balasan[2]["text"]
    assert all(b["parse_mode"] == "HTML" for b in balasan)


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
