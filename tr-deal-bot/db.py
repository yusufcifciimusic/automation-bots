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
                image_url TEXT,
                price_text TEXT,
                prev_price_text TEXT,
                discount_pct INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        existing_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(seen_deals)").fetchall()
        }
        for col, col_type in [
            ("image_url", "TEXT"),
            ("price_text", "TEXT"),
            ("prev_price_text", "TEXT"),
            ("discount_pct", "INTEGER DEFAULT 0"),
        ]:
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE seen_deals ADD COLUMN {col} {col_type}")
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
    image_url: str = "",
    price_text: str = "",
    prev_price_text: str = "",
    discount_pct: int = 0,
) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO seen_deals (
                id, fingerprint, source, category, title, url,
                image_url, price_text, prev_price_text, discount_pct
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                deal_id,
                fingerprint,
                source,
                category,
                title,
                url,
                image_url,
                price_text,
                prev_price_text,
                discount_pct,
            ),
        )
        conn.commit()


def count_seen() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) FROM seen_deals").fetchone()
        return int(row[0]) if row else 0
