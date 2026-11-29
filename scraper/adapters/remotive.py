"""Adapter Remotive (PRD-02).

**Kenapa bukan API.** ``https://remotive.com/robots.txt`` memuat
``Disallow: /api/*``. Endpoint JSON resmi Remotive karena itu **tidak boleh**
dipakai bot ini. Jalur yang diizinkan adalah halaman HTML ``/remote-jobs`` dan
halaman detailnya.

**Kenapa DOM, bukan JSON-LD.** Halaman daftar memang menanam ``ItemList``
schema.org, tetapi isinya hanya judul dan URL — tanpa perusahaan, tipe kerja,
gaji, atau lokasi. Kartu HTML-nya justru memuat semuanya:

    <li data-joburl="...">
      <span class="remotive-bold">Judul</span> • <span>TELUS DIGITAL</span>
      <div class="tw-text-sm">Writing part-time $14/hour USA</div>

Jadi template ini membaca DOM, bukan JSON-LD. Satu-satunya JSON-LD yang dipakai
adalah ``JobPosting`` di halaman detail, untuk deskripsi.

**Skill.** Tidak tersedia sebagai field. Diturunkan dari deskripsi pada PRD-03;
perhatikan bahwa deskripsi memuat bagian promosi "NOT YOUR TECH STACK?" yang
harus dipangkas lebih dahulu — lihat ``core/skills.trim_sections``.
"""

from __future__ import annotations

import json
import re

from .base import BaseAdapter, RawJob

WHITESPACE_RE = re.compile(r"\s+")
LD_JSON_RE = re.compile(
    r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', re.S
)
# Slug lowongan berakhir dengan nomor id: "senior-data-engineer-2091137".
ID_AKHIR_RE = re.compile(r"-(\d+)$")

# `employmentType` schema.org -> himpunan baku. JSON-LD memakai FULL_TIME.
EMPLOYMENT_MAP = {
    "full_time": "full-time", "full-time": "full-time", "full time": "full-time",
    "part_time": "part-time", "part-time": "part-time", "part time": "part-time",
    "contractor": "contract", "contract": "contract",
    "intern": "internship", "internship": "internship",
    "temporary": "contract", "other": None,
}
# Tautan filter tipe kerja pada kartu: /remote-jobs/et-part-time
EMPLOYMENT_PREFIX = "/remote-jobs/et-"
# Level karier: /remote-jobs/cl-senior — bukan employment type, tapi berguna.
LEVEL_PREFIX = "/remote-jobs/cl-"


def _clean(text) -> str | None:
    if not isinstance(text, str):
        return None
    rapi = WHITESPACE_RE.sub(" ", text).strip()
    return rapi or None


def _url_absolut(href: str | None) -> str | None:
    href = _clean(href)
    if not href:
        return None
    if href.startswith("http"):
        return href
    return "https://remotive.com" + (href if href.startswith("/") else "/" + href)


# Simbol dan kode mata uang yang **benar-benar muncul** pada teks gaji
# Remotive (disurvei 29 Nov 2026 atas 16 kategori: $ 38, € 3, £ 2).
# Kode 3 huruf disertakan karena sebagian sumber menulis "USD 120,000".
#
# Urutan diperiksa dari yang terpanjang: "R$" harus menang atas "$", dan
# "HK$" atas "$". Tanpa ini, "R$ 8.000" terbaca sebagai dolar.
_CURRENCY_MARKERS = (
    ("HK$", "HKD"),
    ("NZ$", "NZD"),
    ("S$", "SGD"),
    ("C$", "CAD"),
    ("A$", "AUD"),
    ("R$", "BRL"),
    ("CHF", "CHF"),
    ("zł", "PLN"),
    ("Kč", "CZK"),
    ("₺", "TRY"),
    ("₦", "NGN"),
    ("₪", "ILS"),
    ("₩", "KRW"),
    ("₫", "VND"),
    ("₱", "PHP"),
    ("฿", "THB"),
    ("₹", "INR"),
    ("₽", "RUB"),
    ("€", "EUR"),
    ("£", "GBP"),
    ("¥", "JPY"),
    ("$", "USD"),
    ("IDR", "IDR"),
    ("USD", "USD"),
    ("EUR", "EUR"),
    ("GBP", "GBP"),
    ("SGD", "SGD"),
    ("MYR", "MYR"),
    ("AUD", "AUD"),
    ("CAD", "CAD"),
    ("PHP", "PHP"),
    ("INR", "INR"),
    ("JPY", "JPY"),
)


