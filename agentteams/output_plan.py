"""
output_plan.py — plan the set of output files (agents, instructions, references,
builder) for a team manifest.

Extracted from analyze.py (CH-07). analyze re-exports ``_plan_output_files`` so
``analyze._plan_output_files`` resolves unchanged. The three analyze-owned symbols
it needs (GOVERNANCE_AGENTS, ALWAYS_INCLUDED_DOMAIN_AGENTS, _dedupe_keep_order) are
imported lazily inside the function to keep the module graph acyclic.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # runtime import is lazy in _skill_adapter (keeps the module graph acyclic)
    from agentteams.frameworks.base import FrameworkAdapter

# Canonical Copilot instructions filename (single source of truth). format_spec is
# pure data (stdlib only), so a top-level import introduces no cycle.
from agentteams.frameworks.format_spec import COPILOT_INSTRUCTIONS_FILENAME

__all__ = ["_plan_output_files"]


def _skill_adapter(framework: str) -> "FrameworkAdapter | None":
    """The framework's adapter when it has a skill concept (claude, codex), else ``None``."""
    from agentteams.frameworks.registry import FRAMEWORKS

    cls = FRAMEWORKS.get(framework)
    adapter = cls() if cls is not None else None
    return adapter if adapter is not None and adapter.has_skill_concept() else None


