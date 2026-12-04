"""Persistent Neon storage for the hosted dashboard. Local mode keeps its files."""
from contextlib import contextmanager
from threading import local

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from accounts import Accounts
from dashboard import Dashboard

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS dashboard_state (
           id integer PRIMARY KEY CHECK (id = 1), data jsonb NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS users (
           name text PRIMARY KEY, salt bytea NOT NULL, password bytea NOT NULL,
           role text NOT NULL CHECK (role IN ('admin', 'member')), temporary integer NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS sessions (
           token text PRIMARY KEY, name text NOT NULL REFERENCES users(name) ON DELETE CASCADE,
           expires bigint NOT NULL
       )""",
    """CREATE TABLE IF NOT EXISTS failures (
           id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at bigint NOT NULL
       )""",
)


def connect(dsn):
    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, sslmode="require")


def initialize(dsn):
    with connect(dsn) as db:
        db.execute("SELECT pg_advisory_xact_lock(63481201)")
        for statement in SCHEMA:
            db.execute(statement)


class StateLock:
    def __init__(self, dsn):
        self.dsn = dsn
        self.current = local()

    def __enter__(self):
        db = connect(self.dsn)
        try:
            db.execute("SELECT pg_advisory_xact_lock(63481202)")
        except BaseException:
            db.close()
            raise
        self.current.db = db

    def __exit__(self, kind, value, traceback):
        db = self.current.db
        del self.current.db
        try:
            if kind is None:
                db.commit()
            else:
                db.rollback()
        finally:
            db.close()


class HostedDashboard(Dashboard):
    def __init__(self, directory, dsn):
        super().__init__(directory)
        self.dsn = dsn
        self.write_lock = StateLock(dsn)
        with connect(dsn) as db:
            if not db.execute("SELECT 1 FROM dashboard_state WHERE id = 1").fetchone():
                raise RuntimeError("Migrate the dashboard state before starting the hosted app.")

    @contextmanager
    def db(self):
        db = getattr(self.write_lock.current, "db", None)
        if db is not None:
            yield db
        else:
            with connect(self.dsn) as connection:
                yield connection

    def load(self):
        with self.db() as db:
            return db.execute("SELECT data FROM dashboard_state WHERE id = 1").fetchone()["data"]

    def save(self, state):
        with self.db() as db:
            db.execute("UPDATE dashboard_state SET data = %s WHERE id = 1", (Jsonb(state),))


class HostedAccounts(Accounts):
    def __init__(self, dsn):
        self.dsn = dsn

    @contextmanager
    def db(self):
        with connect(self.dsn) as db:
            yield db

    placeholder = "%s"
    failure_id = "id"
    duplicate_error = psycopg.errors.UniqueViolation

    def reserve_attempt(self, db, now):
        return db.execute("INSERT INTO failures (at) VALUES (%s) RETURNING id", (now,)).fetchone()["id"]

    def lock_attempts(self, db):
        db.execute("SELECT pg_advisory_xact_lock(63481203)")
