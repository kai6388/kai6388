from db.database import get_db


# ── watches CRUD ──

async def create_watch(name: str, cinema_chain: str | None, theater_code: str | None,
                       theater_name: str | None, screen_type: str | None,
                       movie_title: str | None) -> int:
    db = await get_db()
    try:
        cursor = await db.execute(
            "INSERT INTO watches (name, cinema_chain, theater_code, theater_name, screen_type, movie_title) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (name, cinema_chain, theater_code, theater_name, screen_type, movie_title),
        )
        await db.commit()
        return cursor.lastrowid
    finally:
        await db.close()


async def get_all_watches() -> list[dict]:
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM watches ORDER BY id")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        await db.close()


async def get_active_watches() -> list[dict]:
    db = await get_db()
    try:
        cursor = await db.execute("SELECT * FROM watches WHERE is_active = 1 ORDER BY id")
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        await db.close()


async def toggle_watch(watch_id: int) -> bool | None:
    db = await get_db()
    try:
        cursor = await db.execute("SELECT is_active FROM watches WHERE id = ?", (watch_id,))
        row = await cursor.fetchone()
        if not row:
            return None
        new_state = not row["is_active"]
        await db.execute("UPDATE watches SET is_active = ? WHERE id = ?", (new_state, watch_id))
        await db.commit()
        return new_state
    finally:
        await db.close()


async def delete_watch(watch_id: int) -> bool:
    db = await get_db()
    try:
        cursor = await db.execute("DELETE FROM watches WHERE id = ?", (watch_id,))
        await db.commit()
        return cursor.rowcount > 0
    finally:
        await db.close()


# ── theaters_cache CRUD ──

async def upsert_theaters(theaters: list[dict]):
    db = await get_db()
    try:
        await db.executemany(
            "INSERT INTO theaters_cache (cinema_chain, theater_code, theater_name, region, updated_at) "
            "VALUES (:cinema_chain, :theater_code, :theater_name, :region, CURRENT_TIMESTAMP) "
            "ON CONFLICT(cinema_chain, theater_code) DO UPDATE SET "
            "theater_name=excluded.theater_name, region=excluded.region, updated_at=CURRENT_TIMESTAMP",
            theaters,
        )
        await db.commit()
    finally:
        await db.close()


async def get_theaters(cinema_chain: str) -> list[dict]:
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM theaters_cache WHERE cinema_chain = ? ORDER BY region, theater_name",
            (cinema_chain,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        await db.close()


async def get_theaters_cache_age(cinema_chain: str) -> float | None:
    """캐시 최신 갱신 후 경과 시간(초) 반환. 캐시 없으면 None."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT MIN((julianday('now') - julianday(updated_at)) * 86400) as age_seconds "
            "FROM theaters_cache WHERE cinema_chain = ?",
            (cinema_chain,),
        )
        row = await cursor.fetchone()
        return row["age_seconds"] if row and row["age_seconds"] is not None else None
    finally:
        await db.close()


# ── notified CRUD ──

async def is_notified(schedule_hash: str) -> bool:
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT 1 FROM notified WHERE schedule_hash = ?", (schedule_hash,)
        )
        return await cursor.fetchone() is not None
    finally:
        await db.close()


async def mark_notified(watch_id: int, schedule_hash: str):
    db = await get_db()
    try:
        await db.execute(
            "INSERT OR IGNORE INTO notified (watch_id, schedule_hash) VALUES (?, ?)",
            (watch_id, schedule_hash),
        )
        await db.commit()
    finally:
        await db.close()


async def cleanup_old_notifications(days: int = 30):
    """오래된 알림 기록 정리."""
    db = await get_db()
    try:
        await db.execute(
            "DELETE FROM notified WHERE notified_at < datetime('now', ?)",
            (f"-{days} days",),
        )
        await db.commit()
    finally:
        await db.close()
