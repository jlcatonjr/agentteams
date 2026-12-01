"""Render the example briefs for the six agent frameworks and read each agent's body.

Shared by the body-budget, reference-trigger and must-stay-sentence tests. A render is done once per
(brief, framework) per test session, in-process, with the intelligence-freshness gate patched out (the
same stand-in ``test_canonical_files_per_framework.py`` uses); nothing is written outside a temporary
directory.

**What "body" means per framework** (the text an agent is given as its instructions):

* ``copilot-vscode``, ``copilot-cli``, ``claude``: the ``*.md`` agent file after its YAML front matter, as
  :mod:`agentteams.copilot_body_limit` measures it.
* ``agents-md``: the whole ``.agents/<slug>.md`` file (it carries no front matter).
* ``codex``: the ``developer_instructions`` string of ``.codex/agents/<slug>.toml``.
* ``goose``: the ``instructions: |`` block scalar of ``.goose/recipes/<slug>.yaml``, dedented.
"""

from __future__ import annotations

import atexit
import contextlib
import functools
import io
import json
import re
import shutil
import tempfile
import tomllib
import warnings
from pathlib import Path

import build_team
from agentteams.cli import security_gate
from agentteams.frameworks.goose_recipe_read import _recipe_block_scalar
from agentteams.frameworks.registry import agents_dir_for
from agentteams.yaml_frontmatter import parse_yaml_front_matter

ROOT = Path(__file__).resolve().parents[1]
BRIEFS = ("software-project", "data-pipeline", "research-project", "project-repositories")
FRAMEWORKS = ("copilot-vscode", "copilot-cli", "claude", "goose", "agents-md", "codex")

_SUFFIX = {"copilot-vscode": ".agent.md", "copilot-cli": ".agent.md", "claude": ".md",
           "agents-md": ".md", "codex": ".toml", "goose": ".yaml"}

_WORKDIR = Path(tempfile.mkdtemp(prefix="agent-bodies-"))
atexit.register(shutil.rmtree, _WORKDIR, ignore_errors=True)


@functools.cache
def render(brief: str, framework: str) -> Path:
    """Render *brief* for *framework* once and return the project root it was written under."""
    root = _WORKDIR / brief / framework
    agents = agents_dir_for(framework, root)
    args = ["--description", str(ROOT / "examples" / brief / "brief.json"), "--framework", framework,
            "--output", str(agents), "--yes", "--no-scan", "--security-offline"]
    saved = security_gate._assert_security_intelligence_fresh
    security_gate._assert_security_intelligence_fresh = lambda *_a, **_k: None
    try:
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            warnings.simplefilter("ignore")
            rc = build_team.main(args)
    finally:
        security_gate._assert_security_intelligence_fresh = saved
    assert rc == 0, f"render of {brief} for {framework} failed (rc={rc})"
    return root


def body_of(framework: str, text: str) -> str:
    """Return the instruction body of one agent file's *text* for *framework* (see the module docstring)."""
    if framework == "codex":
        return tomllib.loads(text).get("developer_instructions", "")
    if framework == "goose":
        return _recipe_block_scalar(text, "instructions")
    yaml_text, body = parse_yaml_front_matter(text)
    return body if yaml_text is not None else text


def agent_files(brief: str, framework: str) -> dict[str, Path]:
    """Map each agent slug to its file in the agents directory.

    Every agent file is included (the build log's ``agent_slug_list`` omits ``content-enricher`` and
    ``team-builder``, which are emitted too); ``SETUP-REQUIRED`` is a notice, not an agent.
    """
    agents = agents_dir_for(framework, render(brief, framework))
    suffix = _SUFFIX[framework]
    files = {p.name[: -len(suffix)]: p for p in sorted(agents.glob(f"*{suffix}"))
             if not p.name.startswith("SETUP-REQUIRED")}
    log = json.loads((agents / "references" / "build-log.json").read_text(encoding="utf-8"))
    missing = sorted(set(log["agent_slug_list"]) - set(files))
    assert not missing, f"{brief}/{framework}: no agent file for {missing}"
    return files


def bodies(brief: str, framework: str) -> dict[str, str]:
    """Map each agent slug to its rendered body."""
    return {slug: body_of(framework, p.read_text(encoding="utf-8"))
            for slug, p in agent_files(brief, framework).items()}


def references_dir(brief: str, framework: str) -> Path:
    """The framework's real references directory: ``references/`` inside its agents directory."""
    return agents_dir_for(framework, render(brief, framework)) / "references"


#: A backticked repository path under ``references/`` (optionally prefixed by an agents directory).
REFERENCE_PATH_RE = re.compile(r"`((?:[\w.-]+/)*references/[\w./-]+\.[A-Za-z]+)`")
