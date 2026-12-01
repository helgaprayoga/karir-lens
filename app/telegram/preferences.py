"""Parsing dan validasi input preferensi dari pesan Telegram.

Seluruh fungsi di sini **murni**: menerima string, mengembalikan dict. Tidak
menyentuh database, jaringan, atau klien Telegram — sehingga dapat diuji tanpa
fixture apa pun, dan itulah yang membuat bagian ini layak masuk repo kuliah.

Bentuk yang diterima::

    /preferensi kata kunci: backend, data analyst
    /preferensi lokasi: jakarta, bandung
    /preferensi tipe: full-time, magang
    /preferensi sumber: remotive
    /preferensi hapus kata kunci: backend      (buang satu nilai)
    /preferensi reset                          (kosongkan semuanya)
"""

from __future__ import annotations

from dataclasses import dataclass, field as data_field

# Nilai baku tipe kerja, sama dengan `normalize.EMPLOYMENT_TYPES` dan
# `jobs.service.VALID_EMPLOYMENT_TYPES`. Daftar ini sengaja diduplikasi,
# bukan diimpor dari `app.*`: `app/telegram` adalah presenter, dan menyeret
# `app.jobs` ke sini hanya untuk satu konstanta membuat impor melingkar.
EMPLOYMENT_TYPES = ("full-time", "part-time", "contract", "internship", "freelance")

# Sumber yang dikenal, sama dengan yang diambil pipeline.
SOURCES = ("dealls", "kalibrr", "remotive")

# Alias yang lazim ditulis pengguna Indonesia.
EMPLOYMENT_ALIASES = {
    "full time": "full-time", "fulltime": "full-time", "penuh waktu": "full-time",
    "part time": "part-time", "parttime": "part-time", "paruh waktu": "part-time",
    "kontrak": "contract", "contract": "contract",
    "magang": "internship", "internship": "internship",
    "freelance": "freelance", "lepas": "freelance",
}

# Nama bidang yang diterima pengguna -> nama kolom database.
FIELD_ALIASES = {
    "kata kunci": "keywords",
    "keyword": "keywords",
    "kata": "keywords",
    "posisi": "keywords",
    "lokasi": "locations",
    "kota": "locations",
    "location": "locations",
    "tipe": "employment_types",
    "tipe kerja": "employment_types",
    "tipe pekerjaan": "employment_types",
    "sumber": "sources",
    "source": "sources",
}

MAX_VALUES_PER_FIELD = 10
MAX_VALUE_LENGTH = 40


@dataclass
class ParsedPreference:
    """Hasil parsing satu perintah preferensi.

    ``field`` sengaja dinamai begitu (bukan ``dataclasses.field``) karena itu
    nama yang dibaca pemanggil. Modul ``dataclasses.field`` diimpor dengan
    alias ``data_field`` supaya tidak tertutupi atribut ini.
    """

    field: str | None = None
    values: list[str] = data_field(default_factory=list)
    action: str = "set"        # set | clear | reset | show
    unknown: list[str] = data_field(default_factory=list)
    errors: list[str] = data_field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _bersih(nilai: str) -> str:
    return " ".join(str(nilai or "").split()).strip()


def normalize_employment(value: str) -> str | None:
    """Petakan varian tulis ke nilai baku, atau ``None`` bila tidak dikenal."""
    kunci = _bersih(value).lower().replace("_", "-")
    if kunci in EMPLOYMENT_TYPES:
        return kunci
    return EMPLOYMENT_ALIASES.get(kunci.replace("-", " ")) or EMPLOYMENT_ALIASES.get(kunci)


def normalize_source(value: str) -> str | None:
    kunci = _bersih(value).lower()
    return kunci if kunci in SOURCES else None


def split_values(teks: str) -> list[str]:
    """Pecah daftar yang dipisah koma, titik koma, atau garis tegak.

    Koma adalah pemisah yang wajar di sini karena nilai preferensi tidak
    pernah memuat koma sendiri ("backend, data analyst" = dua nilai).
    """
    bagian: list[str] = []
    for potongan in str(teks or "").replace(";", ",").replace("|", ",").split(","):
        nilai = _bersih(potongan)
        if nilai:
            bagian.append(nilai)
    return bagian