def detect_currency(teks: str) -> str | None:
    """Mata uang dari teks gaji, atau ``None`` bila tidak disebut.

    Tidak menebak dari angka: gaji "170k - 200k" tanpa simbol tidak dapat
    dipastikan dolar, dan menandainya USD akan mengotori statistik USD dengan
    angka mata uang lain.
    """
    atas = teks.upper()
    for penanda, kode in _CURRENCY_MARKERS:
        if penanda.upper() in atas:
            return kode
    return None


def _teks_gaji(teks: str) -> bool:
    """True bila teks ini menyebut gaji, bukan lokasi atau tipe kerja.

    Penandanya: ada angka **dan** ada mata uang (simbol atau kode tiga huruf).
    "OTE $25k - $35k" lolos, "USA timezones" dan "full-time" tidak — keduanya
    tidak punya angka.
    """
    if not any(ch.isdigit() for ch in teks):
        return False
    return detect_currency(teks) is not None


def _angka_gaji(mentah: str) -> float | None:
    """Baca satu angka gaji, termasuk pemisah ribuan dan desimal.

    Bentuk yang benar-benar muncul di Remotive:

    - ``130,000`` -> 130000 (koma = pemisah ribuan, bukan desimal)
    - ``130000``  -> 130000
    - ``1,200.50`` -> 1200.5 (koma ribuan + titik desimal)
    - ``1234,56`` -> 1234.56 (gaya Eropa: koma desimal)

    Sebelumnya koma selalu diubah menjadi titik, sehingga ``$130,000`` terbaca
    130 — kesalahan seribu kali pada setiap gaji AS.
    """
    teks = mentah.strip()
    if not teks:
        return None

    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", teks):
        teks = teks.replace(",", "")
    elif re.fullmatch(r"\d+,\d{1,2}", teks):
        teks = teks.replace(",", ".")
    else:
        teks = teks.replace(",", "")

    try:
        return float(teks)
    except ValueError:
        return None


def parse_salary(teks: str | None) -> tuple[float | None, float | None, str | None, str | None]:
    """Urai teks gaji Remotive: "$170k - $200k", "€60,000", "R$ 8.000".

    Notasi ``k`` berarti ribuan. Mata uang dari simbol/kode yang dikenali
    (lihat ``_CURRENCY_MARKERS``). Periode dari kata setelah garis miring atau
    "per X"; tanpa periode, ``None`` — tidak ditebak di sini.
    """
    teks = _clean(teks)
    if not teks:
        return None, None, None, None

    mata_uang = detect_currency(teks)

    # Real Brasil memakai titik sebagai pemisah ribuan ("R$ 8.000"), sedangkan
    # dolar memakai titik sebagai desimal ("$3.5"). Keduanya hanya dapat
    # dipisahkan dari mata uangnya.
    if mata_uang == "BRL":
        nilai = [
            float(bagian.replace(".", ""))
            for bagian in re.findall(r"\d[\d.]*", teks)
            if bagian.replace(".", "").isdigit()
        ]
    else:
        angka = re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?", teks)
        nilai: list[float] = []
        for mentah, ribu in angka:
            n = _angka_gaji(mentah)
            if n is None:
                continue
            if ribu:
                n *= 1000
            nilai.append(n)

    periode = None
    rendah = teks.lower()
    # Garis miring boleh diikuti spasi: "$300,000 / month" sama sahnya dengan
    # "$300,000/month", dan Remotive memakai kedua bentuk.
    for kata, satuan in (("hour", "hour"), ("month", "month"), ("year", "year"), ("day", "day")):
        if re.search(rf"/\s*{kata}\b", rendah) or re.search(rf"\bper\s+{kata}\b", rendah):
            periode = satuan
            break

    if not nilai:
        return None, None, mata_uang, periode
    if len(nilai) >= 2:
        return nilai[0], nilai[1], mata_uang, periode
    return nilai[0], None, mata_uang, periode


