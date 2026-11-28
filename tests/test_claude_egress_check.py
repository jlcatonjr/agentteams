"""test_claude_egress_check.py — the --check-wiring network-egress report and the confined WebFetch ask rule.

The report reads three settings files (the project's two and the user's) and prints booleans only. Every test
points HOME at a temporary directory; the conftest guard keeps every other test away from the real one.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path

import pytest

from agentteams.frameworks import _claude_egress_check as egress
from agentteams.frameworks._claude_egress_check import _user_settings_path as _REAL_USER_SETTINGS_PATH
from agentteams.frameworks.claude import ClaudeAdapter

_SECRET = "sk-test-0000-do-not-echo"
_HOST = "exfil.example.invalid"


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary HOME, read through the real path function (the conftest guard is undone here only)."""
    fake = tmp_path / "home"
    (fake / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake))
    monkeypatch.setenv("USERPROFILE", str(fake))
    monkeypatch.setattr(egress, "_user_settings_path", _REAL_USER_SETTINGS_PATH)
    return fake


def _project(tmp_path: Path, settings: dict | None = None, example: dict | None = None) -> Path:
    root = tmp_path / "proj"
    (root / ".claude").mkdir(parents=True)
    if settings is not None:
        (root / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    if example is not None:
        (root / ".claude" / "settings.hooks.example.json").write_text(json.dumps(example), encoding="utf-8")
    return root


def _user(home: Path, settings: dict) -> None:
    (home / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")


def _strict(extra: dict | None = None) -> dict:
    return {"sandbox": {"network": {"strictAllowlist": True, "allowedDomains": [_HOST], **(extra or {})}},
            "env": {"TOKEN": _SECRET}}


def _status_line(notes: list[str]) -> str:
    return next(n for n in notes if "network egress:" in n)


def test_project_strict_allowlist_flagged_ignored(tmp_path: Path, home: Path) -> None:
    """A project-scoped strictAllowlist is named IGNORED and does not make egress read as confined."""
    root = _project(tmp_path, _strict())
    _user(home, {})
    notes = egress.egress_wiring_notes(root)
    assert any("IGNORED by Claude Code in project settings" in n for n in notes)
    assert egress.EGRESS_UNCONFINED in _status_line(notes)


def test_project_local_strict_allowlist_flagged_ignored(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {})
    (root / ".claude" / "settings.local.json").write_text(json.dumps(_strict()), encoding="utf-8")
    _user(home, {})
    notes = egress.egress_wiring_notes(root)
    assert any("settings.local.json" in n and "IGNORED" in n for n in notes)


def test_no_project_strict_allowlist_no_ignored_note(tmp_path: Path, home: Path) -> None:
    """Negative control: no project strictAllowlist, no IGNORED note."""
    root = _project(tmp_path, {"sandbox": {"enabled": True}})
    _user(home, _strict())
    assert not any("IGNORED" in n for n in egress.egress_wiring_notes(root))


def test_no_user_strict_reports_unconfined(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {})
    _user(home, {"sandbox": {"network": {"strictAllowlist": False}}})
    line = _status_line(egress.egress_wiring_notes(root))
    assert egress.EGRESS_UNCONFINED in line and "confine-run.sh --egress deny" in line


_ON = {"sandbox": {"enabled": True, "allowUnsandboxedCommands": False}}


def test_user_strict_reports_allowlist(tmp_path: Path, home: Path) -> None:
    """Negative control for the UNCONFINED line: user strict mode is reported as such, with what it leaves out."""
    root = _project(tmp_path, _ON)
    _user(home, _strict())
    line = _status_line(egress.egress_wiring_notes(root))
    assert egress.EGRESS_USER_ALLOWLIST in line and egress.EGRESS_UNCONFINED not in line
    assert "WebFetch" in line


@pytest.mark.parametrize("project,local,user_sandbox,reason", [
    ({}, None, {}, "sandbox.enabled"),                                                     # never enabled
    ({"sandbox": {"enabled": "true", "allowUnsandboxedCommands": False}}, None, {}, "sandbox.enabled"),
    (_ON, {"sandbox": {"enabled": False}}, {}, "sandbox.enabled"),                         # local overrides
    ({}, None, {"enabled": True, "allowUnsandboxedCommands": False}, None),                 # user alone suffices
    ({"sandbox": {"enabled": False}}, None, {"enabled": True, "allowUnsandboxedCommands": False}, "sandbox.enabled"),
    ({"sandbox": {"enabled": True, "allowUnsandboxedCommands": True}}, None, {}, "allowUnsandboxedCommands"),
    ({"sandbox": {"enabled": True}}, None, {}, "allowUnsandboxedCommands"),                 # unset: hatch open
    (_ON, {"sandbox": {"allowUnsandboxedCommands": True}}, {}, "allowUnsandboxedCommands"),
])
def test_user_strict_needs_the_effective_sandbox(tmp_path: Path, home: Path, project: dict, local: dict | None,
                                                 user_sandbox: dict, reason: str | None) -> None:
    """A user strict allowlist counts only with sandbox.enabled true and the escape hatch closed (local > project >
    user); otherwise it is NOT IN EFFECT, never reported as set."""
    root = _project(tmp_path, project)
    if local is not None:
        (root / ".claude" / "settings.local.json").write_text(json.dumps(local), encoding="utf-8")
    user = _strict()
    user["sandbox"].update(user_sandbox)
    _user(home, user)
    line = _status_line(egress.egress_wiring_notes(root))
    if reason is None:
        assert egress.EGRESS_USER_ALLOWLIST in line
    else:
        assert egress.EGRESS_NOT_IN_EFFECT in line and reason in line and egress.EGRESS_USER_ALLOWLIST not in line


def test_unreadable_local_settings_leave_the_allowlist_not_in_effect(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, _ON)
    (root / ".claude" / "settings.local.json").write_text("{bad", encoding="utf-8")
    _user(home, _strict())
    assert egress.EGRESS_NOT_IN_EFFECT in _status_line(egress.egress_wiring_notes(root))


@pytest.mark.parametrize("value", ["true", 1, "yes", None])
def test_user_strict_must_be_literal_true(tmp_path: Path, home: Path, value: object) -> None:
    root = _project(tmp_path, _ON)
    _user(home, {"sandbox": {"network": {"strictAllowlist": value}}})
    assert egress.EGRESS_UNCONFINED in _status_line(egress.egress_wiring_notes(root))


def test_missing_user_settings_is_unknown(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {})
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


@pytest.mark.parametrize("body", [b"{not json", b"[1, 2]", b"\xff\xfe"])
def test_malformed_user_settings_is_unknown(tmp_path: Path, home: Path, body: bytes) -> None:
    root = _project(tmp_path, {})
    (home / ".claude" / "settings.json").write_bytes(body)
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


def test_deeply_nested_user_settings_is_unknown_not_a_crash(tmp_path: Path, home: Path) -> None:
    """Under the size cap but nested past the parser's recursion limit."""
    root = _project(tmp_path, {})
    (home / ".claude" / "settings.json").write_text("[" * 60_000 + "]" * 60_000, encoding="utf-8")
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


def test_huge_user_settings_is_unknown(tmp_path: Path, home: Path) -> None:
    """A strict allowlist padded past the size cap is not read, so it is UNKNOWN, never confined."""
    root = _project(tmp_path, {})
    pad = "x" * (egress.MAX_SETTINGS_BYTES + 1)
    _user(home, {**_strict(), "pad": pad})
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


def test_symlinked_user_settings_is_unknown(tmp_path: Path, home: Path) -> None:
    """A symlink is not followed, even to a file that sets strict mode."""
    root = _project(tmp_path, {})
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps(_strict()), encoding="utf-8")
    (home / ".claude" / "settings.json").symlink_to(target)
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


def test_symlinked_project_settings_not_followed(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path)
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps(_strict()), encoding="utf-8")
    (root / ".claude" / "settings.json").symlink_to(target)
    _user(home, {})
    notes = egress.egress_wiring_notes(root)
    assert not any("IGNORED" in n for n in notes)
    assert any(".claude/settings.json could not be read" in n for n in notes)


