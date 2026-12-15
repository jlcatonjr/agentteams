"""_ide_launcher.py — Hardened two-tier active/last-used IDE resolver & workspace launcher.

Implements the ``SEC-IM-MULTI-IDE-2026-12-14`` Track B launcher invariants for
``agentteams.coord_dashboard``:

- Immutable allowlisted :data:`IDE_REGISTRY` (10 IDEs).
- Tier (a): most-recently-active running allowlisted IDE via OS window/app z-order
  skipping web browsers (clicking the dashboard makes the browser frontmost).
- Tier (b): atomic ``0600`` ``.last-ide.json`` MRU (``O_NOFOLLOW`` + ``fstat`` UID/mode/4 KiB
  cap + ``mkstemp``/``fchmod``/``fsync``/``os.replace``), read-only OS last-used metadata
  fallback (macOS ``mdls``), then first installed allowlisted IDE.
- Strict subprocess hygiene: ``shell=False`` everywhere, static AppleScript invoked via
  ``/usr/bin/osascript -e <SCRIPT> -- <proc> <repo> <parent>``, ``<=2s`` OS probe timeouts,
  control-character rejection on paths.

Stdlib only.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping

_LOG = logging.getLogger(__name__)

MRU_FILENAME = ".last-ide.json"
MAX_MRU_BYTES = 4096
PROBE_TIMEOUT_SECONDS = 2.0


@dataclass(frozen=True)
class IdeSpec:
    """Immutable descriptor for one allowlisted IDE in :data:`IDE_REGISTRY`."""

    slug: str
    display_name: str
    macos_app: str
    macos_process_names: tuple[str, ...]
    macos_bundle_ids: tuple[str, ...]
    cli_names: tuple[str, ...]
    linux_wm_classes: tuple[str, ...]
    windows_procs: tuple[str, ...]


_IDE_SPECS: tuple[IdeSpec, ...] = (
    IdeSpec(
        slug="antigravity",
        display_name="Antigravity",
        macos_app="Antigravity",
        macos_process_names=("Antigravity",),
        macos_bundle_ids=("com.google.antigravity", "com.antigravity.ide"),
        cli_names=("agy", "antigravity"),
        linux_wm_classes=("antigravity",),
        windows_procs=("Antigravity.exe",),
    ),
    IdeSpec(
        slug="vscode",
        display_name="VS Code",
        macos_app="Visual Studio Code",
        macos_process_names=("Code", "Electron", "Visual Studio Code"),
        macos_bundle_ids=("com.microsoft.VSCode", "com.microsoft.VSCodeInsiders"),
        cli_names=("code",),
        linux_wm_classes=("code", "code-oss"),
        windows_procs=("Code.exe",),
    ),
    IdeSpec(
        slug="android-studio",
        display_name="Android Studio",
        macos_app="Android Studio",
        macos_process_names=("studio", "Android Studio"),
        macos_bundle_ids=("com.google.android.studio",),
        cli_names=("studio",),
        linux_wm_classes=("jetbrains-studio", "android-studio"),
        windows_procs=("studio64.exe",),
    ),
    IdeSpec(
        slug="positron",
        display_name="Positron",
        macos_app="Positron",
        macos_process_names=("Positron",),
        macos_bundle_ids=("co.posit.positron",),
        cli_names=("positron",),
        linux_wm_classes=("positron",),
        windows_procs=("Positron.exe",),
    ),
    IdeSpec(
        slug="codex",
        display_name="Codex",
        macos_app="Codex",
        macos_process_names=("Codex",),
        macos_bundle_ids=("com.openai.codex",),
        cli_names=("codex",),
        linux_wm_classes=("codex",),
        windows_procs=("Codex.exe",),
    ),
    IdeSpec(
        slug="claude",
        display_name="Claude",
        macos_app="Claude",
        macos_process_names=("Claude",),
        macos_bundle_ids=("com.anthropic.claudefordesktop",),
        cli_names=("claude",),
        linux_wm_classes=("claude",),
        windows_procs=("Claude.exe",),
    ),
    IdeSpec(
        slug="goose",
        display_name="Goose",
        macos_app="Goose",
        macos_process_names=("Goose",),
        macos_bundle_ids=("com.electron.goose",),
        cli_names=("goose",),
        linux_wm_classes=("goose",),
        windows_procs=("Goose.exe",),
    ),
    IdeSpec(
        slug="grok",
        display_name="Grok",
        macos_app="Grok",
        macos_process_names=("Grok",),
        macos_bundle_ids=("ai.x.grok", "com.xai.grok"),
        cli_names=("grok",),
        linux_wm_classes=("grok",),
        windows_procs=("Grok.exe",),
    ),
    IdeSpec(
        slug="cursor",
        display_name="Cursor",
        macos_app="Cursor",
        macos_process_names=("Cursor",),
        macos_bundle_ids=("com.todesktop.230313mzl4w4u92",),
        cli_names=("cursor",),
        linux_wm_classes=("cursor",),
        windows_procs=("Cursor.exe",),
    ),
    IdeSpec(
        slug="zed",
        display_name="Zed",
        macos_app="Zed",
        macos_process_names=("Zed", "zed"),
        macos_bundle_ids=("dev.zed.Zed",),
        cli_names=("zed",),
        linux_wm_classes=("dev.zed.zed", "zed"),
        windows_procs=("Zed.exe",),
    ),
)

#: Immutable mapping of allowlisted IDE slug -> :class:`IdeSpec`.
IDE_REGISTRY: Mapping[str, IdeSpec] = MappingProxyType({spec.slug: spec for spec in _IDE_SPECS})

#: Ordered tuple of allowlisted IDE slugs.
IDE_SLUGS: tuple[str, ...] = tuple(spec.slug for spec in _IDE_SPECS)

#: Browser process/app names skipped during z-order active IDE detection.
BROWSER_NAMES: frozenset[str] = frozenset({
    "safari",
    "google chrome",
    "chrome",
    "firefox",
    "arc",
    "brave browser",
    "brave",
    "microsoft edge",
    "edge",
    "chromium",
    "opera",
    "vivaldi",
    "orion",
    "zen browser",
    "zen",
    "dia",
    "com.apple.safari",
    "com.google.chrome",
    "org.mozilla.firefox",
    "company.thebrowser.browser",
    "com.brave.browser",
    "com.microsoft.edgemac",
})

# Static AppleScript: zero string interpolation; all inputs arrive via `on run argv`.
# Argv: item 1 = procName, item 2 = repoName, item 3 = parentName.
_APPLESCRIPT_FOCUS_IDE = """
on titleMatchesSegment(t, seg)
  if t is missing value or seg is "" then return false
  if t is seg then return true
  set emDash to " \u2014 "
  if t ends with (emDash & seg) then return true
  if t contains (emDash & seg & emDash) then return true
  set hyDash to " - "
  if t ends with (hyDash & seg) then return true
  if t contains (hyDash & seg & hyDash) then return true
  if t contains ("/" & seg) then return true
  return false
