"""The brief field ``control_plane_protect`` (the ``@security`` design-review conditions).

* Monotonic: with the field ``true`` ``protect_control_plane`` is never false; ``false`` equals absent.
* Native generation and hub sync agree whenever the field is ``true`` (the cooperative, no-sandbox case included).
* A non-boolean value is refused at manifest build and in hub sync; the internal sync key is not injectable.
* researchteam's shape emits the control-plane denies for Claude and Goose without the tool narrowing; Codex is
  unchanged by the field; the default render (field absent or ``false``) is byte-identical.
* The three ``--doctor`` notices, each in its case only.
"""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import pytest

from agentteams import analyze
from agentteams import multi_sync as ms
from agentteams import wasm_config
from agentteams.control_plane_field import FIELD, doctor_lines
from agentteams.frameworks import _control_plane_protect as cpp
from agentteams.frameworks._goose_sandbox_emit import goose_sandbox_output_files, _seatbelt_path_expr
from agentteams.frameworks.registry import FRAMEWORKS

REPO = Path(__file__).resolve().parent.parent
BRIEF = json.loads((REPO / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8"))
_CP_RULES = ["Edit(/.agentteams/**)", "Edit(/.claude/agents/**)"]
_LEDGER_ONLY = ["Read(/.agentteams/**)", "Read(/.agentteams-queue/**)", "Edit(/.agentteams-status/**)"]
_ABSENT = object()

_WRITE_POLICY = {
    "absent": {},
    "unscoped": {"write_policy": "orchestrator-only"},
    "scoped-in": {"write_policy": "orchestrator-only", "write_policy_frameworks": ["claude"]},
    "scoped-out": {"write_policy": "orchestrator-only", "write_policy_frameworks": ["codex"]},
}


def _brief(field: object = _ABSENT, **extra) -> dict:
    out = {**BRIEF, "privilege_profile": "confined", **extra}
    if field is not _ABSENT:
        out[FIELD] = field
    return out


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")


def _protects(brief: dict, wasm: bool, sync_key: bool, monkeypatch) -> bool:
    monkeypatch.setattr(wasm_config, "wasm_switch", lambda manifest: (wasm, "brief" if wasm else None))
    manifest = analyze.build_manifest(brief, framework="claude")
    if sync_key:
        manifest[cpp.SYNC_PROTECT_KEY] = True
    return cpp.protect_control_plane(manifest)


@pytest.mark.parametrize("wp, wasm, sync_key", list(itertools.product(_WRITE_POLICY, (False, True), (False, True))))
def test_monotonic_true_never_off_and_false_equals_absent(monkeypatch, wp, wasm, sync_key):
    absent = _protects(_brief(**_WRITE_POLICY[wp]), wasm, sync_key, monkeypatch)
    assert _protects(_brief(True, **_WRITE_POLICY[wp]), wasm, sync_key, monkeypatch) is True
    assert _protects(_brief(False, **_WRITE_POLICY[wp]), wasm, sync_key, monkeypatch) is absent


def test_the_manifest_carries_the_field_only_when_true():
    assert analyze.build_manifest(_brief(True), framework="claude")[FIELD] is True
    for field in (_ABSENT, False):
        assert FIELD not in analyze.build_manifest(_brief(field), framework="claude")


@pytest.mark.parametrize("bad", ["true", "false", 0, 1, None])
def test_non_boolean_refused_at_manifest_build(bad):
    with pytest.raises(ValueError, match=FIELD):
        analyze.build_manifest(_brief(bad), framework="claude")
    with pytest.raises(ValueError, match=FIELD):
        analyze.build_manifest(_brief(bad, **_RESEARCHTEAM), framework="claude")


def _write_brief(root: Path, data: dict) -> None:
    path = root / ".agentteams" / "brief.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("bad", ["true", "false", 0, 1, None])
def test_non_boolean_refused_in_hub_sync(tmp_path, bad):
    _write_brief(tmp_path, {"privilege_profile": "confined", FIELD: bad})
    with pytest.raises(ValueError, match=FIELD):
        ms._read_brief_privilege(tmp_path)


def test_hub_sync_honours_true_and_false_never_clears_another_switch(tmp_path):
    _write_brief(tmp_path, {"privilege_profile": "confined", FIELD: True})
    assert ms._read_brief_privilege(tmp_path)["control_plane_protect"] is True
    _write_brief(tmp_path, {"privilege_profile": "confined", "write_policy": "orchestrator-only", FIELD: False})
    assert ms._read_brief_privilege(tmp_path)["control_plane_protect"] is True
    for brief in ({"privilege_profile": "confined", FIELD: False}, {"privilege_profile": "confined"}):
        _write_brief(tmp_path, brief)
        assert "control_plane_protect" not in ms._read_brief_privilege(tmp_path)


def test_sync_key_not_injectable_from_a_brief(tmp_path):
    for key in (cpp.SYNC_PROTECT_KEY,):
        manifest = analyze.build_manifest(_brief(**{key: True}), framework="claude")
        assert key not in manifest and FIELD not in manifest
        assert cpp.protect_control_plane(manifest) is False
        _write_brief(tmp_path, {"privilege_profile": "confined", key: True})
        priv = ms._read_brief_privilege(tmp_path)
        assert "control_plane_protect" not in priv and key not in priv
        assert cpp.SYNC_PROTECT_KEY not in ms._projected_privilege_manifest(tmp_path, "claude", priv)


def _claude_settings(manifest: dict) -> dict | None:
    text = dict(FRAMEWORKS["claude"]().extra_output_files(manifest)).get("../settings.hooks.example.json")
    return json.loads(text) if text else None


def _cp_rules_present(settings: dict | None) -> bool:
    if not settings or "sandbox" not in settings:
        return False
    deny = settings.get("permissions", {}).get("deny", [])
    return ".agentteams" in settings["sandbox"]["filesystem"]["denyWrite"] and all(r in deny for r in _CP_RULES)


@pytest.mark.parametrize("posture", [
    {"privilege_profile": "confined"},
    {"privilege_profile": "cooperative", "os_sandbox": "on"},
    {"privilege_profile": "cooperative"},  # cooperative, no sandbox: neither path emits the protection
])
def test_native_and_hub_sync_agree_when_true(tmp_path, linux, posture):
    brief = {**BRIEF, **posture, FIELD: True}
    native = _cp_rules_present(_claude_settings(analyze.build_manifest(brief, framework="claude")))
    _write_brief(tmp_path, brief)
    priv = ms._read_brief_privilege(tmp_path)
    ms._emit_privilege_artifacts(tmp_path, "claude", priv or None, dry_run=False)
    hub_file = tmp_path / ".claude" / "settings.hooks.example.json"
    hub = _cp_rules_present(json.loads(hub_file.read_text()) if hub_file.exists() else None)
    assert native == hub == (posture != {"privilege_profile": "cooperative"})


_RESEARCHTEAM = {"write_policy": "orchestrator-only", "write_policy_frameworks": ["codex"]}


def test_researchteam_shape_claude_gets_the_denies_without_narrowing(linux):
    for field in (True, _ABSENT, False):
        manifest = analyze.build_manifest(_brief(field, **_RESEARCHTEAM), framework="claude")
        assert "write_policy" not in manifest  # no orchestrator-only tool narrowing on claude
        settings = _claude_settings(manifest)
        assert _cp_rules_present(settings)
        assert not any(r in settings["permissions"]["deny"] for r in _LEDGER_ONLY)
        assert ".agentteams-status" not in settings["sandbox"]["filesystem"]["denyWrite"]
    assert not _cp_rules_present(_claude_settings(analyze.build_manifest(_brief(), framework="claude")))


def test_researchteam_shape_goose_gets_the_seatbelt_deny_on_darwin(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("agentteams.frameworks._goose_sandbox_emit.is_sandbox_capable", lambda *a, **k: True)

    def profile(field: object, **extra) -> str:
        files = dict(goose_sandbox_output_files(analyze.build_manifest(_brief(field, **extra), framework="goose")))
        return next(v for k, v in files.items() if k.endswith("sandbox.sb"))

    on = profile(True, **_RESEARCHTEAM)
    absent_rt = profile(_ABSENT, **_RESEARCHTEAM)
    false_rt = profile(False, **_RESEARCHTEAM)
    plain_off = profile(_ABSENT)
    for sb in (on, absent_rt, false_rt):
        for rel in (".agentteams", ".goose/recipes"):
            assert _seatbelt_path_expr(rel) in sb and _seatbelt_path_expr(rel) not in plain_off
        assert _seatbelt_path_expr(".agentteams-status") not in sb
    assert absent_rt == on and false_rt == on


def test_codex_output_unchanged_by_the_field(linux):
    def files(field: object) -> dict:
        return dict(FRAMEWORKS["codex"]().extra_output_files(
            analyze.build_manifest(_brief(field, **_RESEARCHTEAM), framework="codex")))

    assert files(True) == files(_ABSENT) == files(False)


@pytest.mark.parametrize("fw", ["claude", "goose", "codex", "copilot-vscode"])
def test_default_render_byte_identical_with_false(linux, fw):
    absent = analyze.build_manifest(_brief(), framework=fw)
    false = analyze.build_manifest(_brief(False), framework=fw)
    assert json.dumps(absent, sort_keys=True, default=str) == json.dumps(false, sort_keys=True, default=str)
    assert dict(FRAMEWORKS[fw]().extra_output_files(absent)) == dict(FRAMEWORKS[fw]().extra_output_files(false))


# --- --doctor --------------------------------------------------------------------------------------------------


def _kinds(lines: list[str]) -> set[str]:
    out = set()
    for line in lines:
        if "hub sync would protect" in line:
            out.add("scoped-out")
        elif "has no effect" in line:
            out.add("no-sandbox")
        elif "agentteams --update" in line or "advisory" in line:
            out.add("in-session")
    return out


@pytest.mark.parametrize("brief, frameworks, expected", [
    ({"privilege_profile": "confined"}, ["claude", "codex"], set()),
    ({"privilege_profile": "confined", **_RESEARCHTEAM}, ["claude", "codex"], {"scoped-out"}),
    ({"privilege_profile": "confined", **_RESEARCHTEAM}, ["codex"], set()),
    ({"privilege_profile": "confined", **_RESEARCHTEAM, FIELD: False}, ["claude", "codex"], {"scoped-out"}),
    ({"privilege_profile": "confined", **_RESEARCHTEAM, FIELD: True}, ["claude", "codex"], {"in-session"}),
    ({"privilege_profile": "cooperative", FIELD: True}, ["claude"], {"no-sandbox"}),
    ({"privilege_profile": "confined", "os_sandbox": "off", FIELD: True}, ["claude"], {"no-sandbox"}),
    ({"privilege_profile": "confined", "write_policy": "orchestrator-only", FIELD: True}, ["claude"], set()),
    ({"privilege_profile": "confined", FIELD: True}, ["grok"], {"in-session"}),
])
def test_doctor_notices_fire_in_their_case_only(brief, frameworks, expected):
    assert _kinds(doctor_lines(brief, frameworks)) == expected


def test_doctor_grok_is_advisory_and_claude_names_the_update_path():
    lines = doctor_lines({"privilege_profile": "confined", FIELD: True}, ["claude", "grok"])
    assert any("claude" in ln and "agentteams --update" in ln for ln in lines)
    assert any("grok" in ln and "advisory" in ln for ln in lines)


def test_doctor_section_is_wired(tmp_path, capsys):
    from agentteams.doctor import run_doctor

    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    _write_brief(tmp_path, {"privilege_profile": "cooperative", FIELD: True})
    run_doctor(str(tmp_path))
    assert "has no effect" in capsys.readouterr().out


def test_both_schemas_declare_a_boolean():
    for name in ("project-description.schema.json", "team-manifest.schema.json"):
        schema = json.loads((REPO / "agentteams" / "schemas" / name).read_text(encoding="utf-8"))
        assert schema["properties"][FIELD]["type"] == "boolean"
