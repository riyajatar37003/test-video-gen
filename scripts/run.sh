#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# An optional local CA bundle lets Python verify enterprise TLS proxies.
if [ -z "${SSL_CERT_FILE:-}" ] && [ -f "$ROOT/.runtime/ca-bundle.pem" ]; then
  export SSL_CERT_FILE="$ROOT/.runtime/ca-bundle.pem"
fi
# The standard HTTP downloader works with TLS-inspecting corporate networks.
export HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}"
# Large weights can exceed the Hub client's 10-second TLS handshake timeout.
export HF_HUB_DOWNLOAD_TIMEOUT="${HF_HUB_DOWNLOAD_TIMEOUT:-120}"
export HF_HUB_ETAG_TIMEOUT="${HF_HUB_ETAG_TIMEOUT:-60}"
exec uv run --python cpython-3.12-macos-aarch64 --no-sync uvicorn studio.app:app --host 127.0.0.1 --port 8000
