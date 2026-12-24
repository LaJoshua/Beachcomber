"""Central settings. Override any value with an environment variable."""
import os
from pathlib import Path

ROOT = Path(os.getenv("SCANNER_HOME", Path(__file__).resolve().parent.parent))
DATA_DIR = ROOT / "data"
VIDEO_DIR = DATA_DIR / "videos"
CARD_DIR = DATA_DIR / "cards"
DB_PATH = DATA_DIR / "scanner.db"

# Models (sized for a 16 GB Apple Silicon Mac; loaded one at a time)
TEXT_MODEL = os.getenv("SCANNER_TEXT_MODEL", "qwen3:8b")
VISION_MODEL = os.getenv("SCANNER_VISION_MODEL", "qwen2.5vl:7b")
EMBED_MODEL = os.getenv("SCANNER_EMBED_MODEL", "nomic-embed-text")
# mlx-whisper model on Mac; faster-whisper model size elsewhere
WHISPER_MODEL = os.getenv("SCANNER_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")
WHISPER_FALLBACK_SIZE = os.getenv("SCANNER_WHISPER_FALLBACK", "small")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")

# Up to this many frames are read for on-screen text, chosen at scene changes
MAX_FRAMES = int(os.getenv("SCANNER_MAX_FRAMES", "10"))
SCENE_THRESHOLD = float(os.getenv("SCANNER_SCENE_THRESHOLD", "0.3"))
FRAME_WIDTH = int(os.getenv("SCANNER_FRAME_WIDTH", "768"))

# Optional link resolution (set SCANNER_RESOLVE=0 or pass --no-resolve to stay 100% offline)
RESOLVE_LINKS = os.getenv("SCANNER_RESOLVE", "1").lower() not in ("0", "false", "no")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")

for d in (DATA_DIR, VIDEO_DIR, CARD_DIR):
    d.mkdir(parents=True, exist_ok=True)