def parse_preference(text: str) -> ParsedPreference:
    """Urai teks setelah ``/preferensi``.

    Contoh::

        ""                       -> action="show"
        "reset"                  -> action="reset"
        "kata kunci: backend"    -> field="keywords", values=["backend"]
        "hapus kata kunci: x"    -> field="keywords", action="clear", values=["x"]

    Kesalahan dikembalikan sebagai daftar, bukan dilempar: bot harus membalas
    dengan penjelasan, dan respons terhadap masukan salah bukan pengecualian
    yang membatalkan request.
    """
    teks = _bersih(text)
    if not teks:
        return ParsedPreference(action="show")

    rendah = teks.lower()
    if rendah in {"reset", "kosongkan", "hapus semua"}:
        return ParsedPreference(action="reset")

    aksi = "set"
    for awalan in ("hapus ", "buang ", "remove "):
        if rendah.startswith(awalan):
            aksi = "clear"
            teks = teks[len(awalan):].strip()
            rendah = teks.lower()
            break

    # Pisahkan pada titik dua pertama: "kata kunci: backend, data".
    if ":" in teks:
        nama, nilai_teks = teks.split(":", 1)
    else:
        # Tanpa titik dua, terima bentuk "kata kunci backend" bila nama bidangnya
        # dikenali; kalau tidak, laporkan sebagai tidak dikenal.
        nama, nilai_teks = "", ""
        for alias in sorted(FIELD_ALIASES, key=len, reverse=True):
            if rendah.startswith(alias + " "):
                nama = teks[: len(alias)]
                nilai_teks = teks[len(alias):]
                break
        if not nama:
            return ParsedPreference(
                action=aksi,
                errors=[
                    "Format belum dikenali. Tulis seperti "
                    "<code>/preferensi kata kunci: backend, data</code>"
                ],
            )

    bidang = FIELD_ALIASES.get(_bersih(nama).lower())
    if not bidang:
        dikenal = ", ".join(sorted(set(FIELD_ALIASES.values())))
        return ParsedPreference(
            action=aksi,
            errors=[f"Bidang <b>{_bersih(nama)}</b> tidak dikenal. Pilihan: {dikenal}."],
        )

    mentah = split_values(nilai_teks)
    if aksi == "set" and not mentah:
        return ParsedPreference(
            field=bidang,
            errors=[f"Nilai untuk <b>{_bersih(nama)}</b> masih kosong."],
        )

    hasil = ParsedPreference(field=bidang, action=aksi)
    for nilai in mentah[:MAX_VALUES_PER_FIELD]:
        if len(nilai) > MAX_VALUE_LENGTH:
            hasil.errors.append(
                f"<b>{nilai[:20]}…</b> terlalu panjang (maksimal {MAX_VALUE_LENGTH} karakter)."
            )
            continue
        if bidang == "employment_types":
            baku = normalize_employment(nilai)
            if baku is None:
                hasil.unknown.append(nilai)
                continue
            hasil.values.append(baku)
        elif bidang == "sources":
            baku = normalize_source(nilai)
            if baku is None:
                hasil.unknown.append(nilai)
                continue
            hasil.values.append(baku)
        else:
            hasil.values.append(nilai.lower())

    if len(mentah) > MAX_VALUES_PER_FIELD:
        hasil.errors.append(
            f"Hanya {MAX_VALUES_PER_FIELD} nilai pertama yang dipakai."
        )

    if hasil.unknown and bidang in {"employment_types", "sources"}:
        pilihan = EMPLOYMENT_TYPES if bidang == "employment_types" else SOURCES
        hasil.errors.append(
            "Nilai tidak dikenal: <b>" + ", ".join(hasil.unknown) + "</b>. "
            "Pilihan: " + ", ".join(pilihan) + "."
        )

    # Buang duplikat sambil mempertahankan urutan.
    dilihat: set[str] = set()
    unik: list[str] = []
    for nilai in hasil.values:
        if nilai not in dilihat:
            dilihat.add(nilai)
            unik.append(nilai)
    hasil.values = unik

    return hasil


def merge_values(lama: list[str] | None, baru: list[str], aksi: str) -> list[str]:
    """Gabungkan nilai lama dengan yang baru, sesuai aksi.

    ``set``   menambah (bukan mengganti) — pengguna menambah kata kunci tanpa
              harus menulis ulang yang lama.
    ``clear`` membuang nilai yang disebut saja.
    """
    sekarang = list(lama or [])
    if aksi == "clear":
        return [nilai for nilai in sekarang if nilai not in baru]
    for nilai in baru:
        if nilai not in sekarang:
            sekarang.append(nilai)
    return sekarang[:MAX_VALUES_PER_FIELD]


def describe(preferences: dict | None) -> str:
    """Ringkasan preferensi untuk dibalas ke pengguna."""
    if not preferences:
        return "Belum ada preferensi. Kirim <code>/preferensi kata kunci: backend</code> untuk mulai."

    kata = preferences.get("keywords") or []
    lokasi = preferences.get("locations") or []
    tipe = preferences.get("employment_types") or []
    sumber = preferences.get("sources") or []

    def baris(judul: str, nilai: list[str]) -> str:
        isi = ", ".join(nilai) if nilai else "semua"
        return f"• <b>{judul}</b>: {isi}"

    return "\n".join(
        [
            baris("Kata kunci", kata),
            baris("Lokasi", lokasi),
            baris("Tipe kerja", tipe),
            baris("Sumber", sumber),
        ]
    )