end titleMatchesSegment

on titleMatchesWorkspace(t, repoName, parentName)
  if t is missing value then return false
  if parentName is not "" then
    set qualified to parentName & "/" & repoName
    if my titleMatchesSegment(t, qualified) then return 2
  end if
  if my titleMatchesSegment(t, repoName) then return 1
  return 0
end titleMatchesWorkspace

on run argv
  set procName to item 1 of argv
  set repoName to item 2 of argv
  set parentName to item 3 of argv
  tell application "System Events"
    if not (exists process procName) then return "not_running"
    tell process procName
      set bestScore to 0
      set bestWin to missing value
      repeat with w in windows
        try
          set s to my titleMatchesWorkspace(name of w, repoName, parentName)
          if s > bestScore then
            set bestScore to s
            set bestWin to w
          end if
        end try
      end repeat
      if bestWin is not missing value then
        perform action "AXRaise" of bestWin
        set frontmost to true
        return "focused:" & procName
      end if
      try
        set winMenu to menu "Window" of menu bar item "Window" of menu bar 1
        set bestMenuScore to 0
        set bestItem to missing value
        repeat with mi in menu items of winMenu
          try
            set s to my titleMatchesWorkspace(name of mi, repoName, parentName)
            if s > bestMenuScore then
              set bestMenuScore to s
              set bestItem to mi
            end if
          end try
        end repeat
        if bestItem is not missing value then
          click bestItem
          set frontmost to true
          return "space_switched:" & procName
        end if
      end try
    end tell
  end tell
  return "not_found"
