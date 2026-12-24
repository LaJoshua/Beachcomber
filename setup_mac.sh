#!/usr/bin/env bash
# One-time setup for an Apple Silicon Mac (tested target: M1, 16 GB).
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v brew >/dev/null; then
  echo "Homebrew is required: https://brew.sh" && exit 1
fi

echo "==> Installing system tools (ffmpeg, python, ollama)"
brew install ffmpeg python@3.12 ollama

echo "==> Starting Ollama in the background"
brew services start ollama || (ollama serve >/dev/null 2>&1 &)
sleep 3

echo "==> Pulling local models (~11 GB total, one-time)"
ollama pull qwen3:8b
ollama pull qwen2.5vl:7b
ollama pull nomic-embed-text

echo "==> Creating Python virtual environment"
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo
echo "✅ Setup complete. Try:"
echo "   source .venv/bin/activate"
echo "   python -m scanner process 'https://www.tiktok.com/@user/video/123'"
