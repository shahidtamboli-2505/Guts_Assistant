"""Local conversation journal and a two-arm contextual bandit for delivery style."""
from contextlib import contextmanager
import datetime
import json
import random
import sqlite3

STYLES = {
    "direct": "Answer directly in plain language. Keep it short unless asked for depth.",
    "example": "Give the answer first, then one short, concrete example if useful.",
}


@contextmanager
def connection():
    from modules import memory
    legacy = memory.HISTORY_FILE
    db = sqlite3.connect(legacy.with_name("conversation.sqlite3"), timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL,
                content TEXT NOT NULL, ts TEXT NOT NULL, context TEXT, style TEXT,
                sources TEXT, reward INTEGER CHECK(reward IN (-1,1)))""")
            if not db.execute("PRAGMA user_version").fetchone()[0]:
                if legacy.exists():
                    rows = json.loads(legacy.read_text(encoding="utf-8"))
                    db.executemany("INSERT INTO messages(role,content,ts) VALUES(?,?,?)",
                                   [(r["role"], r["content"], r.get("ts", "")) for r in rows[-2000:]])
                db.execute("PRAGMA user_version=1")
            yield db
    finally:
        db.close()


def append(role, content, limit, context=None, style=None, sources=None):
    with connection() as db:
        record = db.execute("""INSERT INTO messages(role,content,ts,context,style,sources)
            VALUES(?,?,?,?,?,?)""", (role, content, datetime.datetime.now().isoformat(),
                                    context, style, json.dumps(sources or [])))
        db.execute("DELETE FROM messages WHERE id <= (SELECT id FROM messages ORDER BY id DESC LIMIT 1 OFFSET ?)",
                   (limit,))
        return record.lastrowid


def rows():
    with connection() as db:
        return [dict(r) for r in db.execute("SELECT role,content,ts FROM messages ORDER BY id")]


def clear():
    with connection() as db:
        db.execute("DELETE FROM messages")


def rate(message_id, reward):
    if type(message_id) is not int or not 0 < message_id < 2**63 or type(reward) is not int or reward not in (-1, 1):
        return False
    with connection() as db:
        return bool(db.execute("""UPDATE messages SET reward=? WHERE id=? AND role='assistant'
                                AND style IS NOT NULL AND reward IS NULL""", (reward, message_id)).rowcount)


def choose(context):
    # Thompson sampling. One vote per answer, with a mild preference for concise replies.
    with connection() as db:
        counts = {(r[0], r[1]): r[2] for r in db.execute(
            "SELECT style,reward,count(*) FROM messages WHERE context=? AND reward IS NOT NULL GROUP BY style,reward",
            (context,))}
    if not counts:
        return "direct"
    return max(STYLES, key=lambda s: random.betavariate(
        1 + counts.get((s, 1), 0), 1 + counts.get((s, -1), 0)))