def _judul_dan_perusahaan(li) -> tuple[str | None, str | None]:
    """Ambil judul dan perusahaan dari kartu, tanpa bergantung pada satu kelas.

    Sebagian kartu memakai ``span.remotive-bold``, sebagian lagi hanya teks
    biasa di dalam ``<a>``. Diukur pada halaman kategori
    ``/remote-jobs/software-development``: dari 29 kartu, **13 kartu tidak
    punya** ``span.remotive-bold`` sama sekali — versi lama karena itu hanya
    membaca 16 dari 35 lowongan dan diam-diam kehilangan sisanya.

    Struktur yang dipakai (stabil antar varian):

        <a>Judul</a> • <a>Perusahaan</a>

    Teks lengkapnya "Judul • Perusahaan Perusahaan" (perusahaan tergambar dua
    kali untuk layar kecil), jadi dipisah pada "•" dan bagian kanan didedup.
    """
    wadah = li.select_one(".job-tile-title")
    if wadah is None:
        return None, None

    teks = " ".join(wadah.get_text(" ", strip=True).split())
    if not teks:
        return None, None

    if "•" in teks:
        kiri, kanan = teks.split("•", 1)
        judul = kiri.strip() or None
        perusahaan = kanan.strip() or None
        if perusahaan:
            # "Nama Nama" -> "Nama".
            kata = perusahaan.split()
            separuh = len(kata) // 2
            if len(kata) % 2 == 0 and kata[:separuh] == kata[separuh:]:
                perusahaan = " ".join(kata[:separuh])
        return judul, perusahaan

    return teks or None, None


def parse_salary_jsonld(posting: dict) -> tuple[float | None, float | None, str | None, str | None]:
    """Gaji dari ``baseSalary`` JSON-LD halaman detail.

    **Kenapa ini diperlukan.** Teks gaji pada kartu daftar **dipotong di sisi
    server** menjadi ~95 karakter: "$130,000-$140,0..". Satuan periodenya ada di
    bagian yang terpotong, sehingga ``parse_salary`` membaca 130000-140000
    tanpa periode — dan angka per tahun itu kemudian tercampur dengan angka per
    jam dalam satu kelompok statistik. Terukur: median USD menjadi 141, nilai
    yang tidak bermakna untuk mata uang mana pun.

    JSON-LD menyimpan gaji secara terstruktur beserta satuannya:

        "baseSalary": {"currency": "USD",
                       "value": {"minValue": 130000, "maxValue": 140000,
                                 "unitText": "YEAR"}}

    ``unitText`` dipetakan ke periode baku; nilai yang tidak dikenal menjadi
    ``None``, bukan ditebak.
    """
    gaji = posting.get("baseSalary")
    if not isinstance(gaji, dict):
        return None, None, None, None

    nilai = gaji.get("value")
    if not isinstance(nilai, dict):
        # Bentuk lama: `value` berupa angka tunggal.
        return None, None, _clean(gaji.get("currency")), None

    def _angka(kunci):
        try:
            n = float(nilai.get(kunci))
        except (TypeError, ValueError):
            return None
        return n if n > 0 else None

    satuan = _clean(str(nilai.get("unitText") or "")).lower() if nilai.get("unitText") else None
    periode = {
        "hour": "hour", "day": "day", "week": "day", "month": "month",
        "year": "year", "annual": "year",
    }.get(satuan or "")

    return (
        _angka("minValue"),
        _angka("maxValue"),
        _clean(gaji.get("currency")),
        periode,
    )


