"""PostgreSQL storage: an append-only event log with a unique dedupe key (spec ING-1, ING-2, ING-6)."""
from psycopg import connect, sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app import core

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    dedupe_key  TEXT NOT NULL UNIQUE,
    type        TEXT NOT NULL,
    payload     JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS conflicts (
    id          BIGSERIAL PRIMARY KEY,
    dedupe_key  TEXT NOT NULL,
    payload     JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def open_pool(url: str) -> ConnectionPool:
    pool = ConnectionPool(url, min_size=1, max_size=10, open=True, kwargs={"autocommit": False})
    with pool.connection() as conn:
        conn.execute(SCHEMA)
    return pool


def ensure_database(url: str) -> None:
    """Create the database named in `url` if missing (used for the separate test database)."""
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    info = conninfo_to_dict(url)
    name = info["dbname"]
    admin = make_conninfo(url, dbname="postgres")
    with connect(admin, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def reset(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        conn.execute("TRUNCATE events, conflicts RESTART IDENTITY")


def insert_event(pool: ConnectionPool, ev: dict) -> str:
    """Returns 'stored', 'duplicate' or 'conflict'. The first stored copy always wins."""
    key = core.dedupe_key(ev)
    with pool.connection() as conn, conn.transaction():
        row = conn.execute(
            "INSERT INTO events (dedupe_key, type, payload) VALUES (%s, %s, %s) "
            "ON CONFLICT (dedupe_key) DO NOTHING RETURNING id", (key, ev["type"], Jsonb(ev))).fetchone()
        if row:
            return "stored"
        stored = conn.execute("SELECT payload FROM events WHERE dedupe_key = %s", (key,)).fetchone()[0]
        if core.canonical(stored) == core.canonical(ev):
            return "duplicate"
        conn.execute("INSERT INTO conflicts (dedupe_key, payload) VALUES (%s, %s)", (key, Jsonb(ev)))
        return "conflict"


def load_events(pool: ConnectionPool) -> list:
    with pool.connection() as conn:
        return [r[0] for r in conn.execute("SELECT payload FROM events ORDER BY id")]


def load_conflicts(pool: ConnectionPool) -> list:
    with pool.connection() as conn:
        return [{"dedupe_key": k, "payload": p} for k, p in
                conn.execute("SELECT dedupe_key, payload FROM conflicts ORDER BY id")]


def ping(pool: ConnectionPool) -> bool:
    with pool.connection() as conn:
        return conn.execute("SELECT 1").fetchone()[0] == 1
