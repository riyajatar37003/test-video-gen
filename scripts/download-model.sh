#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/.runtime/ltx-2-mlx"
MODEL="${1:-ltx-2.3-q4}"

case "$MODEL" in
  ltx-2.3-q4|ltx-2.3-q8) ;;
  *) echo "Usage: bash scripts/download-model.sh [ltx-2.3-q4|ltx-2.3-q8]" >&2; exit 2 ;;
esac

if [ ! -x "$RUNTIME/.venv/bin/python" ]; then
  echo "Video runtime missing. Run bash scripts/install-video.sh first." >&2
  exit 1
fi
if [ -z "${SSL_CERT_FILE:-}" ] && [ -f "$ROOT/.runtime/ca-bundle.pem" ]; then
  export SSL_CERT_FILE="$ROOT/.runtime/ca-bundle.pem"
fi
export HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}"
export HF_HUB_DOWNLOAD_TIMEOUT="${HF_HUB_DOWNLOAD_TIMEOUT:-120}"
export HF_HUB_ETAG_TIMEOUT="${HF_HUB_ETAG_TIMEOUT:-60}"

cd "$ROOT"
"$RUNTIME/.venv/bin/python" - "$MODEL" "$RUNTIME" <<'PY'
from pathlib import Path
import subprocess
import sys

from studio.download_model import download_snapshot
from studio.pipeline import model_download_command

model, runtime = sys.argv[1], Path(sys.argv[2])
destination = runtime.parent / "models" / model
if not destination.is_dir():
    print(f"Downloading one-stage {model} weights to the Hugging Face cache...", flush=True)
    subprocess.run(model_download_command(model, runtime), check=True)
else:
    print(f"Video weights already available at {destination}", flush=True)

print("Checking the shared Gemma text encoder...", flush=True)
text_encoder = download_snapshot("mlx-community/gemma-3-12b-it-4bit", ["*"])
print(f"Text encoder ready at {text_encoder}", flush=True)
print(f"Video model ready at {destination}", flush=True)
PY
