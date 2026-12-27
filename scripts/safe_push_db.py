"""Conflict-free SQLite DB commit & push helper for GitHub Actions."""
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


def merge_sqlite(dst_path: Path, src_path: Path) -> int:
    """Union-merge all user tables from src_path into dst_path. Returns added row count."""
    if not dst_path.exists():
        shutil.copy2(src_path, dst_path)
        return 1

    added_total = 0
    con = sqlite3.connect(dst_path)
    try:
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        con.execute("ATTACH DATABASE ? AS run_db", (str(src_path),))
        for tbl in tables:
            dst_cols = {
                r[1]: r[2] or "TEXT"
                for r in con.execute(f"PRAGMA main.table_info({tbl})").fetchall()
            }
            src_cols = [
                (r[1], r[2] or "TEXT")
                for r in con.execute(f"PRAGMA run_db.table_info({tbl})").fetchall()
            ]
            for col_name, col_type in src_cols:
                if col_name not in dst_cols:
                    con.execute(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_type}")
                    dst_cols[col_name] = col_type

            common_cols = ", ".join(c for c, _ in src_cols if c in dst_cols)
            before = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            con.execute(f"INSERT OR IGNORE INTO {tbl} ({common_cols}) SELECT {common_cols} FROM run_db.{tbl}")
            after = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            added_total += max(0, after - before)
        con.commit()
        con.execute("DETACH DATABASE run_db")
    finally:
        con.close()
    return added_total


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python scripts/safe_push_db.py <db_rel_path> <commit_message>")
        sys.exit(2)

    db_rel = sys.argv[1]
    commit_msg = sys.argv[2]
    repo_root = Path(__file__).resolve().parent.parent
    db_file = repo_root / db_rel

    if not db_file.exists():
        print(f"[safe_push_db] {db_rel} bulunamadi, atlaniyor.")
        return

    # Quick check: did working tree DB change at all?
    diff_chk = subprocess.run(
        ["git", "-C", str(repo_root), "status", "--porcelain", "--", db_rel],
        capture_output=True,
        text=True,
    )
    if not diff_chk.stdout.strip():
        print(f"[safe_push_db] {db_rel} degismedi.")
        return

    subprocess.run(["git", "-C", str(repo_root), "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(
        ["git", "-C", str(repo_root), "config", "user.email", "github-actions[bot]@users.noreply.github.com"],
        check=True,
    )

    tmp_dir = Path(tempfile.mkdtemp())
    snapshot = tmp_dir / db_file.name
    shutil.copy2(db_file, snapshot)

    for attempt in range(1, 5):
        subprocess.run(["git", "-C", str(repo_root), "fetch", "origin", "main"], check=True)
        subprocess.run(["git", "-C", str(repo_root), "reset", "--hard", "origin/main"], check=True)
        added = merge_sqlite(db_file, snapshot)

        subprocess.run(["git", "-C", str(repo_root), "add", "--", db_rel], check=True)
        staged = subprocess.run(["git", "-C", str(repo_root), "diff", "--staged", "--quiet"])
        if staged.returncode == 0:
            print(f"[safe_push_db] Birlestirme sonrasi yeni satir yok (added={added}).")
            return

        subprocess.run(["git", "-C", str(repo_root), "commit", "-m", commit_msg], check=True)
        push_res = subprocess.run(["git", "-C", str(repo_root), "push", "origin", "main"])
        if push_res.returncode == 0:
            print(f"[safe_push_db] Basariyla pushlandi ({db_rel}, +{added} yeni kayit).")
            return
        print(f"[safe_push_db] Push yarisi (deneme {attempt}/4), tekrar birlestiriliyor...")
        time.sleep(attempt * 2)

    print(f"[safe_push_db] HATA: {db_rel} 4 denemede pushlanamadi.")
    sys.exit(1)


if __name__ == "__main__":
    main()
