"""Command line entry point.

  python -m scanner process <url> [--cookies safari] [--keep-video] [--no-vision]
  python -m scanner search "local llm runner"
"""
import argparse
import json
import time

from . import config, db


def cmd_process(args):
    from pathlib import Path

    from .card import build_card
    from .download import VideoInfo, download
    from .transcribe import transcribe
    from .vision import read_screen_text

    conn = db.connect()
    t0 = time.time()

    local = Path(args.url).expanduser()
    if local.is_file():
        print(f"📁 Using local file {local}")
        info = VideoInfo(url=f"file://{local.resolve()}", video_id=local.stem,
                         platform="local", path=local, description=args.caption or "")
        args.keep_video = True  # never delete the user's own file
    else:
        print(f"⬇️  Downloading {args.url}")
        info = download(args.url, cookies_from_browser=args.cookies)
        print(f"   {info.platform} · @{info.uploader} · {info.duration:.0f}s")

    print("🎙️  Transcribing speech…")
    transcript = transcribe(info.path)

    screen_text = ""
    if not args.no_vision:
        print("👀 Reading on-screen text…")
        screen_text = read_screen_text(info.path)

    print("🧠 Building knowledge card…")
    card = build_card(info.description, transcript, screen_text, info.uploader)

    db.save(conn, info, transcript, screen_text, card)
    out = config.CARD_DIR / f"{info.platform}_{info.video_id}.json"
    out.write_text(json.dumps({"url": info.url, **card.model_dump(),
                               "transcript": transcript, "screen_text": screen_text}, indent=2))
    if not args.keep_video:
        info.path.unlink(missing_ok=True)

    print(f"\n✅ Done in {time.time() - t0:.0f}s → {out}\n")
    print(json.dumps({"url": info.url, **card.model_dump()}, indent=2))


def cmd_search(args):
    rows = db.keyword_search(db.connect(), args.query, args.limit)
    if not rows:
        print("No matches.")
    for r in rows:
        print(f"\n• {r['topic']}\n  {r['url']}\n  {r['summary']}")
        for k in ("repos", "urls"):
            vals = json.loads(r[k] or "[]")
            if vals:
                print(f"  {k}: {', '.join(vals)}")


def main():
    p = argparse.ArgumentParser(prog="scanner")
    sub = p.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("process", help="Process one video URL into a knowledge card")
    pp.add_argument("url", help="TikTok/Instagram URL or a local video file")
    pp.add_argument("--caption", help="Caption/notes to attach (local files only)")
    pp.add_argument("--cookies", help="Browser to read cookies from (safari/chrome/firefox); needed for Instagram")
    pp.add_argument("--keep-video", action="store_true")
    pp.add_argument("--no-vision", action="store_true", help="Skip on-screen text (faster)")
    pp.set_defaults(func=cmd_process)

    ps = sub.add_parser("search", help="Keyword search your processed videos")
    ps.add_argument("query")
    ps.add_argument("--limit", type=int, default=5)
    ps.set_defaults(func=cmd_search)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
