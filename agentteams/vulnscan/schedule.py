"""Install, remove and inspect the daily ``vulnscan daily`` job.

| Platform | Mechanism | Missed runs |
|---|---|---|
| macOS | launchd user agent ``~/Library/LaunchAgents/io.agentteams.vulnscan.plist``, plus the catch-up agent ``io.agentteams.vulnscan.catchup.plist`` | Asleep: run on wake. Powered off: the catch-up agent (at login, then every 6 h) runs ``daily --catch-up`` |
| Linux with systemd | User timer ``~/.config/systemd/user/agentteams-vulnscan.{service,timer}`` | ``Persistent=true`` catches up |
| Other | A crontab line tagged ``# agentteams-vulnscan`` | None: cron skips a run missed while the machine was off. Add your own ``@reboot`` line running ``daily --catch-up`` if the machine is often off at the run time |

``daily --catch-up`` runs the daily scan only when the last completed run is older than ``stale_after_hours``
(or there is none), after a desktop notification saying so; otherwise it exits 0 without a word. launchd
runs a calendar job missed while the Mac slept on wake, but drops one missed while it was powered off: the
catch-up agent covers that (``RunAtLoad`` at login, ``StartInterval`` every :data:`CATCH_UP_INTERVAL` s).

Every call is a dry run unless ``apply=True``. A dry run returns exactly the files and
commands it would write or run. The job runs this same interpreter
(``sys.executable -P -m agentteams.vulnscan daily``; ``-P`` keeps the working directory off the
import path) with the PATH from :func:`job_path`: the directories the :data:`JOB_TOOLS` (npm, git,
ssh, ...) resolve to at install time, plus :data:`SYSTEM_PATH`. HOME, the XDG config/state directories and the vulnscan location
overrides (:data:`JOB_ENV_VARS`) are baked in as well, so the job resolves the same config and state as
the CLI that installed it; no other ``AGENTTEAMS_*`` variable is (they can hold API keys, and the job file
is plain text).
Per-login values such as ``SSH_AUTH_SOCK`` are not baked: the socket path changes at every
login. A launchd user agent inherits the login session's own ssh-agent socket; for systemd and
cron, point ssh at a stable agent socket with ``IdentityAgent`` in ``~/.ssh/config``. SSH keys
that need a passphrase must be available to that agent (for example a macOS keychain-backed
ssh-agent). Otherwise those hosts show up as unreachable (exit 3), never as clean.
"""

from __future__ import annotations

import json
import os
import platform
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from agentteams.vulnscan import paths

LABEL = "io.agentteams.vulnscan"
#: The macOS catch-up agent (login and every :data:`CATCH_UP_INTERVAL` seconds: ``daily --catch-up``).
CATCH_UP_LABEL = f"{LABEL}.catchup"
CATCH_UP_INTERVAL = 6 * 3600
UNIT = "agentteams-vulnscan"
CRON_TAG = "# agentteams-vulnscan"
#: Present only while systemd is the running init system (``sd_booted(3)``).
SYSTEMD_RUNTIME_DIR = Path("/run/systemd/system")


def check_time(hour: int, minute: int) -> None:
    """Refuse a run time that is not a whole hour 0-23 and minute 0-59.

    Args:
        hour: Local hour.
        minute: Minute.

    Raises:
        ValueError: Either is out of range or not an integer (a bool is not an integer here).
    """
    for name, value, top in (("hour", hour, 23), ("minute", minute, 59)):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= top:
            raise ValueError(f"schedule {name} must be a whole number 0-{top} (got {value!r})")


