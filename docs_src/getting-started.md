# Getting Started

> **Fastest Path — Drop-In 2-Page PDF Guides & Interactive Getting Started Tab:**
> Open the interactive <strong><a href="../#/start">Getting Started Explorer (<code>#/start</code>)</a></strong> to pick your editor and AI provider, or download the 2-page US Letter drop-in guides directly:
> - **Editor, Provider & GitHub Setup Guide:** [`agentteams-editor-setup-guide.pdf`](landing/guides/agentteams-editor-setup-guide.pdf)
> - **`agentteams v1.7.15` Project Startup Guide:** [`agentteams-startup-guide.pdf`](landing/guides/agentteams-startup-guide.pdf)
>
> Save the PDF and drag-and-drop it into your coding agent's chat alongside a 1–3 sentence description of your project and its folder path (`~/projects/my-app`).

## Prerequisites & Official Downloads

- **Python 3.11+:** [python.org/downloads](https://www.python.org/downloads/)
- **Git 2.28+:** [git-scm.com/downloads](https://git-scm.com/downloads)
- **GitHub CLI (`gh`):** [cli.github.com](https://cli.github.com/)
- **Editors & IDEs:** [Visual Studio Code](https://code.visualstudio.com/download) · [Posit Positron (`2026.12.0+`)](https://positron.posit.co/download.html) · [Android Studio (`2026.2.3+`)](https://developer.android.com/studio) · [Google Antigravity](https://antigravity.google/)

## Installation

AgentTeams is not yet published to PyPI. Install directly from GitHub:

```bash
pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.7.15"
```

Install the latest signed release tag (today `v1.7.15`); for a verified install from a separate tag checkout, see [Releases and branches](release-and-branching.md). `release/*` lines hold reviewed fixes queued for the next patch release: unsigned between tags, not for pinning.

Requires **Python 3.11 or later**. One runtime dependency (`jsonschema`); otherwise the module uses only the Python standard library.

For local development, clone and install in editable mode:

```bash
git clone https://github.com/jlcatonjr/agentteams
cd agentteams
pip install -e .
```

### If `agentteams` fails with `ModuleNotFoundError`

An editable install records the *path* of the source tree it was installed from. If that
directory is later moved, renamed, or deleted — a git worktree that was cleaned up, a checkout
under a temporary directory — the install remains registered but resolves to nothing. Every
import through it fails:

```
$ agentteams --version
ModuleNotFoundError: No module named 'build_team'
```

The message names `build_team` only because that is the first import the console script
attempts; `import agentteams` fails the same way. This is an environment fault, not a packaging
problem. Confirm it by checking where the install points:

```bash
pip show agentteams | grep -i "editable project location"
```

If that path no longer exists, reinstall from your current checkout:

```bash
pip uninstall -y agentteams
cd /path/to/agentteams
pip install -e .
```

---

## Prefer a guided or conversational setup?

Run the built-in guided onramp from any terminal:

```bash
# Interactive Quick Setup or 6-group feature walkthrough:
agentteams --onboard --project /path/to/your/project

# Non-interactive Quick Setup (recommended defaults + default-on message bus):
agentteams --onboard --defaults --project /path/to/your/project

# Inspect every brief toggle and recommended default:
agentteams --list-features
```

Or ask any coding agent (Antigravity, Claude Code, Copilot, Codex, Goose) to run the `/agentteams-onboard` skill. See [Agent-Assisted Setup](agent-assisted-setup.md) for guided prompt patterns.

By default, team generation provisions automated cross-orchestrator Maildir bus wiring (`.mcp.json`, `.agents/mcp_config.json`, turn hooks, and `~/.agentteams/teams.json` registration) and prints a Rule 11(c) Host Readiness Summary. Pass `--no-coord` (or set `"auto_enable_coord": false` in `brief.json`) to opt out.

---

## Using Posit Positron or Android Studio (`--ide`)

In addition to VS Code and Google Antigravity, `agentteams v1.7.15` ships inert IDE overlays for **Posit Positron** (`2026.12.0+`) and **Android Studio** (`2026.2.3+`):

```bash
# Posit Positron (emits inert .positron/mcp.agentteams.example.json for repo-local .vscode/mcp.json):
agentteams --ide positron --project ~/projects/my-app --team-id my-project

# Android Studio (emits inert .android-studio/mcp.agentteams.example.json & aiexclude.agentteams.example):
agentteams --ide android-studio --project ~/projects/my-app --team-id my-project
```

See the [Multi-IDE Overlays Guide](ide-overlays-guide.md) and the [Android Studio Integration Guide](android-studio-guide.md) for MCP trust/tool-restriction contracts and Gradle sync safety notes.

---

## Write a Project Description

Create `brief.json`:

```json
{
  "project_name": "MyProject",
  "project_goal": "Build a FastAPI backend with authentication and a task management API.",
  "deliverables": ["Python modules", "OpenAPI docs"],
  "output_format": "Python 3.11",
  "primary_output_dir": "src/",
  "components": [
    {"slug": "auth-module", "name": "Authentication Module", "number": 1},
    {"slug": "tasks-api", "name": "Tasks API", "number": 2}
  ]
}
```

Or use a Markdown brief with section headings:

```markdown
## Project Name
MyProject

## Project Goal
Build a FastAPI backend with authentication and a task management API.

## Deliverables
- Python modules
- OpenAPI docs
```

See [DESCRIPTION-FORMAT.md](DESCRIPTION-FORMAT.md) for all supported fields.

---

## Generate Your Team

```bash
agentteams \
  --description brief.json \
  --project /path/to/your/project \
  --framework copilot-vscode
```

Output is written to `/path/to/your/project/.github/agents/`.

Framework-specific defaults:

- `copilot-vscode` -> `/path/to/your/project/.github/agents/`
- `copilot-cli` -> `/path/to/your/project/.github/agents/`
- `claude` -> `/path/to/your/project/.claude/agents/`
- `goose` **(beta)** -> `/path/to/your/project/.goose/recipes/`
- `agents-md` **(beta)** -> `/path/to/your/project/.agents/`
- `codex` **(beta)** -> `/path/to/your/project/.codex/agents/`
- `grok` **(beta)** -> `/path/to/your/project/.grok/agents/`
- `antigravity` -> `/path/to/your/project/.agents/agents/` (plus shared `.agents/skills/<slug>/SKILL.md` and `.agents/rules/*.md`)

!!! note "Goose is in beta"
    The `goose` framework supports generate, convert, bridge and interop, and its adapter is **Beta** under the [stability policy](https://github.com/jlcatonjr/agentteams/blob/main/STABILITY.md). See the [feature-support matrix](cli-reference.md#feature-support-by-framework).

Instructions file defaults:

- `copilot-vscode` and `copilot-cli` -> `.github/copilot-instructions.md`
- `claude` -> `.claude/CLAUDE.md`
- `goose` -> repo-root `AGENTS.md` (+ `.goosehints` integrator)
- `agents-md`, `codex`, `grok`, and `antigravity` -> repo-root `AGENTS.md` (Google Antigravity also reads `GEMINI.md` and `.agents/rules/*.md`; `agentteams` emits `mainAgent: true` + `ask_question` exclusively on `.agents/agents/orchestrator.md` — see [Privileges (Google Antigravity)](antigravity-privileges.md))

---

## Convert an Existing Team to Another Framework

Use `--convert-from` when you already have an agent team and want to migrate formats while preserving body prose:

```bash
agentteams \
  --convert-from /path/to/source/agents \
  --framework claude \
  --output /path/to/project/.claude/agents
```

Supported conversion directions include all six combinations across `copilot-vscode`, `copilot-cli`, and `claude`.

---

## Review SETUP-REQUIRED.md

Open the generated `SETUP-REQUIRED.md`. Any `{MANUAL:*}` placeholders that could not be auto-resolved are listed there with instructions. Fill them in before activating your team.

---

## Activate Your Team

Open your project in VS Code and start a chat session. Invoke `@orchestrator` to begin.

---

## Keeping Your Team Up to Date

When project structure or templates change, update your team without losing manual edits:

```bash
agentteams --description brief.json --project /path/to/project --update
```

Use `--prune` to also remove agents that are no longer part of the taxonomy.

Check for drift without writing:

```bash
agentteams --description brief.json --project /path/to/project --check
```

---

## Running a Post-Generation Audit

```bash
agentteams --description brief.json --project /path/to/project --post-audit
```

This runs static checks (unresolved placeholders, YAML integrity, required-agent coverage). If the `copilot` CLI is available and authenticated, it also runs an AI-powered conflict and presupposition review.

---

## Migrating a Legacy Agent Team to Fenced Templates

If your repository has existing agent files generated before fencing was introduced, use `--migrate` to upgrade them in a single, reversible step.

### What `--migrate` does

1. Creates a git tag `pre-fencing-snapshot` at the current HEAD — your safety rollback point.
2. Runs `--overwrite` to regenerate all agent files with fenced templates.
3. Prints a quality-audit checklist with `git diff` commands to review any lost project-specific content.

```bash
agentteams \
  --description brief.json \
  --framework copilot-vscode \
  --project /path/to/project \
  --migrate
```

### After migration: restore project-specific rules

Review the diff for content that was in the old files but is not auto-generated:

```bash
git diff pre-fencing-snapshot HEAD -- .github/agents/orchestrator.agent.md
```

Add any project-specific rules to the `### Rules` → `### <Project> Project Rules` subsection in `orchestrator.agent.md`. This is the `USER-EDITABLE` zone — it survives all future `--merge` runs permanently.

Then commit:

```bash
git add .github/agents/ && git commit -m "chore: fence-migrate agent team"
```

### All future updates use `--merge`

Once migrated, never use `--overwrite` again. Use `--merge` instead:

```bash
agentteams \
  --description brief.json \
  --framework copilot-vscode \
  --project /path/to/project \
  --merge --yes
```

`--merge` updates only the template-fenced regions in each file and leaves all user-authored content untouched.

### Reverting if something goes wrong

```bash
agentteams --revert-migration --project /path/to/project
```

This runs `git reset --hard pre-fencing-snapshot` and deletes the tag, restoring all agent files to their pre-migration state. If you have already pushed the migrated commit to a remote, a manual force-push is required after the revert.
