"""Read on-screen text (repo names, URLs, commands) from sampled frames with a local VLM."""
import json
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
    tmp = Path(tempfile.mkdtemp())
    frames = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        out = tmp / f"frame_{i:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
             "-frames:v", "1", "-vf", f"scale={config.FRAME_WIDTH}:-2", str(out)],
            check=False,
        )
        if out.exists():
            frames.append(out)
    return frames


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
