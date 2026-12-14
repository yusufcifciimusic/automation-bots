import sqlite3
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent / "seen_topics.db"


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def init_db(db_path: Path = DB_PATH) -> None:
    """Create the seen_topics table if it does not exist."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_topics (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                niche TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def is_seen(topic_id: str, db_path: Path = DB_PATH) -> bool:
    """Return True if topic_id has already been recorded."""
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("SELECT 1 FROM seen_topics WHERE id = ?", (topic_id,))
        return cur.fetchone() is not None


def mark_seen(
    topic_id: str,
    source: str,
    niche: str,
    title: str,
    url: str,
    db_path: Path = DB_PATH,
) -> None:
    """Record a topic as seen so it is not sent again."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO seen_topics (id, source, niche, title, url) VALUES (?, ?, ?, ?, ?)",
            (topic_id, source, niche, title, url),
        )
        conn.commit()


def count_seen(db_path: Path = DB_PATH) -> int:
    """Return total number of recorded topics."""
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("SELECT COUNT(*) FROM seen_topics")
        row: Optional[tuple] = cur.fetchone()
        return row[0] if row else 0
