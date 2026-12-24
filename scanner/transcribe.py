"""Speech-to-text. Uses mlx-whisper on Apple Silicon (GPU), faster-whisper elsewhere."""
import platform
import subprocess
import tempfile
from pathlib import Path

from . import config


def _extract_audio(video: Path) -> Path:
    out = Path(tempfile.mkdtemp()) / "audio.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
         "-vn", "-ac", "1", "-ar", "16000", str(out)],
        check=True,
    )
    return out


def transcribe(video: Path) -> str:
    try:
        audio = _extract_audio(video)
    except subprocess.CalledProcessError:
        return ""  # no audio track

    if platform.system() == "Darwin" and platform.machine() == "arm64":
        import mlx_whisper
        result = mlx_whisper.transcribe(str(audio), path_or_hf_repo=config.WHISPER_MODEL)
        return result.get("text", "").strip()

    from faster_whisper import WhisperModel
    model = WhisperModel(config.WHISPER_FALLBACK_SIZE, device="auto", compute_type="int8")
    segments, _ = model.transcribe(str(audio), vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()
