"""units.py — render, lint and place collab-watch's service units (launchd on macOS, a systemd user timer elsewhere).

Two services share one snapshot: the poll, and (when ``respond.enabled``) the responder, a 60 s timer under its own
label whose run exits at once when nothing is queued (:mod:`agentteams.collab_watch.respond`).

* :func:`service_argv` is the one command line both units run: the snapshot's own interpreter, with ``-I``, on
  ``-m agentteams.collab_watch --snapshot DIR --snapshot-sha256 HEX --config SNAPSHOT_CONFIG [--watchlist LIVE]
  --state-dir STATE poll``. The watchlist stays live: it is the team's data, not policy, and isn't pinned.
* :func:`render_launchd` and :func:`render_systemd` fill ``agentteams/data/collab_watch/*.template``. Every value is
  escaped for its format (XML, or systemd's quoting with ``%`` and ``$`` doubled), and a value holding a control
  character, or a quote or backslash in a systemd value, is refused rather than escaped.
* The interval is at least :data:`MIN_INTERVAL_S` (@security SEC-2026-11-30-collab-watch-design, 10).
* :func:`lint_units` runs ``plutil -lint`` or ``systemd-analyze verify`` by absolute path; a missing tool is a notice.
* :func:`load_commands` and :func:`uninstall_commands` are printed for the operator: nothing here loads, enables,
  unloads or deletes anything.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Callable, Mapping
from importlib import resources
from pathlib import Path
from xml.sax.saxutils import escape

LABEL = "agentteams.collab-watch"
UNIT_NAME = "agentteams-collab-watch"
MIN_INTERVAL_S = 300
#: The responder's own unit (design revision 6): a 60 s timer whose run exits at once when nothing is queued.
RESPOND_LABEL = "agentteams.collab-watch-respond"
RESPOND_UNIT_NAME = "agentteams-collab-watch-respond"
RESPOND_INTERVAL_S = 60
RUNTIME_MARGIN_S = 300
#: Per verb: label, unit name, minimum interval, launchd ProcessType, log stem, and the default systemd RuntimeMaxSec
#: (the installer passes the responder's as respond.timeout_s plus :data:`RUNTIME_MARGIN_S`).
_UNITS = {"poll": (LABEL, UNIT_NAME, MIN_INTERVAL_S, "Background", "service", 900),
          "respond": (RESPOND_LABEL, RESPOND_UNIT_NAME, RESPOND_INTERVAL_S, "Standard", "respond", 7500)}
#: The fixed part of the service's PATH; gh's directory, when gh is configured, is put in front (both platforms).
BASE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
PLUTIL = "/usr/bin/plutil"
SYSTEMD_ANALYZE = ("/usr/bin/systemd-analyze", "/bin/systemd-analyze")

Runner = Callable[[list[str]], tuple[int, bytes, bytes]]


class UnitError(ValueError):
    """A unit that can't be rendered, or one its linter rejects."""


def template(name: str) -> str:
    """Read one of the packaged unit templates.

    Args:
        name: The file name under ``agentteams/data/collab_watch``.

    Returns:
        Its text.

    Raises:
        OSError: It is missing.
    """
    return resources.files("agentteams").joinpath("data", "collab_watch", name).read_text(encoding="utf-8")


def _plain(value: str) -> str:
    if not value or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise UnitError(f"{value!r}: empty, or holds a control character")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise UnitError(f"{value!r}: not valid UTF-8, so it can't go in a unit") from exc
    return value


def service_argv(snapshot: Path, manifest_sha256: str, config: Path, watchlist: Path | None,
                 state_dir: Path, verb: str = "poll") -> list[str]:
    """The service's command line.

    Args:
        snapshot: The sealed snapshot.
        manifest_sha256: Its manifest digest.
        config: The pinned config inside the snapshot.
        watchlist: The live watchlist, or None (the responder reads none).
        state_dir: The state directory.
        verb: ``poll`` or ``respond``.

    Returns:
        The argv, starting with the snapshot interpreter.

    Raises:
        UnitError: *verb* has no service.
    """
    argv = [str(snapshot / "venv" / "bin" / "python"), "-I", "-m", "agentteams.collab_watch",
            "--snapshot", str(snapshot), "--snapshot-sha256", manifest_sha256, "--config", str(config)]
    if watchlist is not None and verb == "poll":
        argv += ["--watchlist", str(watchlist)]
    if verb not in _UNITS:
        raise UnitError(f"no service for {verb!r}")
    return argv + ["--state-dir", str(state_dir), verb]


