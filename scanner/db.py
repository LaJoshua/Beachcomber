"""SQLite storage with FTS5 keyword search. (Vector search is added in step 2.)"""
import json
import sqlite3

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    url TEXT PRIMARY KEY,
    video_id TEXT, platform TEXT, uploader TEXT, duration REAL,
    caption TEXT, transcript TEXT, screen_text TEXT,
    topic TEXT, summary TEXT, category TEXT, problem_solved TEXT,
    tools TEXT, repos TEXT, urls TEXT, keywords TEXT,
    processed_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE VIRTUAL TABLE IF NOT EXISTS videos_fts USING fts5(
    url UNINDEXED, topic, summary, problem_solved, tools, repos, urls, keywords,
    caption, transcript, screen_text
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def save(conn, info, transcript: str, screen_text: str, card) -> None:
    lists = {k: json.dumps(getattr(card, k)) for k in ("tools", "repos", "urls", "keywords")}
    conn.execute(
        """INSERT OR REPLACE INTO videos (url, video_id, platform, uploader, duration, caption,
           transcript, screen_text, topic, summary, category, problem_solved, tools, repos, urls, keywords)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (info.url, info.video_id, info.platform, info.uploader, info.duration, info.description,
         transcript, screen_text, card.topic, card.summary, card.category, card.problem_solved,
         lists["tools"], lists["repos"], lists["urls"], lists["keywords"]),
    )
    conn.execute("DELETE FROM videos_fts WHERE url = ?", (info.url,))
    conn.execute(
        """INSERT INTO videos_fts (url, topic, summary, problem_solved, tools, repos, urls, keywords,
           caption, transcript, screen_text) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (info.url, card.topic, card.summary, card.problem_solved, " ".join(card.tools),
         " ".join(card.repos), " ".join(card.urls), " ".join(card.keywords),
         info.description, transcript, screen_text),
    )
    conn.commit()


def exists(conn, url: str) -> bool:
    return conn.execute("SELECT 1 FROM videos WHERE url = ?", (url,)).fetchone() is not None


def keyword_search(conn, query: str, limit: int = 5):
    terms = " OR ".join(f'"{t}"' for t in query.replace('"', "").split() if t)
    return conn.execute(
        """SELECT v.url, v.topic, v.summary, v.repos, v.urls, bm25(videos_fts) AS score
           FROM videos_fts JOIN videos v USING (url)
           WHERE videos_fts MATCH ? ORDER BY score LIMIT ?""",
        (terms, limit),
    ).fetchall()
