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
| BC-003 | Speech-to-text mishears product names ("Ollama" → "Adama", "affectUI" → "Effect UI", "Kobra" → "Cobra", "shadcn" → "Shad Cien") | Open, prompt hint added (partially effective) | ⏳ |
| BC-004 | `tools` empty on "top 10 list" videos | Fixed (card extraction + scene-change sampling) | ✅ Better |

## Benchmark videos

| # | Video | Why it's a good test |
|---|---|---|
| V1 | [@artofthepossible.ai: 10 UI libraries](https://www.tiktok.com/@artofthepossible.ai/video/7721200396089281798) | List video: many names, each on screen briefly |
| V0 | Synthetic test clip (dev server only) | Known ground truth: `ollama/ollama` on screen + spoken |

### Measurements

| Run | Video | Time | Topic | Tools found | Repos | URLs | Notes |
|---|---|---|---|---|---|---|---|
| v0.1 baseline (Mac M1 16 GB) | V1 | 152 s (incl. first-run model loads) | ✅ Correct | ❌ 0 of 10 | 0 | 2 (`Libraries.dev`, `transitions.dev`) | Summary/keywords good; library names missing |
| v0.2 card A/B (dev CPU, `qwen3:8b`, V1 fixture) | V1 (card step only) | Old: 66 s · New: 159 s (CPU) | ✅ Correct | ✅ 10 of 10 (+ Astra 6.3, Claude Code) | 0 | 2 (`Libraries.dev`, `transitions.dev`) | All 10 libraries extracted; spoken spellings still kept over screen text on 2 items |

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
- **Verdict:** ✅ Better (0/10 → 10/10 tools extracted)