def service_path(gh_path: str | None) -> str:
    """The service's PATH: gh's directory first (when gh is configured), then the fixed system directories.

    Args:
        gh_path: gh's configured absolute path, or None.

    Returns:
        The PATH value.

    Raises:
        UnitError: gh's directory holds a ``:`` (it would split PATH).
    """
    if not gh_path:
        return BASE_PATH
    gh_dir = os.path.dirname(gh_path)
    if ":" in gh_dir:
        raise UnitError(f"{gh_dir!r}: a ':' in gh's directory would split PATH")
    return BASE_PATH if gh_dir in BASE_PATH.split(":") else f"{gh_dir}:{BASE_PATH}"


def _interval(seconds: int, verb: str = "poll") -> str:
    least = _UNITS[verb][2]
    if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < least:
        raise UnitError(f"the {verb} interval must be an integer of at least {least} seconds")
    return str(seconds)


def render_launchd(argv: list[str], path_env: str, interval: int, log_dir: Path, verb: str = "poll") -> str:
    """Render the launchd agent.

    Args:
        argv: :func:`service_argv`.
        path_env: :func:`service_path`.
        interval: Seconds between runs.
        log_dir: Where launchd writes the service's stdout and stderr (the state directory).
        verb: ``poll`` or ``respond`` (the responder runs at ``Standard`` priority, under its own label).

    Returns:
        The plist text.

    Raises:
        UnitError: A value holds a control character, or the interval is below the minimum.
    """
    label, _, _, process_type, log_stem, _ = _UNITS[verb]
    args = "\n".join(f"    <string>{escape(_plain(a))}</string>" for a in argv)
    return (template("launchd.plist.template").replace("@@PROGRAM_ARGUMENTS@@", args)
            .replace("@@LABEL@@", label).replace("@@PATH@@", escape(_plain(path_env)))
            .replace("@@INTERVAL@@", _interval(interval, verb)).replace("@@LOG_DIR@@", escape(_plain(str(log_dir))))
            .replace("@@VERB@@", verb).replace("@@PROCESS_TYPE@@", process_type).replace("@@LOG_STEM@@", log_stem))


def systemd_quote(value: str) -> str:
    """Quote one systemd ``ExecStart``/``Environment`` word: double quotes, with ``%`` and ``$`` doubled.

    Args:
        value: The word.

    Returns:
        The quoted word.

    Raises:
        UnitError: It is empty or holds a control character, a double quote or a backslash.
    """
    if '"' in _plain(value) or "\\" in value:
        raise UnitError(f"{value!r}: a quote or backslash can't go in a systemd unit")
    return '"' + value.replace("%", "%%").replace("$", "$$") + '"'


def _no_dollar(value: str) -> str:
    # systemd doesn't expand $ in Environment=, so doubling it (as ExecStart needs) would put "$$" in PATH.
    if "$" in value:
        raise UnitError(f"{value!r}: a '$' can't go in the service's PATH")
    return value


def render_systemd(argv: list[str], path_env: str, interval: int, verb: str = "poll",
                   runtime_max: int | None = None) -> tuple[str, str]:
    """Render the systemd user service and its timer.

    Args:
        argv: :func:`service_argv`.
        path_env: :func:`service_path`.
        interval: Seconds between runs.
        verb: ``poll`` or ``respond``.
        runtime_max: ``RuntimeMaxSec`` (default the verb's own).

    Returns:
        ``(service, timer)`` texts.

    Raises:
        UnitError: A value can't be quoted, PATH holds a ``$``, or the interval is below the minimum.
    """
    _, unit, _, _, _, default_max = _UNITS[verb]
    runtime_max = default_max if runtime_max is None else runtime_max
    service = (template("systemd.service.template").replace("@@UNIT_NAME@@", unit)
               .replace("@@EXEC_START@@", " ".join(systemd_quote(a) for a in argv))
               .replace("@@ENV_PATH@@", systemd_quote("PATH=" + _no_dollar(path_env)))
               .replace("@@VERB@@", verb).replace("@@RUNTIME_MAX@@", str(runtime_max)))
    timer = (template("systemd.timer.template").replace("@@UNIT_NAME@@", unit)
             .replace("@@INTERVAL@@", _interval(interval, verb)).replace("@@VERB@@", verb))
    return service, timer


