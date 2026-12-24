"""Local vector embeddings via Ollama (default: nomic-embed-text) + numpy helpers."""
from __future__ import annotations

import json
import numpy as np
import ollama

from . import config


def _prefix(kind: str, model: str) -> str:
    """Nomic embedding models perform best with asymmetric task prefixes."""
    if "nomic" in model.lower():
        return f"search_{kind}: "
    return ""


def _normalize(vec: list[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm > 0 else arr


def embed_text(text: str, kind: str = "document", keep_alive: int | str = 0) -> np.ndarray:
    """Embed text using Ollama and return an L2-normalized float32 vector."""
    model = config.EMBED_MODEL
    prompt = _prefix(kind, model) + text.strip()[:6000]
    client = ollama.Client(host=config.OLLAMA_HOST)
    resp = client.embed(model=model, input=prompt, keep_alive=keep_alive)
    # ollama>=0.4 returns {"embeddings": [[...]]}
    vec = resp["embeddings"][0]
    return _normalize(vec)


def embed_document(text: str, keep_alive: int | str = 0) -> np.ndarray:
    return embed_text(text, kind="document", keep_alive=keep_alive)


def embed_query(query: str, keep_alive: int | str = "2m") -> np.ndarray:
    return embed_text(query, kind="query", keep_alive=keep_alive)


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def build_card_text(
    topic: str = "",
    summary: str = "",
    problem_solved: str = "",
    category: str = "",
    mentions: list[dict] | str = "",
    tools: list[str] | str = "",
    repos: list[str] | str = "",
    urls: list[str] | str = "",
    keywords: list[str] | str = "",
    caption: str = "",
    transcript: str = "",
    screen_text: str = "",
) -> str:
    """Build the compact, high-signal document text to embed for a video."""
    def _as_list(val):
        if isinstance(val, str):
            try:
                parsed = json.loads(val) if val.strip().startswith("[") else []
                return parsed if isinstance(parsed, list) else []
            except Exception:
                return []
        return list(val or [])

    parts: list[str] = []
    if topic:
        parts.append(f"Topic: {topic}")
    if category:
        parts.append(f"Category: {category}")
    if summary:
        parts.append(f"Summary: {summary}")
    if problem_solved:
        parts.append(f"Problem solved: {problem_solved}")

    mention_list = _as_list(mentions)
    if mention_list:
        lines = []
        for m in mention_list:
            if isinstance(m, dict):
                name = m.get("name", "")
                desc = m.get("what_it_is", "")
                extra = " ".join(x for x in (m.get("url", ""), m.get("repo", "")) if x)
                lines.append(f"{name}: {desc}" + (f" ({extra})" if extra else ""))
        if lines:
            parts.append("Tools & items:\n" + "\n".join(lines))
    else:
        tool_list = _as_list(tools)
        if tool_list:
            parts.append("Tools: " + ", ".join(tool_list))

    repo_list = _as_list(repos)
    if repo_list:
        parts.append("Repos: " + ", ".join(repo_list))
    url_list = _as_list(urls)
    if url_list:
        parts.append("URLs: " + ", ".join(url_list))
    kw_list = _as_list(keywords)
    if kw_list:
        parts.append("Keywords: " + ", ".join(kw_list))
    if caption:
        parts.append("Caption: " + caption[:600])
    if transcript:
        parts.append("Transcript excerpt: " + transcript[:1500])
    elif screen_text:
        parts.append("On-screen text: " + screen_text[:800])

    return "\n".join(parts)
