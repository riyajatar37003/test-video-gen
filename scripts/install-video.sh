#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/.runtime/ltx-2-mlx"
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv/getting-started/installation/" >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first: brew install ffmpeg" >&2; exit 1; }
if [ ! -d "$RUNTIME/.git" ]; then
  mkdir -p "$ROOT/.runtime"
  git clone --depth 1 --branch v0.19.1 https://github.com/dgrauet/ltx-2-mlx.git "$RUNTIME"
fi
uv sync --project "$RUNTIME" --python cpython-3.12-macos-aarch64
echo "Video engine installed. First render downloads ~12 GB for q4 and ~8 GB for the Gemma text encoder."