@dataclass
class Plan:
    """What an install/remove would do (or did)."""

    files: dict[str, str] = field(default_factory=dict)       # path -> content ("" = delete)
    commands: list[list[str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)            # failures while applying


def _program(*, catch_up: bool = False) -> list[str]:
    # -P: launchd/systemd/cron start the job in some working directory; keep it off the import path.
    return [sys.executable, "-P", "-m", "agentteams.vulnscan", "daily", *(["--catch-up"] if catch_up else [])]


def _agent_path(label: str) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


#: Programs the unattended job runs by name; their directories (and only theirs) go on the job's PATH.
JOB_TOOLS: tuple[str, ...] = ("git", "gh", "docker", "ssh", "npm", "node", "openssl")
#: Always on the job's PATH (system directories, never agent-writable).
SYSTEM_PATH: tuple[str, ...] = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")


def _in_work_tree(directory: Path) -> bool:
    """True when ``directory`` is inside a git work tree (a repository an agent may be able to write)."""
    return any((d / ".git").exists() for d in (directory, *directory.parents))


def job_path(path: str | None = None) -> tuple[str, list[str]]:
    """Return the PATH baked into the job, and the tools it could not place safely.

    The job runs unsandboxed and invokes the :data:`JOB_TOOLS` by name, so its PATH holds only the
    directories those tools resolve to now, plus :data:`SYSTEM_PATH`. A directory that is relative,
    holds a literal ``~``, or lies inside a git work tree under ``$HOME`` (a project virtualenv's ``bin``,
    which an agent working in that repository could write a fake ``git`` into) is left out (first live
    install). Package-manager prefixes outside ``$HOME`` stay, though ``/opt/homebrew`` is itself a work tree.

    Args:
        path: The PATH to resolve from (default: this process's).

    Returns:
        ``(PATH, skipped)``: the job's PATH, and ``"tool (dir)"`` for each tool found only in a left-out dir.
    """
    path = os.environ.get("PATH", "") if path is None else path
    dirs: list[str] = []
    skipped: list[str] = []

    home = Path.home().resolve()

    def safe(d: str) -> bool:
        # Projects (where agents work) live under $HOME; package-manager prefixes such as /opt/homebrew
        # are git work trees too (Homebrew's own repository) but no agent workspace.
        if not d.startswith("/") or "~" in d:
            return False
        real = Path(d).resolve()
        return not (real.is_relative_to(home) and _in_work_tree(real))

    for tool in JOB_TOOLS:
        candidates = [d for d in path.split(os.pathsep) if d and shutil.which(tool, path=d)]
        good = next((d for d in candidates if safe(d)), None)
        if good is None and candidates:
            skipped.append(f"{tool} ({candidates[0]})")
        elif good and good not in dirs:
            dirs.append(good)
    dirs += [d for d in SYSTEM_PATH if d not in dirs]
    return os.pathsep.join(dirs), skipped


#: The only variables baked into the job: where vulnscan's config, state and server kit live.
JOB_ENV_VARS: frozenset[str] = frozenset({
    "PATH", "HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "AGENTTEAMS_VULNSCAN_CONFIG_DIR",
    "AGENTTEAMS_VULNSCAN_STATE_DIR", "AGENTTEAMS_SERVER_KIT_DIR", "AGENTTEAMS_SERVER_KIT_LOGS",
})


def job_environment() -> dict[str, str]:
    """Return the environment baked into the job, so it resolves the same config and state dirs.

    Per-login values are never baked (D9): ``SSH_AUTH_SOCK`` changes at every macOS login (and
    ``XDG_RUNTIME_DIR`` / D-Bus addresses per session), so a baked copy goes stale and ssh fails.
    Only the named location variables are baked, never a prefix match: the job file (plist, unit,
    crontab) is plain text, and other ``AGENTTEAMS_*`` variables carry API keys (round 2).

    Returns:
        PATH (from :func:`job_path`), HOME and those of :data:`JOB_ENV_VARS` that are set now.

    Raises:
        ValueError: A value holds a control character (a newline would add a line to the unit or crontab).
    """
    env = {k: v for k, v in os.environ.items() if k in JOB_ENV_VARS and k != "PATH"}
    env["PATH"] = job_path()[0]   # only the tools' own directories, never a project's (see job_path)
    bad = sorted(k for k, v in env.items() if any(ord(c) < 0x20 or c == "\x7f" for c in v))
    if bad:
        raise ValueError(f"control characters in {', '.join(bad)}: not baked into the job file")
    return dict(sorted(env.items()))


def _systemd_quote(arg: str) -> str:
    """Quote one word for a systemd unit line (``%`` specifiers escaped, C-style escapes)."""
    arg = arg.replace("%", "%%")
    if not any(c in arg for c in " \t\"'\\"):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def launchd_plist(hour: int, minute: int, *, catch_up: bool = False) -> str:
    """Return the launchd agent definition.

    Args:
        hour: Local hour (0-23).
        minute: Minute (0-59).
        catch_up: The catch-up agent instead (:data:`CATCH_UP_LABEL`): ``daily --catch-up`` at load (login)
            and every :data:`CATCH_UP_INTERVAL` seconds, in place of the calendar time.

    Returns:
        Plist XML text.

    Raises:
        ValueError: A bad time (:func:`check_time`), or a control character in a baked value
            (:func:`job_environment`).
    """
    check_time(hour, minute)
    log = paths.state_dir() / "scheduler.log"
    args = "".join(f"\n    <string>{_xml(a)}</string>" for a in _program(catch_up=catch_up))
    when = (f"<key>RunAtLoad</key><true/>\n  <key>StartInterval</key><integer>{CATCH_UP_INTERVAL}</integer>"
            if catch_up else
            f"<key>StartCalendarInterval</key>\n  <dict><key>Hour</key><integer>{hour}</integer>"
            f"<key>Minute</key><integer>{minute}</integer></dict>")
    env = "".join(f"\n    <key>{_xml(k)}</key><string>{_xml(v)}</string>" for k, v in job_environment().items())
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{CATCH_UP_LABEL if catch_up else LABEL}</string>
  <key>ProgramArguments</key>
  <array>{args}
  </array>
  {when}
  <key>EnvironmentVariables</key>
  <dict>{env}
  </dict>
  <key>StandardOutPath</key><string>{_xml(str(log))}</string>
  <key>StandardErrorPath</key><string>{_xml(str(log))}</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
"""


def systemd_units(hour: int, minute: int) -> tuple[str, str]:
    """Return (service, timer) unit texts for a systemd user timer.

    Args:
        hour: Local hour.
        minute: Minute.

    Returns:
        The two unit files' contents.

    Raises:
        ValueError: A bad time (:func:`check_time`), or a control character in a baked value
            (:func:`job_environment`).
    """
    check_time(hour, minute)
    cmd =" ".join(_systemd_quote(a) for a in _program())
    envs = "".join(f"Environment={_systemd_quote(f'{k}={v}')}\n" for k, v in job_environment().items())
    service = (f"[Unit]\nDescription=agentteams daily vulnerability scan\n\n[Service]\nType=oneshot\n"
               f"{envs}ExecStart={cmd}\n")
    timer = (f"[Unit]\nDescription=Run agentteams vulnscan daily\n\n[Timer]\n"
             f"OnCalendar=*-*-* {hour:02d}:{minute:02d}:00\nPersistent=true\nRandomizedDelaySec=300\n\n"
             f"[Install]\nWantedBy=timers.target\n")
    return service, timer


def cron_line(hour: int, minute: int) -> str:
    """Return the crontab entry.

    Args:
        hour: Hour.
        minute: Minute.

    Returns:
        One crontab line ending in the tag comment. Cron turns an unescaped ``%`` in the command
        into a newline, so every ``%`` before the tag (environment values, the program, the log
        path) is written as ``\\%``; cron removes the backslash before the shell sees it.

    Raises:
        ValueError: A bad time (:func:`check_time`), or a control character in a baked value
            (:func:`job_environment`).
    """
    check_time(hour, minute)
    log = paths.state_dir() / "scheduler.log"
    env = " ".join(f"{k}={shlex.quote(v)}" for k, v in job_environment().items())
    command = f"env {env} {shlex.join(_program())} >> {shlex.quote(str(log))} 2>&1".replace("%", "\\%")
    return f"{minute} {hour} * * * {command} {CRON_TAG}"


def _mechanism() -> str:
    """Pick launchd on macOS, systemd when it is the running init and systemctl exists, else cron."""
    if platform.system() == "Darwin":
        return "launchd"
    if shutil.which("systemctl") and SYSTEMD_RUNTIME_DIR.exists():
        return "systemd"
    return "cron"


def _run(cmd: list[str], apply: bool, plan: Plan, *, may_fail: bool = False) -> subprocess.CompletedProcess | None:
    plan.commands.append(cmd)
    if not apply:
        return None
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode and not may_fail:
        plan.errors.append(f"{' '.join(cmd)} exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:300]}")
    return proc


def _read_crontab(plan: Plan) -> str | None:
    """Current crontab, "" when the user has none, None when it could not be read (never overwrite then)."""
    proc = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return proc.stdout
    if "no crontab" in (proc.stderr or "").lower():
        return ""
    plan.errors.append(f"crontab -l failed ({proc.returncode}): {proc.stderr.strip()[:200]} — not touching the crontab")
    return None


def install(hour: int = 7, minute: int = 30, *, apply: bool = False) -> Plan:
    """Install the daily job for this user.

    Args:
        hour: Local hour to run.
        minute: Minute to run.
        apply: Actually write and activate (otherwise a dry run).

    Returns:
        The :class:`Plan` (performed when ``apply``). A bad time is a plan error, and then nothing
        is written or run.
    """
    plan = Plan()
    try:
        check_time(hour, minute)
        job_environment()   # control characters in a baked value: refuse before writing anything
        skipped = job_path()[1]
        if skipped:
            plan.notes.append("left off the job's PATH (only found inside a git work tree): " + ", ".join(skipped)
                              + " — install them system-wide (e.g. Homebrew) if the job needs them")
    except ValueError as exc:
        plan.errors.append(str(exc))
        return plan
    if apply:
        paths.state_dir().mkdir(parents=True, exist_ok=True)
    mech = _mechanism()
    if mech == "launchd":
        uid = str(os.getuid())
        for label, catch_up in ((LABEL, False), (CATCH_UP_LABEL, True)):
            target = _agent_path(label)
            plan.files[str(target)] = launchd_plist(hour, minute, catch_up=catch_up)
            if apply:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(plan.files[str(target)], encoding="utf-8")
            _run(["launchctl", "bootout", f"gui/{uid}/{label}"], apply, plan, may_fail=True)   # absent on first install
            _run(["launchctl", "bootstrap", f"gui/{uid}", str(target)], apply, plan)
            if plan.errors:
                break   # the daily job did not load: no catch-up agent for a job that is not there
        plan.notes.append("the catch-up agent runs at login and every 6 h; it scans only when the last run is older "
                          "than stale_after_hours (or there is none yet: then it scans right after this install)")
    elif mech == "systemd":
        unit_dir = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"
        service, timer = systemd_units(hour, minute)
        plan.files[str(unit_dir / f"{UNIT}.service")] = service
        plan.files[str(unit_dir / f"{UNIT}.timer")] = timer
        if apply:
            unit_dir.mkdir(parents=True, exist_ok=True)
            for p, text in plan.files.items():
                Path(p).write_text(text, encoding="utf-8")
        _run(["systemctl", "--user", "daemon-reload"], apply, plan)
        _run(["systemctl", "--user", "enable", "--now", f"{UNIT}.timer"], apply, plan)
        plan.notes.append("for runs while logged out: `loginctl enable-linger $USER` (needs admin once)")
    else:
        line = cron_line(hour, minute)
        plan.files["crontab"] = line
        if apply:
            cur = _read_crontab(plan)
            if cur is not None:
                kept = [ln for ln in cur.splitlines() if CRON_TAG not in ln]
                proc = subprocess.run(["crontab", "-"], input="\n".join([*kept, line]) + "\n", text=True,
                                      capture_output=True, check=False)
                if proc.returncode:
                    plan.errors.append(f"crontab - failed: {proc.stderr.strip()[:200]}")
        plan.commands.append(["crontab", "-"])
        plan.notes.append("cron does not catch up a run missed while the machine was off; if that happens often, "
                          "add an @reboot line running the same command with `daily --catch-up`")
    return plan


def remove(*, apply: bool = False) -> Plan:
    """Remove the daily job.

    Args:
        apply: Actually remove (otherwise a dry run).

    Returns:
        The :class:`Plan`.
    """
    plan = Plan()
    mech = _mechanism()
    if mech == "launchd":
        for label in (LABEL, CATCH_UP_LABEL):
            target = _agent_path(label)
            _run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], apply, plan, may_fail=True)
            plan.files[str(target)] = ""
            if apply and target.exists():
                target.unlink()
    elif mech == "systemd":
        # disable fails when the units are not installed (never installed, or removed already):
        # that is only an error when there was something to disable.
        unit_dir = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"
        installed = any((unit_dir / name).exists() for name in (f"{UNIT}.service", f"{UNIT}.timer"))
        disable = ["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"]
        proc = _run(disable, apply, plan, may_fail=True)
        if proc is not None and proc.returncode and installed:
            plan.errors.append(f"{' '.join(disable)} exited {proc.returncode}: "
                               f"{(proc.stderr or proc.stdout).strip()[:300]}")
        for name in (f"{UNIT}.service", f"{UNIT}.timer"):
            plan.files[str(unit_dir / name)] = ""
            if apply and (unit_dir / name).exists():
                (unit_dir / name).unlink()
        _run(["systemctl", "--user", "daemon-reload"], apply, plan, may_fail=True)   # forget the removed units
    else:
        plan.commands.append(["crontab", "-"])
        if apply:
            cur = _read_crontab(plan)
            if cur is not None and CRON_TAG in cur:   # no job: leave the crontab (or its absence) alone
                kept = [ln for ln in cur.splitlines() if CRON_TAG not in ln]
                proc = subprocess.run(["crontab", "-"], input="\n".join(kept) + "\n", text=True,
                                      capture_output=True, check=False)
                if proc.returncode:
                    plan.errors.append(f"crontab - failed: {proc.stderr.strip()[:200]}")
    return plan


def installed_time() -> tuple[int, int] | None:
    """Return the ``(hour, minute)`` the installed daily job runs at, or None when none is installed or readable.

    Reads the job this module writes: the launchd plist's ``StartCalendarInterval``, the systemd timer's
    ``OnCalendar=*-*-* HH:MM:SS``, or the tagged crontab line's minute and hour fields.

    Returns:
        The installed time, or None.
    """
    try:
        mech = _mechanism()
        if mech == "launchd":
            plist = _agent_path(LABEL)
            if not plist.is_file():
                return None
            when = plistlib.loads(plist.read_bytes()).get("StartCalendarInterval")
            if isinstance(when, dict) and isinstance(when.get("Hour"), int):
                return when["Hour"], int(when.get("Minute") or 0)
            return None
        if mech == "systemd":
            timer = Path.home() / ".config" / "systemd" / "user" / f"{UNIT}.timer"
            hit = re.search(r"^OnCalendar=\*-\*-\* (\d{1,2}):(\d{2})", timer.read_text(encoding="utf-8"), re.M) \
                if timer.is_file() else None
            return (int(hit[1]), int(hit[2])) if hit else None
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False).stdout
        line = next((ln for ln in cur.splitlines() if ln.rstrip().endswith(CRON_TAG)), "")
        hit = re.match(r"\s*(\d{1,2})\s+(\d{1,2})\s", line)
        return (int(hit[2]), int(hit[1])) if hit else None
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.SubprocessError):
        return None


def drift(cfg: dict | None) -> str:
    """Return a warning when the installed job's time differs from ``vulnscan.json``'s ``schedule``, else "".

    The config's time only takes effect through ``vulnscan schedule install``; an edit without a re-install (or a
    job installed with ``--hour``/``--minute``) leaves the two apart, and the run happens at the installed time.

    Args:
        cfg: Daily config (None or no ``schedule``: nothing to compare).

    Returns:
        One line, or "".
    """
    want = cfg.get("schedule") if isinstance(cfg, dict) else None
    have = installed_time()
    if not isinstance(want, dict) or have is None:
        return ""
    try:
        target = (int(want.get("hour", 7)), int(want.get("minute", 30)))
    except (TypeError, ValueError):
        return ""
    if have == target:
        return ""
    return (f"the installed daily job runs at {have[0]:02d}:{have[1]:02d} but vulnscan.json's schedule says "
            f"{target[0]:02d}:{target[1]:02d}: run `vulnscan schedule install --apply` (or set schedule to the "
            "installed time) so they agree")


def _printable(value: object, limit: int = 300) -> str:
    """Return ``value`` as one line of printable text, at most ``limit`` characters (state files are not trusted)."""
    return "".join(c if c.isprintable() else "?" for c in str(value))[:limit]


def refusal_lines(state: Path | None = None) -> list[str]:
    """Return ``schedule status``'s lines for the last refused or missed run, from the scheduled jobs' records.

    The install guard appends every refusal, and the staleness check a daily run that has not completed recently,
    to ``<state>/refusals.jsonl``; the staleness check keeps the current state in ``<state>/staleness.json``
    (``scripts/vulnscan-remediation/vulnscan-staleness.sh``). Both are written without importing agentteams, so
    they exist even while every scheduled run is refused.

    Args:
        state: The state directory; defaults to :func:`paths.state_dir`.

    Returns:
        ``last refusal: ...`` when ``refusals.jsonl`` holds a record and ``WARNING: no daily run completed ...``
        when ``staleness.json`` exists; an unreadable file is reported as unreadable, never raised.
    """
    state = state or paths.state_dir()
    out: list[str] = []
    try:
        with (state / "refusals.jsonl").open("rb") as f:
            f.seek(max(f.seek(0, os.SEEK_END) - 65536, 0))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except FileNotFoundError:
        tail = []
    except OSError as exc:
        out.append(f"last refusal: refusals.jsonl unreadable ({type(exc).__name__})")
        tail = []
    for line in reversed(tail):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            out.append(f"last refusal: {_printable(rec['at'], 40)} {_printable(rec['job'], 60)}: "
                       f"{_printable(rec.get('problem') or 'no daily run completed recently')} "
                       f"(notified: {_printable(rec.get('notified', '?'), 20)})")
        except (ValueError, TypeError, KeyError):
            out.append("last refusal: the last line of refusals.jsonl is unreadable")
        break
    if not (state / "staleness.json").exists():
        return out
    try:
        stale = json.loads((state / "staleness.json").read_text(encoding="utf-8"))
        out.append(f"WARNING: no daily run completed since {_printable(stale.get('last_run') or 'ever', 40)} "
                   f"(stale since {_printable(stale['stale_since'], 40)}, threshold "
                   f"{_printable(stale.get('threshold'), 10)}h; checked {_printable(stale.get('checked_at'), 40)})")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        out.append("WARNING: staleness.json exists but is unreadable: the scheduled runs may have stopped")
    return out


def status(cfg: dict | None = None) -> str:
    """Describe whether the job is installed and when it last ran.

    The staleness warning (:func:`daily.stale_warning`) is printed by the CLI before this text.

    Args:
        cfg: Daily config; when given, a schedule drift (:func:`drift`) is added as a warning line.

    Returns:
        Human-readable status, ending with the last refused or missed run (:func:`refusal_lines`).
    """
    mech = _mechanism()
    extra = ""
    if mech == "launchd":
        installed = _agent_path(LABEL).exists()
        extra = f"\ncatch-up job installed: {_agent_path(CATCH_UP_LABEL).exists()}"
    elif mech == "systemd":
        installed = subprocess.run(["systemctl", "--user", "is-enabled", f"{UNIT}.timer"],
                                   capture_output=True, text=True, check=False).returncode == 0
    else:
        cur = subprocess.run(["crontab", "-l"], capture_output=True, text=True, check=False).stdout
        installed = CRON_TAG in cur
    hb = paths.state_dir() / "heartbeat.json"
    last = hb.read_text(encoding="utf-8").strip() if hb.exists() else "(no run recorded)"
    warn = drift(cfg)
    return (f"mechanism: {mech}\ninstalled: {installed}{extra}\nconfig: {paths.config_file()}\nstate: {paths.state_dir()}"
            f"\nlast run: {last}" + (f"\nWARNING: {warn}" if warn else "")
            + "".join(f"\n{line}" for line in refusal_lines()))