def test_unreadable_user_settings_is_unknown(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {})
    (home / ".claude" / "settings.json").mkdir()  # a directory where the file should be
    assert egress.EGRESS_UNKNOWN in _status_line(egress.egress_wiring_notes(root))


def test_values_never_echoed(tmp_path: Path, home: Path) -> None:
    """No settings value (token, host, path) appears in any note, in any state."""
    for user in (_strict(), {"env": {"TOKEN": _SECRET}, "sandbox": {"network": {"allowedDomains": [_HOST]}}}):
        root = _project(tmp_path / str(len(list(tmp_path.iterdir()))), _strict(),
                        {"permissions": {"ask": ["WebFetch"]}})
        _user(home, user)
        text = "\n".join(egress.egress_wiring_notes(root))
        assert _SECRET not in text and _HOST not in text and str(home) not in text and str(tmp_path) not in text


def test_writes_nothing_and_starts_no_process(tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    def _no(*_a: object, **_k: object) -> None:
        raise AssertionError("the egress report started a process")

    monkeypatch.setattr(subprocess, "Popen", _no)
    for name in ("system", "popen", "fork", "execv", "execve", "posix_spawn", "spawnv"):
        if hasattr(os, name):
            monkeypatch.setattr(os, name, _no)
    root = _project(tmp_path, _strict(), {"permissions": {"ask": ["WebFetch"]}})
    _user(home, _strict())
    before = {p: p.stat().st_mtime_ns for p in [*home.rglob("*"), *root.rglob("*")]}
    egress.egress_wiring_notes(root)
    after = {p: p.stat().st_mtime_ns for p in [*home.rglob("*"), *root.rglob("*")]}
    assert before == after


def test_webfetch_ask_not_merged_is_noted(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {"permissions": {"allow": ["WebFetch"]}}, {"permissions": {"ask": ["WebFetch"]}})
    _user(home, {})
    assert any("WebFetch" in n and "not merged" in n for n in egress.egress_wiring_notes(root))


@pytest.mark.parametrize("where,key", [("project", "ask"), ("user", "ask"), ("project", "deny")])
def test_webfetch_ask_merged_is_not_noted(tmp_path: Path, home: Path, where: str, key: str) -> None:
    """Negative control: the rule (or a deny) in project or user settings silences the note."""
    rule = {"permissions": {key: ["WebFetch"]}}
    root = _project(tmp_path, rule if where == "project" else {}, {"permissions": {"ask": ["WebFetch"]}})
    _user(home, rule if where == "user" else {})
    assert not any("not merged" in n for n in egress.egress_wiring_notes(root))


def test_domain_scoped_webfetch_ask_does_not_count(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {"permissions": {"ask": ["WebFetch(domain:docs.example.invalid)"]}},
                    {"permissions": {"ask": ["WebFetch"]}})
    _user(home, {})
    assert any("not merged" in n for n in egress.egress_wiring_notes(root))


def test_cooperative_example_gets_no_webfetch_line(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {}, {"hooks": {}})
    _user(home, {})
    assert not any("WebFetch ask" in n for n in egress.egress_wiring_notes(root))


def _emitted(manifest: dict) -> dict:
    files = dict(ClaudeAdapter().extra_output_files(manifest))
    return json.loads(files["../settings.hooks.example.json"])


@pytest.mark.parametrize("profile", ["confined", "exclusive"])
def test_confined_example_asks_webfetch(profile: str) -> None:
    data = _emitted({"host_features": [], "privilege_profile": profile})
    assert data["permissions"]["ask"] == ["WebFetch"]
    assert "WebFetch" not in data["permissions"].get("allow", [])
    assert not any(r.startswith("WebFetch") for r in data["permissions"]["deny"])


def test_cooperative_example_has_no_webfetch_ask() -> None:
    """Negative control: a cooperative team's example is unchanged (no permissions block at all)."""
    data = _emitted({"host_features": [], "privilege_profile": "cooperative"})
    assert "ask" not in data.get("permissions", {})


def test_conftest_guard_keeps_the_real_home_out() -> None:
    """Without the ``home`` fixture the report reads a path under the test base temp, never the real home."""
    assert Path.home() not in egress._user_settings_path().parents


def test_check_wiring_prints_the_egress_report(tmp_path: Path, home: Path, capsys: pytest.CaptureFixture) -> None:
    """End to end: a confined Claude team's example asks WebFetch, and --check-wiring prints the egress lines."""
    import build_team
    from tests._fresh_intel import seed_offline_intel

    brief = json.loads((Path(__file__).resolve().parent.parent / "examples" / "software-project" / "brief.json")
                       .read_text(encoding="utf-8"))
    root = tmp_path / "proj"
    root.mkdir()
    (root / "brief.json").write_text(json.dumps({**brief, "enforce_decision_signing": False,
                                                 "privilege_profile": "confined"}), encoding="utf-8")
    extra = seed_offline_intel(root / ".claude" / "agents", "claude")
    base = ["--description", str(root / "brief.json"), "--framework", "claude", "--project", str(root)]
    assert build_team.main([*base, "--yes", "--no-scan", *extra]) == 0
    example = json.loads((root / ".claude" / "settings.hooks.example.json").read_text(encoding="utf-8"))
    assert example["permissions"]["ask"] == ["WebFetch"]
    _user(home, {})
    capsys.readouterr()
    build_team.main([*base, "--check-wiring"])
    out = capsys.readouterr().out
    assert f"network egress: {egress.EGRESS_UNCONFINED}" in out and "WebFetch ask rule is not merged" in out


def test_module_imports_no_process_api() -> None:
    """Statically: no subprocess import and no os spawn/fork/exec/system call in the module."""
    tree = ast.parse(Path(egress.__file__).read_text(encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {"subprocess", "multiprocessing", "pty", "asyncio"}
    banned = ("system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp", "startfile")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
            assert node.attr not in banned and not node.attr.startswith(("exec", "spawn")), node.attr


@pytest.mark.parametrize("settings", [{"permissions": {"allow": ["WebFetch"]}},
                                      {"permissions": {"allow": ["WebFetch(domain:docs.example.invalid)"]}}])
def test_allow_webfetch_is_flagged(tmp_path: Path, home: Path, settings: dict) -> None:
    root = _project(tmp_path, settings)
    _user(home, {})
    assert ("NOTE: permissions.allow holds a WebFetch rule. This check did not verify how Claude Code orders ask "
            "against allow for this version; remove the allow entry if every fetch must prompt."
            in egress.egress_wiring_notes(root))


def test_allow_without_webfetch_is_not_flagged(tmp_path: Path, home: Path) -> None:
    """Negative control: other allow rules (and a WebFetchX lookalike) are not flagged."""
    root = _project(tmp_path, {"permissions": {"allow": ["Read", "WebFetchX", 3]}})
    _user(home, {"permissions": {"allow": "WebFetch"}})  # not a list: ignored
    assert not any("permissions.allow" in n for n in egress.egress_wiring_notes(root))


@pytest.mark.parametrize("where", ["project", "local", "user"])
def test_bypass_default_mode_is_flagged(tmp_path: Path, home: Path, where: str) -> None:
    mode = {"permissions": {"defaultMode": "bypassPermissions"}}
    root = _project(tmp_path, mode if where == "project" else {})
    if where == "local":
        (root / ".claude" / "settings.local.json").write_text(json.dumps(mode), encoding="utf-8")
    _user(home, mode if where == "user" else {})
    assert any(n.startswith("NOTE: permissions.defaultMode is bypassPermissions") for n in
               egress.egress_wiring_notes(root))


def test_other_default_mode_is_not_flagged(tmp_path: Path, home: Path) -> None:
    root = _project(tmp_path, {"permissions": {"defaultMode": "acceptEdits"}})
    _user(home, {})
    assert not any("defaultMode" in n for n in egress.egress_wiring_notes(root))


def test_cooperative_with_os_sandbox_on_asks_webfetch() -> None:
    """A cooperative team with the OS sandbox switched on gets the sandbox block, so it gets the ask rule too."""
    data = _emitted({"host_features": [], "privilege_profile": "cooperative", "os_sandbox": "on"})
    assert data["sandbox"]["enabled"] is True and data["permissions"]["ask"] == ["WebFetch"]


def test_ask_merge_is_idempotent_and_keeps_existing_entries() -> None:
    from agentteams.frameworks._sandbox_emit import _inject_sandbox_block
    from agentteams.frameworks.claude import _read_template_asset

    template = json.loads(_read_template_asset("hooks/settings.hooks.example.json"))
    once = _inject_sandbox_block(json.dumps(template), None)
    twice = json.loads(_inject_sandbox_block(once, None))
    assert twice["permissions"]["ask"] == ["WebFetch"]
    template["permissions"] = {"ask": ["Bash(git push:*)", "WebFetch"], "allow": ["Read"]}
    merged = json.loads(_inject_sandbox_block(json.dumps(template), None))["permissions"]
    assert merged["ask"] == ["Bash(git push:*)", "WebFetch"] and merged["allow"] == ["Read"]
    template["permissions"] = {"ask": ["Bash(git push:*)"]}
    assert json.loads(_inject_sandbox_block(json.dumps(template), None))["permissions"]["ask"] == [
        "Bash(git push:*)", "WebFetch"]


def test_the_report_never_changes_the_exit_status(tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture) -> None:
    """--check-wiring exits the same whatever the egress lines say, and with the report removed."""
    import build_team
    from tests._fresh_intel import seed_offline_intel

    brief = json.loads((Path(__file__).resolve().parent.parent / "examples" / "software-project" / "brief.json")
                       .read_text(encoding="utf-8"))
    root = tmp_path / "proj"
    root.mkdir()
    (root / "brief.json").write_text(json.dumps({**brief, "enforce_decision_signing": False,
                                                 "privilege_profile": "confined"}), encoding="utf-8")
    extra = seed_offline_intel(root / ".claude" / "agents", "claude")
    base = ["--description", str(root / "brief.json"), "--framework", "claude", "--project", str(root)]
    assert build_team.main([*base, "--yes", "--no-scan", *extra]) == 0
    codes = []
    for user in (None, {}, _strict(), {"permissions": {"defaultMode": "bypassPermissions", "allow": ["WebFetch"]}}):
        (home / ".claude" / "settings.json").unlink(missing_ok=True)
        if user is not None:
            _user(home, user)
        codes.append(build_team.main([*base, "--check-wiring"]))
    monkeypatch.setattr(egress, "egress_wiring_notes", lambda _root: [])
    codes.append(build_team.main([*base, "--check-wiring"]))
    capsys.readouterr()
    assert len(set(codes)) == 1, codes
