"""Tests for agentteams.keystore and agentteams.cli.keystore_commands (Phase 4B.1)."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
from pathlib import Path

import pytest

from agentteams import keystore as ks
from agentteams.cli import entry as cli_entry
from agentteams.cli import keystore_commands as ks_cli
from agentteams.collab_watch import keystore as cw_ks


def _fake_tool(tmp_path: Path, name: str = "fake-security") -> str:
    p = tmp_path / name
    p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    p.chmod(0o755)
    return str(p)


def test_collab_watch_keystore_service_preserved():
    assert cw_ks.SERVICE == "agentteams-collab-watch-reviewer"
    assert ks.DEFAULT_SERVICE == "agentteams-api-keys"


def test_provider_env_vars_allowlist():
    assert ks.PROVIDER_ENV_VARS == {
        "xai": "XAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "semanticscholar": "SEMANTIC_SCHOLAR_API_KEY",
    }


@pytest.mark.parametrize("plat", ["darwin", "linux"])
def test_condition6_agent_session_refused_everywhere(tmp_path: Path, plat: str):
    tool = _fake_tool(tmp_path)
    agent_session = lambda: "claude-code"
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.read_key("xai", platform=plat, session=agent_session, security=tool, secret_tool=tool)
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.key_status("xai", platform=plat, session=agent_session, security=tool, secret_tool=tool)
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.store_key("xai", platform=plat, session=agent_session, isatty=lambda: True, security=tool, secret_tool=tool)
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.rotate_key("xai", platform=plat, session=agent_session, isatty=lambda: True, security=tool, secret_tool=tool)
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.delete_key("xai", platform=plat, session=agent_session, isatty=lambda: True, security=tool, secret_tool=tool)
    with pytest.raises(ks.KeyUnavailable, match="agent session"):
        ks.run_with_key("xai", [tool], platform=plat, session=agent_session, security=tool, secret_tool=tool)


def test_unsupported_platform_refused():
    with pytest.raises(ks.KeyUnavailable, match="macOS and Linux"):
        ks.check_key_access(platform="win32", session=lambda: None)


def test_write_ops_require_tty(tmp_path: Path):
    tool = _fake_tool(tmp_path)
    with pytest.raises(ks.KeyUnavailable, match="terminal"):
        ks.store_key("xai", platform="darwin", session=lambda: None, isatty=lambda: False, security=tool)
    with pytest.raises(ks.KeyUnavailable, match="terminal"):
        ks.delete_key("xai", platform="darwin", session=lambda: None, isatty=lambda: False, security=tool)


def test_darwin_read_status_store_delete_argv(tmp_path: Path):
    tool = _fake_tool(tmp_path)
    seen: list[list[str]] = []

    def fake_run(argv, env):
        seen.append(list(argv))
        if "-w" in argv:
            return 0, b"sk-test-token-123\n", b""
        return 0, b"keychain: \"/Users/example/Library/Keychains/login.keychain-db\"\n", b""

    def fake_interactive(argv, env):
        seen.append(list(argv))
        return 0

    assert ks.read_key("xai", platform="darwin", session=lambda: None, run=fake_run, security=tool) == "sk-test-token-123"
    assert seen[-1][1:] == ["find-generic-password", "-s", "agentteams-api-keys", "-a", "xai", "-w"]

    assert ks.key_status("xai", platform="darwin", session=lambda: None, run=fake_run, security=tool) is True
    assert "-w" not in seen[-1]
    assert seen[-1][1:] == ["find-generic-password", "-s", "agentteams-api-keys", "-a", "xai"]

    assert ks.store_key(
        "xai", platform="darwin", session=lambda: None, isatty=lambda: True, interactive_run=fake_interactive, security=tool
    ) == 0
    assert seen[-1][1:] == ["add-generic-password", "-U", "-s", "agentteams-api-keys", "-a", "xai", "-w"]

    ks.delete_key("xai", platform="darwin", session=lambda: None, isatty=lambda: True, run=fake_run, security=tool)
    assert seen[-1][1:] == ["delete-generic-password", "-s", "agentteams-api-keys", "-a", "xai"]


def test_linux_read_status_store_delete_argv(tmp_path: Path):
    tool = _fake_tool(tmp_path, "secret-tool")
    seen: list[list[str]] = []

    def fake_run(argv, env):
        seen.append(list(argv))
        if argv[1] == "lookup":
            return 0, b"sk-linux-token\n", b""
        if argv[1] == "search":
            return 0, b"[/org/freedesktop/secrets/collection/login/1]\n", b""
        return 0, b"", b""

    def fake_interactive(argv, env):
        seen.append(list(argv))
        return 0

    assert ks.read_key("openai", platform="linux", session=lambda: None, run=fake_run, secret_tool=tool) == "sk-linux-token"
    assert seen[-1][1:] == ["lookup", "service", "agentteams-api-keys", "account", "openai"]

    assert ks.key_status("openai", platform="linux", session=lambda: None, run=fake_run, secret_tool=tool) is True
    assert seen[-1][1:] == ["search", "--all", "service", "agentteams-api-keys", "account", "openai"]

    assert ks.store_key(
        "openai", platform="linux", session=lambda: None, isatty=lambda: True, interactive_run=fake_interactive, secret_tool=tool
    ) == 0
    assert seen[-1][1:] == ["store", "--label=agentteams-api-keys (openai)", "service", "agentteams-api-keys", "account", "openai"]

    ks.delete_key("openai", platform="linux", session=lambda: None, isatty=lambda: True, run=fake_run, secret_tool=tool)
    assert seen[-1][1:] == ["clear", "service", "agentteams-api-keys", "account", "openai"]


def test_run_with_key_scrubs_env_and_verifies_sha256_on_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tool = _fake_tool(tmp_path)
    interp = _fake_tool(tmp_path, "python3")
    script = tmp_path / "worker.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    digest = hashlib.sha256(script.read_bytes()).hexdigest()

    monkeypatch.setenv("UNRELATED_SECRET", "must-be-scrubbed")
    monkeypatch.setenv("OPENAI_API_KEY", "wrong-provider-key")

    captured: dict[str, object] = {}

    def fake_run(argv, env):
        return 0, b"xai-live-secret\n", b""

    def fake_exec(argv, env):
        captured["argv"] = list(argv)
        captured["env"] = dict(env)
        return 0

    rc = ks.run_with_key(
        "xai",
        [interp, str(script), "--flag"],
        verify_sha256=digest,
        platform="darwin",
        session=lambda: None,
        run=fake_run,
        exec_run=fake_exec,
        security=tool,
    )
    assert rc == 0
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["XAI_API_KEY"] == "xai-live-secret"
    assert "UNRELATED_SECRET" not in env
    assert "OPENAI_API_KEY" not in env

    # Mismatched SHA-256 refuses before execution.
    with pytest.raises(ks.KeyUnavailable, match="SHA-256 mismatch"):
        ks.run_with_key(
            "xai",
            [interp, str(script)],
            verify_sha256="0" * 64,
            platform="darwin",
            session=lambda: None,
            run=fake_run,
            exec_run=fake_exec,
            security=tool,
        )

    # -m / -c refused when --verify-sha256 is set.
    with pytest.raises(ks.KeyUnavailable, match="-m or -c"):
        ks.run_with_key(
            "xai",
            [interp, "-c", "print(1)"],
            verify_sha256=digest,
            platform="darwin",
            session=lambda: None,
            run=fake_run,
            exec_run=fake_exec,
            security=tool,
        )


def test_check_key_access_allows_plain_operator_session():
    assert ks.check_key_access(platform="darwin", session=lambda: None) == "darwin"
    assert ks.check_key_access(platform="linux", session=lambda: None) == "linux"


def test_check_write_access_allows_operator_tty():
    assert ks._check_write_access(platform="darwin", session=lambda: None, isatty=lambda: True) == "darwin"
    assert ks._check_write_access(platform="linux", session=lambda: None, isatty=lambda: True) == "linux"


def test_verify_script_sha256_refuses_mismatch_and_unsafe_custody(tmp_path: Path):
    script = tmp_path / "worker.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    digest = hashlib.sha256(script.read_bytes()).hexdigest()

    ks._verify_script_sha256(str(script), digest)

    with pytest.raises(ks.KeyUnavailable, match="SHA-256 mismatch"):
        ks._verify_script_sha256(str(script), "0" * 64)

    script.chmod(0o666)
    try:
        with pytest.raises(ks.KeyUnavailable, match="custody check"):
            ks._verify_script_sha256(str(script), digest)
    finally:
        script.chmod(0o644)


def test_run_with_key_refuses_unallowlisted_provider(tmp_path: Path):
    tool = _fake_tool(tmp_path)
    with pytest.raises(ks.KeyUnavailable, match="allowlisted"):
        ks.run_with_key("custom-provider", [tool], platform="darwin", session=lambda: None, security=tool)


def test_run_with_key_verifies_direct_executable_sha256(tmp_path: Path):
    tool = _fake_tool(tmp_path)
    target = _fake_tool(tmp_path, "my-bin")
    digest = hashlib.sha256(Path(target).read_bytes()).hexdigest()

    rc = ks.run_with_key(
        "anthropic",
        [target, "--version"],
        verify_sha256=digest,
        platform="darwin",
        session=lambda: None,
        run=lambda argv, env: (0, b"sk-ant-123\n", b""),
        exec_run=lambda argv, env: 0 if env.get("ANTHROPIC_API_KEY") == "sk-ant-123" else 9,
        security=tool,
    )
    assert rc == 0


def test_entry_fast_path_detection():
    assert cli_entry._is_keystore_cmd(["--key", "status", "xai"]) is True
    assert cli_entry._is_keystore_cmd(["--run-with-key", "xai", "--", "python3", "w.py"]) is True
    assert cli_entry._is_keystore_cmd(["--doctor"]) is False
    # Flags after `--` do not trigger keystore dispatch.
    assert cli_entry._is_keystore_cmd(["--doctor", "--", "--key", "status"]) is False


def test_cli_run_with_key_requires_double_dash_command():
    assert ks_cli.main(["--run-with-key", "xai"]) == 2
