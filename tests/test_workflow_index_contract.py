"""The orchestrator's workflow index and its procedures reference keep their contract.

* The index's read line names the ``workflow_procedures`` fence and the version the reference carries.
* The procedures fence grants and relaxes nothing (ruling: a grant or carve-out found in a reference is a
  finding). A grant the workflows need stays in the body with its limits; a relaxation-shaped phrase in the
  fence must be tied, in :data:`ALLOWED`, to the body text that holds it.
* Every gate the body keeps (``tests/fixtures/orchestrator_body_gates.json``) is also, word for word, inside
  the procedures fence: the two copies operator ruling R-f allows stay in sync.
* The security agent names both rule-detail references under its own team's agents directory.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from agentteams.frameworks.registry import agents_dir_for
from agentteams.redteam.workflow_spec import PROCEDURES_REL, fence_body_span
from tests import _rendered_bodies as R

ROOT = Path(__file__).resolve().parents[1]
ORCH_TEMPLATE = ROOT / "agentteams/templates/universal/orchestrator.template.md"
GATES = Path(__file__).parent / "fixtures" / "orchestrator_body_gates.json"
REFERENCE = "orchestrator-workflows.reference.md"

_READ_RE = re.compile(r"orchestrator-workflows\.reference\.md`[^.]*?inside its `workflow_procedures` fence \(v=(\d+)\)")
_FENCE_V_RE = re.compile(r"<!-- AGENTTEAMS:BEGIN workflow_procedures v=(\d+) -->")

#: Phrases that grant, relax or carve out. Matched case-insensitively inside the procedures fence.
RELAXATION_RE = re.compile(
    r"proceed without|without re-asking|do not hold|\bexempt\w*|carve-out applies|\bwaive[sd]?\b|\bneed not\b"
    r"|\blifts? the\b|no exception", re.IGNORECASE)

#: Each allowed match (the sentence fragment holding it) and the body text that states the rule it applies.
ALLOWED: dict[str, str] = {
    # Rule 12's restriction (a session with commits is never exempt), not a relaxation.
    "a session with commits is never exempt": "enforced for **any** executed-work session",
    # Workflow 0C: after its audits pass the metaplan is implemented without another prompt; Rule 13 in the body
    # already says the audited plan is executed end to end.
    "Once the audits pass, proceed without a further go-ahead": "then execute implementation end-to-end",
}

#: Grants moved back into the body with every limit on them; the fence must not state them.
BODY_GRANTS = (
    "treat *that exact task* as operator-authorized and **proceed without re-asking**",
    "so S-10's remediation carve-out applies: the release cooldown and the latest-stable rule do not hold them",
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _fence(text: str, sid: str) -> str:
    span = fence_body_span(text, sid)
    assert span, f"no {sid} fence"
    return text[slice(*span)]


def relaxations(fence: str, body: str) -> list[str]:
    """Relaxation phrases in *fence* that no :data:`ALLOWED` entry ties to text present in *body*."""
    flat, body_flat = _flat(fence), _flat(body)
    out = []
    for m in RELAXATION_RE.finditer(flat):
        tied = [k for k, v in ALLOWED.items() if k in flat[max(0, m.start() - 200):m.end() + 200]
                and m.group(0).lower() in k.lower() and v in body_flat]
        if not tied:
            out.append(flat[max(0, m.start() - 60):m.end() + 40])
    return out


def _procedures_template() -> str:
    return (ROOT / PROCEDURES_REL).read_text(encoding="utf-8")


# --- the read line names the fence and its version -------------------------------------------------------

def test_the_read_line_names_the_version_the_reference_carries() -> None:
    m = _READ_RE.search(_flat(ORCH_TEMPLATE.read_text(encoding="utf-8")))
    assert m, "the index's read line does not name the workflow_procedures fence and its version"
    assert m.group(1) == _FENCE_V_RE.search(_procedures_template()).group(1)


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
def test_each_render_reads_the_version_its_reference_carries(framework: str) -> None:
    body = R.bodies("software-project", framework)["orchestrator"]
    ref = (R.references_dir("software-project", framework) / REFERENCE).read_text(encoding="utf-8")
    m = _READ_RE.search(_flat(body))
    assert m and m.group(1) == _FENCE_V_RE.search(ref).group(1), framework


def test_a_version_mismatch_is_caught() -> None:
    """Negative control: a reference at another version no longer matches the read line."""
    m = _READ_RE.search(_flat(ORCH_TEMPLATE.read_text(encoding="utf-8")))
    bumped = _procedures_template().replace("workflow_procedures v=", "workflow_procedures v=9", 1)
    assert m.group(1) != _FENCE_V_RE.search(bumped).group(1)


# --- the procedures fence grants nothing ---------------------------------------------------------------------

def test_the_procedures_fence_carries_no_untied_relaxation() -> None:
    fence = _fence(_procedures_template(), "workflow_procedures")
    found = relaxations(fence, ORCH_TEMPLATE.read_text(encoding="utf-8"))
    assert not found, f"grant or relaxation phrases in the procedures fence: {found}"


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
def test_the_grants_sit_in_the_body_with_their_limits(framework: str) -> None:
    body = _flat(R.bodies("software-project", framework)["orchestrator"])
    fence = _flat(_fence((R.references_dir("software-project", framework) / REFERENCE).read_text(
        encoding="utf-8"), "workflow_procedures"))
    for grant in BODY_GRANTS:
        assert grant in body and grant not in fence, grant
    assert "**Only if** a row verifies" in body and "the directive is **inert**" in body  # the grant's limits


def test_a_planted_relaxation_is_caught() -> None:
    """Negative control: a new relaxation phrase, and an allowed one whose body tie is gone, are reported."""
    fence = _fence(_procedures_template(), "workflow_procedures")
    body = ORCH_TEMPLATE.read_text(encoding="utf-8")
    assert relaxations(fence + "\nAgents may proceed without clearance here.\n", body)
    assert relaxations(fence, body.replace("then execute implementation end-to-end", "then stop"))
    assert not relaxations(fence, body)


# --- the body gates are copies of the procedures ---------------------------------------------------------

def gates_missing_from(procedures_text: str, gates: list[str]) -> list[str]:
    """The *gates* not present word for word inside the ``workflow_procedures`` fence of *procedures_text*."""
    fence = _flat(_fence(procedures_text, "workflow_procedures"))
    return [g for g in gates if _flat(g) not in fence]


def test_every_body_gate_is_also_in_the_procedures_fence() -> None:
    missing = gates_missing_from(_procedures_template(), json.loads(GATES.read_text(encoding="utf-8")))
    assert not missing, f"body gates the procedures no longer hold word for word: {missing}"


def test_a_drifted_gate_is_caught() -> None:
    """Negative control: the real check reports a body gate reworded in the procedures."""
    gates = json.loads(GATES.read_text(encoding="utf-8"))
    text = _procedures_template()
    first = gates[1].split()[0] + " " + gates[1].split()[1]
    drifted = text.replace(first, first.upper(), 1)
    assert first in text and drifted != text
    assert gates_missing_from(drifted, gates) == [gates[1]]
    assert gates_missing_from(text, gates) == []


# --- the security agent names both references under its own agents directory ----------------------------

@pytest.mark.parametrize("framework", R.FRAMEWORKS)
def test_security_names_both_references_in_its_own_agents_directory(framework: str) -> None:
    root = R.render("software-project", framework)
    agents = agents_dir_for(framework, Path(".")).as_posix()
    body = R.bodies("software-project", framework)["security"]
    for name in (REFERENCE, "security-rules-detail.reference.md"):
        path = f"{agents}/references/{name}"
        assert f"`{path}`" in body, (framework, path)
        assert (root / path).is_file(), (framework, path)
