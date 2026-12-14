#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
"${PYTHON:-python3}" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --no-fund --no-audit
mkdir -p input runs
if [[ -z "${WALKFRAME_CHANNEL:-}" ]] && [[ ! -d "/Applications/Google Chrome.app" ]] && ! command -v google-chrome >/dev/null; then
  .venv/bin/python -m playwright install chromium
fi
printf '%s\n' 'Ready. Activate with source .venv/bin/activate'
