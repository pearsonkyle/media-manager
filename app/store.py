"""The dashboard's own SQLite state."""
import json, sqlite3, threading, time
from .config import DATA

DB_PATH = DATA / "dashboard.db"
_local = threading.local()

SCHEMA = """
create table if not exists kv (k text primary key, v text, ts real);
create table if not exists show_map (key text primary key, tvmaze_id integer, name text, ts real);
create table if not exists intents (hash text primary key, kind text, category text, title text, year integer,
    show text, season integer, episode integer, tvmaze_id integer, tmdb_id integer, torrent_name text,
    magnet text, ts real);
create table if not exists items (hash text primary key, name text, category text, content_path text,
    save_path text, tags text, source text, state text, note text, plan text, finished_ts real,
    updated_ts real, filed_to text);
create table if not exists favorites (kind text, ref text, title text, year text, image text, data text,
    ts real, primary key (kind, ref));
create table if not exists actions (id integer primary key autoincrement, hash text, action text, src text,
    dst text, note text, ts real, undone integer default 0);
"""


def db():
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("pragma journal_mode=wal")
        c.executescript(SCHEMA)
        _local.c = c
    return c


def kv_get(k, default=None):
    r = db().execute("select v from kv where k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def kv_set(k, v):
    c = db()
    c.execute("insert or replace into kv values (?,?,?)", (k, json.dumps(v), time.time()))
    c.commit()
