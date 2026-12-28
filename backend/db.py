"""Small DB adapter shared by PostgreSQL (AWS) and SQLite (local demo)."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
 password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'member'
 CHECK(role IN ('member','admin')), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limits (
 bucket TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
 volunteer_id TEXT REFERENCES users(id), title TEXT NOT NULL, category TEXT NOT NULL,
 area TEXT NOT NULL, description TEXT NOT NULL, priority TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('PENDING','OPEN','CLAIMED','COMPLETED','REJECTED','CANCELLED')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id),
 sender_id TEXT NOT NULL REFERENCES users(id), body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
 id TEXT PRIMARY KEY, request_id TEXT NOT NULL REFERENCES requests(id),
 actor_id TEXT NOT NULL REFERENCES users(id), action TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_requests_status ON requests(status, created_at);
CREATE INDEX IF NOT EXISTS ix_requests_owner ON requests(owner_id);
CREATE INDEX IF NOT EXISTS ix_requests_volunteer ON requests(volunteer_id);
CREATE INDEX IF NOT EXISTS ix_messages_req ON messages(request_id, created_at);
CREATE INDEX IF NOT EXISTS ix_sessions_exp ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS ix_rate_exp ON rate_limits(expires_at);
"""

class DB:
    def __init__(self, conn, postgres):
        self.conn, self.postgres = conn, postgres

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s") if self.postgres else sql, params)

@contextmanager
def connect():
    postgres = bool(os.environ.get("DB_HOST"))
    if postgres:
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(
            host=os.environ["DB_HOST"], port=os.getenv("DB_PORT", "5432"),
            dbname=os.environ["DB_NAME"], user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"], connect_timeout=5,
            sslmode=os.getenv("DB_SSLMODE", "verify-full"),
            sslrootcert=os.getenv("DB_SSLROOTCERT", "/etc/pki/rds/global-bundle.pem"),
            row_factory=dict_row,
        )
    else:
        path = Path(os.getenv("SQLITE_PATH", "local-data/civicbridge.db"))
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
    try:
        yield DB(conn, postgres)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with connect() as db:
        if db.postgres:
            db.execute("SELECT pg_advisory_xact_lock(2438891)")
        else:
            db.execute("PRAGMA journal_mode=WAL")
        for statement in SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
