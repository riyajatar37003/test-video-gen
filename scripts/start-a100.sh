#!/usr/bin/env bash
# Package only the CUDA worker and submit it through the user's Element AI toolkit.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOL="${EAI_GPU_SCRIPT:-/Users/riyaj.atar/Documents/offglide/my-paper/gpu/eai_gpu.sh}"
[[ -x "$TOOL" ]] || { echo "Element AI toolkit not found: $TOOL" >&2; exit 1; }
mkdir -p "$ROOT/.runtime"
BUNDLE="$(mktemp -d "$ROOT/.runtime/frameforge-a100.XXXXXX")"
trap 'rm -r "$BUNDLE"' EXIT
chmod 755 "$BUNDLE"
mkdir "$BUNDLE/a100_worker"
cp "$ROOT/a100_worker/"{__init__,app,inference}.py "$BUNDLE/a100_worker/"
cp "$ROOT/a100_worker/requirements.txt" "$BUNDLE/a100_worker/requirements.txt"

export EAI_GPU_MODEL=A100
export EAI_GPU_MEM=80
export EAI_GPU=1
export EAI_CPU="${EAI_CPU:-16}"
export EAI_MEM="${EAI_MEM:-128}"
export EAI_MAX_HOURS="${EAI_MAX_HOURS:-4}"
export EAI_TUNNEL=1
export EAI_IMAGE="${EAI_IMAGE:-vllm/vllm-openai:latest}"
"$TOOL" submit frameforge_a100_cuda "$BUNDLE" -- \
  bash -c 'set -e; export HF_HOME="${HF_HOME:-$(dirname "$(dirname "$(dirname "$OUT")")")/.hf_cache}"; python3 --version; python3 -m pip install -r a100_worker/requirements.txt; exec python3 -m uvicorn a100_worker.app:app --host 0.0.0.0 --port 8000'
