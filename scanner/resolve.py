"""Resolve mentioned tool/library names to verified official URLs and GitHub repos.

Uses free, no-key search (ddgs web search + GitHub public repo search) to gather
candidates, then one local Ollama pass to pick the real match and correct misheard
spellings. Every returned URL/repo is checked against the fetched candidates so the
model cannot hallucinate links.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import ollama
from pydantic import BaseModel, Field

from . import config
from .card import KnowledgeCard, _add_unique

DOMAIN_RE = re.compile(r"^(?:https?://)?([a-z0-9-]+\.(?:com|io|ai|dev|app|sh|org|net|co|gg|xyz|ui)(?:/[^\s]*)?)$", re.I)
GH_URL_RE = re.compile(r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)", re.I)


class ResolvedMention(BaseModel):
    index: int = Field(description="0-based index of the mention from the input list")
    canonical_name: str = Field(default="", description="Corrected official spelling if a candidate clearly proves a mishearing, else empty")
    url: str = Field(default="", description="Official website URL copied verbatim from the candidates, or empty if no confident match")
    repo: str = Field(default="", description="GitHub owner/repo copied verbatim from the candidates, or empty if none")


class ResolvedBatch(BaseModel):
    items: list[ResolvedMention] = Field(default_factory=list)


def _check_domain(text: str) -> str:
    """If text looks like a bare domain (e.g. 'Transitions.dev'), verify it responds over HTTPS."""
    m = DOMAIN_RE.match(text.strip())
    if not m:
        return ""
    url = "https://" + m.group(1)
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            if r.status < 400:
                return r.geturl()
    except Exception:
        pass
    return ""


def _web_search(query: str, max_results: int = 4) -> list[dict]:
    import time
    from ddgs import DDGS

    for backend in ("bing", "yahoo", "duckduckgo"):
        try:
            rows = list(DDGS(timeout=8).text(query, max_results=max_results, backend=backend))
            if rows:
                return [
                    {
                        "title": (r.get("title") or "")[:100],
                        "url": r.get("href") or "",
                        "snippet": (r.get("body") or "")[:160],
                    }
                    for r in rows
                    if r.get("href")
                ]
        except Exception:
            time.sleep(0.3)
            continue
    return []


def _github_search(query: str, max_results: int = 3) -> list[dict]:
    url = "https://api.github.com/search/repositories?per_page=" + str(max_results) + "&q=" + urllib.parse.quote(query)
    headers = {"User-Agent": "beachcomber", "Accept": "application/vnd.github+json"}
    if config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            items = json.loads(r.read()).get("items") or []
        return [
            {
                "repo": i["full_name"],
                "url": i["html_url"],
                "homepage": i.get("homepage") or "",
                "stars": i.get("stargazers_count", 0),
                "description": (i.get("description") or "")[:140],
            }
            for i in items
        ]
    except Exception:
        return []


def _gather_for_mention(name: str, what_it_is: str, existing_url: str) -> dict:
    direct = _check_domain(existing_url or name)
    short_desc = " ".join(what_it_is.split()[:6])
    web = _web_search(f"{name} {short_desc}", max_results=4)
    gh = _github_search(name, max_results=2)
    return {"direct": direct, "web": web, "github": gh}


def _allowed_from_candidates(cands: dict) -> tuple[set[str], set[str], str]:
    urls: set[str] = set()
    repos: set[str] = set()
    blob_parts: list[str] = []
    if cands.get("direct"):
        urls.add(cands["direct"])
        blob_parts.append(cands["direct"])
    for w in cands.get("web", []):
        u = w.get("url", "")
        if u:
            urls.add(u)
            blob_parts.append(w.get("title", "") + " " + u)
            m = GH_URL_RE.match(u)
            if m:
                repos.add(m.group(1).rstrip("/"))
    for g in cands.get("github", []):
        if g.get("repo"):
            repos.add(g["repo"])
            blob_parts.append(g["repo"])
        if g.get("url"):
            urls.add(g["url"])
        if g.get("homepage"):
            urls.add(g["homepage"])
    return urls, repos, " ".join(blob_parts).lower()


SYSTEM = (
    "You match tool/library mentions from a tech video to their REAL official website and/or "
    "GitHub repository using ONLY the provided search candidates.\n"
    "Rules:\n"
    "1. Copy `url` and `repo` VERBATIM from the candidates for that item. NEVER invent a URL or repo.\n"
    "2. Be strict: ONLY pick a `url` or `repo` if its title/description/homepage clearly matches "
    "the SAME product and platform described in the video. Reject unrelated repos that merely share "
    "a similar word or acronym (e.g. an Android library when the video is about web React/AI UI). "
    "When unsure, leave `url` or `repo` empty.\n"
    "3. Prefer the official homepage/docs for `url`, and `owner/repo` for `repo` (you can fill both).\n"
    "4. If a matching candidate reveals the real spelling of a speech-to-text mishearing "
    "(e.g. spoken 'Super Base' -> 'Supabase'), put the official spelling in `canonical_name`."
)


def resolve_card(card: KnowledgeCard) -> KnowledgeCard:
    """Resolve URLs and GitHub repos for every mention on `card` in place."""
    if not card.mentions:
        return card

    # Fetch web + GitHub candidates concurrently (2 workers avoids search throttling)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [
            pool.submit(_gather_for_mention, m.name, m.what_it_is, m.url)
            for m in card.mentions
        ]
        all_cands = [f.result() for f in futs]

    n_web = sum(len(c["web"]) for c in all_cands)
    n_gh = sum(len(c["github"]) for c in all_cands)
    print(f"   found {n_web} web + {n_gh} GitHub candidates across {len(card.mentions)} mentions")

    # Skip LLM pass if search returned zero candidates (only apply verified direct domains)
    if n_web == 0 and n_gh == 0:
        for m, c in zip(card.mentions, all_cands):
            if not m.url and c["direct"]:
                m.url = c["direct"]
        return _sync_card_lists(card)

    # Build one compact prompt for all mentions so qwen3:8b only loads once
    lines: list[str] = []
    for idx, (m, c) in enumerate(zip(card.mentions, all_cands)):
        lines.append(f"[{idx}] {m.name} — {m.what_it_is}")
        if c["direct"]:
            lines.append(f"  direct: {c['direct']}")
        for w in c["web"]:
            lines.append(f"  web: {w['title']} | {w['url']} | {w['snippet']}")
        for g in c["github"]:
            hp = f" | homepage: {g['homepage']}" if g["homepage"] else ""
            lines.append(f"  github: {g['repo']} ({g['stars']}★){hp} | {g['description']}")

    client = ollama.Client(host=config.OLLAMA_HOST)
    resp = client.chat(
        model=config.TEXT_MODEL,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}],
        format=ResolvedBatch.model_json_schema(),
        think=False,
        options={"temperature": 0, "num_ctx": 8192},
        keep_alive=0,
    )
    batch = ResolvedBatch.model_validate_json(resp["message"]["content"])

    # Apply verified matches (hard guardrails: URL/repo must exist in that item's candidates,
    # and canonical_name must appear in those candidates so names can never be swapped across items)
    for item in batch.items:
        if not (0 <= item.index < len(card.mentions)):
            continue
        m = card.mentions[item.index]
        allowed_urls, allowed_repos, cand_blob = _allowed_from_candidates(all_cands[item.index])
        if item.url and item.url in allowed_urls:
            m.url = item.url
        elif not m.url and all_cands[item.index]["direct"]:
            m.url = all_cands[item.index]["direct"]
        if item.repo and item.repo in allowed_repos:
            m.repo = item.repo
        cname = item.canonical_name.strip()
        if cname and (m.url or m.repo) and cname.lower() in cand_blob:
            m.name = cname

    return _sync_card_lists(card)


def _sync_card_lists(card: KnowledgeCard) -> KnowledgeCard:
    card.tools = []
    for m in card.mentions:
        _add_unique(card.tools, m.name)
        if m.url:
            _add_unique(card.urls, m.url)
        if m.repo:
            _add_unique(card.repos, m.repo)

    # Drop bare domain strings (e.g. 'Libraries.dev') if a full https:// URL for that host exists
    full_hosts = {urllib.parse.urlparse(u).netloc.lower().removeprefix("www.") for u in card.urls if u.startswith("http")}
    card.urls = [
        u for u in card.urls
        if u.startswith("http") or u.lower().removeprefix("www.").rstrip("/") not in full_hosts
    ]
    return card
