"""Parse TikTok & Instagram data exports (JSON files or unzipped folders), plus .txt/.csv URL lists."""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+", re.I)
TIKTOK_ID_RE = re.compile(r"/(?:video|v)/(\d+)", re.I)
IG_CODE_RE = re.compile(r"/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)", re.I)


def normalize_url(raw_url: str) -> tuple[str, str, str] | None:
    """Return (clean_url, canonical_key, platform) for a supported video URL, or None."""
    url = raw_url.strip().rstrip(".,;)")
    if not url.startswith(("http://", "https://")):
        return None
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")

    if "tiktok" in host:
        m = TIKTOK_ID_RE.search(parsed.path)
        if m:
            vid = m.group(1)
            # TikTok exports often use tiktokv.com/share/video/<id>/ which yt-dlp prefers as tiktok.com
            if "tiktokv.com" in host or host.startswith("m."):
                clean = f"https://www.tiktok.com/@_/video/{vid}"
            else:
                clean = f"https://www.tiktok.com{parsed.path.rstrip('/')}"
            return clean, f"tiktok:{vid}", "tiktok"
        if host in ("vm.tiktok.com", "vt.tiktok.com"):
            slug = parsed.path.strip("/")
            if slug:
                return f"https://{host}/{slug}", f"tiktok:short:{slug}", "tiktok"
        return None

    if "instagram.com" in host or host == "instagr.am":
        m = IG_CODE_RE.search(parsed.path)
        if m:
            code = m.group(1)
            kind = "reel" if "/reel" in parsed.path.lower() else (
                "tv" if "/tv/" in parsed.path.lower() else "p"
            )
            return f"https://www.instagram.com/{kind}/{code}/", f"instagram:{code}", "instagram"
        return None

    # Allow other direct video links (e.g. YouTube Shorts) when supplied via .txt/.csv
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}" + (f"?{parsed.query}" if parsed.query else "")
    platform = host.split(".")[0] if host else "web"
    return clean, clean, platform


def _fmt_ts(val) -> str:
    if isinstance(val, (int, float)) and val > 0:
        return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    return str(val or "").strip()


def _make_item(raw_url: str, saved_at: str = "", source: str = "") -> dict | None:
    norm = normalize_url(raw_url)
    if not norm:
        return None
    clean, key, platform = norm
    return {
        "url": clean,
        "canonical_key": key,
        "platform": platform,
        "saved_at": saved_at,
        "source": source,
    }


def _extract_tiktok_list(entries: list, source: str) -> list[dict]:
    items: list[dict] = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        link = e.get("Link") or e.get("link") or e.get("url") or e.get("URL") or ""
        date = _fmt_ts(e.get("Date") or e.get("date") or "")
        item = _make_item(link, saved_at=date, source=source)
        if item:
            items.append(item)
    return items


def _find_dict_lists(obj, target_keys: set[str], path: str = "") -> list[tuple[str, list]]:
    found: list[tuple[str, list]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{path}/{k}" if path else k
            if k in target_keys and isinstance(v, list):
                found.append((sub, v))
            else:
                found.extend(_find_dict_lists(v, target_keys, sub))
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                found.extend(_find_dict_lists(v, target_keys, path))
    return found


def _parse_instagram_json(data: dict, source: str) -> list[dict]:
    items: list[dict] = []

    def _pull_hrefs(node, default_source: str):
        if isinstance(node, dict):
            if "href" in node and isinstance(node["href"], str):
                item = _make_item(node["href"], saved_at=_fmt_ts(node.get("timestamp")), source=default_source)
                if item:
                    items.append(item)
            for k, v in node.items():
                if k != "href" and isinstance(v, (dict, list)):
                    _pull_hrefs(v, default_source)
        elif isinstance(node, list):
            for v in node:
                _pull_hrefs(v, default_source)

    for key in ("saved_saved_media", "saved_saved_collections"):
        if key in data:
            _pull_hrefs(data[key], source)
    return items


def _parse_json_file(path: Path, include_likes: bool = False) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    src = path.name

    # 1. Instagram saved_posts.json / saved_collections.json
    if isinstance(data, dict) and any(k in data for k in ("saved_saved_media", "saved_saved_collections")):
        return _parse_instagram_json(data, src)

    # 2. TikTok user_data_tiktok.json (supports both "Activity" and "Your Activity" / "Likes and Favorites")
    if isinstance(data, dict):
        fav_keys = {"FavoriteVideoList"}
        if include_likes:
            fav_keys.add("ItemFavoriteList")
        found = _find_dict_lists(data, fav_keys)
        if found:
            items: list[dict] = []
            for sub, entries in found:
                items.extend(_extract_tiktok_list(entries, f"{src}:{sub.split('/')[-1]}"))
            return items

        # Standalone TikTok Favorite Videos file with a single VideoList/Link array
        fallback = _find_dict_lists(data, {"VideoList"})
        if fallback:
            items = []
            for sub, entries in fallback:
                items.extend(_extract_tiktok_list(entries, f"{src}:{sub.split('/')[-1]}"))
            return items

    # 3. Generic JSON list of dicts or URL strings
    if isinstance(data, list):
        items = []
        for entry in data:
            if isinstance(entry, str):
                it = _make_item(entry, source=src)
                if it:
                    items.append(it)
            elif isinstance(entry, dict):
                link = entry.get("Link") or entry.get("link") or entry.get("url") or entry.get("href") or ""
                date = _fmt_ts(entry.get("Date") or entry.get("date") or entry.get("timestamp") or "")
                it = _make_item(link, saved_at=date, source=src)
                if it:
                    items.append(it)
        return items

    return []


def _parse_text_file(path: Path) -> list[dict]:
    items: list[dict] = []
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            for row in csv.reader(f):
                for cell in row:
                    for u in URL_RE.findall(cell):
                        it = _make_item(u, source=path.name)
                        if it:
                            items.append(it)
        return items

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for u in URL_RE.findall(line):
            it = _make_item(u, source=path.name)
            if it:
                items.append(it)
    return items


def parse_export(path: str | Path, include_likes: bool = False) -> list[dict]:
    """Load saved video URLs from a JSON/TXT/CSV file or an unzipped IG/TikTok export directory."""
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"Export path not found: {p}")

    files: list[Path] = []
    if p.is_dir():
        candidates = [
            "saved_posts.json",
            "saved_collections.json",
            "user_data_tiktok.json",
            "Favorite Videos.json",
        ]
        if include_likes:
            candidates.append("Like List.json")
        target_lower = {c.lower() for c in candidates}
        for f in sorted(p.rglob("*.json")):
            if f.name.lower() in target_lower:
                files.append(f)
        if not files:
            raise FileNotFoundError(
                f"No TikTok or Instagram saved-video JSON found inside {p}. "
                "Expected saved_posts.json or user_data_tiktok.json."
            )
    else:
        files = [p]

    raw_items: list[dict] = []
    for f in files:
        if f.suffix.lower() == ".json":
            raw_items.extend(_parse_json_file(f, include_likes=include_likes))
        else:
            raw_items.extend(_parse_text_file(f))

    # Deduplicate while preserving order
    deduped: list[dict] = []
    seen: set[str] = set()
    for it in raw_items:
        key = it["canonical_key"]
        if key not in seen:
            seen.add(key)
            deduped.append(it)
    return deduped