def unit_files(platform: str, env: Mapping[str, str], verb: str = "poll") -> list[Path]:
    """Where the operator's unit files go.

    Args:
        platform: ``sys.platform``.
        env: The environment (``HOME``, ``XDG_CONFIG_HOME``).
        verb: ``poll`` or ``respond``.

    Returns:
        ``[plist]`` on macOS, ``[service, timer]`` elsewhere.

    Raises:
        UnitError: ``HOME`` is unset or relative.
    """
    label, unit, *_ = _UNITS[verb]
    home = env.get("HOME", "")
    if not os.path.isabs(home):
        raise UnitError("HOME must be set to an absolute path")
    if platform == "darwin":
        return [Path(home) / "Library" / "LaunchAgents" / f"{label}.plist"]
    xdg = env.get("XDG_CONFIG_HOME", "")
    base = Path(xdg) if os.path.isabs(xdg) else Path(home) / ".config"
    unit_dir = base / "systemd" / "user"
    return [unit_dir / f"{unit}.service", unit_dir / f"{unit}.timer"]


def lint_units(paths: list[Path], platform: str, run: Runner,
               exists: Callable[[str], bool] = os.path.exists) -> str:
    """Lint rendered unit files with the platform's own tool, by absolute path.

    Args:
        paths: The rendered files (a plist, or a service and its timer in one directory).
        platform: ``sys.platform``.
        run: Runs an argv and returns ``(returncode, stdout, stderr)``.
        exists: Tells whether a tool path exists (a test double).

    Returns:
        ``"ok"``, or a notice that the check was skipped because the tool is missing.

    Raises:
        UnitError: The linter rejected a file.
    """
    if platform == "darwin":
        tool, argv = PLUTIL, [PLUTIL, "-lint", *map(str, paths)]
    else:
        tool = next((t for t in SYSTEMD_ANALYZE if exists(t)), SYSTEMD_ANALYZE[0])
        argv = [tool, "--user", "verify", *map(str, paths)]
    if not exists(tool):
        return f"skipped: {os.path.basename(tool)} is not installed, so the unit was not linted"
    rc, out, err = run(argv)
    if rc != 0:
        text = (out + err).decode("utf-8", "replace").strip()[:600]
        raise UnitError(f"{os.path.basename(tool)} rejected the unit: {text}")
    return "ok"


def load_commands(platform: str, files: list[Path], uid: int, verb: str = "poll") -> list[str]:
    """The commands the operator runs to load the service (the installer runs none of them).

    Args:
        platform: ``sys.platform``.
        files: :func:`unit_files`.
        uid: The operator's uid.
        verb: ``poll`` or ``respond``.

    Returns:
        Shell command lines.

    Raises:
        Nothing.
    """
    if platform == "darwin":
        return [f"launchctl bootstrap gui/{uid} {shlex.quote(str(files[0]))}"]
    return ["systemctl --user daemon-reload", f"systemctl --user enable --now {_UNITS[verb][1]}.timer"]


def uninstall_commands(platform: str, files: list[Path], uid: int, snapshots: list[Path],
                       verb: str = "poll") -> list[str]:
    """The commands the operator runs to stop the service and remove it (nothing is deleted automatically).

    Args:
        platform: ``sys.platform``.
        files: :func:`unit_files`.
        uid: The operator's uid.
        snapshots: The snapshot directories to remove (none for the responder: it shares the poll's).
        verb: ``poll`` or ``respond``.

    Returns:
        Shell command lines.

    Raises:
        Nothing.
    """
    label, unit, *_ = _UNITS[verb]
    if platform == "darwin":
        cmds = [f"launchctl bootout gui/{uid}/{label}", f"rm {shlex.quote(str(files[0]))}"]
    else:
        cmds = [f"systemctl --user disable --now {unit}.timer",
                "rm " + " ".join(shlex.quote(str(f)) for f in files), "systemctl --user daemon-reload"]
    for snap in snapshots:
        q = shlex.quote(str(snap))
        cmds.append(f"chmod -R u+w {q} && rm -rf {q}")
    return cmds
