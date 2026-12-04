"""Copy dashboard state and account verifiers to an empty Neon database."""
import argparse
import getpass
import json
import os
import sqlite3
from pathlib import Path

from psycopg.types.json import Jsonb
from postgres_store import connect, initialize


def migrate(state_dir, dsn):
    state = json.loads((state_dir / "state.json").read_text())
    if not isinstance(state.get("fills"), list) or not isinstance(state.get("uploads"), dict):
        raise ValueError("The source is missing dashboard state.")
    source = (state_dir / "accounts.sqlite3").resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(source, uri=True) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("The source accounts database failed integrity check.")
        users = db.execute("SELECT name, salt, password, role, temporary FROM users ORDER BY name").fetchall()
    if sum(user[3] == "admin" for user in users) != 1:
        raise ValueError("Expected one administrator in the source.")
    initialize(dsn)
    with connect(dsn) as db:
        db.execute("SELECT pg_advisory_xact_lock(63481202)")
        current = db.execute("SELECT data FROM dashboard_state WHERE id = 1").fetchone()
        existing = db.execute("SELECT name, salt, password, role, temporary FROM users ORDER BY name").fetchall()
        if current or existing:
            if not current or current["data"] != state or [tuple(row.values()) for row in existing] != users:
                raise ValueError("Destination has different data. Use a new empty Neon database.")
        else:
            db.execute("INSERT INTO dashboard_state VALUES (1, %s)", (Jsonb(state),))
            with db.cursor() as cursor:
                cursor.executemany("INSERT INTO users VALUES (%s, %s, %s, %s, %s)", users)
        saved = db.execute("SELECT data FROM dashboard_state WHERE id = 1").fetchone()["data"]
        saved_users = db.execute("SELECT name, salt, password, role, temporary FROM users ORDER BY name").fetchall()
        if saved != state or [tuple(row.values()) for row in saved_users] != users:
            raise RuntimeError("Migration round-trip did not match the source.")
    print("Verified transfers:", len(state["uploads"]), "daily uploads,", len(state["fills"]),
          "ledger fills,", len(state.get("backfill_bars", {})), "backfilled ETFs,", len(users), "accounts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=Path(__file__).resolve().parent / ".dashboard-data")
    args = parser.parse_args()
    migrate(args.state_dir, os.environ.get("DATABASE_URL") or getpass.getpass("Neon connection string: "))
