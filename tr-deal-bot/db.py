from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).parent / "seen_deals.db"


def _connect() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_deals (
                id TEXT PRIMARY KEY,
                fingerprint TEXT,
                source TEXT,
                category TEXT,
                title TEXT,
                url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_seen_deals_fp ON seen_deals(fingerprint)"
        )
        conn.commit()


def is_seen(deal_id: str, fingerprint: str = "") -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_deals WHERE id = ? LIMIT 1", (deal_id,)
        ).fetchone()
        if row is not None:
            return True
        if fingerprint and len(fingerprint) >= 12:
            fp_row = conn.execute(
                """
                SELECT 1 FROM seen_deals
                WHERE fingerprint = ?
                  AND created_at >= datetime('now', '-3 days')
                LIMIT 1
                """,
                (fingerprint,),
            ).fetchone()
            return fp_row is not None
        return False


def mark_seen(
    deal_id: str,
    fingerprint: str,
    source: str,
    category: str,
    title: str,
    url: str,
) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO seen_deals (id, fingerprint, source, category, title, url)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (deal_id, fingerprint, source, category, title, url),
        )
        conn.commit()


def count_seen() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) FROM seen_deals").fetchone()
        return int(row[0]) if row else 0