def parse_card(li, source: str = "remotive") -> RawJob | None:
    """Urai satu ``<li data-joburl>`` dari halaman daftar."""
    url = _url_absolut(li.get("data-joburl"))
    if not url:
        return None

    judul, perusahaan = _judul_dan_perusahaan(li)
    if not judul:
        return None

    # Baris meta: tipe kerja, level, gaji, lokasi — semuanya tautan/div.
    tipe = None
    for a in li.select("a[href*='/remote-jobs/et-']"):
        slug = (_clean(a.get("href")) or "").split(EMPLOYMENT_PREFIX, 1)[-1]
        tipe = EMPLOYMENT_MAP.get(slug.lower().replace("-", "_")) or EMPLOYMENT_MAP.get(slug.lower())
        if tipe:
            break

    gaji_teks = None
    for s in li.select("span.tag-small, div.tag-small"):
        teks = _clean(s.get_text(" ", strip=True))
        # Kartu gaji tidak selalu diawali simbol: "OTE $25k - $35k" menaruh
        # kata di depan angkanya. Sebelumnya hanya $/€/£ di posisi pertama yang
        # diterima, sehingga gaji seperti itu dilewati sama sekali.
        if teks and _teks_gaji(teks):
            gaji_teks = teks
            break
    smin, smax, mata_uang, periode = parse_salary(gaji_teks)

    lokasi = []
    for d in li.select("div.tag-small"):
        teks = _clean(d.get_text(" ", strip=True))
        if teks and not _teks_gaji(teks) and len(teks) <= 40:
            lokasi.append(teks)

    cocok = ID_AKHIR_RE.search(url)

    return RawJob(
        title=judul,
        source_url=url,
        company_name=perusahaan,
        location=", ".join(lokasi) if lokasi else None,
        employment_type=tipe,
        description=None,
        skills=[],
        salary_min=smin,
        salary_max=smax,
        salary_currency=mata_uang,
        salary_period=periode,
        source_job_id=cocok.group(1) if cocok else None,
        posted_at=None,
        source=source,
    )


def parse_listing(html: str) -> list[dict]:
    """Urai HTML halaman daftar menjadi list objek mentah.

    Mengembalikan dict ringkas berisi ``html`` kartu agar ``parse_card`` dapat
    bekerja tanpa perlu BeautifulSoup di dua tempat.
    """
    if not html:
        return []
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    hasil = []
    dilihat: set[str] = set()
    for li in soup.select("li[data-joburl]"):
        url = _url_absolut(li.get("data-joburl"))
        if not url or url in dilihat:
            continue
        dilihat.add(url)
        hasil.append({"url": url, "node": li})
    return hasil


def baca_mata_uang_halaman(html: str) -> str | None:
    """Mata uang dari teks gaji yang **tampil** di halaman detail.

    **Kenapa bukan ``currency`` JSON-LD.** Alasan yang sama dengan
    ``baca_satuan_halaman``: JSON-LD Remotive menyebut ``"currency": "USD"``
    untuk lowongan yang halamannya jelas menulis ``€60,000 – €75,000``.
    Terukur pada ``full-stack-developer-6752262`` (29 Nov 2026).

    Yang dibaca hanya potongan yang memuat angka **dan** penanda mata uang,
    supaya simbol mata uang di teks lain (mis. biaya kursus "$500") tidak ikut
    terbaca sebagai mata uang gaji. Kembalian ``None`` bila halaman tidak
    menyebutnya.
    """
    if not html:
        return None

    # JSON-LD dibuang lebih dulu: blok itu memuat "currency": "USD" dan akan
    # menang sebagai potongan pertama, padahal justru nilai yang tidak boleh
    # dipercaya. Yang dicari adalah teks yang dilihat manusia.
    tanpa_ld = LD_JSON_RE.sub("\u0000", html)
    teks_bersih = re.sub(r"<[^>]+>", "\u0000", tanpa_ld)
    for potongan in re.split(r"\u0000+", teks_bersih):
        if not any(ch.isdigit() for ch in potongan):
            continue
        kode = detect_currency(potongan)
        if kode:
            return kode
    return None


