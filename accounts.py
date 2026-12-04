"""Local account and session storage for the authenticated dashboard."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager


class Accounts:
    lifetime = 8 * 60 * 60
    placeholder = "?"
    failure_id = "rowid"
    duplicate_error = sqlite3.IntegrityError

    def execute(self, db, sql, values=()):
        return db.execute(sql.replace("?", self.placeholder), values)

    def reserve_attempt(self, db, now):
        return db.execute("INSERT INTO failures VALUES (?)", (now,)).lastrowid

    def lock_attempts(self, db):
        db.execute("BEGIN IMMEDIATE")

    def __init__(self, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = folder / "accounts.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    name TEXT PRIMARY KEY, salt BLOB NOT NULL, password BLOB NOT NULL, role TEXT NOT NULL,
                    temporary INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE,
                    expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS failures (at INTEGER NOT NULL);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def hash_password(password, salt):
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)

    @staticmethod
    def validate_password(password):
        if not isinstance(password, str) or not 14 <= len(password) <= 128:
            raise ValueError("Use a password with 14 to 128 characters.")

    def add(self, name, password, *, admin=False):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", name):
            raise ValueError("Use 3 to 40 lowercase letters, numbers, dots, underscores, or hyphens.")
        self.validate_password(password)
        salt = secrets.token_bytes(16)
        password_hash = self.hash_password(password, salt)
        try:
            with self.db() as db:
                self.execute(db, "INSERT INTO users VALUES (?, ?, ?, ?, 1)",
                           (name, salt, password_hash, "admin" if admin else "member"))
        except self.duplicate_error as error:
            raise ValueError("That username already exists.") from error

    def authenticate(self, name, password):
        if not isinstance(name, str) or not isinstance(password, str) or len(password) > 128:
            return None
        now = int(time.time())
        # Reserve a login attempt before hashing, including concurrent requests.
        with self.db() as db:
            self.lock_attempts(db)
            self.execute(db, "DELETE FROM failures WHERE at < ?", (now - 300,))
            if self.execute(db, "SELECT count(*) AS count FROM failures").fetchone()["count"] >= 12:
                raise ValueError("Too many unsuccessful sign-in attempts. Try again in five minutes.")
            attempt = self.reserve_attempt(db, now)
            row = self.execute(db, "SELECT salt, password FROM users WHERE name = ?", (name,)).fetchone()
        calculated = self.hash_password(password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(calculated, row["password"]):
            return None
        return self.issue(name, attempt)

    @staticmethod
    def token_hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def issue(self, name, attempt=None):
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            self.execute(db, "DELETE FROM sessions WHERE expires <= ?", (now,))
            self.execute(db, "INSERT INTO sessions VALUES (?, ?, ?)", (self.token_hash(token), name, now + self.lifetime))
            if attempt is not None:
                self.execute(db, f"DELETE FROM failures WHERE {self.failure_id} = ?", (attempt,))
        return token

    def session(self, token):
        if not token or len(token) > 128:
            return None
        with self.db() as db:
            row = self.execute(db, """SELECT users.name, users.role, users.temporary FROM users JOIN sessions
                ON users.name = sessions.name WHERE token = ? AND expires > ?""",
                (self.token_hash(token), int(time.time()))).fetchone()
        return dict(row) if row else None

    def logout(self, token):
        with self.db() as db:
            self.execute(db, "DELETE FROM sessions WHERE token = ?", (self.token_hash(token),))

    def change_password(self, name, current, password):
        self.validate_password(current)
        self.validate_password(password)
        if current == password:
            raise ValueError("Choose a new password.")
        with self.db() as db:
            row = self.execute(db, "SELECT salt, password FROM users WHERE name = ?", (name,)).fetchone()
            if not row or not hmac.compare_digest(self.hash_password(current, row["salt"]), row["password"]):
                raise ValueError("Current password is incorrect.")
            salt = secrets.token_bytes(16)
            self.execute(db, "UPDATE users SET salt = ?, password = ?, temporary = 0 WHERE name = ?",
                       (salt, self.hash_password(password, salt), name))
            self.execute(db, "DELETE FROM sessions WHERE name = ?", (name,))
        return self.issue(name)

    def list(self):
        with self.db() as db:
            return [dict(row) for row in self.execute(db, "SELECT name, role, temporary FROM users ORDER BY name")]

    def remove_member(self, name):
        with self.db() as db:
            if not self.execute(db, "DELETE FROM users WHERE name = ? AND role = 'member'", (name,)).rowcount:
                raise ValueError("No member account matches that username.")