def _plan_output_files(
    archetypes: list[str],
    tool_agents: list[dict[str, Any]],
    reference_tools: list[dict[str, Any]],
    components: list[dict[str, Any]],
    framework: str,
    *,
    x_discourse: bool = False,
) -> list[dict[str, Any]]:
    """Plan the list of files the emit phase will generate."""
    # These three live in analyze.py (reused across it); import lazily here so
    # output_plan does not import analyze at module load (avoids a cycle — analyze
    # imports _plan_output_files from this module).
    from agentteams.analyze import (
        ALWAYS_INCLUDED_DOMAIN_AGENTS,
        GOVERNANCE_AGENTS,
        _dedupe_keep_order,
    )
    files: list[dict[str, Any]] = []
    agents_dir = "universal/"
    domain_dir = "domain/"

    # Governance agents (always)
    for slug in ["orchestrator"] + GOVERNANCE_AGENTS:
        files.append({
            "path": f"{slug}.agent.md",
            "template": f"{agents_dir}{slug}.template.md",
            "type": "agent",
            "component_slug": None,
        })

    # Domain agents (always-included operational + selected archetypes)
    for slug in _dedupe_keep_order(ALWAYS_INCLUDED_DOMAIN_AGENTS + list(archetypes)):
        files.append({
            "path": f"{slug}.agent.md",
            "template": f"{domain_dir}{slug}.template.md",
            "type": "agent",
            "component_slug": None,
        })

    # Operational tool docs (specialist tier). Tools are resources agents USE,
    # never agents themselves. For Claude they become skill documents under
    # `.claude/skills/`; for Copilot (no skills concept) they become reference
    # documents under `references/`. Operational depth is preserved via the
    # category-specific `.doc` templates (no agent front matter / handoffs).
    for ta in tool_agents:
        category = ta.get("tool_category", "other")
        category_template = f"{domain_dir}tool-{category}.doc.template.md"
        fallback_template = f"{domain_dir}tool-specific.doc.template.md"
        base = ta["slug"][len("tool-"):] if ta["slug"].startswith("tool-") else ta["slug"]
        skill_adapter = _skill_adapter(framework)
        if skill_adapter is not None:
            # Directory-per-skill layout: Claude Code discovers a project skill
            # only as `<name>/SKILL.md`, and the DIRECTORY name is the invocable
            # command name. A flat `<name>.md` is never loaded.
            # See https://code.claude.com/docs/en/skills.md.
            # `../skills/` resolves to `.claude/skills/` (agents dir is
            # `.claude/agents/`), mirroring how `../CLAUDE.md` is emitted.
            doc_path = skill_adapter.skill_output_rel_path(ta["slug"])
            doc_type = "skill"
        else:
            doc_path = f"references/ref-{base}-reference.md"
            doc_type = "reference"
        files.append({
            "path": doc_path,
            "template": category_template,
            "fallback_template": fallback_template,
            "type": doc_type,
            "component_slug": None,
            "tool_slug": ta["slug"],
        })

    # Reference files (reference tier — lightweight library/framework docs)
    for rt in reference_tools:
        files.append({
            "path": f"references/{rt['slug']}-reference.md",
            "template": f"{domain_dir}tool-reference.template.md",
            "type": "reference",
            "component_slug": None,
            "tool_slug": rt["slug"],
        })

    # Code-hygiene companion reference file (always)
    files.append({
        "path": "references/code-hygiene-rules.reference.md",
        "template": f"{domain_dir}code-hygiene-rules-reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Unix-philosophy mapping reference (always — @code-hygiene design-principle
    # reference linked from code-hygiene.template.md's "Philosophical Alignment" section).
    files.append({
        "path": "references/unix-philosophy-mapping.reference.md",
        "template": f"{domain_dir}unix-philosophy-mapping-reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Security vulnerability watch references (always)
    files.append({
        "path": "references/security-vulnerability-watch.reference.md",
        "template": f"{agents_dir}security-vulnerability-watch.reference.template.md",
        "type": "artifact",
        "component_slug": None,
    })
    files.append({
        "path": "references/security-vulnerability-watch.json",
        "template": f"{agents_dir}security-vulnerability-watch.json.template",
        "type": "artifact",
        "component_slug": None,
    })
    # OS security hardening references (always — curated platform-hardening
    # baselines linked from security.template.md, each gated to its deployment OS).
    files.append({
        "path": "references/security-linux-hardening.reference.md",
        "template": f"{agents_dir}security-linux-hardening.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/security-macos-hardening.reference.md",
        "template": f"{agents_dir}security-macos-hardening.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/security-windows-hardening.reference.md",
        "template": f"{agents_dir}security-windows-hardening.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    # Orchestrator workflow procedures (always — the full steps the orchestrator's Available Workflows index names).
    files.append({
        "path": "references/orchestrator-workflows.reference.md",
        "template": f"{agents_dir}orchestrator-workflows.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    # Security rule detail (always — catalogues, tool commands and rationale the security body's read lines name).
    files.append({
        "path": "references/security-rules-detail.reference.md",
        "template": f"{agents_dir}security-rules-detail.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    # Infrastructure-security layer model (always — the deployed-system companion to the
    # per-OS hardening baselines and the agentic security.agent.md; scope-gated in-doc to
    # projects that build/deploy/operate a program, server, or service).
    files.append({
        "path": "references/security-infrastructure-layers.reference.md",
        "template": f"{agents_dir}security-infrastructure-layers.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # AI bad-habits catalog (always — @code-hygiene CH-25 + @security screening)
    files.append({
        "path": "references/ai-bad-habits-watch.reference.md",
        "template": f"{agents_dir}ai-bad-habits-watch.reference.template.md",
        "type": "artifact",
        "component_slug": None,
    })

    # Framework watch reference (always — daily-pipeline transmission target)
    files.append({
        "path": "references/framework-watch.reference.md",
        "template": f"{agents_dir}framework-watch.reference.template.md",
        "type": "artifact",
        "component_slug": None,
    })

    # Adjacent repository registry (always — repo-liaison reference)
    files.append({
        "path": "references/adjacent-repos.md",
        "template": f"{agents_dir}adjacent-repos.reference.template.md",
        "type": "artifact",
        "component_slug": None,
    })

    # Cross-agent & cross-repository coordination reference + handoff template (always)
    files.append({
        "path": "references/cross-agent-coordination.reference.md",
        "template": f"{agents_dir}cross-agent-coordination.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/handoff-request.template.md",
        "template": f"{agents_dir}handoff-request.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Git operations merge workflow reference (always)
    files.append({
        "path": "references/github-workflows-merge.reference.md",
        "template": f"{agents_dir}github-workflows-merge.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Branch lifecycle reference (always — git-operations / cleanup / orchestrator closeout)
    files.append({
        "path": "references/branch-lifecycle.reference.md",
        "template": f"{agents_dir}branch-lifecycle.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Work summary references (always — work-summarizer support)
    files.append({
        "path": "references/work-summary-spec.reference.md",
        "template": f"{agents_dir}work-summary-spec.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/work-summary-tooling.reference.md",
        "template": f"{agents_dir}work-summary-tooling.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/work-summary-backfill.reference.md",
        "template": f"{agents_dir}work-summary-backfill.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({  # #454: the closed trigger catalog and per-entry schema (book Ch 16 §4)
        "path": "references/work-summary-trigger-catalog.reference.md",
        "template": f"{agents_dir}work-summary-trigger-catalog.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Parallelization reference (always — @orchestrator Workflow 0A support;
    # documents the independence heuristic + parallel_plan analyzer for all
    # frameworks, including those with no skills concept).
    files.append({
        "path": "references/parallelization.reference.md",
        "template": f"{agents_dir}parallelization.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Net-benefit prioritization (always — the plan rule's prioritization clause and
    # @orchestrator Workflow 0C steps 1/3/6 + Workflow 10 step 2a). The S/B/C/p rubric, bands,
    # safety floor, pins and rating governance; backed by agentteams.plan_priority.
    files.append({
        "path": "references/net-benefit-prioritization.reference.md",
        "template": f"{agents_dir}net-benefit-prioritization.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Script consolidation (always — the evidence-gathering procedure behind @code-hygiene's CH-08 / CH-27
    # judgment: phases, the reviewer brief, the two audit prompts, the "Reference branch" line every coverage
    # verdict carries (agentteams.ref_branch), and a USER-EDITABLE placement decision rule).
    files.append({
        "path": "references/script-consolidation.reference.md",
        "template": f"{agents_dir}script-consolidation.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Sandbox operator handoff (always — @orchestrator's Sandbox Operator Handoff sub-protocol,
    # Workflow 0's capability-gap check, Workflow 11's closeout gates, @git-operations). How a
    # sandboxed agent hands refused work to the operator as a reviewable .sh script plus the complete
    # command to run it; backed by agentteams.sandbox_handoff.
    files.append({
        "path": "references/sandbox-handoff.reference.md",
        "template": f"{agents_dir}sandbox-handoff.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # API impact review (always — @orchestrator's API Impact Review sub-protocol, Workflow 11 gate 6b).
    # What the pre-commit hook detects, how review state is computed from the commits and the committed
    # ledger, and the review / update / audit / revise / record loop; backed by agentteams.api_impact.
    files.append({
        "path": "references/api-impact.reference.md",
        "template": f"{agents_dir}api-impact.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Operator decision query (always — @orchestrator's Operator Decision Query sub-protocol). How an
    # agent puts a decision to the operator through the host's interactive selection interface, with
    # the recommended option first, and what to do when no operator is present.
    files.append({
        "path": "references/operator-decision.reference.md",
        "template": f"{agents_dir}operator-decision.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Instruction-authority ordering (always). The project's authority_sources hierarchy ranks
    # sources of *fact*; this ranks sources of *instruction*, which is the ordering a prompt
    # injection actually attacks. Deliberately fenceless so emit wraps it whole — see the note at
    # the top of the template.
    files.append({
        "path": "references/instruction-authority.reference.md",
        "template": f"{agents_dir}instruction-authority.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Spawn-authority & query-funnel reference (always — @orchestrator Workflows 12/13 and
    # @repo-liaison Protocol 3's delegate branch). Single source of truth for the spawner-authority
    # principle, the three-axis reconciliation, the carve-out + refusal mechanisms, the in-repo
    # nested-orchestrator depth budget, and the escalation ledger. The orchestrator's fenced
    # workflow/rule text stays terse and points here.
    files.append({
        "path": "references/orchestrator-spawn-authority.reference.md",
        "template": f"{agents_dir}orchestrator-spawn-authority.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Red-team methodology (always — @adversarial's standing-audit extension). Carries the
    # seven-phase cycle, the T0/T1/T2 tier model, the five outcome classes, and the six ways a
    # red team fools itself.
    #
    # Deliberately a REFERENCE rather than a 31st agent. @adversarial is already the
    # presupposition critic and already runs on every plan; "does this control actually
    # measure what it claims" is the same competence. A separate @redteam agent would cost
    # every generated team a file, a routing row in the orchestrator, and a slot in every
    # "which agent do I call" decision — for a role that fires on a schedule rather than on
    # request.
    files.append({
        "path": "references/redteam-methodology.reference.md",
        "template": f"{agents_dir}redteam-methodology.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Post-Deliverable Retrospective reference (always — @orchestrator Workflow 1/2/3
    # support; @repo-liaison Protocol 5 support).
    files.append({
        "path": "references/retrospective-remediation.reference.md",
        "template": f"{agents_dir}retrospective-remediation.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # CLI tool discovery + skill-generation references (always — @orchestrator Workflow 0
    # "Capability gap check" support). Framework-agnostic methodology: how to discover/expand
    # actual shell capability, and the attempt-then-build-infrastructure protocol for a
    # confirmed gap. Uniform `type: "reference"` for every framework — this module reserves
    # `type: "skill"` for the manifest-driven tool_agents pathway, not unconditional content.
    files.append({
        "path": "references/cli-tool-discovery.reference.md",
        "template": f"{agents_dir}cli-tool-discovery.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })
    files.append({
        "path": "references/skill-generation.reference.md",
        "template": f"{agents_dir}skill-generation.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # External-retrieval quality gate (always — content-enricher.agent.md is emitted
    # unconditionally for every team further below, and its own procedure links here;
    # research-analyst/tool-doc-researcher link here too when either is selected). The
    # mandatory adversarial + conflict-auditor pass on any summary built from
    # externally-retrieved information.
    files.append({
        "path": "references/external-retrieval-quality-gate.reference.md",
        "template": f"{agents_dir}external-retrieval-quality-gate.reference.template.md",
        "type": "reference",
        "component_slug": None,
    })

    # Process-bloat method (only with the devops-bloat agent, which joins the roster with the PR agents):
    # tiers, admission test, gate-retention test, the floor; backed by agentteams.gate_catch_ledger.
    if "devops-bloat" in archetypes:
        files.append({
            "path": "references/devops-bloat.reference.md",
            "template": f"{agents_dir}devops-bloat.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })

    if "retrieval-integrator" in archetypes:
        files.append({
            "path": "references/retrieval-integration.reference.md",
            "template": f"{agents_dir}retrieval-integration.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })
        files.append({
            "path": "references/retrieval-trigger-contract.reference.md",
            "template": f"{agents_dir}retrieval-trigger-contract.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })

    if "ux-auditor" in archetypes:
        files.append({
            "path": "references/experiential-ux.reference.md",
            "template": f"{agents_dir}experiential-ux.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })
    if "application-tester" in archetypes:
        files.append({
            "path": "references/application-tester-contracts.reference.md",
            "template": f"{agents_dir}application-tester-contracts.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })

    if x_discourse:
        files.append({
            "path": "references/x-discourse-extraction.reference.md",
            "template": f"{domain_dir}x-discourse-extraction.reference.template.md",
            "type": "reference",
            "component_slug": None,
        })
        skill_adapter = _skill_adapter(framework)
        if skill_adapter is not None:
            sweep_path = skill_adapter.skill_output_rel_path("x-discourse-sweep")
            sweep_type = "skill"
        else:
            sweep_path = "references/x-discourse-sweep.reference.md"
            sweep_type = "reference"
        files.append({
            "path": sweep_path,
            "template": f"{domain_dir}x-discourse-sweep.skill.template.md",
            "type": sweep_type,
            "component_slug": None,
        })
        files.append({
            "path": "bus/wave1-request.json",
            "template": f"{domain_dir}x-discourse-wave.request.template.json",
            "type": "project-root-artifact",
            "component_slug": None,
        })
        files.append({
            "path": "requirements-xsearch.txt",
            "template": f"{domain_dir}x-discourse-requirements.template.txt",
            "type": "project-root-artifact",
            "component_slug": None,
        })

    # Workstream experts
    for comp in components:
        files.append({
            "path": f"{comp['slug']}-expert.agent.md",
            "template": "workstream-expert.template.md",
            "type": "agent",
            "component_slug": comp["slug"],
        })

    # Framework instructions file in repository root
    instructions_path = f"../{COPILOT_INSTRUCTIONS_FILENAME}"
    if framework == "claude":
        instructions_path = "../CLAUDE.md"

    files.append({
        "path": instructions_path,
        "template": "copilot-instructions.template.md",
        "type": "instructions",
        "component_slug": None,
    })

    # Builder agent (framework-native)
    builder_templates = {
        "copilot-vscode": "builder/team-builder-copilot-vscode.template.md",
        "copilot-cli": "builder/team-builder-copilot-cli.template.md",
        "claude": "builder/team-builder-claude.template.md",
        "goose": "builder/team-builder-goose.template.md",
        # agents-md reuses the copilot-vscode builder source; AgentsMdAdapter
        # .render_builder_file neutralizes it into a plain .agents/ Markdown file.
        "agents-md": "builder/team-builder-copilot-vscode.template.md",
        # codex: same copilot-vscode builder source; CodexAdapter.render_builder_file
        # renders it as a .codex/agents/team-builder.toml custom agent.
        "codex": "builder/team-builder-copilot-vscode.template.md",
        "grok": "builder/team-builder-grok.template.md",
    }
    if framework in builder_templates:
        files.append({
            "path": "team-builder.agent.md",
            "template": builder_templates[framework],
            "type": "builder",
            "component_slug": None,
        })

    # SETUP-REQUIRED.md
    files.append({
        "path": "SETUP-REQUIRED.md",
        "template": "",
        "type": "setup-required",
        "component_slug": None,
    })

    # Team topology graph — generated post-render in build_team.py
    files.append({
        "path": "references/pipeline-graph.md",
        "template": "",
        "type": "graph",
        "component_slug": None,
    })
    # Companion SVG diagrams referenced by the graph .md (raw XML, no content fence)
    files.append({
        "path": "references/pipeline-graph.svg",
        "template": "",
        "type": "graph-svg",
        "component_slug": None,
    })
    files.append({
        "path": "references/pipeline-handoffs.svg",
        "template": "",
        "type": "graph-svg",
        "component_slug": None,
    })

    # Content enricher — user-invocable agent for filling MANUAL placeholders
    files.append({
        "path": "content-enricher.agent.md",
        "template": "domain/content-enricher.template.md",
        "type": "agent",
        "component_slug": None,
    })

    return files


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------
