# Project Description Format

This guide documents every field in the project description format used by the Agent Teams Module. A JSON description is checked against the schema when it is loaded: a mismatch is reported as one `[WARN]` per file and nothing is refused yet (IM item 13a). For the full JSON Schema, see [schemas/project-description.schema.json](https://github.com/jlcatonjr/agentteams/blob/main/agentteams/schemas/project-description.schema.json).

---

## Quick Template

Copy this template and fill in your values. Only `project_goal` is required; all other fields improve the quality of the generated team.

```json
{
  "project_name": "MyProject",
  "project_goal": "One to three sentences describing what this project produces.",
  "deliverables": ["primary deliverable type", "secondary deliverable type"],
  "output_format": "Python 3.11 modules",
  "primary_output_dir": "src/",
  "build_output_dir": "dist/",
  "figures_dir": "docs/figures/",
  "authority_sources": [
    {
      "name": "Source specification",
      "path": "docs/spec.md",
      "scope": "what this source is authoritative for",
      "rank": 1
    }
  ],
  "style_reference": null,
  "reference_db_path": null,
  "reference_key_convention": "AuthorYear",
  "tools": [
    {"name": "Python", "version": "3.11", "category": "language"},
    {"name": "FastAPI", "category": "framework"},
    {
      "name": "PostgreSQL",
      "version": "15",
      "category": "database",
      "config_files": ["docker-compose.yml"],
      "needs_specialist_agent": true
    }
  ],
  "style_rules": [
    "Rule one",
    "Rule two"
  ],
  "components": [
    {
      "slug": "module-name",
      "name": "Human-Readable Module Name",
      "number": 1,
      "output_file": "src/module.py",
      "description": "What this component does.",
      "sections": ["Section 1", "Section 2"],
      "sources": ["SourceKey2024"],
      "cross_refs": ["other-component"],
      "quality_criteria": ["Criterion one", "Criterion two"]
    }
  ]
}
```

---

## Field Reference

### `project_goal` *(required)*

**Type:** string  
**Purpose:** The engine uses this as the top-level description of the project. It appears verbatim in the orchestrator and workstream expert files, and drives project type classification.

**What the engine does with it:** Analyzes keywords to classify the project type (`software`, `research`, `content`, `data-pipeline`, `mixed`), then uses the type to select domain agent archetypes.

**Good:**
```json
"project_goal": "Build a Python FastAPI backend with JWT authentication, task CRUD endpoints, and automated test coverage to 80%."
```

**Too vague:**
```json
"project_goal": "Make a web app."
```

**Common mistake:** Describing _how_ to build rather than _what_ to produce. Focus on the deliverable.

---

### `project_name`

**Type:** string  
**Default:** Derived from the project directory name if not provided.  
**Purpose:** Appears in every agent file name and header.

---

### `deliverables`

**Type:** array of strings  
**Purpose:** Tells the engine what types of artifacts the project produces. Used to select domain archetypes (e.g., LaTeX deliverables trigger `format-converter`; citations in deliverables trigger `reference-manager`).

**Examples:**
```json
"deliverables": ["Python modules", "OpenAPI documentation", "test suite"]
"deliverables": ["HTML chapter drafts", "LaTeX manuscript", "BibTeX bibliography"]
"deliverables": ["Python ETL modules", "SQL scripts", "PDF reports"]
```

---

### `output_format`

**Type:** string  
**Default:** Inferred from project type (e.g., `"Python modules"` for software projects).  
**Purpose:** The final compiled format. Appears in the `format-converter` agent and in copilot-instructions.

---

### `primary_output_dir`

**Type:** string (path)  
**Default:** Inferred from project type (`"src/"` for software, `"html/"` for content).  
**Purpose:** Where authored files live. This is what agents treat as the "source of truth" for primary deliverables.

**One path only.** The field holds a single directory. A glob such as `*/outputs/` is not expanded: it is rendered
as literal text. It names a place inside this project, never a repository; templates name the repository with
`{PROJECT_NAME}`.

**Deliverables in several places.** Describe the real layout in the **Project Layout** section of
`copilot-instructions.md`, `CLAUDE.md` and `AGENTS.md`. That section is user-editable and sits outside every fence,
so `--update` never overwrites it, and the generated Directory Structure and Output Conventions defer to it where
they differ. Structured multi-root fields are not supported yet.

---

### `build_output_dir`

**Type:** string (path)  
**Default:** `"build/"`  
**Purpose:** Where compiled/built artifacts are written. Agents do not directly author files here.

---

### `figures_dir`

**Type:** string (path)  
**Default:** `"figures/"`  
**Purpose:** Directory for diagram source files and rendered figures. Used by `visual-designer` if included.

---

### `authority_sources`

**Type:** array of objects  
**Purpose:** Files that agents treat as ground truth. The ranking determines which source wins in a conflict.

Each entry:
```json
{
  "name": "Human-readable name",
  "path": "relative/path/to/file",
  "scope": "What this source is authoritative for",
  "rank": 1
}
```

**What the engine does with it:** Builds the authority hierarchy in orchestrator, technical-validator, and conflict-auditor agents. Lower rank numbers = higher authority.

**Common mistake:** Listing sources that don't yet exist. Only list files that are (or will be) present before agents start working.

---

### `style_reference`

**Type:** string (path) or null  
**Default:** null  
**Purpose:** Path to a style guide, voice samples directory, or editorial conventions file. When provided, the `style-guardian` archetype is included in the generated team.

**Effect when null:** `style-guardian` is not generated. The `{STYLE_REFERENCE_PATH}` placeholder resolves to `{MANUAL:STYLE_REFERENCE_PATH}` and appears in `SETUP-REQUIRED.md`.

---

### `os_sandbox`

**Type:** `"on"` or `"off"` · **Default:** absent (follows `privilege_profile`: confined/exclusive = on, cooperative = off)
**Purpose:** Switches the OS sandbox boundary independently of `privilege_profile`:
- `"off"` suppresses every OS boundary agentteams emits for the selected framework (the Claude settings `sandbox`
  block, the Goose Seatbelt profile, the Codex/Goose/Grok runners, the Grok profile, the neutral launcher); the rest
  of `privilege_profile` is unchanged, and the control-plane stubs a sibling team's launcher needs are still emitted;
- `"on"` emits the boundary even under `cooperative`, and counts as the explicit opt-in that makes the Claude gate
  hook fail closed.

`--os-sandbox on|off` overrides it for one run. Any other value fails closed. Turning the boundary off is
constraint-relaxing (see the constraint-relaxing-authorizations rule): in a governed workspace (strict decision signing, on by default) it needs an
operator Ed25519-signed decision `sandbox-os-off:<framework>`; otherwise generation prints a `SANDBOX RELAXATION`
notice. The effective state is recorded in the build-log `sandbox_state`, and `--check-wiring` reports live config
that still enables a sandbox. Never touches live settings or the runner's `confined_programs` sandbox.

---

### `wasm_sandbox`

**Type:** object · **Default:** absent (WASM confinement off)
**Purpose:** Opt-in WASM confinement of agent code execution. Agents run prebuilt `.wasm` modules, Python and
JavaScript inside a pinned wasmtime grant: stdio only, no preopened directory, no environment, no network, with
fuel / memory / timeout limits. When an OS sandbox is available the host process still runs inside it.

```json
"wasm_sandbox": {
  "enabled": true,
  "languages": ["module", "python"],
  "limits": {"fuel": 10000000000, "memory_mib": 64, "timeout_s": 120},
  "agents": {"format-converter": {"read_paths": ["docs", "src"], "scratch": true}},
  "native_exec": "replace",
  "native_exec_keep": ["git-operations", "navigator"]
}
```

- `enabled` (boolean, default `false`); `--wasm-sandbox on|off` overrides it for one run.
- `languages`: a non-empty subset of `module`, `python`, `javascript` (default: all three).
- `limits`: `fuel` 1..10^15, `memory_mib` 1..4096, `timeout_s` 1..3600. Out-of-range values are refused, never clamped.
- `agents`: per-agent widening beyond compute-only. `read_paths` are project-relative and mounted read-only at
  `/project/<path>`; `scratch: true` gives one private writable `/scratch` at `.agentteams/wasm/scratch/<agent>/`
  (agentteams picks the location). A grant reaches an agent only through its `agentteams_wasm` copy. On Claude and
  on Goose under `goose_tool_scoping: grant`, only a WASM-eligible agent (one holding an execute-class tool) gets
  one; Goose under legacy scoping and AGENTS.md wire none. A grant that reaches no copy has no effect, and the
  render prints a `NOTE (WASM): ... has no effect on <framework>` line and records a `wasm-grant-no-effect`
  advisory. Codex, Copilot (VS Code, CLI) and Grok take one shared compute-only copy, so a widened grant there is
  refused and the render stops. `--framework wasm` honours grants in its own runtime. Read paths may not be
  absolute or `~`, contain `..`, name the whole project, reach
  the control plane (`.git`, `.agentteams`, `.claude`, `.goose`, `.codex`, `.grok`, `.github/agents`,
  `.github/hooks`, `sandbox`, or an ancestor of one), credential material (`.env*`, `*.pem`, `*.key`, `id_*`, ...), a
  governance / trust root, or anything that resolves through a symlink. A read directory that holds credential-named
  entries anywhere below it (or is too large to scan: 20,000 entries or 32 levels) is refused when the grant is
  built and again before each run. There is no network key.
- `native_exec`: `replace` (default), `deny` or `keep`; `native_exec_keep`: agents that keep native execution while
  WASM is on. Every agent holding an execute-class tool is WASM-eligible. When the key is absent the default is
  `navigator` and `git-operations` (they need git), restricted to the team's agents; an explicit list replaces the
  default (list both to extend it, `[]` to keep none). The orchestrator and the team builder are exempt by design and
  may not be listed.
- `model_substrate` (`on` / `off`; absent: nothing is projected): a model-substrate WASM switch projected to consumers
  that run model code (for example baseAgent's battery), written to `.agentteams/sandbox-state.json` (schema
  `agentteams-sandbox-state/v1`). `on`: the consumer must run model code WASM-confined under an enforcing runner and
  refuse rather than fall back to native or to an unenforced runner; `off`: native substrates by default. Independent
  of `enabled` (which confines agent code). `--wasm-substrate on|off` overrides it for one run. Turning it from `on` to
  `off` is constraint-relaxing (`sandbox-wasm-off:model-substrate`). Removing the key leaves the file in place as the
  consumer's floor (a notice says so). See [`sandbox_projection`](api-reference/sandbox-projection.md).

Every unknown key, wrong type or unknown agent slug refuses the render, naming the key path. Widening a grant and
keeping native execution (the default keep entries included) are constraint-relaxing
(`wasm-grant-widen:<framework>`, `native-exec-keep:<framework>`, under any `write_policy`), and so is
turning WASM off after it was on (`sandbox-wasm-off:<framework>`): in a governed workspace each needs an operator
Ed25519-signed decision; elsewhere generation prints a `SANDBOX RELAXATION` notice. Grants are carried but inert while
WASM is off. See [`wasm_config`](api-reference/wasm-config.md).

**The example needs two standing exceptions in a governed workspace.** Each of those decisions also registers a
standing exception in `references/exception-registry.json`: one `wasm-grant-widen:<framework>` and one
`native-exec-keep:<framework>` (one per framework, however many agents or paths it lists). Both count toward
`cap.max_active_relaxing`, which defaults to `1` when the registry sets none; active carve-outs
(`.agentteams/carveouts.json`) pinned to the team count toward it too. With the default cap, the example above
(a widening plus a keep list, and the default keep counts too) is refused before anything is consumed: `activating 2
more relaxing exception(s) would bring the active total to 2, over the cap of 1 ...`. Signing them one at a time does
not help: once the first is active, the second is refused the same way. Either raise `cap.max_active_relaxing`
deliberately in the git-tracked registry, or drop one of the two (`native_exec_keep: []`, or no `agents` widening).

---

### `write_policy`

**Type:** `"default"` or `"orchestrator-only"` · **Default:** absent (off)
**Purpose:** Under `"orchestrator-only"`:
- non-orchestrator agents are read-only and return proposals;
- agents named in `mcp_grants` write through the `agentteams_runner` MCP server as staged proposals;
- the operator's out-of-session runner applies everything.

**Requirements and support:**
- an explicit `privilege_profile` of `"confined"` or `"exclusive"`, and `os_sandbox` not `"off"`;
- **supported on Claude** (and Codex through its launcher);
- **refused on Goose**: Goose delegates inherit the orchestrator's write tools (agentteams #204).

See `docs_src/api-reference/proposal-runner.md` and `runner-mcp.md`.

---

### `control_plane_protect`

**Type:** boolean · **Default:** absent (off)
**Purpose:** Write-protects the session control plane for every framework this brief renders, without the
`orchestrator-only` tool narrowing. The protected paths are `.agentteams/` and the agent files: on Claude a
`denyWrite` entry plus `Edit(/.agentteams/**)` and `Edit(/.claude/agents/**)` rules, and on Goose (macOS Seatbelt,
Linux runner) `.agentteams` and `.goose/recipes`.

When to set it: `write_policy: "orchestrator-only"` scoped with `write_policy_frameworks` leaves the other
frameworks unprotected when they are rendered natively, while a hub sync of the same brief protects them. Setting
`control_plane_protect: true` makes a native render protect them too. For example, researchteam sets
`write_policy_frameworks: ["codex"]` and renders Claude natively.

**What it does and does not do:**
- It takes effect only where an OS sandbox is requested: a `privilege_profile` other than `"cooperative"` (the
  default is `"confined"`) without `os_sandbox: "off"`, or `os_sandbox: "on"`. A cooperative team gets nothing.
- Codex is unchanged: its runner already protects `.agentteams`. Grok gets no rule: its profile cannot deny a write
  without denying the read, so the field is advisory there.
- Only `true` has an effect. `false` is the same as leaving the field out. It never removes protection that
  `write_policy` or the WASM sandbox turns on. Any value that is not a JSON boolean (`"true"`, `1`, `null`) is
  refused at generation and at hub sync.

**What stops working:** with the field on, and once the emitted settings are merged (Claude) or the sandbox profile
is wired (Goose), agents in a session can no longer edit their own agent files or anything under `.agentteams/`.
Until then the rules are emitted but not in force; `agentteams --check-wiring` shows which. On Codex the protection
depends on the confined launcher, as before.

**Supported update path:** change agent files with `agentteams --update` (or `--update --merge`), run outside the
agent session.

`agentteams --doctor` reports, under **Control-plane protection**: a scoped `write_policy` that leaves out a
framework rendered here while the field is not set; the field set with no OS sandbox requested; and, for each
framework the field protects without the orchestrator-only runner, that agent files change only through
`agentteams --update`.

---

### `git_workflow`

Optional. Chooses how work reaches the default branch. Leaving it out means `"trunk"`.

```json
"git_workflow": {"branch_model": "integration", "integration_branch": "dev", "release_cadence": "milestone"}
```

| Key | Values | Default |
|---|---|---|
| `branch_model` | `"trunk"`: feature branches merge to the default branch through PRs. `"integration"`: feature branches merge locally into `integration_branch` behind a local gate, and the default branch advances only through a release PR or a hotfix PR. | `"trunk"` |
| `integration_branch` | Any valid branch name except `main` or `master` | `"dev"` |
| `release_cadence` | `"milestone"`, `"weekly"`, `"on-demand"` | `"milestone"` |

The integration model cuts GitHub Actions cost. CI and deploys run once per release instead of once per feature,
because cost follows the number of trigger events. It adds `references/integration-branch.reference.md` and
integration rows to `@git-operations`, `@pr-manager` and the merge and branch-lifecycle references.
`--branch-inventory` and `--branch-post-merge` then never propose the integration branch for deletion.
Vulnerability-fix PRs target it unless `vulnerability_scanning.base_branch` says otherwise. A trunk team renders
byte-identically to one without the block. See [Branches, releases and contributions](release-and-branching.md).

### `legacy_plan_folder`

Optional opt-out, `false` by default. A team saves the plan rule's plan and steps CSV in the tracked folder
`plans/YYYY-Www/` and commits them before the session closes; its instruction file carries a fenced
"Plans are committed" section (`session_work_rule`) that says so. `true` keeps the earlier wording,
`tmp/by-week/YYYY-Www/` (a folder most repositories gitignore), and leaves that section out of the render. The
tools that read plans (session scan, gate-catch ledger, work summaries) read `plans/` and `tmp/by-week/` either way.

```json
"legacy_plan_folder": true
```

### `reference_db_path`

**Type:** string (path) or null  
**Default:** null  
**Purpose:** Path to a BibTeX `.bib` file or similar citation database. When provided, the `reference-manager` archetype is included and this path populates the agent's database reference.

A single path. A glob (e.g. `Projects/*/references/bibliography.bib`) is rendered as literal text. If a project
keeps several bibliographies, list them in the instruction files' **Project Layout** section.

---

### `reference_key_convention`

**Type:** string  
**Default:** `"AuthorYear"`  
**Purpose:** Citation key format (e.g., `"AuthorYear"`, `"IEEE"`, `"Chicago"`). Appears in `reference-manager` agent instructions.

---

### `selected_archetypes`

**Type:** array of lowercase slugs (optional)  
**Purpose:** Overrides the analyzer's archetype selection. Any lowercase slug is accepted. One with no `agentteams/templates/domain/<slug>.template.md` is not rendered by agentteams (another layer, such as researchteam, may provide it), and loading the description prints one `[INFO]` line naming it. The schema's `x-agentteams-known-archetypes` lists the archetypes agentteams renders; it is a documentation key (JSON Schema ignores `x-` keys), kept equal to the templates by a test.

---

### `tools`

**Type:** array of tool objects  
**Purpose:** Languages, frameworks, libraries, and infrastructure tools used in the project.

Each tool:
```json
{
  "name": "ToolName",
  "version": "1.0",
  "category": "database",
  "config_files": ["path/to/config.yaml"],
  "needs_specialist_agent": true
}
```

**Tool categories and their effects:**

Tools are documents, never agents. Operational tools become a reference doc
(Copilot) or a skill (Claude); library/framework tools become reference docs.

| Category | Default tier | Output (Copilot / Claude) | Override |
|----------|-------------|---------------------------|----------|
| `language` | Passive (listed only) | — | Set `true` for an operational doc |
| `framework` | Reference | `references/ref-<tool>-reference.md` / same | Set `true` for an operational doc |
| `library` | Reference | `references/ref-<tool>-reference.md` / same | Set `true` for an operational doc |
| `cli` | Operational | `references/ref-<tool>-reference.md` / `.claude/skills/tool-<tool>.md` | Set `false` to downgrade |
| `database` | Operational | `references/ref-<tool>-reference.md` / `.claude/skills/tool-<tool>.md` | Set `false` to downgrade |
| `build-system` | Operational | `references/ref-<tool>-reference.md` / `.claude/skills/tool-<tool>.md` | Set `false` to downgrade |
| `build` | Passive, unless the tool is a known specialist (by name) | — | Set `true` for an operational doc |
| `infrastructure` | Passive, unless the tool is a known specialist (by name) | — | Set `true` for an operational doc |
| `other` | Passive | — | Set `true` for an operational doc |

**Auto-detection:** If `--project` points to an existing directory, the engine also scans `requirements.txt`, `pyproject.toml`, `package.json`, `Cargo.toml`, and `go.mod` to supplement the tools list.

---

### `style_rules`

**Type:** array of strings  
**Purpose:** Project-specific coding or writing conventions. Written verbatim into governance agents.

**Examples:**
```json
"style_rules": [
  "All public functions must have docstrings",
  "Type annotations required on all public signatures",
  "No mutable default arguments"
]
```

---

### `components`

**Type:** array of component objects  
**Purpose:** One component = one workstream expert agent. Each component maps to a distinct deliverable module, chapter, or subsystem.

Each component:
```json
{
  "slug": "auth-module",
  "name": "Authentication Module",
  "number": 1,
  "output_file": "src/auth/",
  "description": "What this component produces.",
  "sections": ["JWT token validation", "Permission decorators"],
  "sources": ["AuthorYear2024"],
  "cross_refs": ["tasks-api"],
  "quality_criteria": ["All endpoints covered by tests", "No hardcoded secrets"]
}
```

Fields:
- `slug` — machine-readable identifier; becomes the file name `{slug}-expert.agent.md`
- `name` — human-readable label for the agent
- `number` — ordering hint
- `output_file` — path where this component's output is written
- `description` — appears in the workstream expert's invariant core
- `sections` — sub-sections or modules within this component
- `sources` — citation keys or source names this component is grounded in
- `cross_refs` — slugs of other components this one depends on
- `quality_criteria` — acceptance criteria the expert uses to ACCEPT/REVISE

---

### Layer-2 keys (researchteam-derived projects)

**Type:** optional keys, each with a typed schema  
**Purpose:** Layer-2 tools built on agentteams (researchteam and the projects derived from it) keep a few keys of their own in the same brief. The schema accepts them so these briefs pass strict validation unchanged. Apart from `frozen_surfaces`, agentteams validates only their shape and does not act on them.

| Key | Type | Meaning |
|---|---|---|
| `layer2_profile` | string (lowercase slug) | The Layer-2 profile the project was scaffolded with, e.g. `"scholarly"`. |
| `frozen_surfaces` | array of framework ids (`codex`, `goose`, `agents-md`, `claude`, `copilot-vscode`, `copilot-cli`, `grok`), unique | Under the constraint-relaxing-authorizations rule: the agent surfaces the project keeps frozen. A render never writes a path a frozen surface owns: rendering a frozen framework is refused, and another surface's file in a frozen path (the shared `AGENTS.md` under a Codex freeze, for one) is skipped with a notice. The effect classifier reads the recorded freeze state, not the working brief. |
| `s10_cooldown_exempt_repos` | array of `owner/name` repository identifiers, unique | Rule S-10's local-repository carve-out (an operator ruling): the project's own interdependent repositories, whose releases may be adopted inside the 14-day cooldown. The vulnerability search, Rule S-9's signed-tag check and the latest-stable rule still apply. In a governed workspace a repository renders only with the operator's Ed25519-signed decision for `s10-cooldown-exempt:<owner/name>` (`cli/s10_exempt_gate`); otherwise it is left out with a notice. Sign it into `.github/agents`: every surface of the project (`.claude`, `.goose`, `.codex`, …) authorizes against that log and its exception registry, so one row exempts the repository on all of them, while a HALT in any surface's own log still removes it there. |
| `s10_cooldown_deprecated` | boolean | Rule S-10's cooldown deprecation (agentteams#592): `true` renders the 14-day package-release cooldown as deprecated in the security agent, the vulnerability-watch reference and the instructions files. The vulnerability search, Rule S-9's identity check, the latest-stable rule and the remediation carve-out still apply. In a governed workspace it renders only with the operator's Ed25519-signed decision for `s10-cooldown-deprecated` (`scope` and `effect_relaxes` equal to it, no `effect_grants`; `cli/s10_deprecation_gate`), registered with a 90-day sunset the operator re-signs; otherwise the cooldown renders, with a notice naming the row to record. An unretracted HALT on any `s10-cooldown` or `s10-toolchain-group` action, in any surface's log, removes it. In an ungoverned workspace `true` applies as written, with a notice, and a HALT on those actions still removes it. Any value other than `true` requests nothing. |
| `researchteam_notes` | object; `exclude`: array of agent slugs | researchteam notes agents this project does not take. |
| `governance_agents` | array of agent slugs, unique | The governance roster the Layer-2 tooling expects. Informational: agentteams still derives the generated roster itself. |
| `license` | string (1–200 characters) | The project's licence, preferably an SPDX expression such as `"Apache-2.0"`. |
| `methodology_coverage` | object; `units_dir`, `map_path`: strings | Where researchteam's methodology-coverage check finds its unit folders and the map file in each. |

Any other unknown top-level key is still refused (`additionalProperties: false`).

---

## Markdown Format Alternative

If you prefer Markdown input, structure the file with these section headers:

```markdown
## Project Goal
One to three sentences describing the project.

## Deliverables
- Primary deliverable type
- Secondary deliverable type

## Output Format
Python 3.11 modules

## Primary Output Directory
src/

## Tools
- Python 3.11
- FastAPI (framework)
- PostgreSQL 15 (database, operational tool doc)

## Style Rules
- All public functions must have docstrings

## Components
- auth-module: Authentication Module
- tasks-api: Tasks API
```

The Markdown parser uses section headings to identify fields. Unrecognized sections are appended to `project_goal`. JSON format is recommended for complex projects.

---

## Common Mistakes

| Mistake | Effect | Fix |
|---------|--------|-----|
| Omitting `components` | No workstream experts generated | Add one component per major deliverable |
| Using `needs_specialist_agent: true` on `language` tools | Generates a tool doc for "Python" | Set only on tools with real operational complexity |
| Setting `reference_db_path` when no bib file exists | reference-manager agent generated but non-functional | Set to null if the bib file doesn't exist yet |
| Component slugs with spaces | Invalid file names | Use hyphens: `auth-module`, not `auth module` |
| Long `project_goal` | Agent files become verbose | Keep to 1–3 sentences; use `components` for detail |
