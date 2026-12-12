"""install.py — ``python -m agentteams.collab_watch install``: the operator-run service installer.

The operator runs it once, from their own terminal. It refuses inside an agent session and without a terminal
(:func:`agentteams.collab_watch.terminal.check_operator_terminal`, shared with ``send``), then, in order:

1. **Pins** (:mod:`agentteams.collab_watch.pins`). gh's path, version and sha256 go into the snapshot's config as
   ``backends.gh.path``, ``version`` and ``sha256`` (a gh that changed since the config's own pin is refused unless
   the operator passes ``--repin-gh``); ``gh auth status`` is shown with every token line withheld; on
   Linux notify-send's custody-checked absolute path goes into ``notify.notify_send`` (@security
   SEC-2026-11-30-collab-watch-design, 3 and 11). With ``reviewer.enabled`` on macOS, Goose's path, version and
   sha256 go into ``reviewer.goose`` after Rule S-10's check (``--repin-goose`` accepts a changed hash), then the
   provider disclosure is shown and the model key is stored through the keychain's own prompt
   (:mod:`agentteams.collab_watch.review_install`; SEC-2026-11-30-collab-watch-reviewer-design). With ``wake.enabled``,
   the operator is asked which agent program a wake hands over to (:func:`choose_responder`), and the answer goes into
   the snapshot's config as ``wake.responder`` (SEC-2026-12-12-collab-watch-wake-provider-design, condition 8).
2. **Snapshot.** The state root (0700, refused in a git worktree) and its ``snapshots/`` directory are created if
   missing. The installed ``agentteams`` package (schemas included), the pinned config and the rendered ``send.sh``
   are written into a new venv-backed snapshot there, recorded in a sha256 manifest and sealed read-only
   (:mod:`agentteams.collab_watch.snapshot`). A package in a git checkout must be fully committed, and the bytes
   copied must be exactly that commit's. A wheel install's bytes must match its dist-info ``RECORD``
   (:mod:`agentteams.collab_watch.wheel_record`).
3. **Unit.** The launchd agent or systemd user service and timer is rendered and linted
   (:mod:`agentteams.collab_watch.units`) in a temporary directory under the state root, shown, and written to its
   real place only after the operator types ``INSTALL``. Before that, nothing is written outside the state root.
4. **Check.** It runs ``validate`` and then a first ``poll`` exactly as the unit will; with the reviewer enabled on
   macOS, then the reviewer's ``selftest`` live (review stays off unless it passes).
5. **Hand-off.** It prints the ``launchctl``/``systemctl`` commands that load the service, and the ones that remove
   it. It runs none of them and deletes nothing.

Exit codes: 0 installed (the operator loads it); 1 the snapshot's ``validate`` or first ``poll`` was refused; 2
refused before any unit file was written; 3 a unit file could not be written after another one was (the removal
commands are printed). Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import secrets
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
from agentteams.collab_watch.config import (
    ConfigError,
    check_config_file,
    load_json,
    load_watchlist,
    validate_config,
)
from agentteams.collab_watch.pins import PinRefused, Run, find_tool, pin_tools
from agentteams.collab_watch.proc import build_env, run_bounded, scrub_stderr
from agentteams.collab_watch.review_install import pin_goose, store_key
from agentteams.collab_watch.sanitize import clean_line, clean_text
from agentteams.collab_watch.state import StateDirError, check_state_dir, default_state_dir
from agentteams.collab_watch.terminal import OperatorRefused, check_operator_terminal, session_from

CONFIRM = "INSTALL"
SNAPSHOTS = "snapshots"
RUN_TIMEOUT_S = 300
INSTALLED, CHECK_FAILED, REFUSED, PARTIAL = 0, 1, 2, 3
_SH_UNSAFE = re.compile(r"[\"$`\\\x00-\x1f\x7f]")


RESPONDER_QUESTION = (
    "Which agent program should take over when a watched blocker clears?\n"
    "(This is separate from the reviewer's model provider{reviewer}.)\n"
    "  [1] none: the notice waits on the coordination bus for `coord wait` or your next hooked prompt\n"
    "  [2] antigravity: the coordination daemon opens a new Antigravity conversation (needs the daemon run with\n"
    "      --idle-wakeup --execute; health reports it when it isn't)\n"
    "  Claude Code, Codex, Copilot CLI and Goose as headless responders are not available yet.\n"
    "Choose 1 or 2 [{default}]: ")
_RESPONDER_ANSWERS = {"1": "none", "none": "none", "2": "antigravity", "antigravity": "antigravity"}


def choose_responder(raw: dict[str, Any], cfg: dict[str, Any], *, ask: Callable[[str], str],
                     out: Callable[[str], None]) -> dict[str, Any]:
    """Ask the operator which agent program a wake hands over to, and write it into the config to be sealed.

    Asked only when the config's wake is on (SEC-2026-12-12-collab-watch-wake-provider-design, condition 8). An empty
    answer keeps the config's value (``none`` unless it sets one). The answer goes into the snapshot's config, so the
    manifest sha256 covers it.

    Args:
        raw: The operator's config as parsed (copied, not changed).
        cfg: Its validated form.
        ask: Reads the operator's answer.
        out: Shows a line.

    Returns:
        The raw config to seal, with ``wake.responder`` set when the wake is on; *raw* itself when it is off.

    Raises:
        InstallRefused: The answer is not one of the choices.
    """
    wk = cfg["wake"]
    if not wk["enabled"]:
        return raw
    rv = cfg["reviewer"]
    reviewer = f", currently {rv['provider']}" if rv.get("enabled") and rv.get("provider") else ""
    answer = ask(RESPONDER_QUESTION.format(reviewer=reviewer, default=wk["responder"])).strip().lower()
    choice = wk["responder"] if not answer else _RESPONDER_ANSWERS.get(answer)
    if choice is None:
        raise InstallRefused(f"not a responder choice: {clean_line(answer, 40)!r}; nothing was installed")
    sealed = json.loads(json.dumps(raw))
    sealed["wake"]["responder"] = choice
    out(f"Wake responder: {choice}")
    if choice == "antigravity":
        out("  Run the coordination daemon with --idle-wakeup --execute for this to act; for example:")
        out(f"  python -m agentteams.coord_daemon --bus-dir {wk['bus_dir']} --idle-wakeup --execute")
    return sealed


class InstallRefused(RuntimeError):
    """An install the installer refuses."""


def _run_default(argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
    return run_bounded(argv, env, timeout=RUN_TIMEOUT_S)


def _git_runner(run: Run) -> snap_mod.GitRunner:
    def go(args: list[str], cwd: Path) -> tuple[int, bytes]:
        try:
            git = find_tool("git")
        except FetchError as exc:
            raise snap_mod.SnapshotError(f"git: {exc}") from exc
        if git is None:
            raise snap_mod.SnapshotError("git was not found; can't tell whether the package is committed")
        rc, out, _err = run([git, "-C", str(cwd), *args], build_env([], {"GIT_OPTIONAL_LOCKS": "0"}))
        return rc, out
    return go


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
                   make_venv: Callable[[Path], None] = _make_venv,
                   source: snap_mod.PackageSource | None = None) -> tuple[Path, str]:
    """Write, record and seal a new snapshot.

    Args:
        parent: The vetted ``snapshots`` directory.
        raw: The pinned raw config (already validated).
        package_dir: The ``agentteams`` package directory to copy.
        meta: Provenance for the manifest.
        make_venv: Creates the snapshot's venv (a test double).
        source: The committed state the copied bytes must match (None outside a checkout).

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
    copied = snap_mod.copy_package(package_dir, site / "agentteams", source)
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


