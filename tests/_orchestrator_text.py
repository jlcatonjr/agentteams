"""The orchestrator's text with its workflow procedures spliced back in, for content tests.

The orchestrator body keeps a workflow index (heading, trigger, gates); the procedures live in the
``workflow_procedures`` fence of ``references/orchestrator-workflows.reference.md``. A test that checks a
workflow's steps reads this splice, so it still finds them inside the ``available_workflows`` fence.
"""

from __future__ import annotations

from pathlib import Path

from agentteams.redteam.workflow_spec import load_template, with_procedures

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = "orchestrator-workflows.reference.md"


def template() -> str:
    """The orchestrator template with the procedures reference template's fence spliced into its index."""
    return load_template(ROOT)


def procedures_template() -> str:
    """The procedures reference template's text."""
    return (ROOT / "agentteams/templates/universal/orchestrator-workflows.reference.template.md").read_text(
        encoding="utf-8")


def rendered(agents_dir: Path, name: str = "orchestrator.agent.md") -> str:
    """A rendered orchestrator file with its team's procedures reference spliced into its index."""
    body = (agents_dir / name).read_text(encoding="utf-8")
    ref = agents_dir / "references" / REFERENCE
    return with_procedures(body, ref.read_text(encoding="utf-8")) if ref.is_file() else body


def rendered_text(body: str, reference: str) -> str:
    """Splice rendered *reference* text into rendered orchestrator *body* text."""
    return with_procedures(body, reference)


def procedures_fence() -> str:
    """The ``workflow_procedures`` fence of the procedures reference template (routing rows included)."""
    text = procedures_template()
    return text[text.index("<!-- AGENTTEAMS:BEGIN workflow_procedures"):
                text.index("<!-- AGENTTEAMS:END workflow_procedures -->")]
