"""Whole-value validators refuse a trailing newline.

``re.match`` with a pattern ending in ``$`` accepts ``value + "\\n"``, because ``$`` also matches just before a
final newline. The validators below check one whole value (an id, a host, a key id, a date), so each uses
``fullmatch``. Every case pairs the newline-suffixed value (refused) with the same value without it (accepted).
"""
from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import pytest

from agentteams import fence_inject, surface_matrix
from agentteams.vulnscan import escalations, grant_v2, handoff, merge_digest, notes, run_records

REPO = Path(__file__).resolve().parent.parent

#: Unpinned modules converted together with the pinned ones; every ENFORCEMENT_MODULES entry is checked too.
EXTRA_MODULES = ("agentteams/fence_inject.py", "agentteams/ingest.py", "agentteams/surface_matrix.py")

#: ``(module, pattern)`` pairs whose ``.match`` is a line parse, not a whole-value check. Each entry permits any
#: ``.match`` on that pattern in that module, so keep the list short and the reason exact.
_BUNDLE = ("hash-pinned WASM bundle: accepted only until the bundle is re-pinned; the follow-up converts all seven, "
           "re-pins the bundle hash in the same commit and deletes these entries")
ALLOWED = {
    ("agentteams/cli/decision_log.py", "_INSTANCE_ID_SUFFIX_RE"): "not converted yet: other open work edits this file",
    ("agentteams/wasm_exec.py", "_GUEST_RE"): _BUNDLE,
    ("agentteams/wasm_exec.py", "_ARGV0_RE"): _BUNDLE,
    ("agentteams/wasm_exec.py", "_AGENT_RE"): _BUNDLE,
    ("agentteams/wasm_exec.py", "_SRC_NAME_RE"): _BUNDLE,
    ("agentteams/data/agentteams-wasm-mcp.py", "_AGENT_RE"): _BUNDLE,
    ("agentteams/data/agentteams-wasm-mcp.py", "_SEGMENT_RE"): _BUNDLE,
    ("agentteams/data/agentteams-wasm-mcp.py", "_HEX64"): _BUNDLE,
}


