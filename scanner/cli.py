"""Command line entry point.

  python -m scanner process <url> [--cookies safari] [--no-vision] [--no-resolve]
  python -m scanner import <export.json|folder|urls.txt> [--include-likes] [--dry-run]
  python -m scanner batch [--limit 20] [--platform tiktok|instagram] [--cookies safari]
  python -m scanner search "vague description of that tool" [--mode hybrid|semantic|keyword]
  python -m scanner reindex [--force]
  python -m scanner status
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import config, db


def cmd_process(args):
    from .batch import process_one

    conn = db.connect()
    info, card, out, elapsed = process_one(
        conn,
        args.url,
        caption=args.caption or "",
        cookies=args.cookies,
        keep_video=args.keep_video,
        no_vision=args.no_vision,
        no_resolve=args.no_resolve,
    )
    print(f"\n✅ Done in {elapsed:.0f}s → {out}\n")
    print(json.dumps({"url": info.url, **card.model_dump()}, indent=2))


def cmd_recard(args):
    """Rebuild cards from saved transcript + screen text (no download/transcription)."""
    from .batch import embed_and_save
    from .card import build_card
    from .download import VideoInfo

    conn = db.connect()
    paths = [Path(p) for p in args.cards] or sorted(config.CARD_DIR.glob("*.json"))
    for p in paths:
        d = json.loads(p.read_text())
        platform, _, vid = p.stem.partition("_")
        info = VideoInfo(
            url=d["url"], video_id=d.get("video_id", vid), platform=d.get("platform", platform),
            path=p, uploader=d.get("uploader", ""), duration=d.get("duration", 0),
            description=d.get("caption", ""),
        )
        t0 = time.time()
        print(f"🧠 Rebuilding {p.name}…")
        card = build_card(info.description, d.get("transcript", ""), d.get("screen_text", ""), info.uploader)
        if config.RESOLVE_LINKS and not args.no_resolve:
            from .resolve import resolve_card
            print("🔎 Resolving links & GitHub repos…")
            card = resolve_card(card)
        embed_and_save(conn, info, d.get("transcript", ""), d.get("screen_text", ""), card)
        print(f"✅ {time.time() - t0:.0f}s · {len(card.tools)} tools · {len(card.urls)} urls · {len(card.repos)} repos")
        if args.verbose:
            print(json.dumps(card.model_dump(), indent=2))


def cmd_resolve(args):
    """Resolve official URLs and GitHub repos on already-saved cards."""
    from .batch import embed_and_save
    from .card import KnowledgeCard
    from .download import VideoInfo
    from .resolve import resolve_card

    conn = db.connect()
    paths = [Path(p) for p in args.cards] or sorted(config.CARD_DIR.glob("*.json"))
    for p in paths:
        d = json.loads(p.read_text())
        platform, _, vid = p.stem.partition("_")
        info = VideoInfo(
            url=d["url"], video_id=d.get("video_id", vid), platform=d.get("platform", platform),
            path=p, uploader=d.get("uploader", ""), duration=d.get("duration", 0),
            description=d.get("caption", ""),
        )
        card = KnowledgeCard.model_validate({
            "mentions": d.get("mentions", []),
            "topic": d.get("topic", ""),
            "summary": d.get("summary", ""),
            "problem_solved": d.get("problem_solved", ""),
            "category": d.get("category", "other"),
            "repos": d.get("repos", []),
            "urls": d.get("urls", []),
            "keywords": d.get("keywords", []),
            "tools": d.get("tools", []),
        })
        t0 = time.time()
        print(f"🔎 Resolving links for {p.name}…")
        card = resolve_card(card)
        embed_and_save(conn, info, d.get("transcript", ""), d.get("screen_text", ""), card)
        print(f"✅ {time.time() - t0:.0f}s · {len(card.urls)} urls · {len(card.repos)} repos")
        if args.verbose:
            print(json.dumps(card.model_dump(), indent=2))


def cmd_import(args):
    """Import TikTok/Instagram export (JSON file or unzipped folder) or .txt/.csv URL list into queue."""
    from .importer import parse_export

    items = parse_export(args.path, include_likes=args.include_likes)
    by_plat: dict[str, int] = {}
    for it in items:
        by_plat[it["platform"]] = by_plat.get(it["platform"], 0) + 1

    plat_summary = ", ".join(f"{k}: {v}" for k, v in sorted(by_plat.items())) or "none"
    print(f"📦 Parsed {len(items)} unique video URL(s) ({plat_summary})")
    if not items:
        return

    if args.dry_run:
        for it in items[:10]:
            print(f"   [{it['platform']}] {it['url']}" + (f"  ({it['saved_at']})" if it["saved_at"] else ""))
        if len(items) > 10:
            print(f"   … and {len(items) - 10} more")
        return

    conn = db.connect()
    res = db.enqueue_many(conn, items)
    print(
        f"✅ Queued {res['added']} new · {res['already_done']} already processed · "
        f"{res['duplicate']} already in queue"
    )
    if res["added"] > 0:
        print("   Next: run `python -m scanner batch --limit 5` to test a small batch, or `python -m scanner batch` for all.")


def cmd_batch(args):
    from .batch import run_batch

    conn = db.connect()
    run_batch(
        conn,
        limit=args.limit,
        platform=args.platform,
        cookies=args.cookies,
        delay=args.delay,
        retry_failed=args.retry_failed,
        keep_video=args.keep_video,
        no_vision=args.no_vision,
        no_resolve=args.no_resolve,
    )


def cmd_reindex(args):
    """Sync saved JSON cards into SQLite and generate missing local vector embeddings."""
    from .card import KnowledgeCard
    from .download import VideoInfo
    from .embed import build_card_text, embed_document

    conn = db.connect()
    synced = 0
    for p in sorted(config.CARD_DIR.glob("*.json")):
        d = json.loads(p.read_text())
        if "url" not in d:
            continue
        platform, _, vid = p.stem.partition("_")
        info = VideoInfo(
            url=d["url"], video_id=d.get("video_id", vid), platform=d.get("platform", platform),
            path=p, uploader=d.get("uploader", ""), duration=d.get("duration", 0),
            description=d.get("caption", ""),
        )
        card = KnowledgeCard.model_validate({
            "mentions": d.get("mentions", []),
            "topic": d.get("topic", ""),
            "summary": d.get("summary", ""),
            "problem_solved": d.get("problem_solved", ""),
            "category": d.get("category", "other"),
            "repos": d.get("repos", []),
            "urls": d.get("urls", []),
            "keywords": d.get("keywords", []),
            "tools": d.get("tools", []),
        })
        db.save(conn, info, d.get("transcript", ""), d.get("screen_text", ""), card)
        synced += 1

    rows = db.videos_to_embed(conn, force=args.force)
    if not rows:
        total, embedded = db.embedding_counts(conn)
        print(f"✅ All {embedded}/{total} videos already embedded with `{config.EMBED_MODEL}` (synced {synced} card file(s)).")
        return

    print(f"🧮 Embedding {len(rows)} video(s) with `{config.EMBED_MODEL}`…")
    t0 = time.time()
    for i, r in enumerate(rows, start=1):
        text = build_card_text(
            topic=r["topic"] or "",
            summary=r["summary"] or "",
            problem_solved=r["problem_solved"] or "",
            category=r["category"] or "",
            mentions=r["mentions"] or "[]",
            tools=r["tools"] or "[]",
            repos=r["repos"] or "[]",
            urls=r["urls"] or "[]",
            keywords=r["keywords"] or "[]",
            caption=r["caption"] or "",
            transcript=r["transcript"] or "",
            screen_text=r["screen_text"] or "",
        )
        # Keep model loaded during loop, unload on the last item
        keep = "2m" if i < len(rows) else 0
        vec = embed_document(text, keep_alive=keep)
        db.save_embedding(conn, r["url"], vec)
    print(f"✅ Embedded {len(rows)} video(s) in {time.time() - t0:.1f}s.")


def cmd_status(args):
    conn = db.connect()
    total, embedded = db.embedding_counts(conn)
    qs = db.queue_stats(conn)
    print(f"📚 Library: {total} video(s) indexed · {embedded}/{total} embedded (`{config.EMBED_MODEL}`)")
    if sum(qs.values()) > 0:
        print(
            f"📋 Queue:   {qs['pending']} pending · {qs['done']} done · "
            f"{qs['skipped']} skipped · {qs['failed']} failed"
        )
        errs = db.recent_queue_errors(conn, limit=5)
        if errs:
            print("\nRecent queue errors/skips:")
            for e in errs:
                print(f"  [{e['status']}] {e['url']} — {e['error'][:100]}")
    else:
        print("📋 Queue:   empty (import a TikTok/Instagram export with `python -m scanner import <path>`)")


def cmd_search(args):
    conn = db.connect()
    query_vec = None
    mode = args.mode

    if mode in ("hybrid", "semantic"):
        total, embedded = db.embedding_counts(conn)
        if embedded == 0:
            if mode == "semantic":
                print(f"No embeddings found yet. Run `python -m scanner reindex` first.")
                return
            print("ℹ️  No vector embeddings yet — using keyword search (run `python -m scanner reindex` to enable hybrid search).")
            mode = "keyword"
        else:
            try:
                from .embed import embed_query
                query_vec = embed_query(args.query)
            except Exception as e:
                if mode == "semantic":
                    print(f"❌ Could not embed query via Ollama ({e}). Is Ollama running with `{config.EMBED_MODEL}`?")
                    return
                print(f"ℹ️  Ollama unavailable ({e}) — falling back to keyword search.")
                mode = "keyword"

    rows = db.hybrid_search(conn, args.query, query_vec=query_vec, limit=args.limit, mode=mode)
    if not rows:
        print("No matches.")
        return

    for idx, r in enumerate(rows, start=1):
        via = r.get("match_via", mode)
        sim = f" · sim={r['cosine']:.2f}" if "cosine" in r else ""
        print(f"\n{idx}. {r['topic']}  [{via}{sim}]")
        print(f"   Video: {r['url']}")
        if r.get("summary"):
            print(f"   {r['summary']}")
        mentions = json.loads(r.get("mentions") or "[]")
        if mentions:
            print("   Items:")
            for m in mentions:
                links = " · ".join(x for x in (m.get("url"), m.get("repo")) if x)
                suffix = f" → {links}" if links else ""
                print(f"     - {m.get('name')}: {m.get('what_it_is')}{suffix}")
        else:
            for k in ("repos", "urls"):
                vals = json.loads(r.get(k) or "[]")
                if vals:
                    print(f"   {k}: {', '.join(vals)}")


def main():
    p = argparse.ArgumentParser(prog="scanner")
    sub = p.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("process", help="Process one video URL into a knowledge card")
    pp.add_argument("url", help="TikTok/Instagram URL or a local video file")
    pp.add_argument("--caption", help="Caption/notes to attach (local files only)")
    pp.add_argument("--cookies", help="Browser to read cookies from (safari/chrome/firefox); needed for Instagram")
    pp.add_argument("--keep-video", action="store_true")
    pp.add_argument("--no-vision", action="store_true", help="Skip on-screen text (faster)")
    pp.add_argument("--no-resolve", action="store_true", help="Skip online URL/GitHub lookup (100% offline)")
    pp.set_defaults(func=cmd_process)

    pi = sub.add_parser("import", help="Import TikTok/Instagram export (JSON/folder/TXT/CSV) into the batch queue")
    pi.add_argument("path", help="Export JSON file, unzipped export directory, or .txt/.csv URL list")
    pi.add_argument("--include-likes", action="store_true", help="Also import TikTok Liked videos (not just Favorites)")
    pi.add_argument("--dry-run", action="store_true", help="Preview parsed URLs without queueing them")
    pi.set_defaults(func=cmd_import)

    pb = sub.add_parser("batch", help="Process queued videos with resume support (Ctrl+C safe)")
    pb.add_argument("--limit", type=int, help="Max number of videos to process in this run")
    pb.add_argument("--platform", choices=["tiktok", "instagram"], help="Only process one platform")
    pb.add_argument("--cookies", help="Browser cookies (safari/chrome/firefox); needed for Instagram")
    pb.add_argument("--delay", type=float, default=3.0, help="Seconds to wait between videos (default: 3)")
    pb.add_argument("--retry-failed", action="store_true", help="Also retry previously failed videos")
    pb.add_argument("--keep-video", action="store_true")
    pb.add_argument("--no-vision", action="store_true", help="Skip on-screen text (faster)")
    pb.add_argument("--no-resolve", action="store_true", help="Skip online URL/GitHub lookup (100% offline)")
    pb.set_defaults(func=cmd_batch)

    px = sub.add_parser("reindex", help="Sync saved JSON cards to SQLite and generate missing vector embeddings")
    px.add_argument("--force", action="store_true", help="Re-embed all videos even if already embedded")
    px.set_defaults(func=cmd_reindex)

    pst = sub.add_parser("status", help="Show library and batch queue status")
    pst.set_defaults(func=cmd_status)

    pr = sub.add_parser("recard", help="Rebuild cards from saved transcripts (all cards if none given)")
    pr.add_argument("cards", nargs="*", help="Card JSON files (default: all in data/cards)")
    pr.add_argument("--no-resolve", action="store_true", help="Skip online URL/GitHub lookup")
    pr.add_argument("-v", "--verbose", action="store_true", help="Print the full card")
    pr.set_defaults(func=cmd_recard)

    pl = sub.add_parser("resolve", help="Look up official URLs and GitHub repos for saved cards")
    pl.add_argument("cards", nargs="*", help="Card JSON files (default: all in data/cards)")
    pl.add_argument("-v", "--verbose", action="store_true", help="Print the full card")
    pl.set_defaults(func=cmd_resolve)

    ps = sub.add_parser("search", help="Hybrid semantic + keyword search across your processed videos")
    ps.add_argument("query")
    ps.add_argument("--limit", type=int, default=5)
    ps.add_argument("--mode", choices=["hybrid", "semantic", "keyword"], default="hybrid",
                    help="Search mode (default: hybrid)")
    ps.set_defaults(func=cmd_search)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
