# Multi-IDE Overlays Guide (`--ide <target>`)

`agentteams --ide <target>` emits **inert example files** under `.<target>/` inside a project root without modifying live IDE profiles, `~/`, or active repository configs.

## Supported Targets

| Target | Wave | Directory | Emitted Files | Live-Binary Status |
|---|---|---|---|---|
| `android-studio` | Baseline (`v1.5.6`) | `.android-studio/` | `mcp.agentteams.example.json`, `aiexclude.agentteams.example`, `README.md` | Verified (`2026.2.3`) |
| `positron` | Wave 1 | `.positron/` | `mcp.agentteams.example.json`, `assistant-mcp.agentteams.example.json`, `IDE-README.md` | `UNVERIFIED-LIVE` |
| `codex` | Wave 1 | `.codex/` | `ide.agentteams.example.toml`, `IDE-README.md` | `UNVERIFIED-LIVE` (`Codex.app`) |
| `claude` | Wave 2 | `.claude/` | `mcp.agentteams.example.json`, `desktop-mcp.agentteams.example.json`, `IDE-README.md` | `UNVERIFIED-LIVE` (`Claude.app`) |
| `goose` | Wave 2 | `.goose/` | `extension.agentteams.example.yaml`, `IDE-README.md` | Verified (`/Applications/Goose.app`) |
| `grok` | Wave 2 | `.grok/` | `mcp.agentteams.example.json`, `IDE-README.md` | `UNVERIFIED-LIVE` |

## Security Invariants (`SEC-IM-MULTI-IDE-2026-12-14`)

- **Inert-only:** Emits only `*.agentteams.example*` and `IDE-README.md` (or `README.md`) inside the project root; refuses symlinks and path escapes.
- **Repo-local first:** Prefer repo-local MCP configs (`.vscode/mcp.json`, `.codex/config.toml`, `.mcp.json`, `.grok/mcp.json`) with `trust: false`, `AGENTTEAMS_COORD_TEAM`, and explicit tool allowlists.
- **Read-only global examples:** Any IDE-global example (`assistant-mcp.agentteams.example.json`, `desktop-mcp.agentteams.example.json`, `extension.agentteams.example.yaml`) restricts to read-only `coord-read` + `coord_inbox` and `coord_verify_authority` with a cross-project exposure warning.
- **No auto-approve / no home paths:** Never emits `"trust": true`, `approval_policy = "never"`, remote URLs, or `/Users/` paths.

## Usage

```bash
agentteams --ide positron --project . --team-id myteam
agentteams --ide codex --project . --team-id myteam --dry-run
agentteams --doctor --project .
```