def _text(node: ast.AST) -> str | None:
    """A pattern expression's literal text (f-string holes as ``{}``), or None when it is not literal."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text(node.left), _text(node.right)
        return left + right if left is not None and right is not None else None
    return None


def _anchored(pattern: str | None, flags: list[ast.AST]) -> bool:
    """A pattern ending in an unescaped ``$`` and not compiled MULTILINE (any other flag still counts)."""
    names = {getattr(n, "attr", getattr(n, "id", "")) for f in flags for n in ast.walk(f)}
    return pattern is not None and pattern.endswith("$") and not pattern.endswith("\\$") \
        and not names & {"M", "MULTILINE"} and "(?m" not in pattern


def _compiled_anchored(value: ast.AST) -> bool:
    return isinstance(value, ast.Call) and getattr(value.func, "attr", "") == "compile" and bool(value.args) \
        and _anchored(_text(value.args[0]), [*value.args[1:], *(k.value for k in value.keywords)])


def _module_rel(dotted: str) -> str:
    path = dotted.replace(".", "/")
    return f"{path}.py" if (REPO / f"{path}.py").is_file() else f"{path}/__init__.py"


_NAMES: dict[str, set[str]] = {}


def _names_in(tree: ast.Module) -> set[str]:
    """Module-level names bound to an anchored ``re.compile`` in *tree*."""
    return {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None
            and _compiled_anchored(n.value)
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}


def _anchored_names(rel: str) -> set[str]:
    """Module-level names bound to an anchored ``re.compile`` in the repository file *rel* (cached)."""
    if rel not in _NAMES:
        path = REPO / rel
        _NAMES[rel] = _names_in(ast.parse(path.read_text("utf-8"))) if path.is_file() else set()
    return _NAMES[rel]


def _anchored_match_calls(path: Path, rel: str = "") -> list[tuple[str, int]]:
    """``(pattern, line)`` for each ``.match(`` on an anchored pattern: local, imported by name, ``mod.NAME``, or
    an inline ``re.match("...$", value)``."""
    tree = ast.parse(path.read_text("utf-8"))
    local = _names_in(tree)
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").startswith("agentteams"):
            for alias in node.names:
                if alias.name in _anchored_names(_module_rel(node.module)):
                    local.add(alias.asname or alias.name)
                else:
                    modules[alias.asname or alias.name] = _module_rel(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            modules.update({a.asname or a.name: _module_rel(a.name) for a in node.names
                            if a.name.startswith("agentteams") and a.asname})
    found = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "match"):
            continue
        target = n.func.value
        if isinstance(target, ast.Name) and target.id in local:
            found.append((target.id, n.lineno))
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) \
                and target.attr in _anchored_names(modules.get(target.value.id, "")):
            found.append((target.attr, n.lineno))
        elif isinstance(target, ast.Name) and target.id == "re" and n.args \
                and _anchored(_text(n.args[0]), [*n.args[2:], *(k.value for k in n.keywords)]):
            found.append(("re.match", n.lineno))
    return [(name, line) for name, line in found if (rel, name) not in ALLOWED]


def _guarded() -> list[str]:
    from agentteams.integrity import ENFORCEMENT_MODULES, INSTALLED_COPIES

    # The per-install hook copies are gitignored and absent from a clean checkout; their tracked template is listed.
    listed = {m for m in (*ENFORCEMENT_MODULES, *EXTRA_MODULES) if m.endswith(".py") and m not in INSTALLED_COPIES}
    missing = sorted(m for m in listed if not (REPO / m).is_file())
    assert not missing, f"listed modules missing on disk (a guard over nothing is not a pass): {missing}"
    return sorted(listed)


@pytest.mark.parametrize("rel", _guarded())
def test_whole_value_validators_use_fullmatch(rel):
    assert not _anchored_match_calls(REPO / rel, rel), rel


def test_every_allowlist_entry_is_still_needed():
    """An entry whose pattern no longer has a ``.match`` call is stale and is removed, not kept as a permit."""
    for rel, name in ALLOWED:
        assert any(n == name for n, _ in _anchored_match_calls(REPO / rel)), (rel, name)   # rel="" filters nothing


@pytest.mark.parametrize("src, hits", [
    ('import re\n_ID_RE = re.compile(r"^a$")\nx = _ID_RE.match("a")\n', [("_ID_RE", 3)]),
    ('import re\n_ID_RE = re.compile(r"^a$", re.ASCII)\nx = _ID_RE.match("a")\n', [("_ID_RE", 3)]),
    ('import re\nP = re.compile(rf"^{X}$")\nx = P.match("a")\n', [("P", 3)]),
    ('import re\nx = re.match(r"^a$", v)\n', [("re.match", 2)]),
    ('from agentteams.slugs import AGENT_SLUG_RE\nx = AGENT_SLUG_RE.match("a")\n', []),  # unanchored: fullmatch-only
    ('import re\n_ID_RE = re.compile(r"^a$")\nx = _ID_RE.fullmatch("a")\n', []),
    ('import re\nL = re.compile(r"^a$", re.M)\nx = L.match("a")\n', []),
])
def test_guard_sees_a_match_call(tmp_path, src, hits):
    """Negative controls: the guard flags ``.match(`` on an anchored pattern, flags or not, and passes
    ``fullmatch``, a MULTILINE pattern, and an unanchored one."""
    path = tmp_path / "m.py"
    path.write_text(src, "utf-8")
    assert _anchored_match_calls(path) == hits


@pytest.mark.parametrize("src, hits", [
    ("from agentteams.cli import key_retirement as kr\nx = kr.KEY_ID_RE.match(v)\n", [("KEY_ID_RE", 2)]),
    ("from agentteams.cli import key_retirement as kr\nx = kr.KEY_ID_RE.fullmatch(v)\n", []),
    ("from agentteams.cli import key_retirement as kr\nx = kr.RECORD_FIELDS.match(v)\n", []),   # not a pattern
    ("from agentteams.cli.key_retirement import KEY_ID_RE\nx = KEY_ID_RE.match(v)\n", [("KEY_ID_RE", 2)]),
    ("from agentteams.cli.key_retirement import KEY_ID_RE as K\nx = K.match(v)\n", [("K", 2)]),
    ("from agentteams.cli.key_retirement import KEY_ID_RE\nx = KEY_ID_RE.fullmatch(v)\n", []),
    ("from agentteams.runner_wasm import _AGENT\nx = _AGENT.match(v)\n", [("_AGENT", 2)]),   # compiled re.ASCII
])
def test_guard_resolves_imported_patterns(tmp_path, src, hits):
    """Both resolution paths, with negative controls: ``mod.NAME.match`` and ``from mod import NAME``."""
    path = tmp_path / "m.py"
    path.write_text(src, "utf-8")
    assert _anchored_match_calls(path) == hits


def test_fence_id_base():
    assert fence_inject._unique_fence_id("", "retro_fit") == "retro_fit"
    with pytest.raises(ValueError):
        fence_inject._unique_fence_id("", "retro_fit\n")


def test_surface_matrix_names():
    assert surface_matrix._clean(["Read", "Read\n"]) == ["Read", "(invalid entry)"]


def test_grant_host_pair_and_formula_and_window():
    assert grant_v2.pair("web1:nginx", what="x") == ("web1", "nginx")
    with pytest.raises(ValueError):
        grant_v2.pair("web1\n:nginx", what="x")
    assert grant_v2.refused_formula("jq") == "" and grant_v2.refused_formula("jq\n")
    noon = datetime(2026, 1, 1, 12, 0)
    assert grant_v2.in_window("11:00-13:00", noon) and not grant_v2.in_window("11:00-13:00\n", noon)


def test_escalation_ids():
    with pytest.raises(escalations.EscalationError, match="malformed escalation id"):
        escalations.build_resolution("ve-0123456789abcdef\n", "why", "k1")
    with pytest.raises(escalations.EscalationError, match="malformed key_id"):
        escalations.build_resolution("ve-0123456789abcdef", "why", "k1\n")


def test_note_and_known_entry_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "notes_dir", lambda: tmp_path)
    assert notes.remove("note-0123456789abcdef") is False
    with pytest.raises(ValueError):
        notes.remove("note-0123456789abcdef\n")
    from agentteams.vulnscan import known

    monkeypatch.setattr(known, "store_dir", lambda: tmp_path)
    (tmp_path / "vk-0123456789abcdef\n.json").write_text("{}", "utf-8")
    assert known.remove("vk-0123456789abcdef\n") is False
    assert (tmp_path / "vk-0123456789abcdef\n.json").exists()


def test_handoff_id(tmp_path):
    with pytest.raises(Exception, match="handoff"):
        handoff.verify_directive(tmp_path, "h1\n")


def test_merge_digest_pr_and_run_name():
    sha = "a" * 40
    assert merge_digest.GreenPr("github.com/o/r", 1, sha)
    with pytest.raises(ValueError):
        merge_digest.GreenPr("github.com/o/r\n", 1, sha)
    with pytest.raises(ValueError):
        merge_digest.GreenPr("github.com/o/r", 1, sha + "\n")
    assert "2026-01-02:" in merge_digest.render_script([], "2026-01-02")
    assert "(unknown)" in merge_digest.render_script([], "2026-01-02\n")


def test_run_record_previous_id(tmp_path):
    status = tmp_path / "status.json"
    status.write_text('{"run_id": "run-1"}', "utf-8")
    assert run_records._previous_id(status) == "run-1"
    status.write_text('{"run_id": "run-1\\n"}', "utf-8")
    assert run_records._previous_id(status).startswith("earlier-")


def test_clearance_scope(tmp_path):
    from agentteams.cli.clearance_binding import clearance_action

    f = tmp_path / "f"
    f.write_text("x", "utf-8")
    assert clearance_action("merge-pr", f).startswith("merge-pr:sha256-")
    with pytest.raises(ValueError):
        clearance_action("merge-pr\n", f)


def test_relaxing_authorization_key_id(tmp_path):
    from agentteams.cli.decision_log import _load_verify_key

    with pytest.raises(RuntimeError, match="no Ed25519 verify key"):          # control: well-formed, just absent
        _load_verify_key(tmp_path, "k1", signature="")
    with pytest.raises(RuntimeError, match="missing/invalid key_id"):
        _load_verify_key(tmp_path, "k1\n", signature="")


@pytest.mark.parametrize("field, bad", [
    ("signed_by", "new\n"), ("not_after", "2026-01-01\n"), ("binding", "p:team\n"),
    ("signature_sha256", ["a" * 64 + "\n"]), ("signature", "b" * 128 + "\n"),
])
def test_key_retirement_record(field, bad):
    from agentteams.cli import key_retirement as kr

    doc = {"key_id": "old", "not_after": "2026-01-01", "signed_by": "new", "binding": "p:team",
           "signature_sha256": ["a" * 64], "signature": "b" * 128}
    assert kr.validate(dict(doc), "old")
    with pytest.raises(RuntimeError):
        kr.validate({**doc, field: bad}, "old")
    with pytest.raises(RuntimeError):
        kr.validate({**doc, "key_id": "old\n"}, "old\n")


def test_toolchain_group_and_carveout_key_ids():
    from agentteams.cli import carveout_commands, toolchain_group

    for pattern in (toolchain_group._KEY_ID_RE, carveout_commands._KEY_ID_RE):
        assert pattern.fullmatch("op-key.1") and not pattern.fullmatch("op-key.1\n")


def test_flagged_patterns_refuse_a_newline():
    """Patterns compiled with ``re.ASCII`` escaped the old guard; their callers now use fullmatch."""
    from agentteams import runner_wasm, sandbox_tokens

    assert runner_wasm._AGENT.fullmatch("agent-1") and not runner_wasm._AGENT.fullmatch("agent-1\n")
    assert sandbox_tokens.valid_rel("docs/a.md") == "docs/a.md"
    with pytest.raises(ValueError):
        sandbox_tokens.valid_rel("docs/a.md\n")


def test_github_remote_owner_name_refuses_an_embedded_newline():
    from agentteams.branch_inventory import github_repo_of

    assert github_repo_of("https://github.com/o/r.git") == "o/r"
    assert github_repo_of("https://github.com/o\nx/r") is None


def test_registry_origin_host_refuses_an_embedded_newline():
    from agentteams.vulnscan.registry import origin_identity

    assert origin_identity("https://github.com/o/r.git") == origin_identity("git@github.com:o/r") == "github.com/o/r"
    assert origin_identity("https://gith\nub.com/o/r") is None and origin_identity("gith\nub.com:o/r") is None


def test_shrink_allow_path_refuses_an_embedded_newline():
    from agentteams.shrink_allow import ShrinkAllowError, parse_entries

    assert parse_entries(["a b/x.md:content@0123456789ab"])       # a space in a path stays valid
    with pytest.raises(ShrinkAllowError):
        parse_entries(["a\nb/x.md:content@0123456789ab"])


def test_ingest_component_slug_refuses_a_trailing_newline():
    from agentteams.ingest import validate

    def slug_errors(slug):
        return [e for e in validate({"components": [{"slug": slug}]}) if "Component slug" in e]

    assert slug_errors("core-api") == [] and slug_errors("core-api\n")
