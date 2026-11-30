"""install.py — ``python -m agentteams.collab_watch install``: the operator-run service installer.

The operator runs it once, from their own terminal. It refuses inside an agent session (the
``update_lock.INVOKER_ENV_MARKERS`` variables and ``CLAUDE_CODE_SSE_PORT``) and without a terminal, then, in order:

1. **Pins.** gh's absolute path, version and sha256 go into the snapshot's config as ``backends.gh.path``,
   ``version`` and ``sha256``, after its custody check (:func:`agentteams.collab_watch.proc.check_executable`). It shows
   ``gh auth status`` with every token line withheld, and recommends a fine-grained, read-only token; it never reads a
   token itself. On Linux, ``notify-send``'s absolute path goes into ``notify.notify_send`` (@security
   SEC-2026-11-30-collab-watch-design, 3 and 11).
2. **Snapshot.** The installed ``agentteams`` package (schemas included), the pinned config and the rendered
   ``send.sh`` are written into a new venv-backed snapshot under the state root, recorded in a sha256 manifest and
   sealed read-only (:mod:`agentteams.collab_watch.snapshot`). A package in a git checkout must be fully committed.
3. **Unit.** The launchd agent or systemd user service and timer is rendered and linted
   (:mod:`agentteams.collab_watch.units`), shown, and written only after the operator types ``INSTALL``; nothing
   outside the snapshot is written before that.
4. **Check.** It runs ``validate`` and then a first ``poll`` exactly as the unit will.
5. **Hand-off.** It prints the ``launchctl``/``systemctl`` commands that load the service, and the ones that remove
   it. It runs none of them and deletes nothing.

Exit codes: 0 installed (the operator loads it), 1 the snapshot's ``validate`` or first ``poll`` was refused, 2
refused before anything outside the snapshot was written. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agentteams.atomicio import write_new_atomic
from agentteams.collab_watch import snapshot as snap_mod
from agentteams.collab_watch import units
from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.config import ConfigError, load_json, load_watchlist, validate_config
from agentteams.collab_watch.proc import build_env, check_executable, run_bounded, scrub_stderr
from agentteams.collab_watch.sanitize import clean_line, clean_text
from agentteams.collab_watch.state import StateDirError, check_state_dir, default_state_dir

CONFIRM = "INSTALL"
#: Agent-session markers beyond ``INVOKER_ENV_MARKERS`` that only this operator-only verb checks.
EXTRA_SESSION_MARKERS = (("CLAUDE_CODE_SSE_PORT", "claude-code"),)
SNAPSHOTS = "snapshots"
#: Where git and notify-send are looked for: fixed system directories, never the caller's PATH.
TOOL_PATH = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"
RUN_TIMEOUT_S = 300
_GH_VERSION_RE = re.compile(r"gh version ([0-9A-Za-z][0-9A-Za-z.+_-]{0,63})")
_SH_UNSAFE = re.compile(r"[\"$`\\\x00-\x1f\x7f]")
TOKEN_ADVICE = ("Recommended: give the gh login collab-watch uses a fine-grained personal access token with read-only "
                "access (Contents, Issues, Pull requests: read) to the watched repositories, plus Issues: write on "
                "team_repo only if tracking issues or sends are on. collab-watch never reads or prints the token.")

Run = Callable[[list[str], Mapping[str, str]], tuple[int, bytes, bytes]]


class InstallRefused(RuntimeError):
    """An install the installer refuses."""


def check_operator_terminal(env: Mapping[str, str], isatty: bool) -> None:
    """Refuse an agent session and a missing terminal: only the operator installs the service.

    Args:
        env: The environment.
        isatty: Whether stdin and stdout are terminals.

    Raises:
        InstallRefused: An agent-session marker is set, or there is no terminal.
    """
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    for var, who in (*INVOKER_ENV_MARKERS, *EXTRA_SESSION_MARKERS):
        if env.get(var):
            raise InstallRefused(f"this is an agent session ({who}: {var} is set); the operator installs the "
                                 "service from their own terminal")
    if not isatty:
        raise InstallRefused("stdin and stdout must be a terminal")


def _run_default(argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
    return run_bounded(argv, env, timeout=RUN_TIMEOUT_S)


def _git_runner(run: Run) -> snap_mod.GitRunner:
    git = shutil.which("git", path=TOOL_PATH)

    def go(args: list[str], cwd: Path) -> tuple[int, bytes]:
        if git is None:
            raise snap_mod.SnapshotError("git was not found; can't tell whether the package is committed")
        rc, out, _err = run([git, "-C", str(cwd), *args], build_env([], {"GIT_OPTIONAL_LOCKS": "0"}))
        return rc, out
    return go


def auth_status_lines(text: str) -> list[str]:
    """``gh auth status`` output safe to show: every line naming a token (but not its scopes) withheld, then scanned.

    Args:
        text: gh's combined output.

    Returns:
        The lines to show.

    Raises:
        Nothing.
    """
    from agentteams.scan import scan_content

    lines = []
    for raw in clean_text(text, 8000).splitlines():
        line = clean_line(raw, 200)
        if re.search(r"(?i)token", line) and not re.search(r"(?i)token scopes", line):
            lines.append("  [a token line withheld]")
        elif line:
            lines.append("  " + line)
    if scan_content("\n".join(lines), "<gh-auth-status>"):
        return ["  [gh auth status withheld: the content scanner flagged it]"]
    return lines


def pin_gh(gh: dict[str, Any], run: Run) -> tuple[dict[str, Any], list[str]]:
    """Pin gh: its custody-checked path, its version and its sha256; and show its auth scopes.

    Args:
        gh: The config's raw ``backends.gh``.
        run: Runs an argv with an environment.

    Returns:
        The new ``backends.gh``, and the lines to show the operator.

    Raises:
        FetchError: gh is missing, not executable, or not safely owned.
    """
    real = check_executable(gh["path"], None)
    sha = snap_mod.file_sha256(Path(real))
    env = build_env(gh.get("env", []), {"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"})
    rc, out, _err = run([real, "--version"], env)
    m = _GH_VERSION_RE.search(out.decode("utf-8", "replace")) if rc == 0 else None
    pinned = {**gh, "sha256": sha}
    lines = [f"gh: {gh['path']} -> {real}", f"  sha256 {sha}"]
    if m:
        pinned["version"] = m.group(1)
        lines.append(f"  version {m.group(1)}")
    else:
        pinned.pop("version", None)
        lines.append("  version: gh --version gave none; only the sha256 is recorded")
    if gh.get("sha256") and gh["sha256"] != sha:
        lines.append(f"  NOTE: the config pinned {gh['sha256']}; gh has changed since. Check the upgrade first.")
    rc, out, err = run([real, "auth", "status"], env)
    lines.append(f"gh auth status (exit {rc}):")
    shown = auth_status_lines((out + err).decode("utf-8", "replace"))
    lines += shown
    if any(re.search(r"'(repo|write:[a-z_]+|admin:[a-z_]+)'", s) for s in shown):
        lines.append("  WARNING: this token has write scopes; the service needs read access only.")
    lines.append(TOKEN_ADVICE)
    return pinned, lines


def pin_tools(raw: dict[str, Any], platform: str, run: Run) -> tuple[dict[str, Any], list[str]]:
    """Pin gh (when configured) and, on Linux, notify-send's absolute path, in a copy of the raw config.

    Args:
        raw: The operator's raw config.
        platform: ``sys.platform``.
        run: Runs an argv with an environment.

    Returns:
        The pinned raw config, and the lines to show.

    Raises:
        FetchError: gh is configured but fails its custody check.
    """
    raw = json.loads(json.dumps(raw))
    lines: list[str] = []
    gh = raw.get("backends", {}).get("gh")
    if isinstance(gh, dict) and isinstance(gh.get("path"), str):
        raw["backends"]["gh"], lines = pin_gh(gh, run)
    else:
        lines.append("gh: not configured; nothing to pin")
    notify = raw.setdefault("notify", {})
    if platform != "darwin" and notify.get("desktop", True) and "notify_send" not in notify:
        found = shutil.which("notify-send", path=TOOL_PATH)
        if found:
            notify["notify_send"] = os.path.normpath(found)
            lines.append(f"notify-send: {notify['notify_send']}")
        else:
            lines.append("notify-send: not found; there will be no desktop notifications")
    return raw, lines


def render_send_sh(python: Path, config: Path) -> str:
    """Fill ``send.sh.template`` with the snapshot's interpreter and config.

    Args:
        python: The snapshot interpreter's absolute path.
        config: The snapshot config's absolute path.

    Returns:
        The script.

    Raises:
        InstallRefused: A path holds a character the script's double quotes can't hold safely.
    """
    for value in (str(python), str(config)):
        if not os.path.isabs(value) or _SH_UNSAFE.search(value):
            raise InstallRefused(f"{value!r} can't be written into send.sh")
    return (units.template("send.sh.template").replace("@@PYTHON@@", str(python))
            .replace("@@CONFIG@@", str(config)))


def _make_venv(path: Path) -> None:
    import venv

    venv.EnvBuilder(with_pip=False, symlinks=True).create(path)


def build_snapshot(parent: Path, raw: dict[str, Any], package_dir: Path, meta: dict[str, Any],
                   make_venv: Callable[[Path], None] = _make_venv) -> tuple[Path, str]:
    """Write, record and seal a new snapshot.

    Args:
        parent: The vetted ``snapshots`` directory.
        raw: The pinned raw config (already validated).
        package_dir: The ``agentteams`` package directory to copy.
        meta: Provenance for the manifest.
        make_venv: Creates the snapshot's venv (a test double).

    Returns:
        The snapshot directory and its manifest digest.

    Raises:
        SnapshotError: The package can't be copied, or the sealed snapshot fails its own manifest.
        InstallRefused: send.sh can't be rendered.
        OSError: A write fails.
    """
    snap = parent / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{secrets.token_hex(3)}"
    snap.mkdir(mode=0o700)
    venv_dir = snap / "venv"
    make_venv(venv_dir)
    site = snap_mod.site_packages(venv_dir)
    if not site.is_dir():
        raise snap_mod.SnapshotError(f"the snapshot venv has no {site}")
    copied = snap_mod.copy_package(package_dir, site / "agentteams")
    write_new_atomic(snap, "config.json", (json.dumps(raw, indent=2, sort_keys=True) + "\n").encode(), mode=0o600)
    script = render_send_sh(venv_dir / "bin" / "python", snap / "config.json")
    write_new_atomic(snap, "send.sh", script.encode("utf-8"), mode=0o700)
    digest = snap_mod.write_manifest(snap, {**meta, "package_files": copied})
    snap_mod.seal(snap)
    snap_mod.verify_snapshot(snap, digest)
    return snap, digest


def _write_unit(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = os.lstat(path.parent)
    if not os.path.isdir(path.parent) or os.path.islink(path.parent) or st.st_uid != os.geteuid():
        raise InstallRefused(f"{path.parent} is a symlink, not a directory, or not the user's own")
    if os.path.lexists(path) and (os.path.islink(path) or not os.path.isfile(path)):
        raise InstallRefused(f"{path} exists and is a symlink or not a regular file")
    write_new_atomic(path.parent, path.name, text.encode("utf-8"), mode=0o644)


def _render(platform: str, argv: list[str], path_env: str, interval: int, log_dir: Path) -> list[str]:
    if platform == "darwin":
        return [units.render_launchd(argv, path_env, interval, log_dir)]
    return list(units.render_systemd(argv, path_env, interval))


def _show_run(label: str, result: tuple[int, bytes, bytes], out: Callable[[str], None]) -> int:
    rc, stdout, stderr = result
    out(f"--- {label} (exit {rc}) ---")
    text = clean_text(stdout.decode("utf-8", "replace"), 4000).strip()
    if text:
        out(text)
    if stderr.strip():
        out(scrub_stderr(stderr))
    return rc


def run_install(config_path: Path, watchlist_path: Path | None, state_dir: Path | None, *,
                interval: int | None = None, platform: str | None = None, env: Mapping[str, str] | None = None,
                isatty: Callable[[], bool] | None = None, ask: Callable[[str], str] = input,
                out: Callable[[str], None] = print, run: Run = _run_default, package_dir: Path | None = None,
                source_check: Callable[[Path], str | None] | None = None,
                make_venv: Callable[[Path], None] = _make_venv) -> int:
    """Install the service, in the order the module docstring gives.

    Args:
        config_path: The operator's config.
        watchlist_path: The live watchlist (absolute), or None.
        state_dir: The state root (default :func:`agentteams.collab_watch.state.default_state_dir`).
        interval: Seconds between polls (default the config's ``limits.min_poll_interval_s``; at least 300).
        platform: ``sys.platform`` (default the running one).
        env: The environment (default ``os.environ``).
        isatty: Whether stdin and stdout are terminals (default: asks ``sys``).
        ask: Reads the operator's answer.
        out: Shows a line.
        run: Runs an argv with an environment (default :func:`agentteams.collab_watch.proc.run_bounded`).
        package_dir: The package to snapshot (default the imported ``agentteams``).
        source_check: Vets the package's source (default :func:`snapshot.check_package_source` through git).
        make_venv: Creates the snapshot's venv.

    Returns:
        0 installed, 1 the snapshot's validate or first poll was refused, 2 refused.

    Raises:
        Nothing: every refusal is reported and returned as an exit code.
    """
    import agentteams

    platform = platform or sys.platform
    env = os.environ if env is None else env

    def refuse(why: object) -> int:
        print(f"collab-watch install: refused: {clean_line(why, 600)}", file=sys.stderr)
        return 2

    try:
        check_operator_terminal(env, isatty() if isatty is not None else sys.stdin.isatty() and sys.stdout.isatty())
        root = check_state_dir(state_dir or default_state_dir(env, platform))
        parent = check_state_dir(root / SNAPSHOTS)
        if watchlist_path is not None and not watchlist_path.is_absolute():
            raise InstallRefused("--watchlist must be an absolute path: the service reads it live")
        load_watchlist(watchlist_path, validate_config(load_json(config_path)))
        package_dir = package_dir or Path(agentteams.__file__).resolve().parent
        commit = (source_check or (lambda p: snap_mod.check_package_source(p, git=_git_runner(run))))(package_dir)
        raw, lines = pin_tools(load_json(config_path), platform, run)
        cfg = validate_config(raw)
        interval = interval or cfg["limits"]["min_poll_interval_s"]
        for line in lines:
            out(line)
        meta = {"source_commit": commit, "source_dir": str(package_dir), "created": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "interpreter": os.path.realpath(
            getattr(sys, "_base_executable", sys.executable))}
        snap, digest = build_snapshot(parent, raw, package_dir, meta, make_venv)
        out(f"Snapshot: {snap}\n  manifest sha256 {digest}")
        gh_path = (cfg["backends"].get("gh") or {}).get("path")
        path_env = units.service_path(gh_path)
        argv = units.service_argv(snap, digest, snap / "config.json", watchlist_path, root)
        files = units.unit_files(platform, env)
        texts = _render(platform, argv, path_env, interval, root)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged = [Path(tmp) / f.name for f in files]
            for path, text in zip(staged, texts, strict=True):
                path.write_text(text, encoding="utf-8")
            notice = units.lint_units(staged, platform, lambda a: run(a, build_env([], {})))
    except (InstallRefused, StateDirError, ConfigError, snap_mod.SnapshotError, units.UnitError, FetchError,
            OSError) as exc:
        return refuse(exc)
    for path, text in zip(files, texts, strict=True):
        out(f"----- {path} -----\n{text}----- end -----")
    out(f"Lint: {notice}")
    remove = units.uninstall_commands(platform, files, os.getuid(), [snap])
    if ask(f"Type {CONFIRM} to write {len(files)} unit file(s): ").strip() != CONFIRM:
        out(f"Not confirmed: nothing outside the snapshot was written. To remove the snapshot: {remove[-1]}")
        return 2
    try:
        for path, text in zip(files, texts, strict=True):
            _write_unit(path, text)
    except (InstallRefused, OSError) as exc:
        return refuse(exc)
    service_env = {"HOME": env.get("HOME", ""), "LANG": "C.UTF-8", "PATH": path_env}
    try:
        if _show_run("validate", run(argv[:-1] + ["validate"], service_env), out) != 0:
            out("The snapshot's validate failed; fix the config and reinstall. To remove this install:")
            out("\n".join("  " + c for c in remove))
            return 1
        rc = _show_run("first poll", run(argv, service_env), out)
    except FetchError as exc:
        out(f"The check could not run: {clean_line(exc, 300)}")
        rc = 2
    if rc == 2:
        out("The first poll was refused; the service would be too. To remove this install:")
        out("\n".join("  " + c for c in remove))
        return 1
    if rc == 1:
        out("The first poll ran, but a source failed or the service is unhealthy; `health` says which.")
    out("Installed. Load the service yourself:")
    out("\n".join("  " + c for c in units.load_commands(platform, files, os.getuid())))
    out("To remove it later:")
    out("\n".join("  " + c for c in remove))
    return 0


def run_uninstall(state_dir: Path | None, *, platform: str | None = None, env: Mapping[str, str] | None = None,
                  out: Callable[[str], None] = print) -> int:
    """Print the commands that stop and remove the service and every snapshot; nothing is run or deleted.

    Args:
        state_dir: The state root (default :func:`agentteams.collab_watch.state.default_state_dir`).
        platform: ``sys.platform``.
        env: The environment.
        out: Shows a line.

    Returns:
        0, or 2 when ``HOME`` is unusable.

    Raises:
        Nothing.
    """
    platform = platform or sys.platform
    env = os.environ if env is None else env
    root = Path(state_dir or default_state_dir(env, platform))
    snaps = sorted(p for p in (root / SNAPSHOTS).glob("*") if p.is_dir() and not p.is_symlink()) \
        if (root / SNAPSHOTS).is_dir() else []
    try:
        files = units.unit_files(platform, env)
    except units.UnitError as exc:
        print(f"collab-watch uninstall: {exc}", file=sys.stderr)
        return 2
    out("To stop and remove collab-watch, run (nothing has been changed):")
    out("\n".join("  " + c for c in units.uninstall_commands(platform, files, os.getuid(), snaps)))
    out(f"The state directory {root} (inbox, state, logs) is left for you to keep or remove.")
    return 0
