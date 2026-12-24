"""Read on-screen text (repo names, URLs, commands) from sampled frames with a local VLM."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import ollama

from . import config

PROMPT = (
    "This is a frame from a short tech video. Transcribe ALL readable on-screen text "
    "exactly as written: captions, URLs, GitHub repo names (owner/repo), product names, "
    "terminal commands, code. Output only the text, one item per line. "
    "If there is no readable text, output NONE."
)


def _duration(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(video)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(out.stdout)["format"].get("duration", 0) or 0)


def sample_frames(video: Path, n: int = config.MAX_FRAMES) -> list[Path]:
    """Grab n evenly spaced frames (skipping the very first/last moments)."""
    dur = _duration(video)
    if dur <= 0:
        return []
    times = pick_timestamps(dur, scene_changes(video), n)
    tmp = Path(tempfile.mkdtemp())
    frames = []
    for i, t in enumerate(times):
        out = tmp / f"frame_{i:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
             "-frames:v", "1", "-vf", f"scale={config.FRAME_WIDTH}:-2", str(out)],
            check=False,
        )
        if out.exists():
            frames.append(out)
    return frames


def scene_changes(video: Path, threshold: float = config.SCENE_THRESHOLD) -> list[float]:
    """Timestamps (s) where the picture changes a lot, e.g. a new list item appears."""
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video), "-an",
         "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", proc.stderr)]


def pick_timestamps(dur: float, cuts: list[float], n: int, settle: float = 0.6) -> list[float]:
    """Choose up to n frame times: just after scene cuts (text has settled), topped up
    with evenly spaced times so long static shots are still covered."""
    cand = [min(c + settle, dur - 0.1) for c in cuts]
    if len(cand) > n:  # too many cuts: keep an evenly spread subset
        step = len(cand) / n
        cand = [cand[int(i * step)] for i in range(n)]
    for i in range(n):  # top up with even samples not too close to existing ones
        if len(cand) >= n:
            break
        t = dur * (i + 0.5) / n
        if all(abs(t - c) > dur / (2 * n) for c in cand):
            cand.append(t)
    return sorted(cand)[:n]


def read_screen_text(video: Path) -> str:
    client = ollama.Client(host=config.OLLAMA_HOST)
    seen: list[str] = []
    for frame in sample_frames(video):
        resp = client.chat(
            model=config.VISION_MODEL,
            messages=[{"role": "user", "content": PROMPT, "images": [str(frame)]}],
            options={"temperature": 0},
        )
        for line in resp["message"]["content"].splitlines():
            line = line.strip(" -*\t")
            if line and line.upper() != "NONE" and line not in seen:
                seen.append(line)
    # Free memory before the text model loads (important on 16 GB)
    client.generate(model=config.VISION_MODEL, prompt="", keep_alive=0)
    return "\n".join(seen)
