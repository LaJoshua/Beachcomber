"""SQLite storage: videos, FTS5 keyword index, float32 vector embeddings, and batch queue."""
from __future__ import annotations

import json
import re
import sqlite3

import numpy as np

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    url TEXT PRIMARY KEY,
    video_id TEXT, platform TEXT, uploader TEXT, duration REAL,
    caption TEXT, transcript TEXT, screen_text TEXT,
    topic TEXT, summary TEXT, category TEXT, problem_solved TEXT,
    mentions TEXT DEFAULT '[]',
    tools TEXT, repos TEXT, urls TEXT, keywords TEXT,
    processed_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE VIRTUAL TABLE IF NOT EXISTS videos_fts USING fts5(
    url UNINDEXED, topic, summary, problem_solved, tools, repos, urls, keywords,
    caption, transcript, screen_text
);
CREATE TABLE IF NOT EXISTS video_embeddings (
    url TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vec BLOB NOT NULL,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS queue (
    url TEXT PRIMARY KEY,
    canonical_key TEXT,
    platform TEXT,
    saved_at TEXT DEFAULT '',
    source TEXT DEFAULT '',
    status TEXT DEFAULT 'pending',
    error TEXT DEFAULT '',
    attempts INTEGER DEFAULT 0,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_queue_status ON queue(status, platform);
CREATE INDEX IF NOT EXISTS idx_queue_canonical ON queue(canonical_key);
"""

TOKEN_RE = re.compile(r"[A-Za-z0-9_.\-]+")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    # Lightweight schema migration for existing v0.1-v0.3 databases
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "mentions" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN mentions TEXT DEFAULT '[]'")
        conn.commit()
    return conn


def save(conn: sqlite3.Connection, info, transcript: str, screen_text: str, card) -> None:
    lists = {k: json.dumps(getattr(card, k)) for k in ("tools", "repos", "urls", "keywords")}
    mentions_json = json.dumps([m.model_dump() for m in getattr(card, "mentions", [])])
    conn.execute(
        """INSERT OR REPLACE INTO videos (url, video_id, platform, uploader, duration, caption,
           transcript, screen_text, topic, summary, category, problem_solved, mentions,
           tools, repos, urls, keywords)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (info.url, info.video_id, info.platform, info.uploader, info.duration, info.description,
         transcript, screen_text, card.topic, card.summary, card.category, card.problem_solved,
         mentions_json, lists["tools"], lists["repos"], lists["urls"], lists["keywords"]),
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


def save_embedding(conn: sqlite3.Connection, url: str, vec: np.ndarray, model: str = config.EMBED_MODEL) -> None:
    arr = np.asarray(vec, dtype=np.float32)
    conn.execute(
        """INSERT OR REPLACE INTO video_embeddings (url, model, dim, vec, updated_at)
           VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)""",
        (url, model, int(arr.shape[0]), arr.tobytes()),
    )
    conn.commit()


def exists(conn: sqlite3.Connection, url: str) -> bool:
    return conn.execute("SELECT 1 FROM videos WHERE url = ?", (url,)).fetchone() is not None


def existing_video_keys(conn: sqlite3.Connection) -> tuple[set[str], set[str]]:
    """Return (urls, platform:video_id keys) already saved in `videos`."""
    urls: set[str] = set()
    keys: set[str] = set()
    for r in conn.execute("SELECT url, platform, video_id FROM videos").fetchall():
        urls.add(r["url"])
        if r["platform"] and r["video_id"]:
            keys.add(f"{r['platform'].lower()}:{r['video_id']}")
    return urls, keys


def keyword_search(conn: sqlite3.Connection, query: str, limit: int = 10) -> list[dict]:
    tokens = TOKEN_RE.findall(query)
    if not tokens:
        return []
    terms = " OR ".join(f'"{t}"' for t in tokens)
    rows = conn.execute(
        """SELECT v.url, v.platform, v.uploader, v.topic, v.summary, v.problem_solved,
                  v.mentions, v.tools, v.repos, v.urls, bm25(videos_fts) AS bm25_score
           FROM videos_fts JOIN videos v USING (url)
           WHERE videos_fts MATCH ? ORDER BY bm25_score LIMIT ?""",
        (terms, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def semantic_search(
    conn: sqlite3.Connection,
    query_vec: np.ndarray,
    limit: int = 10,
    model: str = config.EMBED_MODEL,
) -> list[dict]:
    """Cosine similarity search over stored float32 embeddings."""
    q = np.asarray(query_vec, dtype=np.float32)
    dim = int(q.shape[0])
    rows = conn.execute(
        """SELECT e.url, e.vec, v.platform, v.uploader, v.topic, v.summary, v.problem_solved,
                  v.mentions, v.tools, v.repos, v.urls
           FROM video_embeddings e JOIN videos v USING (url)
           WHERE e.dim = ? AND e.model = ?""",
        (dim, model),
    ).fetchall()
    if not rows:
        return []
    mat = np.vstack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows])
    sims = mat @ q  # vectors are L2-normalized at write and query time
    top_idx = np.argsort(-sims)[:limit]
    results: list[dict] = []
    for i in top_idx:
        d = {k: rows[int(i)][k] for k in rows[int(i)].keys() if k != "vec"}
        d["cosine"] = float(sims[int(i)])
        results.append(d)
    return results


def hybrid_search(
    conn: sqlite3.Connection,
    query: str,
    query_vec: np.ndarray | None = None,
    limit: int = 5,
    mode: str = "hybrid",
    model: str = config.EMBED_MODEL,
) -> list[dict]:
    """Combine FTS5 keyword search and vector cosine similarity with Reciprocal Rank Fusion."""
    pool = max(limit * 4, 20)
    kw_rows = keyword_search(conn, query, limit=pool) if mode in ("hybrid", "keyword") else []
    sem_rows = (
        semantic_search(conn, query_vec, limit=pool, model=model)
        if (query_vec is not None and mode in ("hybrid", "semantic"))
        else []
    )

    if mode == "keyword" or (mode == "hybrid" and not sem_rows):
        for r in kw_rows[:limit]:
            r["score"] = -float(r.get("bm25_score", 0.0))
            r["match_via"] = "keyword"
        return kw_rows[:limit]

    if mode == "semantic":
        for r in sem_rows[:limit]:
            r["score"] = float(r.get("cosine", 0.0))
            r["match_via"] = "semantic"
        return sem_rows[:limit]

    # Reciprocal Rank Fusion (k=60) + small semantic tiebreaker
    k = 60.0
    by_url: dict[str, dict] = {}
    scores: dict[str, float] = {}
    sources: dict[str, list[str]] = {}

    for rank, r in enumerate(kw_rows, start=1):
        u = r["url"]
        by_url[u] = r
        scores[u] = scores.get(u, 0.0) + 1.0 / (k + rank)
        sources.setdefault(u, []).append("keyword")

    for rank, r in enumerate(sem_rows, start=1):
        u = r["url"]
        by_url.setdefault(u, r)
        by_url[u]["cosine"] = r["cosine"]
        # Give semantic search slight edge for vague memory queries + smooth cosine tiebreaker
        scores[u] = scores.get(u, 0.0) + 1.2 / (k + rank) + max(0.0, r["cosine"]) * 0.01
        sources.setdefault(u, []).append("semantic")

    ranked = sorted(by_url.values(), key=lambda x: scores[x["url"]], reverse=True)[:limit]
    for r in ranked:
        r["score"] = round(scores[r["url"]], 4)
        r["match_via"] = "+".join(sources[r["url"]])
    return ranked


def embedding_counts(conn: sqlite3.Connection, model: str = config.EMBED_MODEL) -> tuple[int, int]:
    total = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
    embedded = conn.execute(
        "SELECT COUNT(*) FROM video_embeddings WHERE model = ?", (model,)
    ).fetchone()[0]
    return int(total), int(embedded)


def videos_to_embed(conn: sqlite3.Connection, force: bool = False, model: str = config.EMBED_MODEL) -> list[dict]:
    if force:
        rows = conn.execute("SELECT * FROM videos ORDER BY processed_at").fetchall()
    else:
        rows = conn.execute(
            """SELECT v.* FROM videos v
               LEFT JOIN video_embeddings e ON v.url = e.url AND e.model = ?
               WHERE e.url IS NULL ORDER BY v.processed_at""",
            (model,),
        ).fetchall()
    return [dict(r) for r in rows]


# --- Batch queue helpers ---

def enqueue_many(conn: sqlite3.Connection, items: list[dict]) -> dict[str, int]:
    """Insert new URLs into `queue`, skipping anything already processed or queued."""
    done_urls, done_keys = existing_video_keys(conn)
    queued_urls = {r[0] for r in conn.execute("SELECT url FROM queue").fetchall()}
    queued_keys = {r[0] for r in conn.execute("SELECT canonical_key FROM queue WHERE canonical_key != ''").fetchall()}

    added = skipped_done = skipped_dup = 0
    seen_batch: set[str] = set()
    for it in items:
        url = it["url"]
        key = it.get("canonical_key") or url
        if url in done_urls or key in done_keys:
            skipped_done += 1
            continue
        if url in queued_urls or key in queued_keys or key in seen_batch:
            skipped_dup += 1
            continue
        seen_batch.add(key)
        conn.execute(
            """INSERT OR IGNORE INTO queue (url, canonical_key, platform, saved_at, source, status)
               VALUES (?, ?, ?, ?, ?, 'pending')""",
            (url, key, it.get("platform", "unknown"), it.get("saved_at", ""), it.get("source", "")),
        )
        added += 1
    conn.commit()
    return {"added": added, "already_done": skipped_done, "duplicate": skipped_dup}


def get_pending(
    conn: sqlite3.Connection,
    limit: int | None = None,
    platform: str | None = None,
    include_failed: bool = False,
) -> list[dict]:
    statuses = ("pending", "failed") if include_failed else ("pending",)
    placeholders = ",".join("?" for _ in statuses)
    sql = f"SELECT * FROM queue WHERE status IN ({placeholders})"
    params: list = list(statuses)
    if platform:
        sql += " AND platform = ?"
        params.append(platform.lower())
    sql += " ORDER BY rowid ASC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def mark_queue(conn: sqlite3.Connection, url: str, status: str, error: str = "") -> None:
    conn.execute(
        """UPDATE queue
           SET status = ?, error = ?, attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP
           WHERE url = ?""",
        (status, error[:500], url),
    )
    conn.commit()


def queue_stats(conn: sqlite3.Connection) -> dict[str, int]:
    stats = {"pending": 0, "done": 0, "skipped": 0, "failed": 0}
    for r in conn.execute("SELECT status, COUNT(*) AS n FROM queue GROUP BY status").fetchall():
        stats[r["status"]] = int(r["n"])
    return stats


def recent_queue_errors(conn: sqlite3.Connection, limit: int = 5) -> list[dict]:
    rows = conn.execute(
        """SELECT url, platform, status, error, attempts FROM queue
           WHERE status IN ('failed', 'skipped') AND error != ''
           ORDER BY updated_at DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]
