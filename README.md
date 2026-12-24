# Agent Teams Module

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-github--pages-blue)](https://jlcatonjr.github.io/agentteams/)

> **Explore:** **[Documentation Site](https://jlcatonjr.github.io/agentteams/)** · **[API Reference](https://jlcatonjr.github.io/agentteams/api-reference/)** · **[CLI Reference](https://jlcatonjr.github.io/agentteams/cli-reference/)** · **[Security Handbook](https://jlcatonjr.github.io/agentteams/agentteams-security-guide/)** · **[Interactive Manuscript Reader](https://jlcatonjr.github.io/agentteams/book/index.html)**

**agentteams** generates a coordinated, constitutionally governed team of AI coding agents for any software, research, or data project from a single project brief. Rather than relying on one agent to draft, review, and approve its own work, it gives your repository clear roles, explicit authority boundaries, institutional memory, and living rules that stay current as the project evolves.

Long AI sessions fail in predictable ways: instructions fade as context grows, a single agent blurs drafting with self-review, and project documentation silently drifts out of date. `agentteams` treats these as organizational problems—scaffolding the roles, verification gates, memory, and maintenance workflows that keep multi-agent work coherent.

## Core Value

### 1. Constitutional Team Structure & Controlled Execution
- **Clear separation of duties:** One brief (or an interactive `@team-builder` interview) generates an orchestrator, governance reviewers, domain specialists, and a dedicated expert per component. ([Anatomy of a team](https://jlcatonjr.github.io/agentteams/why/anatomy-of-a-team/) · [Agent-Assisted Setup](https://jlcatonjr.github.io/agentteams/agent-assisted-setup/))
- **Structured execution & model routing:** Supports step-audited planning with parallel execution, per-role model and effort routing, and an optional orchestrator-only write policy backed by a confined proposal runner. ([Working with Your Team](https://jlcatonjr.github.io/agentteams/working-with-your-generated-team-guide/) · [Model Routing](https://jlcatonjr.github.io/agentteams/api-reference/model-routing/))
- **Guarded repository operations:** Enforces clearance-gated branch cleanup, PR lifecycle checks, and optional read-only monitoring of collaborator repositories for upstream blockers. ([Branch Cleanup](https://jlcatonjr.github.io/agentteams/api-reference/branch-cleanup/) · [Collaborator Monitoring](https://jlcatonjr.github.io/agentteams/collaborator-repo-monitoring-guide/))

### 2. Institutional Memory, Verification & Self-Healing Docs
- **Searchable project memory:** Indexes work summaries and project docs behind read-only MCP tools—alongside a local code and API index—so agents recall prior decisions without flooding context. ([Memory Index](https://jlcatonjr.github.io/agentteams/api-reference/memory-index/) · [MCP Servers](https://jlcatonjr.github.io/agentteams/api-reference/mcp-servers/))
- **Safe updates & living knowledge:** Section fencing propagates template updates across one repo or an entire fleet with automatic backups, while refresh hooks catch stale citations and sync learned notes across providers. ([Update Lifecycle](https://jlcatonjr.github.io/agentteams/update-lifecycle-guide/) · [Stale Detection](https://jlcatonjr.github.io/agentteams/stale-detection-guide/))
- **Continuous diagnostics & evaluation:** Post-generation audits, placeholder enrichment, cross-provider parity diagnostics, and portable behavioral eval suites catch drift early. ([Post-Production Auditor](https://jlcatonjr.github.io/agentteams/post-production-auditor-guide/) · [Eval Suite](https://jlcatonjr.github.io/agentteams/api-reference/eval-suite/))

### 3. Defense-in-Depth Governance & Supply-Chain Security
- **Auditable, signed authority:** Destructive actions require clearance through hash-chained decision logs, with optional operator-signed grants and workspace carve-outs for relaxing constraints. ([Security Handbook](https://jlcatonjr.github.io/agentteams/agentteams-security-guide/))
- **Confinement, threat intelligence & red-teaming:** Combines per-agent privilege scoping, OS and WASM sandboxing, live advisory intelligence, and a prompt-injection red-team harness. ([Sandboxing Guide](https://jlcatonjr.github.io/agentteams/agentteams-sandboxing-guide/) · [Security Hardening](https://jlcatonjr.github.io/agentteams/security-hardening-guide/))
- **Automated vulnerability remediation:** An operator-side scanner (`agentteams.vulnscan`) checks dependencies and runtimes against live advisories and prepares minimal, grant-governed upgrade PRs. ([Vulnerability Remediation](https://jlcatonjr.github.io/agentteams/vulnerability-remediation-guide/))

*Scope note: generated teams govern how a project is built, not live LLM output served to end users ([Runtime Security](https://jlcatonjr.github.io/agentteams/runtime-security-guide/)). The optional `agentteams[research]` / `[browser]` extras are the one disclosed runtime library ([SECURITY.md](SECURITY.md#the-agentteamsresearchbrowser-extras-are-a-disclosed-bounded-exception-to-this-boundary)).*

### 4. Portable & Interoperable Across Providers
- **Write once, use across coding tools:** Stable support for VS Code Copilot, Copilot CLI, and Claude Code, plus beta adapters for Goose, Codex, Grok Build, Antigravity, AGENTS.md, and WASM—with pinned sync, conversion, bridging, and zero-integration portable team packages. ([Interoperability](https://jlcatonjr.github.io/agentteams/interoperability/) · [STABILITY.md](STABILITY.md))
- **Provider-independent agent messaging:** Agents running on any supported provider communicate and exchange verified handoffs across provider and repository boundaries through a neutral messaging bus and first-party MCP server, with optional end-to-end encryption. ([Coordination API](https://jlcatonjr.github.io/agentteams/api-reference/coord/) · [Cross-Repo Guide](https://jlcatonjr.github.io/agentteams/cross-repository-coordination-guide/))

![Adaptive Plan Execution Workflow](docs_src/assets/images/workflow-12-adaptive-plan-execution.svg)

*From Chapter 5 of [Agent Teams: A Theoretically Grounded Approach](https://jlcatonjr.github.io/agentteams/book/index.html) ([blog series & further reading](https://jlcatonjr.github.io/agentteams/why/further-reading/)).*

## Quick Start

Requires **Python 3.11+** (one core dependency, `jsonschema`; MIT licensed). Install the latest signed release (`v1.7.11`):

```bash
pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.7.11"
agentteams --description brief.json --project /path/to/your/project --framework claude
agentteams --description brief.json --project /path/to/your/project --framework claude --check
```

- **Start here:** [Getting Started](https://jlcatonjr.github.io/agentteams/getting-started/) · [Examples](examples/) · [Brief Format](https://jlcatonjr.github.io/agentteams/DESCRIPTION-FORMAT/)
- **Full reference:** [CLI Reference](https://jlcatonjr.github.io/agentteams/cli-reference/) · [API Reference](https://jlcatonjr.github.io/agentteams/api-reference/) · [CHANGELOG.md](CHANGELOG.md)
- **Verified installs & optional extras:** [Releases and Branches](https://jlcatonjr.github.io/agentteams/release-and-branching/) (`[signing]`, `[encryption]`, `[research]`, `[browser]`)

## Repository Layout

| Path | Purpose |
|---|---|
| `agentteams/` | Core pipeline, memory/code indexing, fencing/drift management, security gates, coordination, and CLI |
| `agentteams/frameworks/` | Target adapters (Copilot, Claude Code, Goose, Codex, Grok Build, Antigravity, AGENTS.md, WASM) |
| `agentteams/templates/` & `agentteams/schemas/` | Shipped agent templates, conventions, and JSON Schemas |
| `agentteams/vulnscan/` & `agentteams/research/` | Vulnerability scanning/remediation and optional runtime research library |
| `docs_src/`, `examples/` & `tests/` | Documentation site, interactive manuscript reader, sample briefs, and test/red-team suites |

## Contributing & Security

See [Contribute to agentteams](https://jlcatonjr.github.io/agentteams/contribute/) for development setup and pull-request guidelines, [STABILITY.md](STABILITY.md) for the public API contract, and [SECURITY.md](SECURITY.md) for vulnerability reporting. Licensed under the [MIT License](LICENSE).