def _default_source(package_dir: Path, run: Run) -> snap_mod.PackageSource:
    """A checkout's committed state, else (a wheel install) its dist-info RECORD; either the copy must match."""
    from agentteams.collab_watch.wheel_record import check_package_record

    return snap_mod.check_package_source(package_dir, git=_git_runner(run)) or check_package_record(package_dir)


def _prepare(config_path: Path, watchlist_path: Path | None, interval: int | None, platform: str, run: Run,
             out: Callable[[str], None], repin_gh: bool,
             repin_goose: bool = False) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Read the config once, check it and the watchlist, pin the tools, and settle the interval."""
    if interval is not None and (isinstance(interval, bool) or interval < units.MIN_INTERVAL_S):
        raise InstallRefused(f"--interval must be at least {units.MIN_INTERVAL_S} seconds")
    if watchlist_path is not None and not watchlist_path.is_absolute():
        raise InstallRefused("--watchlist must be an absolute path: the service reads it live")
    raw0 = load_json(config_path)
    cfg0 = validate_config(raw0)
    if cfg0["tracking_issue"]["enabled"]:
        check_config_file(config_path)
    load_watchlist(watchlist_path, cfg0)
    raw, lines = pin_tools(raw0, platform, run, repin_gh=repin_gh)
    raw, goose_lines = pin_goose(raw, platform, run, repin=repin_goose)
    lines += goose_lines
    cfg = validate_config(raw)
    for line in lines:
        out(line)
    return raw, cfg, interval if interval is not None else cfg["limits"]["min_poll_interval_s"]


def run_install(config_path: Path, watchlist_path: Path | None, state_dir: Path | None, *,
                interval: int | None = None, platform: str | None = None, env: Mapping[str, str] | None = None,
                isatty: Callable[[], bool] | None = None, ask: Callable[[str], str] = input,
                out: Callable[[str], None] = print, run: Run = _run_default, package_dir: Path | None = None,
                source_check: Callable[[Path], snap_mod.PackageSource | None] | None = None,
                make_venv: Callable[[Path], None] = _make_venv, repin_gh: bool = False, repin_goose: bool = False,
                interactive: Callable[[list[str]], int] | None = None) -> int:
    """Install the service, in the order the module docstring gives.

    Args:
        config_path: The operator's config (read once).
        watchlist_path: The live watchlist (absolute), or None.
        state_dir: The state root (default :func:`agentteams.collab_watch.state.default_state_dir`).
        interval: Seconds between polls (default the config's ``limits.min_poll_interval_s``); under 300 is refused.
        platform: ``sys.platform`` (default the running one).
        env: The environment (default ``os.environ``).
        isatty: Whether stdin and stdout are terminals (default: asks ``sys``).
        ask: Reads the operator's answer.
        out: Shows a line.
        run: Runs an argv with an environment (default :func:`agentteams.collab_watch.proc.run_bounded`).
        package_dir: The package to snapshot (default the imported ``agentteams``).
        source_check: Vets the package's source (default :func:`snapshot.check_package_source` through git, else
            :func:`agentteams.collab_watch.wheel_record.check_package_record`).
        make_venv: Creates the snapshot's venv.
        repin_gh: ``--repin-gh``: accept a gh whose sha256 differs from the config's pin.
        repin_goose: ``--repin-goose``: accept a Goose whose sha256 differs from the config's pin.
        interactive: Runs the keychain's store command on the operator's terminal (a test double).

    Returns:
        :data:`INSTALLED`, :data:`CHECK_FAILED`, :data:`REFUSED` or :data:`PARTIAL`.

    Raises:
        Nothing: every refusal (a path that can't be encoded included) is reported and returned as an exit code.
    """
    import agentteams

    platform = platform or sys.platform
    env = os.environ if env is None else env

    def refuse(why: object, code: int = REFUSED) -> int:
        print(f"collab-watch install: refused: {clean_line(why, 600)}", file=sys.stderr)
        return code

    try:
        check_operator_terminal(lambda: session_from(env), isatty)
        raw, cfg, interval = _prepare(config_path, watchlist_path, interval, platform, run, out, repin_gh,
                                      repin_goose)
        store_key(cfg, platform, ask=ask, out=out, interactive=interactive)
        raw = choose_responder(raw, cfg, ask=ask, out=out)
        cfg = validate_config(raw)
        root = check_state_dir(state_dir or default_state_dir(env, platform))
        parent = check_state_dir(root / SNAPSHOTS)
        package_dir = package_dir or Path(agentteams.__file__).resolve().parent
        source = (source_check or (lambda p: _default_source(p, run)))(package_dir)
        meta = {"source_commit": source.commit if source else None, "source": source.where() if source else None,
                "source_dir": str(package_dir),
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "interpreter": os.path.realpath(getattr(sys, "_base_executable", sys.executable))}
        snap, digest = build_snapshot(parent, raw, package_dir, meta, make_venv, source)
        out(f"Snapshot: {snap}\n  manifest sha256 {digest}")
        path_env = units.service_path((cfg["backends"].get("gh") or {}).get("path"))
        argv = units.service_argv(snap, digest, snap / "config.json", watchlist_path, root)
        files = units.unit_files(platform, env)
        texts = _render(platform, argv, path_env, interval, root)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            staged = [Path(tmp) / f.name for f in files]
            for path, text in zip(staged, texts, strict=True):
                path.write_text(text, encoding="utf-8")
            notice = units.lint_units(staged, platform, lambda a: run(a, build_env([], {})))
    except (OperatorRefused, InstallRefused, PinRefused, StateDirError, ConfigError, snap_mod.SnapshotError,
            units.UnitError, FetchError, OSError, ValueError) as exc:
        return refuse(exc)
    for path, text in zip(files, texts, strict=True):
        out(f"----- {path} -----\n{text}----- end -----")
    out(f"Lint: {notice}")
    remove = units.uninstall_commands(platform, files, os.getuid(), [snap])
    if ask(f"Type {CONFIRM} to write {len(files)} unit file(s): ").strip() != CONFIRM:
        out(f"Not confirmed: no unit file was written. To remove the snapshot: {remove[-1]}")
        return REFUSED
    written = 0
    try:
        for path, text in zip(files, texts, strict=True):
            _write_unit(path, text)
            written += 1
    except (InstallRefused, OSError, ValueError) as exc:
        if written:
            out("A unit file was written before the failure. To remove this install:")
            out("\n".join("  " + c for c in remove))
        return refuse(exc, PARTIAL if written else REFUSED)
    service_env = {"HOME": env.get("HOME", ""), "LANG": "C.UTF-8", "PATH": path_env}
    try:
        if _show_run("validate", run(argv[:-1] + ["validate"], service_env), out) != 0:
            out("The snapshot's validate failed; fix the config and reinstall. To remove this install:")
            out("\n".join("  " + c for c in remove))
            return CHECK_FAILED
        rc = _show_run("first poll", run(argv, service_env), out)
    except FetchError as exc:
        out(f"The check could not run: {clean_line(exc, 300)}")
        rc = 2
    if rc == 2:
        out("The first poll was refused; the service would be too. To remove this install:")
        out("\n".join("  " + c for c in remove))
        return CHECK_FAILED
    if rc == 1:
        out("The first poll ran, but a source failed or the service is unhealthy; `health` says which.")
    out("Installed. Load the service yourself:")
    out("\n".join("  " + c for c in units.load_commands(platform, files, os.getuid())))
    out("To remove it later:")
    out("\n".join("  " + c for c in remove))
    if cfg["reviewer"]["enabled"] and platform == "darwin":
        _reviewer_selftest(argv[:-1] + ["selftest"], service_env, run, out)
    return INSTALLED


def _reviewer_selftest(argv: list[str], env: Mapping[str, str], run: Run, out: Callable[[str], None]) -> None:
    """Run the reviewer's selftest live, as the unit would (barriers, canaries, the output-token cap)."""
    try:
        rc = _show_run("reviewer selftest", run(argv, env), out)
    except FetchError as exc:
        out(f"The reviewer's selftest could not run: {clean_line(exc, 300)}")
        rc = 2
    if rc != 0:
        out("The reviewer's selftest did not pass, so review stays off. Fix what it names, then run: " + " ".join(argv))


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
