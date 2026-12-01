"""Akses data tabel Telegram.

Modul ini hanya boleh menyentuh tabel ``telegram_*`` dan membacanya sendiri.
Untuk data milik modul lain (``jobs``, ``users``, ``user_skills``) ia memanggil
service modul tersebut, sesuai ARCHITECTURE §4 aturan 2.
"""

from __future__ import annotations

from datetime import datetime, timezone

from core import db as core_db

SUBSCRIBERS = "telegram_subscribers"
PREFERENCES = "telegram_preferences"
SENT = "telegram_sent"
CANDIDATES = "telegram_cv_candidates"


def _client():
    return core_db.get_db()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- pelanggan ------------------------------------------------------------


def upsert_subscriber(chat_id: int, username: str | None, display_name: str | None) -> dict:
    """Daftarkan chat_id atau perbarui identitasnya.

    ``/start`` boleh dipanggil berkali-kali; yang kedua tidak boleh mendaftarkan
    ulang atau mengaktifkan kembali orang yang sudah berhenti. Karena itu yang
    diperbarui hanya `username`/`display_name`, sedangkan `is_active` diset
    hanya pada pendaftaran pertama.
    """
    lama = find_subscriber(chat_id)
    if lama is not None:
        _client().table(SUBSCRIBERS).update(
            {"username": username, "display_name": display_name, "updated_at": _now()}
        ).eq("chat_id", chat_id).execute()
        return lama

    baris = {
        "chat_id": chat_id,
        "username": username,
        "display_name": display_name,
        "is_active": True,
    }
    hasil = _client().table(SUBSCRIBERS).insert(baris).execute()
    data = hasil.data or []
    return data[0] if data else baris


def find_subscriber(chat_id: int) -> dict | None:
    baris = (
        _client()
        .table(SUBSCRIBERS)
        .select("*")
        .eq("chat_id", chat_id)
        .limit(1)
        .execute()
        .data
        or []
    )
    return baris[0] if baris else None


def set_active(chat_id: int, aktif: bool) -> None:
    _client().table(SUBSCRIBERS).update(
        {"is_active": aktif, "updated_at": _now()}
    ).eq("chat_id", chat_id).execute()


def link_user(chat_id: int, user_id: int) -> None:
    _client().table(SUBSCRIBERS).update(
        {"user_id": user_id, "updated_at": _now()}
    ).eq("chat_id", chat_id).execute()


def active_subscribers() -> list[dict]:
    """Semua pelanggan aktif, beserta preferensinya.

    Preferensi diambil dalam satu query terpisah lalu digabung di memori:
    PostgREST tidak mendukung join bersarang yang mudah dibaca di sini, dan
    jumlah pelanggan untuk proyek ini kecil.
    """
    langganan = (
        _client().table(SUBSCRIBERS).select("*").eq("is_active", True).execute().data
        or []
    )
    if not langganan:
        return []

    semua = _client().table(PREFERENCES).select("*").execute().data or []
    peta = {row["chat_id"]: row for row in semua}

    return [{**row, "preferences": peta.get(row["chat_id"])} for row in langganan]


# --- preferensi -----------------------------------------------------------


def save_preferences(chat_id: int, **bidang) -> dict:
    """Simpan preferensi; bidang yang tidak dikirim dibiarkan apa adanya."""
    sah = {
        kunci: list(nilai)
        for kunci, nilai in bidang.items()
        if kunci in {"keywords", "locations", "employment_types", "sources"}
    }
    sah["updated_at"] = _now()

    lama = find_preferences(chat_id)
    if lama is None:
        hasil = (
            _client()
            .table(PREFERENCES)
            .insert({"chat_id": chat_id, **sah})
            .execute()
        )
        data = hasil.data or []
        return data[0] if data else {"chat_id": chat_id, **sah}

    _client().table(PREFERENCES).update(sah).eq("chat_id", chat_id).execute()
    return {**lama, **sah}


def find_preferences(chat_id: int) -> dict | None:
    baris = (
        _client()
        .table(PREFERENCES)
        .select("*")
        .eq("chat_id", chat_id)
        .limit(1)
        .execute()
        .data
        or []
    )
    return baris[0] if baris else None


# --- riwayat kirim --------------------------------------------------------


def sent_job_ids(chat_id: int) -> set[int]:
    """Lowongan yang sudah pernah dikirim ke chat ini.

    Tanpa ini, setiap eksekusi notifikasi mengirim ulang lowongan yang sama.
    """
    baris = (
        _client().table(SENT).select("job_id").eq("chat_id", chat_id).execute().data
        or []
    )
    return {row["job_id"] for row in baris if row.get("job_id") is not None}


def terakhir_kirim(chat_id: int) -> str | None:
    """Waktu kirim terakhir ke chat ini, atau ``None`` bila belum pernah.

    Dipakai sebagai **awal jendela** notifikasi berikutnya: lowongan yang
    masuk setelah waktu ini yang dikirim. Dengan begitu jadwal yang diubah-ubah
    (07:00, 21:00, kapan saja) tetap mengirim rentang yang bersambung, bukan
    hanya potongan hari kalender.
    """
    baris = (
        _client()
        .table(SENT)
        .select("sent_at")
        .eq("chat_id", chat_id)
        .order("sent_at", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    return baris[0].get("sent_at") if baris else None


def count_sent_today(chat_id: int) -> int:
    """Jumlah pesan yang sudah dikirim ke chat ini **24 jam terakhir**.

    Batas harian di PDF adalah "maksimal sepuluh lowongan per hari". Yang
    dihitung adalah 24 jam bergerak, bukan hari kalender UTC: dengan kalender,
    notifikasi pukul 07:00 dan 07:05 pada hari yang sama dianggap dua hari
    berbeda bila melewati tengah malam UTC, sedangkan pengguna tetap merasa
    menerima 20 pesan dalam sehari.

    Konsekuensi yang disengaja: menguji berkali-kali dalam satu hari akan
    menghabiskan jatah. Untuk pengujian, jalankan worker dengan ``--abaikan-batas``.
    """
    from datetime import datetime, timedelta, timezone

    batas = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    baris = (
        _client()
        .table(SENT)
        .select("job_id")
        .eq("chat_id", chat_id)
        .gte("sent_at", batas)
        .execute()
        .data
        or []
    )
    return len(baris)


def mark_sent(chat_id: int, job_ids: list[int]) -> None:
    if not job_ids:
        return
    baris = [{"chat_id": chat_id, "job_id": job_id} for job_id in job_ids]
    _client().table(SENT).insert(baris).execute()


# --- kandidat skill CV ----------------------------------------------------


def replace_candidates(chat_id: int, skills: list[str]) -> None:
    """Ganti seluruh kandidat untuk satu chat.

    Unggahan CV baru menggantikan yang lama: menyisakan kandidat lama membuat
    pengguna melihat skill dari CV yang sudah tidak dipakainya.
    """
    _client().table(CANDIDATES).delete().eq("chat_id", chat_id).execute()
    if not skills:
        return
    _client().table(CANDIDATES).insert(
        [{"chat_id": chat_id, "skill": skill} for skill in skills]
    ).execute()


def find_candidates(chat_id: int) -> list[str]:
    baris = (
        _client().table(CANDIDATES).select("skill").eq("chat_id", chat_id).execute().data
        or []
    )
    return sorted(row["skill"] for row in baris if row.get("skill"))


def remove_candidate(chat_id: int, skill: str) -> None:
    _client().table(CANDIDATES).delete().eq("chat_id", chat_id).eq("skill", skill).execute()
