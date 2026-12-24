"""Turn transcript + screen text + caption into a structured knowledge card with a local LLM."""
import re

import ollama
from pydantic import BaseModel, Field

from . import config


class KnowledgeCard(BaseModel):
    topic: str = Field(description="Short title of what the video is about")
    summary: str = Field(description="2-4 sentence summary")
    category: str = Field(description="e.g. AI tool, dev tool, library, tutorial, hardware, news, other")
    tools: list[str] = Field(default_factory=list, description="Products/tools/libraries mentioned")
    repos: list[str] = Field(default_factory=list, description="GitHub repos as owner/repo if known")
    urls: list[str] = Field(default_factory=list, description="Websites or URLs mentioned")
    keywords: list[str] = Field(default_factory=list, description="Search keywords, incl. synonyms")
    problem_solved: str = Field(default="", description="What problem this helps with, in plain words")


SYSTEM = (
    "You extract structured notes from short tech videos so the user can find them later "
    "from a vague memory. Use only information present in the inputs; never invent URLs or "
    "repos. Keywords should include synonyms and the problem being solved."
)

URL_RE = re.compile(r"(https?://[^\s)>\]]+|(?:www\.)?[a-z0-9-]+\.(?:com|io|ai|dev|app|sh|org|net|co)(?:/[^\s]*)?)", re.I)
REPO_RE = re.compile(r"(?:github\.com/)?\b([A-Za-z0-9-]{2,39}/[A-Za-z0-9._-]{2,100})\b")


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

    # Safety net: add any URLs / repos literally seen in the text that the model missed
    raw = f"{caption}\n{screen_text}"
    for u in URL_RE.findall(raw):
        if u not in card.urls:
            card.urls.append(u)
    if "github" in raw.lower():
        for r in REPO_RE.findall(raw):
            if r not in card.repos and not r.startswith("http"):
                card.repos.append(r)
    return card
