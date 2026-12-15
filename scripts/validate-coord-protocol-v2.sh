#!/usr/bin/env bash
# Location-agnostic post-production validator for agentteams-coord Protocol v2
# (Phase A P1-P3, Persistent Task-Owner Routing P5, Cross-Provider 3h/5m Stale Watchdog,
# and optional --live read-only host bus/daemon health check).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

PY_BIN=""
for candidate in \
  "${PYTHON:-}" \
  "/opt/homebrew/bin/python3.13" \
  "/opt/homebrew/bin/python3" \
  "$(command -v python3 2>/dev/null || true)"; do
  if [[ -n "${candidate}" && -x "${candidate}" ]]; then
    if "${candidate}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PY_BIN="${candidate}"
      break
    fi
  fi
done

if [[ -z "${PY_BIN}" ]]; then
  echo "ERROR: Python >= 3.11 not found. Set PYTHON=/path/to/python3.11+ and retry." >&2
  exit 1
fi

echo "==> Running agentteams-coord Protocol v2 post-production validation (${PY_BIN})"
cd "${REPO_ROOT}"
PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}" "${PY_BIN}" -m agentteams._coord_postprod_validate "$@"
