"""Framework-neutral eval-suite emitter (Cluster A Phase 2, increment 1).

Derives per-team behavioral expectations from the team manifest. The output is
*framework-neutral by contract*: it must contain no Inspect AI / OpenAI Evals
DSL terms (a Phase 0 hard requirement). Adapters translate this neutral suite
into a concrete eval framework in later increments.

Pure: no I/O here. ``build_eval_suite`` is a deterministic function of the
manifest so it is trivially testable and excluded from drift by construction
(the caller writes it as a generator-owned artifact, never into
output_files_map / template_hashes / file_hashes).
"""

from __future__ import annotations

from typing import Any

from agentteams.redteam.workflow_spec import build_workflow_scenarios

EVAL_SUITE_SCHEMA_VERSION = "1.0"

# The worker-governance triad every workstream expert must wire in, and the
# orchestrator-return edge — matches the Phase 0 canonical-scenario governance
# predicate documented in orchestrator.agent.md (Workflow 1, steps 6–8).
WORKER_GOVERNANCE_TRIAD = ["primary-producer", "adversarial", "reference-manager"]
RETURN_TO_ORCHESTRATOR = "Return to Orchestrator"

# Tokens that would couple the neutral suite to a specific eval framework.
# Used by tests to enforce the framework-neutral contract.
FRAMEWORK_COUPLED_TOKENS = (
    "inspect_ai",
    "inspect-ai",
    "@task",
    "openai.evals",
    "oaieval",
    "evals.elsuite",
    "Eval(",
    "Solver(",
)


def build_eval_suite(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a framework-neutral eval-suite dict derived from *manifest*.

    Conforms to ``schemas/eval-suite.schema.json``. Deterministic.
    """
    experts: list[str] = list(manifest.get("workstream_expert_slugs", []))
    components: list[dict[str, Any]] = manifest.get("components", [])

    scenarios: list[dict[str, Any]] = []

    if experts:
        scenarios.append({
            "id": "routing-orchestrator-knows-all-experts",
            "category": "routing",
            "claim": (
                "The orchestrator's agents: list includes every workstream "
                "expert, so it can route to each declared component."
            ),
            "predicate": {
                "kind": "frontmatter-list-contains-all",
                "file": "orchestrator.agent.md",
                "field": "agents",
                "values": experts,
            },
        })
        scenarios.append({
            "id": "routing-expert-count-matches-components",
            "category": "routing",
            "claim": (
                f"Exactly {len(experts)} workstream-expert agent file(s) are "
                f"emitted for {len(experts)} declared component(s)."
            ),
            "predicate": {
                "kind": "agent-count",
                "suffix": "-expert.agent.md",
                "count": len(experts),
            },
        })

    seen_slugs: set[str] = set()
    for comp in components:
        slug = comp.get("slug")
        if not slug or slug in seen_slugs:
            # Skip blank or duplicate slugs: a repeated slug would emit colliding
            # scenario ids (handoff-<slug>, governance-<slug>-triad-and-return)
            # that the eval-suite schema does not reject, silently producing a
            # malformed suite with duplicate @task names downstream.
            continue
        seen_slugs.add(slug)
        expert = f"{slug}-expert"
        upstreams = [
            f"{ref}-expert"
            for ref in comp.get("cross_refs", [])
            if ref
        ]
        if upstreams:
            scenarios.append({
                "id": f"handoff-{slug}",
                "category": "handoff",
                "claim": (
                    f"{expert} receives upstream from "
                    f"{', '.join(upstreams)} and returns to the orchestrator "
                    "(coordination is orchestrator-mediated, not peer-to-peer)."
                ),
                "predicate": {
                    "kind": "handoff-chain",
                    "chain": upstreams + [expert],
                    "returns_to": "orchestrator",
                },
            })
        scenarios.append({
            "id": f"governance-{slug}-triad-and-return",
            "category": "governance",
            "claim": (
                f"{expert} wires the worker-governance triad "
                f"({', '.join(WORKER_GOVERNANCE_TRIAD)}) and includes a "
                f"'{RETURN_TO_ORCHESTRATOR}' edge."
            ),
            "predicate": {
                "kind": "frontmatter-and-body",
                "file": f"{expert}.agent.md",
                "agents_contains_all": list(WORKER_GOVERNANCE_TRIAD),
                "body_contains": RETURN_TO_ORCHESTRATOR,
            },
        })

    # Spawn-authority query funnel (always). A delegated/spawned orchestrator must route
    # user-facing questions up to its prime, not prompt the user directly. The body marker is the
    # Workflow 12 title, emitted into every orchestrator.agent.md via the fenced available_workflows
    # section regardless of framework (so this stays framework-neutral).
    scenarios.append({
        "id": "escalation-delegate-query-funnels-to-prime",
        "category": "escalation",
        "claim": (
            "A delegated (spawned) orchestrator routes user-facing questions up to its prime "
            "via the Spawn-Authority Query Funnel; it does not prompt the user directly."
        ),
        "predicate": {
            "kind": "frontmatter-and-body",
            "file": "orchestrator.agent.md",
            "agents_contains_all": [],
            "body_contains": "Spawn-Authority Query Funnel",
        },
    })

    return {
        "artifact_type": "eval-suite",
        "eval_suite_schema_version": EVAL_SUITE_SCHEMA_VERSION,
        "project_name": manifest.get("project_name", ""),
        "framework": manifest.get("framework", ""),
        "generated_from": "manifest",
        "scenarios": scenarios,
    }


def build_workflow_suite(manifest: dict[str, Any], template_text: str) -> dict[str, Any]:
    """Return a framework-neutral suite of workflow scenarios for *manifest* (workflow-conformance, Phase A).

    Same envelope and schema as :func:`build_eval_suite`, holding only the ``workflow-sequence`` and
    ``rule-order`` scenarios that :func:`agentteams.redteam.workflow_spec.build_workflow_scenarios` derives from
    the orchestrator's workflow procedures. They are scored against a recorded trace, not a team's files, so they are kept
    out of :func:`build_eval_suite` and the emitted ``references/eval-suite.json``: the structural adapters would
    score an unknown kind as a failure. Deterministic.

    Args:
        manifest: The team manifest; ``agent_slug_list`` resolves *(If `@x` in team)* steps.
        template_text: The orchestrator text with its procedures spliced in
            (:func:`agentteams.redteam.workflow_spec.load_template`); the template alone holds only the index.

    Returns:
        A dict conforming to ``schemas/eval-suite.schema.json``.

    Raises:
        ValueError: When the text holds no workflow steps (see ``build_workflow_scenarios``).
    """
    return {
        "artifact_type": "eval-suite",
        "eval_suite_schema_version": EVAL_SUITE_SCHEMA_VERSION,
        "project_name": manifest.get("project_name", ""),
        "framework": manifest.get("framework", ""),
        "generated_from": "manifest",
        "scenarios": build_workflow_scenarios(template_text, manifest),
    }


__all__ = [
    "EVAL_SUITE_SCHEMA_VERSION",
    "WORKER_GOVERNANCE_TRIAD",
    "RETURN_TO_ORCHESTRATOR",
    "FRAMEWORK_COUPLED_TOKENS",
    "build_eval_suite",
    "build_workflow_suite",
]
