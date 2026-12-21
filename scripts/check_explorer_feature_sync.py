#!/usr/bin/env python3
"""check_explorer_feature_sync.py — Fail-closed Obsidian Signal feature-tab & exposure gate (P3).

Delegates to :mod:`agentteams.explorer_sync` so the reusable validation logic lives
in ``agentteams`` and stays uniform across downstream repositories.

    python3 scripts/check_explorer_feature_sync.py --check
    python3 scripts/check_explorer_feature_sync.py --json
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from agentteams.explorer_sync import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
