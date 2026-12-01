-- Bot Telegram (PRD Telegram): pelanggan, preferensi, dan riwayat kirim.
-- Idempoten: dapat dijalankan ulang tanpa error.
--
-- Kenapa `chat_id` jadi kunci utama: bot tidak punya konsep akun lain. Satu
-- chat Telegram = satu pelanggan, dan Telegram menjamin `chat_id` unik.
--
-- `user_id` sengaja NULL-able: pengguna boleh memakai bot tanpa punya akun web.
-- Kalau ia menautkan akun (`/tautkan email password`), `user_id` terisi dan
-- skill CV-nya ikut dipakai mencocokkan.

create table if not exists telegram_subscribers (
  chat_id bigint primary key,
  user_id bigint references users(id) on delete set null,
  username text,
  display_name text,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Satu baris per pelanggan. Disimpan terpisah dari pelanggan supaya
-- `/berhenti` tidak menghapus preferensi yang sudah disusun pengguna.
create table if not exists telegram_preferences (
  chat_id bigint primary key
    references telegram_subscribers(chat_id) on delete cascade,
  keywords text[] not null default '{}',
  locations text[] not null default '{}',
  employment_types text[] not null default '{}',
  sources text[] not null default '{}',
  updated_at timestamptz not null default now()
);

-- Penanda anti-duplikat. Tanpa tabel ini, setiap eksekusi notifikasi akan
-- mengirim ulang lowongan yang sama — dan itu bug pertama yang terlihat.
create table if not exists telegram_sent (
  chat_id bigint not null
    references telegram_subscribers(chat_id) on delete cascade,
  job_id bigint not null references jobs(id) on delete cascade,
  sent_at timestamptz not null default now(),
  primary key (chat_id, job_id)
);

-- Kandidat skill dari CV yang menunggu dikonfirmasi pengguna lewat Telegram.
-- Disimpan di database, bukan di memori, karena webhook dan balasan tombol
-- datang sebagai dua permintaan HTTP terpisah.
create table if not exists telegram_cv_candidates (
  chat_id bigint not null
    references telegram_subscribers(chat_id) on delete cascade,
  skill text not null,
  created_at timestamptz not null default now(),
  primary key (chat_id, skill)
);

create index if not exists telegram_sent_sent_at_idx
  on telegram_sent (sent_at desc);
create index if not exists telegram_subscribers_active_idx
  on telegram_subscribers (is_active);
create index if not exists jobs_scraped_at_idx
  on jobs (scraped_at desc);

-- Grant eksplisit. `alter default privileges` di 002 seharusnya sudah mencakup
-- tabel baru, tetapi grant ini ditulis ulang di sini supaya berkas migrasi ini
-- tetap mandiri: menjalankannya pada database yang dibuat tanpa 002 tidak
-- menghasilkan tabel yang tidak dapat diakses PostgREST.
grant select, insert, update, delete
  on telegram_subscribers, telegram_preferences, telegram_sent,
     telegram_cv_candidates
  to anon, authenticated;