end run
""".strip()


def validate_ide_override(ide: str | None) -> str | None:
    """Validate an optional IDE override slug against :data:`IDE_REGISTRY`.

    Returns ``None`` for ``None``, empty string, or ``"auto"``.
    Raises ``ValueError`` for any unknown slug.
    """
    if ide is None:
        return None
    if not isinstance(ide, str):
        raise ValueError("ide must be a string or null")
    cleaned = ide.strip().lower()
    if not cleaned or cleaned == "auto":
        return None
    if cleaned not in IDE_REGISTRY:
        raise ValueError(f"unsupported IDE {ide!r}; allowed: {', '.join(IDE_SLUGS)}")
    return cleaned


def validate_repo_path_chars(path_str: str) -> str:
    """Reject control characters (``\\x00``, ``\\n``, ``\\r``) in a path argument."""
    if not isinstance(path_str, str) or not path_str:
        raise ValueError("repo_path must be a non-empty string")
    if any(ch in path_str for ch in ("\x00", "\n", "\r")):
        raise ValueError("repo_path contains forbidden control characters")
    return path_str


def _match_token_to_ide(token: str) -> str | None:
    """Match a process name, bundle ID, or WM_CLASS token to an allowlisted IDE slug."""
    low = token.strip().strip('"').strip("'").lower()
    if not low or low in BROWSER_NAMES:
        return None
    for spec in _IDE_SPECS:
        if low == spec.slug:
            return spec.slug
        if low == spec.macos_app.lower():
            return spec.slug
        if any(low == b.lower() for b in spec.macos_bundle_ids):
            return spec.slug
        if any(low == p.lower() for p in spec.macos_process_names if p.lower() != "electron"):
            return spec.slug
        if any(low == c.lower() for c in spec.linux_wm_classes):
            return spec.slug
        if any(low == w.lower() or low == w.lower().removesuffix(".exe") for w in spec.windows_procs):
            return spec.slug
    return None


# ---------------------------------------------------------------------------
# Hardened MRU state file (~/.agentteams/bus/.last-ide.json)
# ---------------------------------------------------------------------------

def read_last_ide(bus_dir: Path) -> str | None:
    """Read and validate ``<bus_dir>/.last-ide.json`` safely.

    Uses ``O_RDONLY | O_NOFOLLOW``, ``fstat`` verifying regular file, owner UID,
    and size ``<= 4096`` bytes, and strict JSON + :data:`IDE_REGISTRY` allowlist check.
    """
    mru_path = bus_dir / MRU_FILENAME
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(mru_path), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None
        if hasattr(os, "getuid") and st.st_uid != os.getuid():
            return None
        if st.st_size <= 0 or st.st_size > MAX_MRU_BYTES:
            return None
        raw = os.read(fd, MAX_MRU_BYTES + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(raw) > MAX_MRU_BYTES:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    ide = data.get("ide")
    if not isinstance(ide, str) or ide not in IDE_REGISTRY:
        return None
    return ide


def write_last_ide(bus_dir: Path, ide_slug: str) -> Path:
    """Atomically persist ``{"ide": ide_slug, "updated_at": ...}`` with mode ``0600``."""
    if ide_slug not in IDE_REGISTRY:
        raise ValueError(f"refusing to persist non-allowlisted IDE {ide_slug!r}")
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlink bus_dir: {bus_dir}")
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    mru_path = bus_dir / MRU_FILENAME
    if mru_path.is_symlink():
        raise ValueError(f"refusing symlink MRU file: {mru_path}")

    payload = (
        json.dumps(
            {
                "ide": ide_slug,
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(dir=str(bus_dir), prefix=".last-ide.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        os.write(fd, payload)
        os.fsync(fd)
        os.close(fd)
        fd = -1
        os.replace(tmp_path, mru_path)
    except OSError:
        if fd >= 0:
            os.close(fd)
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError as exc:
            _LOG.debug("failed to clean up temp MRU file %s: %s", tmp_path, exc)
        raise
    return mru_path


# ---------------------------------------------------------------------------
# Tier (a) — OS window/app z-order active IDE detection (skipping browsers)
# ---------------------------------------------------------------------------

def _run_probe(argv: list[str], *, timeout: float = PROBE_TIMEOUT_SECONDS) -> str:
    """Run a read-only OS probe with ``shell=False`` and bounded timeout."""
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.debug("probe %s skipped: %s", argv[0], exc)
        return ""
    return proc.stdout if proc.returncode == 0 else ""


_LSAPPINFO_VISIBLE_RE = re.compile(r'ASN:0x[0-9a-fA-F]+-0x[0-9a-fA-F]+-"([^"]+)"')


def _parse_lsappinfo_visible_process_list(output: str) -> list[str]:
    """Parse ``lsappinfo visibleProcessList`` into front-to-back activation z-order tokens."""
    tokens: list[str] = []
    for raw in _LSAPPINFO_VISIBLE_RE.findall(output):
        cleaned = raw.strip()
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _parse_lsappinfo_order(output: str) -> list[str]:
    """Parse ``lsappinfo list`` output into ordered app tokens (fallback when visibleProcessList is empty)."""
    tokens: list[str] = []
    for line in output.splitlines():
        s = line.strip()
        # Lines like: 1) "Google Chrome" ASN:0x0-...
        if ") " in s and '"' in s:
            first_q = s.find('"')
            second_q = s.find('"', first_q + 1)
            if first_q != -1 and second_q > first_q:
                tokens.append(s[first_q + 1 : second_q])
        elif s.startswith("bundleID="):
            val = s.split("=", 1)[1].strip().strip('"')
            if val and val != "[NULL]":
                tokens.append(val)
    return tokens


def _first_non_browser_ide(tokens: list[str]) -> str | None:
    """Return the first allowlisted IDE in *tokens*, skipping browsers.

    Normalizes ``_`` to spaces so ``lsappinfo visibleProcessList`` names like
    ``"Google_Chrome"`` and ``"Visual_Studio_Code"`` match ``BROWSER_NAMES``
    and ``_match_token_to_ide()``.
    """
    for tok in tokens:
        raw = tok.strip()
        norm = raw.replace("_", " ").strip()
        if raw.lower() in BROWSER_NAMES or norm.lower() in BROWSER_NAMES:
            continue
        matched = _match_token_to_ide(raw)
        if matched is None and norm != raw:
            matched = _match_token_to_ide(norm)
        if matched is not None:
            return matched
    return None


def detect_active_ide_macos(
    run_probe: Callable[[list[str]], str] = _run_probe,
) -> str | None:
    """Return the frontmost running allowlisted IDE on macOS, skipping browsers.

    Uses ``lsappinfo visibleProcessList`` first (true front-to-back activation
    z-order), falling back to ``lsappinfo list`` only if ``visibleProcessList``
    returns no parseable entries.
    """
    vis_out = run_probe(["/usr/bin/lsappinfo", "visibleProcessList"])
    vis_tokens = _parse_lsappinfo_visible_process_list(vis_out)
    if vis_tokens:
        return _first_non_browser_ide(vis_tokens)
    list_out = run_probe(["/usr/bin/lsappinfo", "list"])
    return _first_non_browser_ide(_parse_lsappinfo_order(list_out))


def detect_active_ide_linux(
    run_probe: Callable[[list[str]], str] = _run_probe,
) -> str | None:
    """Return the top running allowlisted IDE on Linux via EWMH stacking or pgrep."""
    stacking = run_probe(["/usr/bin/xprop", "-root", "_NET_CLIENT_LIST_STACKING"])
    if "#" in stacking:
        win_ids = [w.strip().rstrip(",") for w in stacking.split("#", 1)[1].split() if w.strip()]
        # _NET_CLIENT_LIST_STACKING is bottom-to-top; iterate top-to-bottom.
        for wid in reversed(win_ids):
            cls_out = run_probe(["/usr/bin/xprop", "-id", wid, "WM_CLASS"])
            if "=" in cls_out:
                for part in cls_out.split("=", 1)[1].split(","):
                    tok = part.strip().strip('"')
                    if tok.lower() in BROWSER_NAMES:
                        break
                    matched = _match_token_to_ide(tok)
                    if matched is not None:
                        return matched
    wm_out = run_probe(["wmctrl", "-lx"])
    for line in reversed(wm_out.splitlines()):
        parts = line.split()
        if len(parts) >= 3:
            wm_cls = parts[2].split(".")[-1]
            if wm_cls.lower() in BROWSER_NAMES:
                continue
            matched = _match_token_to_ide(wm_cls)
            if matched is not None:
                return matched
    return None


def detect_active_ide_windows(
    run_probe: Callable[[list[str]], str] = _run_probe,
) -> str | None:
    """Return the top running allowlisted IDE on Windows via PowerShell EnumWindows."""
    ps_script = (
        "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; "
        "public class W { [DllImport(\"user32.dll\")] public static extern bool EnumWindows(System.Func<IntPtr,IntPtr,bool> cb, IntPtr l); "
        "[DllImport(\"user32.dll\")] public static extern bool IsWindowVisible(IntPtr h); "
        "[DllImport(\"user32.dll\")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p); }'; "
        "$out = New-Object System.Collections.Generic.List[string]; "
        "[W]::EnumWindows({ param($h,$l) if ([W]::IsWindowVisible($h)) { [uint32]$p=0; [void][W]::GetWindowThreadProcessId($h,[ref]$p); "
        "$pr=Get-Process -Id $p -ErrorAction SilentlyContinue; if ($pr) { $out.Add($pr.ProcessName) } }; return $true }, [IntPtr]::Zero) | Out-Null; "
        "$out -join \"`n\""
    )
    out = run_probe(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script])
    for line in out.splitlines():
        tok = line.strip()
        if tok.lower() in BROWSER_NAMES:
            continue
        matched = _match_token_to_ide(tok)
        if matched is not None:
            return matched
    return None


def detect_active_ide(
    *,
    platform_name: str | None = None,
    run_probe: Callable[[list[str]], str] = _run_probe,
) -> str | None:
    """Tier (a): detect the most-recently-active running allowlisted IDE."""
    plat = platform_name or sys.platform
    if plat == "darwin":
        return detect_active_ide_macos(run_probe=run_probe)
    if plat.startswith("linux"):
        return detect_active_ide_linux(run_probe=run_probe)
    if plat in ("win32", "cygwin"):
        return detect_active_ide_windows(run_probe=run_probe)
    return None


# ---------------------------------------------------------------------------
# Tier (b) — OS last-used metadata & installed IDE fallback
# ---------------------------------------------------------------------------

def _macos_app_bundle_path(spec: IdeSpec) -> Path | None:
    for base in (Path("/Applications"), Path.home() / "Applications"):
        candidate = base / f"{spec.macos_app}.app"
        if candidate.is_dir():
            return candidate
    return None


def detect_last_used_ide_macos(
    run_probe: Callable[[list[str]], str] = _run_probe,
    app_locator: Callable[[IdeSpec], Path | None] = _macos_app_bundle_path,
) -> str | None:
    """Read-only macOS ``mdls -name kMDItemLastUsedDate`` fallback."""
    best_ts = ""
    best_slug: str | None = None
    for spec in _IDE_SPECS:
        app_path = app_locator(spec)
        if app_path is None:
            continue
        raw = run_probe(["/usr/bin/mdls", "-name", "kMDItemLastUsedDate", "-raw", str(app_path)]).strip()
        if not raw or raw == "(null)":
            continue
        if raw > best_ts:
            best_ts = raw
            best_slug = spec.slug
    return best_slug


def detect_first_installed_ide(
    *,
    platform_name: str | None = None,
    app_locator: Callable[[IdeSpec], Path | None] = _macos_app_bundle_path,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Return the first installed allowlisted IDE in registry order."""
    plat = platform_name or sys.platform
    for spec in _IDE_SPECS:
        if plat == "darwin" and app_locator(spec) is not None:
            return spec.slug
        for cli in spec.cli_names:
            if which_fn(cli):
                return spec.slug
    return None