def baca_satuan_halaman(html: str) -> str | None:
    """Satuan gaji dari teks yang **tampil** di halaman detail.

    **Kenapa bukan ``unitText`` JSON-LD.** JSON-LD Remotive menulis
    ``"unitText": "YEAR"`` bahkan untuk gaji per jam. Terukur pada
    ``chip-design-engineer-6752277``: halaman menampilkan ``$40–$140/hour`` di
    kartu, di ringkasan, dan di badan deskripsi, sementara ``baseSalary``
    menyebut ``YEAR``. Mempercayai JSON-LD membuat gaji 40–140 dolar/jam
    tersimpan sebagai 40–140 dolar/tahun — salah tiga orde besaran.

    Teks yang dilihat manusia adalah kebenarannya, jadi satuannya dibaca dari
    sana. Kembalian ``None`` bila halaman tidak menyebut satuan apa pun; nilai
    itu tidak ditebak.
    """
    if not html:
        return None

    # Satuan yang sah, terpanjang lebih dulu agar "per hour" menang atas
    # kecocokan yang lebih pendek di kata yang sama.
    pola = (
        (r"/\s*(?:hour|hr)\b", "hour"),
        (r"per\s+(?:hour|hr)\b", "hour"),
        (r"/\s*(?:day)\b", "day"),
        (r"per\s+day\b", "day"),
        (r"/\s*(?:month|mo)\b", "month"),
        (r"per\s+month\b", "month"),
        (r"/\s*(?:year|yr)\b", "year"),
        (r"per\s+(?:year|annum)\b", "year"),
        (r"\bannual(?:ly)?\b", "year"),
        (r"\bhourly\b", "hour"),
        (r"\bmonthly\b", "month"),
        (r"\byearly\b", "year"),
        (r"\bper\s+annum\b", "year"),
    )
    # Hanya potongan yang memuat penanda mata uang **dan** angka yang
    # diperiksa, supaya "/hour" dari jam kerja ("10–20 hours/week") tidak
    # terbaca sebagai satuan gaji. Penandanya dari _CURRENCY_MARKERS, bukan
    # tiga simbol yang di-hardcode: euro, pound, dan rupee sama-sama muncul.
    # JSON-LD dibuang: di dalamnya ada "unitText": "YEAR" yang justru salah.
    tanpa_ld = LD_JSON_RE.sub("\u0000", html)
    teks_bersih = re.sub(r"<[^>]+>", "\u0000", tanpa_ld)
    for potongan in re.split(r"\u0000+", teks_bersih):
        if not any(ch.isdigit() for ch in potongan):
            continue
        if detect_currency(potongan) is None:
            continue
        rendah = potongan.lower()
        for regex, satuan in pola:
            if re.search(regex, rendah):
                return satuan
    return None


def parse_detail(html: str) -> dict | None:
    """Ambil ``JobPosting`` JSON-LD dari halaman detail."""
    if not html:
        return None
    for blok in LD_JSON_RE.findall(html):
        try:
            data = json.loads(blok)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    return None


def _teks(html_mentah: str | None) -> str | None:
    """Buang tag dan entitas; rapikan baris kosong berlebih.

    Deskripsi JSON-LD Remotive berupa HTML penuh (``<p>``, ``<ul>``, ``&amp;``).
    Tanpa dibersihkan, kolom ``jobs.description`` berisi markup — bertentangan
    dengan R-03-05 dan akan tampil sebagai tag di antarmuka.
    """
    if not isinstance(html_mentah, str) or not html_mentah.strip():
        return None

    import html as html_module

    teks = re.sub(r"(?i)<br\s*/?>", "\n", html_mentah)
    teks = re.sub(r"(?i)</(p|li|h[1-6]|div)>", "\n", teks)
    teks = re.sub(r"<[^>]+>", " ", teks)
    teks = html_module.unescape(teks)
    baris = [" ".join(b.split()) for b in teks.splitlines()]
    hasil = "\n".join(b for b in baris if b)
    return hasil or None


# Kategori Remotive yang berisi lowongan IT. Diambil dari halaman daftar
# mereka sendiri, bukan dikarang: kategori non-IT (writing, sales,
# customer-service) sengaja tidak diambil sama sekali.
IT_CATEGORIES = (
    "software-development",
    "information-technology",
    "data",
    "devops",
    "engineering",
    "artificial-intelligence",
    "qa",
)


