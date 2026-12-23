"""Opt-in desktop transcript. Each thread owns its short-lived connection."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

from memory import memory_manager as facts


@contextmanager
def database():
    path = facts.MEMORY_PATH.with_name("history.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path,timeout=.35)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, body TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, enabled INTEGER)")
            yield db
    finally:
        db.close()


def enable(value):
    with database() as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('history', ?)", (bool(value),))


def enabled():
    with database() as db:
        return bool(db.execute("SELECT 1 FROM settings WHERE name='history' AND enabled=1").fetchone())


def append(role, text):
    if role not in ('user', 'assistant') or not text.strip():
        return
    with database() as db:
        cursor = db.execute("""INSERT INTO turns(role,body) SELECT ?,? FROM settings
                               WHERE name='history' AND enabled=1""", (role, text))
        return cursor.lastrowid if cursor.rowcount else None


def summary_turns(ids):
    if not ids:
        return []
    with database() as db:
        placeholders = ",".join("?" for _ in ids)
        rows = db.execute(f"SELECT role, body FROM turns WHERE id IN ({placeholders}) "
                          "AND EXISTS (SELECT 1 FROM settings WHERE name='history' AND enabled=1) ORDER BY id", ids)
        return [f"{r['role']}: {r['body']}" for r in rows]


def search(query='', limit=500):
    with database() as db:
        if not query:
            return [dict(r) for r in db.execute("SELECT * FROM turns ORDER BY id DESC LIMIT ?",(limit,))]
        db.create_function("fold", 1, str.casefold)
        return [dict(r) for r in db.execute(
            "SELECT * FROM turns WHERE instr(fold(body),?) ORDER BY id DESC LIMIT ?",
            (query.casefold(), limit))]


def delete(turn_id):
    with database() as db:
        db.execute("DELETE FROM turns WHERE id=?", (turn_id,))


def export(path, tasks, schedules=None):
    target = Path(path)
    if target.resolve() in (facts.MEMORY_PATH.resolve(), facts.MEMORY_PATH.with_name('history.db').resolve()):
        raise ValueError("Select a separate export file.")
    data = dict(memory=facts.load_memory(), conversations=search(limit=-1), tasks=tasks, schedules=schedules or [])
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
