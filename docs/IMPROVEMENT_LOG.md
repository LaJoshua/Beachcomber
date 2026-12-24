# Beachcomber Improvement Log

Tracks every problem found, what was changed, whether it was fixed, and whether the change
actually made the system better (measured against a baseline, not assumed).

## How to use this log

- Each problem gets an ID (`BC-###`) and an entry below.
- **Baseline** = how the system behaved before the change. **Result** = after.
- **Verdict** is one of: ✅ Better · ➖ No change · ❌ Worse · ⏳ Not measured yet.
- Benchmark videos are re-run after each change so results are comparable.

## Summary

| ID | Problem | Status | Verdict |
|---|---|---|---|
| BC-001 | TikTok blocks downloads from cloud dev server | Won't fix (environment only) | — |
| BC-002 | Linux transcription fallback crashed (PyAV version clash) | Fixed | ✅ Better |
| BC-003 | Speech-to-text mishears product names ("Ollama" → "Adama", "affectUI" → "Effect UI", "Kobra" → "Cobra", "shadcn" → "Shad Cien") | Improved by link lookup (`Cobra` → `kobra.systems`, `BUI` → `beui.dev`); still open for `Effect UI` vs `affectUI` | ✅ Better |
| BC-004 | `tools` empty on "top 10 list" videos | Fixed (verified on M1: 10/10 libraries in 37 s) | ✅ Better |
| BC-005 | Cards lack clickable URLs/repos when videos only say tool names | Fixed (`scanner/resolve.py` web + GitHub lookup) | ✅ Better |
| BC-006 | `problem_solved` returned empty in v0.2 | Fixed (verified on M1) | ✅ Better |
| BC-007 | Link resolver occasionally accepts unrelated GitHub repos with similar acronyms (`Effect UI` → `EffectiveAndroidUI`, `beUI` → `dxq613/bui`) | Tightened prompt + `yahoo` fallback; monitoring | ⏳ |
| BC-008 | Keyword-only search misses vague memories and FTS5 breaks on punctuation; no way to batch-import 1,000+ saved videos | Fixed on `feat/step2-batch-vector-search` (local `nomic-embed-text` hybrid search + TikTok/IG export queue) | ✅ Better |

## Benchmark videos

