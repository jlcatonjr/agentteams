#!/usr/bin/env bash
# Location-agnostic host upgrade + launchd coord-daemon reload script for agentteams v1.6.0.
# Upgrades the host pipx agentteams install from the local repo (or PyPI/tag when passed),
# regenerates ~/Library/LaunchAgents/com.agentteams.coord-daemon.plist with --stale-watchdog,
# reloads the launchd agent, and runs the --live post-production validator.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PLIST_PATH="${HOME}/Library/LaunchAgents/com.agentteams.coord-daemon.plist"
LABEL="com.agentteams.coord-daemon"
INSTALL_SPEC="${1:-${REPO_ROOT}}"

echo "==> 1) Upgrading pipx agentteams from: ${INSTALL_SPEC}"
pipx install --force "${INSTALL_SPEC}"

PIPX_PY="${HOME}/.local/pipx/venvs/agentteams/bin/python3"
if [[ ! -x "${PIPX_PY}" ]]; then
  echo "ERROR: Expected pipx python at ${PIPX_PY}" >&2
  exit 1
fi

echo "==> 2) Regenerating ${PLIST_PATH} with --idle-wakeup --stale-watchdog --execute"
mkdir -p "$(dirname "${PLIST_PATH}")"
"${PIPX_PY}" -m agentteams.coord_daemon \
  --emit-launchd-plist \
  --idle-wakeup \
  --stale-watchdog \
  --execute > "${PLIST_PATH}"

echo "==> 3) Reloading launchd agent ${LABEL}"
launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "${PLIST_PATH}"
launchctl kickstart -k "gui/$(id -u)/${LABEL}" 2>/dev/null || true

echo "==> 4) Waiting 3s for heartbeat and running post-production validator (--live)"
sleep 3
bash "${REPO_ROOT}/scripts/validate-coord-protocol-v2.sh" --live
