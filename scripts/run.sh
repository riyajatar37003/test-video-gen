#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec uv run --python cpython-3.12-macos-aarch64 --no-sync uvicorn studio.app:app --host 127.0.0.1 --port 8000