def resolve_target_ide(
    bus_dir: Path,
    *,
    ide_override: str | None = None,
    platform_name: str | None = None,
    active_detector: Callable[[], str | None] | None = None,
    os_last_used_detector: Callable[[], str | None] | None = None,
    installed_detector: Callable[[], str | None] | None = None,
) -> tuple[str | None, str]:
    """Resolve ``(ide_slug, source)`` using the two-tier algorithm.

    Returns ``(slug, source)`` where ``source`` is one of ``"override"``,
    ``"active_zorder"``, ``"mru_file"``, ``"os_last_used"``, ``"installed_fallback"``,
    or ``"none"``.
    """
    override = validate_ide_override(ide_override)
    if override is not None:
        return override, "override"

    plat = platform_name or sys.platform
    active = active_detector() if active_detector is not None else detect_active_ide(platform_name=plat)
    if active in IDE_REGISTRY:
        return active, "active_zorder"

    mru = read_last_ide(bus_dir)
    if mru in IDE_REGISTRY:
        return mru, "mru_file"

    if os_last_used_detector is not None:
        os_last = os_last_used_detector()
    elif plat == "darwin":
        os_last = detect_last_used_ide_macos()
    else:
        os_last = None
    if os_last in IDE_REGISTRY:
        return os_last, "os_last_used"

    installed = (
        installed_detector()
        if installed_detector is not None
        else detect_first_installed_ide(platform_name=plat)
    )
    if installed in IDE_REGISTRY:
        return installed, "installed_fallback"

    return None, "none"


