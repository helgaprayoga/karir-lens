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
| `/cari backend` | Cari lowongan sekarang, tanpa menunggu jadwal |
| `/cari data analyst jakarta` | Pencarian dengan beberapa kata |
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

### Preferensi vs skill

Dua sumber istilah, satu dimensi penyaringan:

| | Preferensi | Skill |
|---|---|---|
| Sumber | diketik pengguna | dibaca dari CV |
| Tabel | `telegram_preferences` | `user_skills` |
| Butuh akun web | tidak | ya |

Aturan penyaringan notifikasi harian:

```
Istilah (kata kunci ∪ skill)  →  OR, salah satu cocok sudah lolos
Lokasi                        →  AND
Tipe kerja                    →  AND
Sumber                        →  AND
```

**Kata kunci dan skill digabung, bukan dipisah.** Keduanya menjawab pertanyaan
yang sama — "istilah apa yang saya cari" — dan hanya berbeda asalnya. Memakai
AND akan memberi nol hasil untuk pengguna yang skill-nya tidak persis sama
dengan kata kuncinya.

Pengguna tanpa kata kunci dan tanpa skill tidak disaring sama sekali: ia
menerima semua lowongan baru. Ini disengaja, supaya pelanggan baru langsung
menerima sesuatu sebelum mengatur apa pun.

**Pencocokan ke judul dan perusahaan, bukan hanya kolom skill.** 31% lowongan
(301 dari 962 saat ditulis) tidak punya data skill sama sekali; mencocokkan
hanya ke kolom itu akan membuang sepertiga katalog. "Backend Engineer" tetap
cocok dengan istilah "backend" lewat judulnya.

### `/cari`

| Perintah | Arti |
|---|---|
| `/cari backend` | Pencarian manual. Kata itu yang menentukan; preferensi dan skill **tidak** diberlakukan. |
| `/cari` (tanpa kata) | **Pratinjau**: apa yang akan dikirim notifikasi hari ini, memakai preferensi + skill. |

Pratinjau berguna untuk memeriksa apakah kriteria sudah benar tanpa menunggu
jam kirim, dan tanpa menambah sintaks perintah baru.

### Menu perintah

Menu yang muncul saat pengguna mengetik `/` di Telegram dikelola lewat
`setMyCommands`, bukan dari webhook:

```powershell
python -m telegram_bot menu set    # daftarkan menu
python -m telegram_bot menu info   # lihat yang terdaftar
```

**Satu daftar untuk tiga tempat.** `messages.PERINTAH` adalah sumber tunggal
untuk teks `/start`, teks `/bantuan`, dan menu Telegram. Sebelumnya ketiganya
ditulis terpisah, dan `/cari` pernah ditambahkan ke dua tempat tetapi lupa di
yang ketiga — pengguna melihat menu dan `/bantuan` yang menyebut `/cari`,
tetapi `/start` tidak. Sekarang satu entri melayani ketiganya, dan ada tes yang
memastikan setiap perintah muncul di `/start` dan `/bantuan`.

Setiap entri punya dua kalimat: `singkat` untuk `/start` (satu baris, tanpa
contoh) dan `detail` untuk `/bantuan` (lengkap, beserta `contoh` pakai).

Telegram menolak **seluruh** panggilan bila satu entri tidak sah — nama harus
huruf kecil/angka/garis bawah, deskripsi ≤256 karakter. Ada tes yang menjaga
aturan ini.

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

Daftarkan menu perintah sekali setelah webhook terpasang:

```powershell
python -m telegram_bot menu set
```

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
# Kirim notifikasi sungguhan ke semua pelanggan aktif
python -m telegram_bot notify --jam 24

