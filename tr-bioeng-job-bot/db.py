from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).parent / "seen_tr_bio_jobs.db"


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    return sqlite3.connect(db_path)


def init_db(db_path: Path = DB_PATH) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS seen_tr_bio_jobs (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def is_seen(job_id: str, db_path: Path = DB_PATH) -> bool:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_tr_bio_jobs WHERE id = ? LIMIT 1", (job_id,)
        ).fetchone()
        return row is not None


def mark_seen(
    job_id: str,
    source: str,
    title: str,
    url: str,
    db_path: Path = DB_PATH,
) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO seen_tr_bio_jobs (id, source, title, url) VALUES (?, ?, ?, ?)",
            (job_id, source, title, url),
        )
        conn.commit()


def count_seen(db_path: Path = DB_PATH) -> int:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) FROM seen_tr_bio_jobs").fetchone()
        return int(row[0]) if row else 0