# ---------------------------------------------------------------------------
# Focus existing window or launch workspace in resolved IDE
# ---------------------------------------------------------------------------

def focus_or_open_workspace(
    repo_path: Path,
    *,
    bus_dir: Path,
    ide_override: str | None = None,
    platform_name: str | None = None,
    active_detector: Callable[[], str | None] | None = None,
    os_last_used_detector: Callable[[], str | None] | None = None,
    installed_detector: Callable[[], str | None] | None = None,
) -> dict[str, Any]:
    """Focus an existing window for *repo_path* or open it in the resolved IDE."""
    canonical_str = validate_repo_path_chars(os.path.realpath(str(repo_path)))
    canonical_path = Path(canonical_str)
    repo_name = validate_repo_path_chars(canonical_path.name)
    parent_name = canonical_path.parent.name if canonical_path.parent != canonical_path else ""
    if parent_name:
        validate_repo_path_chars(parent_name)

    plat = platform_name or sys.platform
    target_ide, source = resolve_target_ide(
        bus_dir,
        ide_override=ide_override,
        platform_name=plat,
        active_detector=active_detector,
        os_last_used_detector=os_last_used_detector,
        installed_detector=installed_detector,
    )
    if target_ide is None:
        return {
            "ok": False,
            "action": "no_ide_available",
            "ide": None,
            "source": source,
            "workspace": canonical_str,
        }

    spec = IDE_REGISTRY[target_ide]

    # 1. On macOS, try to focus an existing window of the resolved IDE via static AppleScript.
    if plat == "darwin":
        for proc_name in spec.macos_process_names:
            try:
                res = subprocess.run(
                    [
                        "/usr/bin/osascript",
                        "-e",
                        _APPLESCRIPT_FOCUS_IDE,
                        "--",
                        proc_name,
                        repo_name,
                        parent_name,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=PROBE_TIMEOUT_SECONDS,
                    check=False,
                    shell=False,
                )
                out = res.stdout.strip()
                if res.returncode == 0 and (out.startswith("focused:") or out.startswith("space_switched:")):
                    write_last_ide(bus_dir, target_ide)
                    return {
                        "ok": True,
                        "action": out,
                        "ide": target_ide,
                        "source": source,
                        "workspace": canonical_str,
                    }
            except (OSError, subprocess.SubprocessError) as exc:
                _LOG.debug("osascript focus skipped for %s/%s: %s", target_ide, proc_name, exc)

        # 2. Not open in a window: launch via `/usr/bin/open -a <allowlisted_app> <canonical_path>`.
        try:
            res = subprocess.run(
                ["/usr/bin/open", "-a", spec.macos_app, canonical_str],
                capture_output=True,
                text=True,
                timeout=PROBE_TIMEOUT_SECONDS,
                check=False,
                shell=False,
            )
            if res.returncode == 0:
                write_last_ide(bus_dir, target_ide)
                return {
                    "ok": True,
                    "action": f"opened_app:{spec.macos_app}",
                    "ide": target_ide,
                    "source": source,
                    "workspace": canonical_str,
                }
        except (OSError, subprocess.SubprocessError) as exc:
            _LOG.debug("open -a %s failed: %s", spec.macos_app, exc)

    # 3. Cross-platform allowlisted CLI fallback (`shell=False`).
    for cli_name in spec.cli_names:
        cli_bin = shutil.which(cli_name)
        if cli_bin:
            subprocess.Popen(
                [cli_bin, canonical_str],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            write_last_ide(bus_dir, target_ide)
            return {
                "ok": True,
                "action": f"opened_cli:{cli_name}",
                "ide": target_ide,
                "source": source,
                "workspace": canonical_str,
            }

    return {
        "ok": False,
        "action": "not_found",
        "ide": target_ide,
        "source": source,
        "workspace": canonical_str,
    }


__all__ = [
    "BROWSER_NAMES",
    "IDE_REGISTRY",
    "IDE_SLUGS",
    "IdeSpec",
    "MAX_MRU_BYTES",
    "MRU_FILENAME",
    "PROBE_TIMEOUT_SECONDS",
    "detect_active_ide",
    "detect_active_ide_linux",
    "detect_active_ide_macos",
    "detect_active_ide_windows",
    "detect_first_installed_ide",
    "detect_last_used_ide_macos",
    "focus_or_open_workspace",
    "read_last_ide",
    "resolve_target_ide",
    "validate_ide_override",
    "validate_repo_path_chars",
    "write_last_ide",
]
