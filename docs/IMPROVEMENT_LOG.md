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
| BC-003 | Small models mishear product names ("Ollama" → "Adama") | Open, monitoring | ⏳ |
| BC-004 | `tools` empty on "top 10 list" videos | Open, diagnosing | ⏳ |

## Benchmark videos

| # | Video | Why it's a good test |
|---|---|---|
| V1 | [@artofthepossible.ai: 10 UI libraries](https://www.tiktok.com/@artofthepossible.ai/video/7721200396089281798) | List video: many names, each on screen briefly |
| V0 | Synthetic test clip (dev server only) | Known ground truth: `ollama/ollama` on screen + spoken |

### Baseline: v0.1 on MacBook Pro M1, 16 GB (2026-12-23)

| Video | Time | Topic | Tools found | Repos | URLs | Notes |
|---|---|---|---|---|---|---|
| V1 | 152 s (incl. first-run model loads) | ✅ Correct | ❌ 0 of ~10 | 0 | 2 (`Libraries.dev`, `transitions.dev`) | Summary/keywords good; library names missing |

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

### BC-003: Small models mishear product names
- **Found:** 2026-12-23, synthetic test with `qwen3:1.7b` / whisper `small`.
- **Problem:** Keywords included "Adama" instead of "Ollama".
- **Cause:** Small speech model + robotic TTS audio. Repo was still correct because it was read from the screen.
- **Change:** None yet. Mac uses whisper large-v3-turbo + qwen3:8b, which should do better.
- **Next:** Watch real Mac runs. If it recurs, have the card step prefer on-screen spellings over spoken ones.
- **Verdict:** ⏳

### BC-004: `tools` empty on "top 10 list" videos
- **Found:** 2026-12-23, V1 on the Mac.
- **Problem:** The video lists ~10 UI libraries; the card's `tools` field is empty.
- **Suspected causes:**
  1. Only 6 evenly spaced frames sampled; each item is on screen ~5 s, so most are missed.
  2. The LLM summarized ("a list of 10 libraries") instead of enumerating names.
- **Diagnosis:** Pending. Inspect `transcript` and `screen_text` in the V1 card JSON.
- **Planned change:**
  - Scene-change frame sampling instead of fixed intervals.
  - Stricter extraction prompt: list every named product/library/site individually.
  - Optional link resolution (web/GitHub lookup) to turn names into verified URLs.
- **Success criteria:** V1 finds ≥ 8 of 10 library names with no large slowdown (≤ 1.5× baseline time).
- **Verdict:** ⏳
