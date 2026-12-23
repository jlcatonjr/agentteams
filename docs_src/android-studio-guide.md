# Android Studio Integration Guide (`--ide android-studio`)

`agentteams` supports Android Studio **2026.2.3+** via an **IDE overlay** (`--ide android-studio`) and **`--doctor` workspace diagnostics**, paired with existing multi-agent frameworks (`claude`, `codex`, `antigravity`).

> **Official Downloads:** [Android Studio (`2026.2.3+`)](https://developer.android.com/studio) · [Claude Code JetBrains / Android Studio Plugin (`27310`)](https://plugins.jetbrains.com/plugin/27310-claude-code) · [Posit Positron IDE](https://positron.posit.co/download.html) · Back to [Getting Started](getting-started.md) and [Multi-IDE Overlays](ide-overlays-guide.md).

## Why an IDE Overlay (Not a Bespoke Multi-Agent Adapter)

Android Studio's built-in Gemini agent (`android-studio-agent-v2`) does not execute isolated per-role subagents with `tools:` grants or `PreToolUse` hooks. Flattening multi-agent roles into `AGENTS.md` would weaken Constitutional Core C-3 and C-5. Instead, the overlay emits inert Android Studio configuration examples alongside your existing `claude` / `codex` / `antigravity` team.

## Usage

```bash
agentteams --ide android-studio --project /path/to/android-project --team-id my-team
agentteams --doctor --project /path/to/android-project
```

`--ide android-studio` writes **inert examples only** under `.android-studio/`:
- `.android-studio/mcp.agentteams.example.json`
- `.android-studio/aiexclude.agentteams.example`
- `.android-studio/README.md`

It **never** modifies `~/`, `<PathManager.getConfigDir()>/mcp.json`, `~/.android/studio/agent/acp.json`, or an existing repo-root `.aiexclude`.

## Local MCP Configuration (IDE-Global Scope Warning)

Android Studio reads local MCP servers from its **IDE-global** configuration file (`<PathManager.getConfigDir()>/mcp.json`), **not** `.vscode/mcp.json`:

- **macOS (2026.2.3):** `~/Library/Application Support/Google/AndroidStudio2026.2.3/mcp.json`
- **Linux:** `~/.config/Google/AndroidStudio2026.2.3/mcp.json`
- **Windows:** `%APPDATA%\Google\AndroidStudio2026.2.3\mcp.json`

Because this file is IDE-global, any MCP server configured there is visible to **every** project opened in Android Studio. Always keep:
- `"trust": false`
- An explicit `"includeTools"` allowlist
- The team pinned through `AGENTTEAMS_COORD_TEAM` (from `--team-id`), and the server launched as `agentteams --serve-mcp coord --project <root>`
- Zero remote URLs by default

## Exclusions (`.aiexclude`) & Scope Limits

Merge `.android-studio/aiexclude.agentteams.example` into repo-root `.aiexclude` to exclude Android secrets and build artifacts (`*.jks`, `*.keystore`, `local.properties`, `gradle.properties`, `google-services.json`, `.env`, `.env.*`, `.gradle/`, `build/`, `app/build/`, `.agentteams/`).

> **Scope Limit:** `.aiexclude` governs the **Gemini in Android Studio plugin only**. It does **not** restrict ACP/MCP child processes or Gradle sync.

## Gradle Auto-Sync Code Execution Risk

`build.gradle`, `build.gradle.kts`, `settings.gradle`, and `settings.gradle.kts` execute code during IDE sync. Treat edits to these files as code-execution targets and review them before syncing.

## ACP Confinement Gate (B3 Fallback)

Live B3 confinement probing did not pass the mandatory gate (`claude` CLI v2.1.332 has no `--acp` flag, `antigravity-acp` is absent, and `goose acp` does not enforce `PreToolUse` `constitutional-gate.py` exit-2 denial). Accordingly, `.android-studio/acp.agentteams.example.json` is intentionally omitted.

**Supported execution paths in Android Studio:**
1. **Claude Code JetBrains plugin (`27310`)**
2. **Android Studio integrated terminal** running `sandbox/confine-run.sh` (macOS/Linux) or **WSL terminal** (Windows)
