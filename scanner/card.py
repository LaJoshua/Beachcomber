"""Turn transcript + screen text + caption into a structured knowledge card with a local LLM."""
import re

import ollama
from pydantic import BaseModel, Field

from . import config


class Mention(BaseModel):
    name: str = Field(description="Exact product/library/tool/site name, using the ON-SCREEN spelling when available")
    what_it_is: str = Field(description="One short phrase: what it is or what it's good for, per the video")
    url: str = Field(default="", description="URL only if literally shown or said in the video, else empty")
    repo: str = Field(default="", description="GitHub repo (owner/repo) if known or resolved, else empty")


class KnowledgeCard(BaseModel):
    # NOTE: field order matters. The model generates fields in schema order, so enumerating
    # every mention *first* stops it from collapsing lists into "a list of 10 libraries".
    mentions: list[Mention] = Field(
        default_factory=list,
        description="EVERY named product, library, tool, model, or website in the video, in order. "
                    "If the video is a numbered list, include every item.",
    )
    topic: str = Field(description="Short title of what the video is about")
    summary: str = Field(description="2-4 sentence summary")
    problem_solved: str = Field(description="1-2 sentences: what problem this helps with, in plain words")
    category: str = Field(description="e.g. AI tool, dev tool, library, tutorial, hardware, news, other")
    repos: list[str] = Field(default_factory=list, description="GitHub repos as owner/repo if shown or said")
    urls: list[str] = Field(default_factory=list, description="Websites or URLs shown or said")
    keywords: list[str] = Field(default_factory=list, description="Search keywords, incl. synonyms")
    tools: list[str] = Field(default_factory=list, description="Filled automatically from mentions")


SYSTEM = (
    "You extract structured notes from short tech videos so the user can find them later "
    "from a vague memory.\n"
    "Rules:\n"
    "1. List EVERY named product, library, tool, model, or website in `mentions`. Never summarize "
    "a list as 'N tools'; enumerate each one. Numbered lists must be complete.\n"
    "2. The transcript comes from speech recognition and often misspells names. When the "
    "ON-SCREEN TEXT has a similar-looking name, use the on-screen spelling "
    "(e.g. spoken 'Lang Chain' + on-screen 'LangChain' -> 'LangChain'). Fix obvious tech "
    "mis-hearings (e.g. 'next JS' -> 'Next.js', 'super base' -> 'Supabase').\n"
    "3. Use only information present in the inputs; never invent URLs or repos.\n"
    "4. Keywords should include synonyms and the problem being solved."
)

URL_RE = re.compile(r"(https?://[^\s)>\]]+|(?:www\.)?[a-z0-9-]+\.(?:com|io|ai|dev|app|sh|org|net|co)(?:/[^\s]*)?)", re.I)
REPO_RE = re.compile(r"(?:github\.com/)?\b([A-Za-z0-9-]{2,39}/[A-Za-z0-9._-]{2,100})\b")


def _add_unique(items: list[str], value: str) -> None:
    value = value.strip().rstrip(".,")
    if value and value.lower() not in {i.lower() for i in items}:
        items.append(value)


def build_card(caption: str, transcript: str, screen_text: str, uploader: str = "") -> KnowledgeCard:
    prompt = (
        f"CREATOR: {uploader}\n\nCAPTION:\n{caption[:3000]}\n\n"
        f"TRANSCRIPT:\n{transcript[:8000]}\n\nON-SCREEN TEXT:\n{screen_text[:3000]}"
    )
    client = ollama.Client(host=config.OLLAMA_HOST)
    resp = client.chat(
        model=config.TEXT_MODEL,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        format=KnowledgeCard.model_json_schema(),
        think=False,
        options={"temperature": 0, "num_ctx": 8192},
        keep_alive=0,
    )
    card = KnowledgeCard.model_validate_json(resp["message"]["content"])

    # Derive tools/urls/repos from the itemized mentions
    for m in card.mentions:
        _add_unique(card.tools, m.name)
        if m.url:
            _add_unique(card.urls, m.url)
        if m.repo:
            _add_unique(card.repos, m.repo)

    # Safety net: add any URLs / repos literally seen in the text that the model missed
    raw = f"{caption}\n{screen_text}"
    for u in URL_RE.findall(raw):
        _add_unique(card.urls, u)
    if "github" in raw.lower():
        for r in REPO_RE.findall(raw):
            if not r.startswith("http"):
                _add_unique(card.repos, r)
    return card
