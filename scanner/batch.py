"""Shared single-video processor and resumable batch runner."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import config, db
from .card import KnowledgeCard, build_card
from .download import VideoInfo, download
from .embed import build_card_text, embed_document
from .transcribe import transcribe
from .vision import read_screen_text

# Errors that mean the post can never yield a video (photo-only, deleted, private)
SKIP_MARKERS = (
    "there is no video in this post",
    "video currently unavailable",
    "video unavailable",
    "has been deleted",
    "http error 404",
    "post not found",
    "this content isn't available",
    "unsupported url",
)

AUTH_MARKERS = (
    "login required",
    "logged-in",
    "cookies",
    "rate-limit",
    "not available without",
)


def embed_and_save(conn, info: VideoInfo, transcript: str, screen_text: str, card: KnowledgeCard,
                   keep_alive: int | str = 0) -> Path:
    """Persist video row + FTS5 + JSON card + vector embedding."""
    db.save(conn, info, transcript, screen_text, card)
    out = config.CARD_DIR / f"{info.platform}_{info.video_id}.json"
    out.write_text(json.dumps({
        "url": info.url, "platform": info.platform, "video_id": info.video_id,
        "uploader": info.uploader, "duration": info.duration, "caption": info.description,
        **card.model_dump(), "transcript": transcript, "screen_text": screen_text,
    }, indent=2))
    try:
        text = build_card_text(
            topic=card.topic,
            summary=card.summary,
            problem_solved=card.problem_solved,
            category=card.category,
            mentions=[m.model_dump() for m in card.mentions],
            tools=card.tools,
            repos=card.repos,
            urls=card.urls,
            keywords=card.keywords,
            caption=info.description,
            transcript=transcript,
            screen_text=screen_text,
        )
        vec = embed_document(text, keep_alive=keep_alive)
        db.save_embedding(conn, info.url, vec)
    except Exception as e:
        print(f"⚠️  Embedding skipped ({e}). Run `ollama pull {config.EMBED_MODEL}` then `python -m scanner reindex`.")
    return out


def process_one(
    conn,
    target: str,
    *,
    caption: str = "",
    cookies: str | None = None,
    keep_video: bool = False,
    no_vision: bool = False,
    no_resolve: bool = False,
) -> tuple[VideoInfo, KnowledgeCard, Path, float]:
    """Run the full pipeline for one URL or local video file."""
    t0 = time.time()
    local = Path(target).expanduser()
    if local.is_file():
        print(f"📁 Using local file {local}")
        info = VideoInfo(
            url=f"file://{local.resolve()}",
            video_id=local.stem,
            platform="local",
            path=local,
            description=caption or "",
        )
        keep_video = True
    else:
        print(f"⬇️  Downloading {target}")
        info = download(target, cookies_from_browser=cookies)
        print(f"   {info.platform} · @{info.uploader} · {info.duration:.0f}s")

    try:
        print("🎙️  Transcribing speech…")
        transcript = transcribe(info.path)

        screen_text = ""
        if not no_vision:
            print("👀 Reading on-screen text…")
            screen_text = read_screen_text(info.path)

        print("🧠 Building knowledge card…")
        card = build_card(info.description, transcript, screen_text, info.uploader)
        if config.RESOLVE_LINKS and not no_resolve:
            from .resolve import resolve_card
            print("🔎 Resolving links & GitHub repos…")
            card = resolve_card(card)

        out = embed_and_save(conn, info, transcript, screen_text, card)
    finally:
        if not keep_video and info.path.exists():
            info.path.unlink(missing_ok=True)

    return info, card, out, time.time() - t0


def _classify_error(msg: str) -> str:
    low = msg.lower()
    if any(m in low for m in SKIP_MARKERS):
        return "skipped"
    return "failed"


def run_batch(
    conn,
    *,
    limit: int | None = None,
    platform: str | None = None,
    cookies: str | None = None,
    delay: float = 3.0,
    retry_failed: bool = False,
    keep_video: bool = False,
    no_vision: bool = False,
    no_resolve: bool = False,
) -> dict[str, int]:
    """Process queued videos sequentially with Ctrl+C resume and polite delays."""
    items = db.get_pending(conn, limit=limit, platform=platform, include_failed=retry_failed)
    if not items:
        print("Queue has no pending videos matching your filters.")
        return {"done": 0, "skipped": 0, "failed": 0}

    total = len(items)
    counts = {"done": 0, "skipped": 0, "failed": 0}
    durations: list[float] = []
    warned_ig_cookies = False

    print(f"🚀 Starting batch: {total} video(s) queued (press Ctrl+C anytime to pause & resume later)\n")
    try:
        for idx, item in enumerate(items, start=1):
            url = item["url"]
            plat = item.get("platform", "")
            eta = ""
            if durations:
                avg = sum(durations) / len(durations)
                rem_min = (avg + delay) * (total - idx + 1) / 60.0
                eta = f" · ~{rem_min:.0f}m left"
            print(f"[{idx}/{total}{eta}] {url}")

            try:
                info, card, out, elapsed = process_one(
                    conn,
                    url,
                    cookies=cookies,
                    keep_video=keep_video,
                    no_vision=no_vision,
                    no_resolve=no_resolve,
                )
                durations.append(elapsed)
                db.mark_queue(conn, url, "done")
                counts["done"] += 1
                print(
                    f"   ✅ {elapsed:.0f}s · {card.topic} "
                    f"({len(card.tools)} tools, {len(card.urls)} urls, {len(card.repos)} repos)\n"
                )
            except Exception as e:
                err = str(e).splitlines()[-1] if str(e) else type(e).__name__
                status = _classify_error(err)
                db.mark_queue(conn, url, status, error=err)
                counts[status] += 1
                icon = "⏭️" if status == "skipped" else "❌"
                print(f"   {icon} {status}: {err}")
                if plat == "instagram" and not cookies and not warned_ig_cookies and any(m in err.lower() for m in AUTH_MARKERS):
                    print("   💡 Tip: Instagram usually needs your browser login cookies: `--cookies safari` (or `chrome`).")
                    warned_ig_cookies = True
                print()

            if idx < total and delay > 0:
                time.sleep(delay)
    except KeyboardInterrupt:
        print("\n⏸️  Paused by user. Progress is saved — run `python -m scanner batch` anytime to resume.")

    print(
        f"📊 Batch summary: {counts['done']} done · {counts['skipped']} skipped · {counts['failed']} failed"
    )
    return counts
