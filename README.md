# Beachcomber

Turn your saved TikTok / Instagram tech videos into a searchable, fully local knowledge base.
Describe what you vaguely remember → get the video link plus the repo / website it talked about.

Everything runs on your Mac: **Ollama** (Qwen models), **mlx-whisper**, **SQLite**. No paid APIs.

## Pipeline

```
link → yt-dlp download → mlx-whisper transcript
                       → Qwen2.5-VL reads on-screen text (scene-change frames)
                       → Qwen3 builds a knowledge card (itemized mentions, summary, keywords)
                       → Link lookup resolves official URLs & GitHub repos (optional, no API key)
                       → SQLite (+ FTS5 keyword index)
```

## Setup (Apple Silicon Mac)

```bash
git clone https://github.com/LaJoshua/Beachcomber.git
cd Beachcomber
./setup_mac.sh
source .venv/bin/activate
```

## Usage

```bash
# Process one video (downloads, transcribes, reads screen, builds card, resolves links)
python -m scanner process "https://www.tiktok.com/@creator/video/1234567890"

# Instagram usually needs your browser login cookies
python -m scanner process "https://www.instagram.com/reel/XXXX/" --cookies safari

# Stay 100% offline (skip online URL/GitHub lookup) or skip vision
python -m scanner process "<url>" --no-resolve
python -m scanner process "<url>" --no-vision

# Rebuild cards from saved transcripts or resolve links on existing cards
python -m scanner recard -v
python -m scanner resolve -v

# Keyword search what you've processed
python -m scanner search "terminal ai autocomplete"
```

Cards are saved to `data/cards/*.json` and `data/scanner.db`. Videos are deleted after
processing unless you pass `--keep-video`.

## Tuning for 16 GB RAM

Models are loaded one at a time and unloaded after each step. Override via env vars:

| Variable | Default | Lighter / offline option |
|---|---|---|
| `SCANNER_TEXT_MODEL` | `qwen3:8b` | `qwen3:4b` |
| `SCANNER_VISION_MODEL` | `qwen2.5vl:7b` | `qwen2.5vl:3b` |
| `SCANNER_MAX_FRAMES` | `10` | `4` |
| `SCANNER_RESOLVE` | `1` | `0` (disable online link lookup) |

## Improvement log

Problems, changes, fixes and before/after results are tracked in [docs/IMPROVEMENT_LOG.md](docs/IMPROVEMENT_LOG.md).

## Roadmap

1. ✅ Single video → knowledge card
2. Batch import from Instagram/TikTok data export + vector search
3. Search agent (local Qwen with tools) exposed as an MCP server
4. Share-to-capture (phone shortcut / Telegram bot) for new saves
