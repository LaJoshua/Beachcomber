"""Download a TikTok / Instagram video plus its caption metadata with yt-dlp."""
from dataclasses import dataclass, field
from pathlib import Path

import yt_dlp

from . import config


@dataclass
class VideoInfo:
    url: str
    video_id: str
    platform: str
    path: Path
    title: str = ""
    description: str = ""
    uploader: str = ""
    duration: float = 0
    tags: list[str] = field(default_factory=list)


def download(url: str, cookies_from_browser: str | None = None) -> VideoInfo:
    """Download the video. Instagram usually needs cookies_from_browser='safari' or 'chrome'."""
    opts = {
        "outtmpl": str(config.VIDEO_DIR / "%(extractor_key)s_%(id)s.%(ext)s"),
        "format": "best[height<=720]/best",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    if cookies_from_browser:
        opts["cookiesfrombrowser"] = (cookies_from_browser,)

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("_type") == "playlist" and info.get("entries"):
            info = info["entries"][0]  # carousel posts: take the first video
        path = Path(ydl.prepare_filename(info))

    return VideoInfo(
        url=info.get("webpage_url") or url,
        video_id=str(info.get("id")),
        platform=(info.get("extractor_key") or "unknown").lower(),
        path=path,
        title=info.get("title") or "",
        description=info.get("description") or "",
        uploader=info.get("uploader") or info.get("channel") or "",
        duration=float(info.get("duration") or 0),
        tags=list(info.get("tags") or []),
    )
