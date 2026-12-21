#!/usr/bin/env bash
# Reusable pre-release / local Obsidian Explorer & API docs synchronization check (P2).
set -euo pipefail

PROJECT_ROOT="${1:-.}"
if command -v agentteams >/dev/null 2>&1; then
  exec agentteams --check-docs-sync --project "$PROJECT_ROOT"
fi
exec python3 -m agentteams.explorer_sync --full-docs-sync --check --project "$PROJECT_ROOT"