| # | Video | Why it's a good test |
|---|---|---|
| V1 | [@artofthepossible.ai: 10 UI libraries](https://www.tiktok.com/@artofthepossible.ai/video/7721200396089281798) | List video: many names, each on screen briefly |
| V0 | Synthetic test clip (dev server only) | Known ground truth: `ollama/ollama` on screen + spoken |

### Measurements

| Run | Video | Time | Topic | Tools found | Repos | URLs | Notes |
|---|---|---|---|---|---|---|---|
| v0.1 baseline, cold (Mac M1 16 GB) | V1 | 152 s | ✅ Correct | ❌ 0 of 10 | 0 | 2 bare domains | First-run model loads; library names missing |
| v0.1 baseline, warm (Mac M1 16 GB) | V1 | 108 s | ✅ Correct | ❌ 0 of 10 | 0 | 2 bare domains | Warm-cache M1 speed baseline |
| v0.2 `recard` (Mac M1 16 GB) | V1 (card step) | 37 s | ✅ Correct | ✅ 10 of 10 (+2) | 0 | 2 bare domains | All 10 libraries itemized; `problem_solved` empty (BC-006) |
| v0.3 `resolve` (dev CPU, `qwen3:8b`) | V1 (resolve step) | 405 s (CPU) | — | 10 of 10 (+2) | 0 | 10 verified HTTPS URLs | Zero hallucinations |
| v0.3.1 `recard` + `resolve` (Mac M1 16 GB) | V1 (card + resolve) | 127 s | ✅ Correct | ✅ 10 of 10 (+2) | 6 (4 exact, 2 false positives) | 8 HTTPS URLs | Auto-corrected `HorizonX`, `beUI`, `Kobra`, `Evil Charts`; `problem_solved` filled; `Jakubantalik/Libraries.dev`, `ERCamilo/bencho`, `Jakubantalik/transitions.dev`, `legions-developer/evilcharts` exact |

---

## Entries

### BC-001: TikTok blocks downloads from the cloud dev server
- **Found:** 2026-12-23, during first test on the remote dev machine.
- **Problem:** yt-dlp error "Your IP address is blocked from accessing this post".
- **Cause:** TikTok blocks datacenter IPs. Home connections are not affected.
- **Change:** None. Testing on the dev server uses local video files instead
  (`python -m scanner process ./video.mp4`, added in v0.1).
- **Result:** Confirmed downloads work on the Mac (V1 downloaded fine).
- **Verdict:** — (not a product bug)

### BC-002: Linux transcription fallback crashed
- **Found:** 2026-12-23, first end-to-end run on the dev server.
- **Problem:** `TypeError: open() got an unexpected keyword argument 'metadata_errors'` in faster-whisper.
- **Cause:** faster-whisper's audio decoder is incompatible with the installed PyAV version.
- **Change:** `scanner/transcribe.py` now decodes audio with ffmpeg into a numpy array and
  hands that to faster-whisper, bypassing PyAV entirely. (Mac path uses mlx-whisper and was never affected.)
- **Result:** Synthetic clip transcribed and processed end-to-end in 137 s on CPU.
- **Verdict:** ✅ Better (crash → working)

### BC-003: Speech-to-text mishears product names
- **Found:** 2026-12-23, synthetic test (`qwen3:1.7b` / whisper `small`), and confirmed on V1 on the Mac (`mlx-whisper`).
- **Problem:** Spoken names get misheard: "Ollama" → "Adama", "affectUI" → "Effect UI", "Kobra" → "Cobra", "shadcn" → "Shad Cien".
- **Cause:** Speech recognition doesn't know niche library names.
- **Change:** Added a rule in `scanner/card.py` telling the LLM to prefer on-screen spellings when available and fix obvious tech mis-hearings.
- **Result:** On V1 with `qwen3:8b`, the model still kept the transcript spellings (`Effect UI`, `Cobra`, `Shad Cien`) despite `affectUI` and `Kobra` appearing in `screen_text`.
- **Next:** Will likely be resolved cleanly once optional link/GitHub lookup or a dedicated spelling-reconciliation pass is added.
- **Verdict:** ⏳ (still open)

### BC-004: `tools` empty on "top 10 list" videos
- **Found:** 2026-12-23, V1 on the Mac.
- **Problem:** The video lists 10 UI libraries; the card's `tools` field came back empty.
- **Diagnosis:** Inspected V1 `transcript` and `screen_text`:
  - All 10 library names were present in the transcript, so the primary bug was the LLM summarizing instead of enumerating them.
  - Only 4 of 10 items appeared in `screen_text` because 6 evenly spaced frames missed most 5-second segments.
- **Change:**
  - `scanner/card.py`: Added an itemized `mentions` array generated *first* in the JSON schema (before `summary`), and populated `tools` / `urls` from it.
  - `scanner/vision.py` & `scanner/config.py`: Replaced fixed-interval sampling with ffmpeg scene-change detection (`pick_timestamps`, up to 10 frames by default).
  - `scanner/cli.py`: Added `python -m scanner recard` to rebuild cards from saved transcripts without re-downloading.
- **Result:**
  - **Card A/B test on V1 (`qwen3:8b`, dev CPU):** Old = **0 of 10** tools (66 s); New = **10 of 10** libraries + Astra 6.3 + Claude Code (159 s on CPU because of the longer structured output; Mac M1 GPU time pending).
  - **Scene-change test (synthetic 10-item list video):** Old fixed 6 frames hit 6 of 10 items; new scene-change sampling hit **10 of 10** items.
- **Remaining:** Re-run full V1 on the MacBook Pro M1 to verify end-to-end runtime stays within 1.5× baseline.
- **Verdict:** ✅ Better (0/10 → 10/10 tools extracted; verified in 37 s on M1)

### BC-005: Cards lack clickable URLs/repos when videos only say tool names
- **Found:** 2026-12-23, V1 `recard` run on the Mac.
- **Problem:** Even after extracting all 10 UI library names, only 2 bare domains (`Libraries.dev`, `transitions.dev`) had URLs because the creator only spoke the other names.
- **Change:**
  - Added `scanner/resolve.py`: free, no-API-key lookup (direct HTTPS domain check + `ddgs` Bing/DuckDuckGo search + public GitHub repo search), followed by one batched local `qwen3:8b` verification pass.
  - Programmatic guardrail: every accepted `url` and `repo` must appear verbatim in that mention's fetched search candidates (prevents hallucinated links).
  - Wired into `process`, `recard` (toggleable via `--no-resolve` / `SCANNER_RESOLVE=0`), and a new standalone `python -m scanner resolve` command.
- **Result:** On V1 (12 mentions), resolved **9 of 10 UI libraries + Claude Code = 10 verified HTTPS URLs** (`ui.effect.website`, `horizonx.so`, `libraries.dev`, `bencho.dev/sounds`, `beui.dev`, `transitions.dev`, `uiarc.dev`, `kobra.systems`, `evilcharts.com`, `code.claude.com/docs/en/overview`), with zero hallucinated links (`Board UI` and `Astra 6.3` left blank).
- **Caveats:** Unauthenticated GitHub search caps at 10 req/min (can set `GITHUB_TOKEN` for higher limits), and `Effect UI` matched `ui.effect.website` instead of on-screen `affectUI` (`affectui.com`).
- **Verdict:** ✅ Better (2 bare domains → 10 verified HTTPS URLs)

### BC-006: `problem_solved` returned empty in v0.2
- **Found:** 2026-12-23, V1 `recard` run on the Mac.
- **Problem:** `problem_solved` was `""` even though v0.1 populated it.
- **Cause:** `problem_solved` had `default=""` and was placed at the end of the JSON schema after the long `mentions` and `keywords` lists.
- **Change:** Removed `default=""` (made it required) and moved `problem_solved` directly after `summary` in `scanner/card.py`.
- **Result:** Verified populated on M1 v0.3.1 (`UI development for AI applications, including animations, interactions, and integration with AI tools.`).
- **Verdict:** ✅ Better

### BC-007: Unrelated GitHub repos matched on short/similar names
- **Found:** 2026-12-23, V1 `recard` + `resolve` run on the Mac.
- **Problem:** `Effect UI` matched `pedrovgs/EffectiveAndroidUI` (an Android Java library) and `beUI` matched `dxq613/bui` (unrelated repo).
- **Cause:** GitHub search queries by name alone and `qwen3:8b` was too permissive when picking a repo candidate. Also, `ddgs` retried dead backends (`duckduckgo`, `brave`, `startpage`) instead of `yahoo`, which worked cleanly on the Mac.
- **Change:** Switched web search fallback order in `scanner/resolve.py` to `bing → yahoo → duckduckgo` and tightened the resolver prompt to reject repos that don't match the same product/platform.
- **Verdict:** ⏳ (monitoring on next run)

### BC-008: Vague-memory search & 1,000+ video batch import (Step 2)
- **Found:** 2026-12-24, roadmap milestone on branch `feat/step2-batch-vector-search`.
- **Problem:** FTS5 keyword search misses paraphrases ("remembering old bash commands across computers" vs "Atuin shell history") and threw syntax errors on punctuation (`C++ / evilcharts?!`). No resumable way to ingest TikTok/Instagram JSON exports.
- **Change:**
  - `scanner/embed.py` + `scanner/db.py`: Local embeddings via Ollama (`nomic-embed-text`, stored as L2-normalized `float32` BLOBs in SQLite, searched via numpy dot product — zero native SQLite extension issues), Reciprocal Rank Fusion hybrid search, safe FTS5 tokenization, and automatic `mentions` column migration for existing DBs.
  - `scanner/importer.py`: Parses TikTok JSON (`Activity` & `Your Activity`, `tiktokv.com` normalization), Instagram JSON (`saved_posts.json` / `saved_collections.json` or unzipped export directory), and `.txt`/`.csv` lists with canonical-ID deduplication.
  - `scanner/batch.py` + `scanner/cli.py`: Resumable SQLite `queue` table, `import`, `batch` (Ctrl+C safe, polite delay, ETA, skips photo-only/deleted posts vs retries transient failures), `reindex`, `status`, and hybrid `search`.
- **Result:** Verified end-to-end on dev machine: old-schema DB migrated cleanly; 3 cards embedded in 0.6 s; 4/4 vague-memory and punctuation queries ranked the exact target video #1 (cosine similarities 0.63–0.75); TikTok + Instagram export parsers and dedup passed all assertions.
- **Verdict:** ✅ Better (keyword-only + single URL → hybrid semantic search + resumable batch queue)
