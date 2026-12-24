# Beachcomber

Turn your saved TikTok / Instagram tech videos into a searchable, fully local knowledge base.
Describe what you vaguely remember → get the video link plus the repo / website it talked about.

Everything runs on your Mac: **Ollama** (Qwen models), **mlx-whisper**, **SQLite**. No paid APIs.

## Pipeline

```
link / export → yt-dlp download → mlx-whisper transcript
                                → Qwen2.5-VL reads on-screen text (scene-change frames)
                                → Qwen3 builds a knowledge card (itemized mentions, summary, keywords)
                                → Link lookup resolves official URLs & GitHub repos (optional, no API key)
                                → nomic-embed-text vector embedding
                                → SQLite (FTS5 keyword + float32 vector hybrid search + batch queue)
```

## Setup (Apple Silicon Mac)

```bash
git clone https://github.com/LaJoshua/Beachcomber.git
cd Beachcomber
./setup_mac.sh
source .venv/bin/activate
```

## Usage

### Single video
```bash
# Process one video (downloads, transcribes, reads screen, builds card, resolves links, embeds)
python -m scanner process "https://www.tiktok.com/@creator/video/1234567890"

# Instagram usually needs your browser login cookies
python -m scanner process "https://www.instagram.com/reel/XXXX/" --cookies safari

# Stay 100% offline (skip online URL/GitHub lookup) or skip vision
python -m scanner process "<url>" --no-resolve
python -m scanner process "<url>" --no-vision
```

### Batch import (TikTok & Instagram data exports)
Request your JSON data export from TikTok (*Settings → Privacy → Download your data → JSON*)
or Instagram (*Settings → Accounts Center → Download your information → JSON*), unzip it, then:

```bash
# Preview what will be imported (accepts a JSON file, unzipped export folder, .txt, or .csv)
python -m scanner import ~/Downloads/tiktok_export --dry-run

# Queue all saved/favorited videos (automatically skips duplicates and already-processed videos)
python -m scanner import ~/Downloads/user_data_tiktok.json
python -m scanner import ~/Downloads/instagram_export_folder

# Process a small test batch first, then run the full queue (Ctrl+C safe; resumes where it left off)
python -m scanner batch --limit 5
python -m scanner batch --platform tiktok
python -m scanner batch --platform instagram --cookies safari

# Check library + queue progress, or retry transient failures
python -m scanner status
python -m scanner batch --retry-failed
```

### Search & maintenance
```bash
# Hybrid semantic + keyword search (describe what you vaguely remember)
python -m scanner search "that tool that plays fun click sounds on buttons"
python -m scanner search "evilcharts" --mode keyword
python -m scanner search "remembering old bash commands" --mode semantic

# Embed any previously processed videos that don't have vectors yet
python -m scanner reindex

# Rebuild cards from saved transcripts or resolve links on existing cards
python -m scanner recard -v
python -m scanner resolve -v
```

Cards are saved to `data/cards/*.json` and `data/scanner.db`. Videos are deleted after
processing unless you pass `--keep-video`.

## Tuning for 16 GB RAM

Models are loaded one at a time and unloaded after each step. Override via env vars:

| Variable | Default | Lighter / offline option |
|---|---|---|
| `SCANNER_TEXT_MODEL` | `qwen3:8b` | `qwen3:4b` |
| `SCANNER_VISION_MODEL` | `qwen2.5vl:7b` | `qwen2.5vl:3b` |
| `SCANNER_EMBED_MODEL` | `nomic-embed-text` | `bge-m3` |
| `SCANNER_MAX_FRAMES` | `10` | `4` |
| `SCANNER_RESOLVE` | `1` | `0` (disable online link lookup) |

## Improvement log

Problems, changes, fixes and before/after results are tracked in [docs/IMPROVEMENT_LOG.md](docs/IMPROVEMENT_LOG.md).

## Roadmap

1. ✅ Single video → knowledge card + link resolution
2. ✅ Batch import from Instagram/TikTok data export + local hybrid vector search
3. Search agent (local Qwen with tools) exposed as an MCP server
4. Share-to-capture (phone shortcut / Telegram bot) for new saves