class RemotiveAdapter(BaseAdapter):
    """Adapter Remotive berbasis HTML (API dilarang robots.txt).

    **Paginasi.** Remotive tidak mendukung `?page=N` — diuji langsung, halaman
    dua identik dengan halaman satu. Yang tersedia adalah halaman kategori,
    masing-masing memuat ±20 kartu. Karena itu "mengambil semua" di sini berarti
    mengambil **seluruh kategori IT**, bukan menelusuri nomor halaman.
    """

    name = "remotive"
    base_url = "https://remotive.com"
    listing_path = "/remote-jobs"
    page_param = None

    def listing_url(self, page: int = 1) -> str:
        """Halaman kategori ke-``page``; halaman 1 berarti daftar umum."""
        dasar = self.base_url.rstrip("/") + self.listing_path
        if page <= 1:
            return dasar
        if page - 2 < len(IT_CATEGORIES):
            return f"{dasar}/{IT_CATEGORIES[page - 2]}"
        return dasar

    def fetch(self, page: int = 1) -> list[dict]:
        # Halaman 1 = daftar umum (semua kategori), lalu satu halaman per
        # kategori IT. Total `1 + len(IT_CATEGORIES)` halaman.
        if page > 1 + len(IT_CATEGORIES):
            return []
        return parse_listing(self.http.get(self.listing_url(page)))

    @property
    def page_count(self) -> int:
        return 1 + len(IT_CATEGORIES)

    def parse(self, item: dict) -> RawJob | None:
        node = item.get("node")
        if node is None:
            return None
        return parse_card(node, source=self.name)

    def category_of(self, item: dict) -> str | None:
        """Kategori dari segmen URL: ``/remote-jobs/software-development/...``.

        Segmen pertama setelah `/remote-jobs/` adalah kategori. Segmen yang
        diawali ``et-``/``cl-`` adalah tipe kerja dan level, bukan kategori,
        sehingga diabaikan.
        """
        url = _clean(item.get("url")) or ""
        bagian = url.split("/remote-jobs/", 1)
        if len(bagian) != 2:
            return None
        segmen = bagian[1].split("/", 1)[0].strip().lower()
        if not segmen or segmen.startswith(("et-", "cl-")):
            return None
        return segmen

    def detail_url(self, job: RawJob) -> str | None:
        """Halaman detail sudah menjadi ``source_url``; jangan diambil dua kali."""
        return job.source_url if job.source_url else None

    def parse_detail(self, job: RawJob, html: str) -> RawJob:
        """Lengkapi deskripsi, lokasi, dan **gaji bersatuan** dari halaman detail.

        Angka diambil dari JSON-LD (terstruktur, tidak terkena pemotongan teks),
        tetapi **satuannya dari teks yang tampil di halaman**. ``unitText``
        Remotive terbukti salah untuk lowongan berbayar per jam: gaji
        ``$40–$140/hour`` ditandai ``YEAR`` di JSON-LD. Lihat
        ``baca_satuan_halaman``.

        Bila halaman tidak menyebut satuan, JSON-LD dipakai apa adanya —
        termasuk ``year`` yang memang benar untuk mayoritas lowongan — tetapi
        gaji dari kartu yang sudah bersatuan tidak pernah ditimpa angka tanpa
        satuan.
        """
        posting = parse_detail(html)
        if not posting:
            return job

        deskripsi = _teks(posting.get("description"))
        if deskripsi:
            job.description = deskripsi

        smin, smax, mata_uang_jsonld, periode_jsonld = parse_salary_jsonld(posting)
        periode_halaman = baca_satuan_halaman(html)
        periode = periode_halaman or periode_jsonld
        # JSON-LD juga berbohong soal mata uang: lowongan yang halamannya
        # menulis "€60,000 – €75,000" ditandai "currency": "USD". Halaman
        # menang, seperti pada satuan.
        mata_uang = baca_mata_uang_halaman(html) or mata_uang_jsonld

        if periode and (smin is not None or smax is not None):
            job.salary_min = smin
            job.salary_max = smax
            job.salary_currency = mata_uang or job.salary_currency
            job.salary_period = periode
        elif job.salary_period is None and periode_jsonld:
            # Kartu tidak memberi satuan, JSON-LD memberi. Angkanya dari kartu
            # (sudah terpotong tetapi cukup), satuannya dari JSON-LD.
            job.salary_period = periode_jsonld

        tipe = _clean(posting.get("employmentType"))
        if tipe and not job.employment_type:
            job.employment_type = EMPLOYMENT_MAP.get(tipe.lower().replace("-", "_"))

        negeri = []
        for negara in posting.get("applicantLocationRequirements") or []:
            nama = _clean(negara.get("name")) if isinstance(negara, dict) else None
            if nama:
                negeri.append(nama)
        if negeri and not job.location:
            job.location = ", ".join(negeri)

        waktu = _clean(posting.get("datePosted"))
        if waktu and not job.posted_at:
            job.posted_at = waktu
        return job
