# Bot Telegram KarirLens

Bot mengirim lowongan baru sesuai kriteria tiap pelanggan, maksimal
`TELEGRAM_DAILY_LIMIT` per hari (bawaan 10).

## Cara kerjanya

```text
Pengguna ──pesan──▶ Telegram ──webhook──▶ Render (Flask)  ──▶ app/telegram/
                                              │
                                     (tidur bila 15 menit idle)

cron-job.org ──POST dispatch──▶ GitHub Actions ──▶ python -m telegram_bot notify
     (22:30 tepat)                                        │
                                                    Supabase + Bot API
```

Dua jalur, sengaja dipisah:

| Jalur | Penggerak | Kenapa |
|---|---|---|
| Perintah (`/start`, `/preferensi`, `/cv`) | Webhook → Render | Telegram mengirim begitu ada pesan. Saat container tidur, kiriman pertama tertunda ±60 detik lalu **diulang otomatis** oleh Telegram — tidak hilang. |
| Notifikasi harian | GitHub Actions, dipicu cron-job.org | Tidak menyentuh Render sama sekali, jadi tidak ada cold start dan tidak memakai kuota 750 jam Render. |

**Kenapa tidak polling.** Polling tiap 5 menit lewat GitHub Actions menghabiskan
±7.200 menit/bulan, sedangkan kuota repo privat 2.000 menit.

**Kenapa cron-job.org.** Cron bawaan GitHub (`schedule:`) tidak tepat waktu —
jadwal 22:30 bisa berjalan jauh lebih lambat saat antrean padat.
`repository_dispatch` dipicu dari luar sehingga tidak melewati antrean itu.

## Perintah

| Perintah | Fungsi |
|---|---|
| `/start` | Daftar, atau aktifkan kembali setelah `/stop` |
| `/preferensi` | Lihat kriteria sekarang |
| `/preferensi kata kunci: backend, data analyst` | Tambah kata kunci |
| `/preferensi lokasi: Jakarta, Bandung` | Tambah lokasi |
| `/preferensi tipe: full-time, magang` | Tambah tipe kerja |
| `/preferensi sumber: remotive` | Batasi ke sumber tertentu |
| `/preferensi hapus kata kunci: backend` | Buang satu nilai |
| `/preferensi reset` | Kosongkan semua |
| `/cv` | Instruksi unggah CV; kirim berkas PDF/DOCX sebagai **dokumen** |
| `/konfirmasi semua` atau `/konfirmasi python, sql` | Simpan skill dari CV |
| `/skill` | Lihat skill terkonfirmasi |
| `/skill hapus python` | Hapus satu skill |
| `/tautkan email password` | Tautkan chat ke akun web |
| `/stop` | Hentikan notifikasi (preferensi tetap disimpan) |
| `/bantuan` | Daftar perintah |

Kriteria yang **kosong berarti tidak menyaring**. Pelanggan baru langsung
menerima notifikasi sebelum mengatur apa pun.

## Setup

### 1. Buat bot

Buka [@BotFather](https://t.me/BotFather) → `/newbot` → simpan tokennya
(berbentuk `123456789:AA...`).

### 2. Migrasi database

```powershell
python -m db migrate
```

Membuat empat tabel: `telegram_subscribers`, `telegram_preferences`,
`telegram_sent`, `telegram_cv_candidates`.

### 3. Isi environment

| Variabel | Di mana |
|---|---|
| `TELEGRAM_BOT_TOKEN` | `.env` lokal, dan **Environment** Render |
| `TELEGRAM_WEBHOOK_SECRET` | sama; string acak bebas |
| `TELEGRAM_DAILY_LIMIT` | opsional, bawaan 10 |

`TELEGRAM_BOT_TOKEN` kosong berarti fitur bot mati seluruhnya: blueprint tidak
didaftarkan dan `/telegram/webhook` menjawab 404.

### 4. Daftarkan webhook

Setelah deploy punya URL publik:

```powershell
python -m telegram_bot webhook set --url https://<app>.onrender.com/telegram/webhook
```

Cek statusnya kapan saja:

```powershell
python -m telegram_bot webhook info
```

`info` menampilkan `pending_update_count` — bila angkanya terus bertambah,
webhook belum berhasil dijangkau.

### 5. Secrets GitHub

Di **Settings → Secrets and variables → Actions**:

| Secret | Isi |
|---|---|
| `SUPABASE_URL`, `SUPABASE_KEY` | sudah ada dari workflow scraping |
| `TELEGRAM_BOT_TOKEN` | token BotFather |

### 6. Jadwalkan cron-job.org

| Field | Nilai |
|---|---|
| URL | `https://api.github.com/repos/<user>/<repo>/dispatches` |
| Method | `POST` |
| Header | `Authorization: Bearer <PAT>` |
| Header | `Accept: application/vnd.github+json` |
| Body | `{"event_type":"telegram-notify"}` |
| Jadwal | custom, `30 15 * * *` (22:30 WIB) |

PAT butuh scope `repo` (classic) atau **Contents: Read and write**
(fine-grained). Simpan **hanya** di cron-job.org.

Workflow juga punya jadwal cadangan `30 15 * * *` (22:30 WIB) untuk kalau
dispatch gagal. Notifikasi idempoten — tabel `telegram_sent` mencegah lowongan
yang sama terkirim dua kali, jadi cadangan ini aman.

## Pengujian manual

```powershell
python -m telegram_bot notify --days 2   # kirim notifikasi sungguhan
```

`--days 2` memberi kelonggaran bila scraping hari ini telat.

## Aturan yang dipegang

- Berkas dan teks CV **tidak disimpan**; jalur ekstraksinya sama dengan web
  (`app/cv/service`), termasuk penghapusan berkas sementara di `finally`.
- Yang dikirim hanya lowongan yang **belum pernah** dikirim ke chat itu
  (`telegram_sent`).
- Kata kunci dicocokkan per kata, bukan per frasa: "data analyst" menemukan
  "Analyst, Data".
- Lowongan tanpa lokasi atau tipe kerja **tidak** digugurkan — datanya kosong,
  bukan tidak cocok.
- Webhook wajib membawa header rahasia; tanpa itu 403.