# Untuk menguji berulang kali — abaikan batas 10 per 24 jam
python -m telegram_bot notify --jam 24 --abaikan-batas --manual --chat-id <id>
```

| Opsi | Tanpa opsi ini |
|---|---|
| `--abaikan-batas` | Batas 10 per 24 jam memblokir eksekusi kedua |
| `--manual --chat-id` | Diam bila kosong, sehingga terlihat seperti bot rusak |

### Setiap eksekusi memakai jendela penuh

Notifikasi **selalu** menampilkan lowongan dari `--jam` jam terakhir, disaring
preferensi dan skill. Tidak ada jendela "sejak kiriman terakhir".

Itu keputusan yang disengaja. Sebelumnya jendelanya menyempit ke sejak kiriman
terakhir, dan akibatnya:

- **Header berbohong.** Pesan menulis "masuk dalam 24 jam terakhir" padahal
  isinya hanya lowongan sejak beberapa jam lalu.
- **Eksekusi kedua hampir selalu kosong.** Terukur: 63 lowongan dalam 24 jam
  menyusut jadi 3 setelah jendela, lalu 0 setelah disaring preferensi.
- **Terlihat seperti bot rusak**, padahal ada 60+ lowongan sehari.

Konsekuensi yang diterima: bila jadwalnya lebih dari sekali sehari, lowongan
yang sama bisa muncul lagi pada eksekusi berikutnya. Untuk jadwal sekali sehari
itu tidak terasa.

### Dasarnya `posted_at`, bukan `scraped_at`

`scraped_at` adalah **kapan KarirLens mengambil** baris itu; `posted_at` adalah
**kapan lowongan terbit** di sumbernya.

Pipeline berjalan dengan `--replace` dan mengambil ulang seluruh daftar, jadi
`scraped_at` semua baris di-refresh setiap hari. Memakai `scraped_at` membuat
lowongan berumur sebulan ikut terkirim sebagai "baru".

Terukur 1 Des 2026:

| Dasar | Jumlah |
|---|---|
| `scraped_at` < 6 jam | **269** |
| `posted_at` < 24 jam | **63** |

Angka **63** sama dengan yang tampil di katalog web, karena keduanya memakai
`posted_at`.

### Batas total per eksekusi

`limit` membatasi per pelanggan (10). `batas_total` (bawaan 150) membatasi
**satu eksekusi** lintas pelanggan: tanpa itu, 100 pelanggan berarti 1000 pesan
berturut-turut dan Telegram membalas 429 lalu memblokir bot untuk sementara.

Yang belum terlayani mendapatkannya pada eksekusi berikutnya, karena `sent_ids`
membuat pengiriman bersifat melanjutkan. Log mencatat
`Batas total ... tercapai` saat itu terjadi.

### Batas harian: 24 jam bergerak

Batas `TELEGRAM_DAILY_LIMIT` dihitung atas **24 jam terakhir**, bukan hari
kalender UTC. Dengan kalender, notifikasi 07:00 dan 07:05 yang melewati tengah
malam UTC dianggap dua hari berbeda, padahal pengguna merasa menerima 20 pesan
sehari.

**Konsekuensi saat menguji:** sekali menerima 10 notifikasi, eksekusi
berikutnya pada 24 jam yang sama **tidak mengirim apa pun** dan hanya mencatat
di log. Ini bukan kerusakan. Pakai `--abaikan-batas` saat menguji.

### Kenapa notifikasi bisa kosong

Scraping berjalan sekali sehari, sehingga lowongan masuk **berkelompok** —
terukur 269 lowongan dalam satu jam, lalu nol selama berjam-jam. Kalau
notifikasi dijadwalkan beberapa jam setelah scraping, jendelanya memang berisi.
Kalau dijadwalkan sebelum scraping hari itu selesai, isinya hanya sisa kemarin
— dan bisa kosong bila kemarin pun tidak ada yang baru.

Saat terjadwal, kosong berarti **diam** — itu perilaku yang benar untuk
notifikasi. Saat manual, pakai `--manual --chat-id <id>` supaya dapat pesan
penjelasan.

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
