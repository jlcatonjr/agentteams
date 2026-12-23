"""all_surfaces_switch.py — CLI flag, multi-surface --update dispatch, and drift checks.

Addresses fleet-wide multi-surface version drift (handoff
``2026-W51-agentteams-checkout-off-main-and-surface-drift``):

- ``--all-surfaces``: detects every installed agent
  surface directory under ``--project`` (or ``existing_project_path`` from
  ``--description``, else CWD) via the CH-05 framework registry and runs
  ``--update`` across all of them in a single invocation under the same
  ``agentteams`` version/commit.
- Post-update single-surface drift advisory: when a single-surface ``--update``
  completes in a repository that has *other* installed surfaces (especially when
  their ``references/build-log.json`` ``agentteams_version`` differs), prints a
  clear warning pointing to ``--all-surfaces --update --merge``.
- ``--doctor`` section (:func:`surface_version_drift_lines`): reports cross-surface
  ``agentteams_version`` drift across all installed ``references/build-log.json``
  files.

Kept in its own module so ``cli/parser.py``, ``cli/app.py``, and ``doctor.py``
stay within their CH-07 line ceilings.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Callable

from agentteams.frameworks.registry import FRAMEWORK_IDS, agents_dir_for

_BUILD_LOG_REL = Path("references") / "build-log.json"


def add_all_surfaces_arguments(parser: argparse.ArgumentParser) -> None:
    """Register ``--all-surfaces`` on the main CLI parser.

    Args:
        parser: The main CLI argument parser to extend in place.

    Returns:
        None.

    Raises:
        TypeError: If *parser* is not an :class:`argparse.ArgumentParser`.
    """
    if not isinstance(parser, argparse.ArgumentParser):
        raise TypeError(
            f"parser must be an argparse.ArgumentParser, got {type(parser).__name__}"
        )
    parser.add_argument(
        "--all-surfaces",
        action="store_true",
        dest="all_surfaces",
        default=False,
        help=(
            "With --update: detect every installed agent surface directory under "
            "--project (or CWD) and update all of them in a single run under the "
            "same agentteams version/commit. Cannot be combined with --output."
        ),
    )


def _validate_project_root(project_root: Path) -> Path:
    """Validate that *project_root* is a :class:`Path` pointing to an existing directory."""
    if not isinstance(project_root, Path):
        raise TypeError(
            f"project_root must be a pathlib.Path, got {type(project_root).__name__}"
        )
    if not project_root.exists():
        raise FileNotFoundError(f"project_root does not exist: {project_root}")
    if not project_root.is_dir():
        raise NotADirectoryError(f"project_root is not a directory: {project_root}")
    return project_root.resolve()


def _rel_pos(path: Path, root: Path) -> str:
    """Return *path*'s POSIX path relative to *root* (both resolved)."""
    return path.resolve().relative_to(root.resolve()).as_posix()


def _read_build_log(agents_dir: Path) -> tuple[dict | None, str | None]:
    """Read ``references/build-log.json`` under *agents_dir* if it is a regular JSON object."""
    log_path = agents_dir / _BUILD_LOG_REL
    if log_path.is_symlink():
        msg = f"symlinked build-log.json ignored at {log_path}"
        print(f"  !  Warning: {msg}", file=sys.stderr)
        return None, msg
    if not log_path.is_file():
        return None, None
    try:
        data = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        msg = f"unreadable/corrupt build-log.json at {log_path} ({type(exc).__name__}: {exc})"
        print(f"  !  Warning: {msg}", file=sys.stderr)
        return None, msg
    if not isinstance(data, dict):
        msg = f"build-log.json at {log_path} is not a JSON object (got {type(data).__name__})"
        print(f"  !  Warning: {msg}", file=sys.stderr)
        return None, msg
    return data, None


def _is_populated_surface_dir(agents_dir: Path) -> bool:
    """Return True when *agents_dir* holds a build-log or direct regular agent files.

    Distinguishes an actual ``agents-md`` surface at ``.agents/`` from a parent
    container that only holds ``.agents/agents/`` (Antigravity) or ``.agents/skills/``.
    """
    log_path = agents_dir / _BUILD_LOG_REL
    if log_path.is_file() and not log_path.is_symlink():
        return True
    try:
        for entry in agents_dir.iterdir():
            if entry.name.startswith("."):
                continue
            if entry.is_file() and not entry.is_symlink():
                return True
    except OSError as exc:
        print(
            f"  !  Warning: could not inspect surface directory {agents_dir} "
            f"({type(exc).__name__}: {exc})",
            file=sys.stderr,
        )
        return False
    return False


def _safe_resolve_under(candidate: Path, root: Path) -> Path | None:
    """Resolve *candidate* and return it only if it sits inside *root*."""
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        print(f"  !  Skipping unreadable surface path {candidate}: {exc}", file=sys.stderr)
        return None
    return resolved if resolved.is_relative_to(root) else None


def _discover_surfaces(
    root: Path,
    *,
    require_populated: bool,
    skip_symlinks: bool,
    keep_ambiguous: bool,
) -> list[tuple[str, Path]]:
    """Group registered framework dirs under *root* and disambiguate shared dirs via ``build-log.json``."""
    by_dir: dict[Path, list[str]] = {}
    for fw in FRAMEWORK_IDS:
        candidate = agents_dir_for(fw, root)
        if skip_symlinks and candidate.is_symlink():
            continue
        if not candidate.is_dir():
            continue
        resolved = _safe_resolve_under(candidate, root)
        if resolved is None:
            continue
        if require_populated and not _is_populated_surface_dir(resolved):
            continue
        key = resolved if skip_symlinks else candidate
        by_dir.setdefault(key, []).append(fw)

    surfaces: list[tuple[str, Path]] = []
    for agents_dir, fws in by_dir.items():
        if len(fws) > 1:
            log, _ = _read_build_log(agents_dir)
            logged = log.get("framework") if isinstance(log, dict) else None
            chosen = (
                [logged]
                if isinstance(logged, str) and logged in fws
                else (fws if keep_ambiguous else [fws[0]])
            )
            surfaces.extend((fw, agents_dir) for fw in chosen)
        else:
            surfaces.append((fws[0], agents_dir))
    return surfaces


def detect_installed_surfaces(project_root: Path) -> list[tuple[str, Path]]:
    """Detect every installed agent surface under *project_root* using the CH-05 registry.

    Symlinked directories and paths resolving outside *project_root* are skipped.
    When multiple frameworks share a physical directory (e.g. ``copilot-vscode``
    and ``copilot-cli`` at ``.github/agents``), ``references/build-log.json``'s
    ``framework`` field disambiguates; otherwise the first registered framework
    wins so the same directory is never rendered twice.

    Args:
        project_root: Repository or workspace root directory.

    Returns:
        Ordered list of ``(framework_id, agents_dir)`` pairs.

    Raises:
        TypeError: If *project_root* is not a :class:`pathlib.Path`.
        FileNotFoundError: If *project_root* does not exist.
        NotADirectoryError: If *project_root* is not a directory.
    """
    root = _validate_project_root(project_root)
    return _discover_surfaces(
        root,
        require_populated=True,
        skip_symlinks=True,
        keep_ambiguous=False,
    )


def _surface_versions(
    root: Path,
) -> list[tuple[str, Path, str | None, str | None]]:
    """Return ``(framework, agents_dir, version_or_None, log_error_or_None)`` per installed surface."""
    rows: list[tuple[str, Path, str | None, str | None]] = []
    for fw, agents_dir in detect_installed_surfaces(root):
        log, err = _read_build_log(agents_dir)
        ver = log.get("agentteams_version") if isinstance(log, dict) else None
        ver_str = str(ver).strip() if isinstance(ver, str) and ver.strip() else None
        rows.append((fw, agents_dir, ver_str, err))
    return rows


def surface_version_drift_lines(project_root: Path) -> tuple[list[str], int]:
    """``--doctor`` section: report ``agentteams_version`` drift across installed surfaces.

    Escalates multi-surface version drift (2+ installed surfaces with divergent
    or missing/unreadable ``agentteams_version``) to ``FAIL`` (returns ``1`` failure)
    so ``--doctor`` enforces atomic ``--all-surfaces`` alignment.

    Args:
        project_root: Repository or workspace root directory.

    Returns:
        ``(lines, fail_count)`` matching ``agentteams.doctor`` section conventions.

    Raises:
        TypeError: If *project_root* is not a :class:`pathlib.Path`.
        FileNotFoundError: If *project_root* does not exist.
        NotADirectoryError: If *project_root* is not a directory.
    """
    root = _validate_project_root(project_root)
    rows = _surface_versions(root)
    lines: list[str] = []
    for fw, d, _, err in rows:
        if err is not None:
            lines.append(f"  !  WARN {fw} ({_rel_pos(d, root)}): {err}")
    if len(rows) >= 2:
        known_versions = {ver for _, _, ver, _ in rows if ver is not None}
        has_missing = any(ver is None for _, _, ver, _ in rows)
        if len(known_versions) > 1 or (len(known_versions) >= 1 and has_missing):
            summary = ", ".join(
                f"{fw} ({_rel_pos(d, root)}: {ver or 'unknown'})"
                for fw, d, ver, _ in rows
            )
            lines.extend([
                f"  ✗  FAIL Surface version drift detected across {len(rows)} installed surfaces: {summary}",
                "  ℹ  Re-align all surfaces together: "
                "agentteams --description <brief> --project <dir> --all-surfaces --update --merge",
            ])
            return lines, 1
        if has_missing:
            summary = ", ".join(
                f"{fw} ({_rel_pos(d, root)}: {ver or 'unknown'})"
                for fw, d, ver, _ in rows
            )
            lines.extend([
                f"  !  WARN Surface version drift detected across {len(rows)} installed surfaces: {summary}",
                "  ℹ  Re-align all surfaces together: "
                "agentteams --description <brief> --project <dir> --all-surfaces --update --merge",
            ])
    return lines, 0


def single_surface_drift_warning(
    project_root: Path,
    active_framework: str,
    active_output_dir: Path | None = None,
) -> list[str]:
    """Build advisory warning lines when a single-surface ``--update`` leaves peer surfaces behind.

    Args:
        project_root: Repository or workspace root directory.
        active_framework: Framework id updated in the current invocation.
        active_output_dir: Optional resolved output directory of the current run.

    Returns:
        Warning lines to print (empty when no other surfaces exist).

    Raises:
        TypeError: If *project_root* is not a :class:`pathlib.Path`,
            *active_framework* is not a :class:`str`, or *active_output_dir*
            is neither ``None`` nor a :class:`pathlib.Path`.
        FileNotFoundError: If *project_root* does not exist.
        NotADirectoryError: If *project_root* is not a directory.
    """
    root = _validate_project_root(project_root)
    if not isinstance(active_framework, str):
        raise TypeError(
            f"active_framework must be a str, got {type(active_framework).__name__}"
        )
    if active_output_dir is not None and not isinstance(active_output_dir, Path):
        raise TypeError(
            "active_output_dir must be a pathlib.Path or None, "
            f"got {type(active_output_dir).__name__}"
        )
    rows = _surface_versions(root)
    if len(rows) < 2:
        return []
    active_resolved = active_output_dir.resolve() if active_output_dir else None
    active_ver: str | None = None
    peers: list[tuple[str, str, str | None]] = []
    for fw, agents_dir, ver, _ in rows:
        rel = _rel_pos(agents_dir, root)
        is_active = fw == active_framework or (
            active_resolved is not None and agents_dir.resolve() == active_resolved
        )
        if is_active:
            active_ver = ver
        else:
            peers.append((fw, rel, ver))
    if not peers:
        return []

    drifted = [
        (fw, rel, ver)
        for fw, rel, ver in peers
        if active_ver is None or ver != active_ver
    ]
    if drifted:
        detail = ", ".join(f"{fw} ({rel}: {ver or 'unknown'})" for fw, rel, ver in drifted)
        return [
            f"\n  [warn] Single-surface update ({active_framework}: {active_ver or 'unknown'}) "
            f"left {len(drifted)} other surface(s) at a different version: {detail}",
            "         To update every installed surface together, re-run with --all-surfaces --update --merge.",
        ]
    peer_names = ", ".join(f"{fw} ({rel})" for fw, rel, _ in peers)
    return [
        f"\n  [note] Updated only {active_framework}; {len(peers)} other surface(s) present ({peer_names}). "
        "Pass --all-surfaces to update all installed surfaces together.",
    ]


def _description_project_path(description_arg: object) -> Path | None:
    """Return resolved ``existing_project_path`` from *description_arg* if readable."""
    if not isinstance(description_arg, (str, Path)) or not str(description_arg).strip():
        return None
    desc_path = Path(description_arg)
    if desc_path.is_symlink() or not desc_path.is_file():
        return None
    if desc_path.suffix == ".json":
        try:
            data = json.loads(desc_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(
                f"  !  Warning: could not read description {desc_path} "
                f"({type(exc).__name__}: {exc}); falling back to current directory.",
                file=sys.stderr,
            )
            return None
    else:
        from agentteams import ingest

        try:
            data = ingest.load(desc_path, scan_project=False)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            print(
                f"  !  Warning: could not read description {desc_path} "
                f"({type(exc).__name__}: {exc}); falling back to current directory.",
                file=sys.stderr,
            )
            return None
    raw = data.get("existing_project_path") if isinstance(data, dict) else None
    if isinstance(raw, str) and raw.strip():
        return Path(raw.strip()).resolve()
    return None


def _resolve_project_root(args: argparse.Namespace) -> Path:
    """Resolve the project root from ``args.project``, ``args.description``, or CWD."""
    raw_project = getattr(args, "project", None)
    if raw_project is not None:
        if not isinstance(raw_project, (str, Path)):
            raise TypeError(
                "args.project must be a str, pathlib.Path, or None, "
                f"got {type(raw_project).__name__}"
            )
        if str(raw_project).strip():
            return Path(raw_project).resolve()
    from_desc = _description_project_path(getattr(args, "description", None))
    if from_desc is not None:
        return from_desc
    return Path(".").resolve()


def emit_single_surface_drift_warning(args: argparse.Namespace) -> None:
    """Print the single-surface drift advisory after a single-surface ``--update`` run.

    Args:
        args: Parsed CLI namespace.

    Returns:
        None.

    Raises:
        TypeError: If *args* is not an :class:`argparse.Namespace`, or
            ``args.project`` is not a ``str``, ``Path``, or ``None``.
    """
    if not isinstance(args, argparse.Namespace):
        raise TypeError(
            f"args must be an argparse.Namespace, got {type(args).__name__}"
        )
    if not getattr(args, "update", False):
        return
    if getattr(args, "all_surfaces", False) or getattr(args, "json", False):
        return
    project_root = _resolve_project_root(args)
    active_fw = str(getattr(args, "framework", "copilot-vscode"))
    active_out = Path(args.output).resolve() if getattr(args, "output", None) else None
    try:
        lines = single_surface_drift_warning(project_root, active_fw, active_out)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"  !  Warning: skipping drift check ({exc})", file=sys.stderr)
        return
    if lines:
        print("\n".join(lines), file=sys.stderr)


def run_all_surfaces(
    args: argparse.Namespace,
    strict_manual_placeholders: bool,
    *,
    migrate_exemption: bool,
    runner: Callable[..., int],
) -> int:
    """Run ``--update`` across every installed surface detected under ``--project``.

    Args:
        args: Parsed CLI namespace with ``all_surfaces=True``.
        strict_manual_placeholders: Passed through to *runner*.
        migrate_exemption: Passed through to *runner*.
        runner: Callable matching ``agentteams.cli.generate.run_generate``.

    Returns:
        0 when every detected surface succeeds; non-zero on validation error,
        missing project directory, empty detection, or any per-surface failure.

    Raises:
        TypeError: If *args* is not an :class:`argparse.Namespace`,
            *strict_manual_placeholders* or *migrate_exemption* is not a
            :class:`bool`, *runner* is not callable, or ``args.project`` is not
            a ``str``, ``Path``, or ``None``.
    """
    if not isinstance(args, argparse.Namespace):
        raise TypeError(
            f"args must be an argparse.Namespace, got {type(args).__name__}"
        )
    if not isinstance(strict_manual_placeholders, bool):
        raise TypeError(
            "strict_manual_placeholders must be a bool, "
            f"got {type(strict_manual_placeholders).__name__}"
        )
    if not isinstance(migrate_exemption, bool):
        raise TypeError(
            f"migrate_exemption must be a bool, got {type(migrate_exemption).__name__}"
        )
    if not callable(runner):
        raise TypeError(f"runner must be callable, got {type(runner).__name__}")

    if not getattr(args, "update", False):
        print(
            "Error: --all-surfaces requires --update (e.g. --all-surfaces --update --merge).",
            file=sys.stderr,
        )
        return 2
    if getattr(args, "output", None):
        print(
            "Error: --all-surfaces cannot be combined with --output; "
            "each detected surface uses its canonical directory.",
            file=sys.stderr,
        )
        return 2

    try:
        project_root = _validate_project_root(_resolve_project_root(args))
        surfaces = detect_installed_surfaces(project_root)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if not surfaces:
        print(
            f"Error: --all-surfaces found no installed agent surfaces under {project_root}.",
            file=sys.stderr,
        )
        return 1

    print(
        f"Multi-surface update: {len(surfaces)} surface(s) detected under {project_root}: "
        + ", ".join(fw for fw, _ in surfaces)
    )
    results: list[tuple[str, Path, int]] = []
    for fw, agents_dir in surfaces:
        rel = _rel_pos(agents_dir, project_root)
        print(f"\n=== Surface: {fw} ({rel}) ===")
        sub_args = copy.copy(args)
        sub_args.framework = fw
        sub_args.output = str(agents_dir)
        sub_args.all_surfaces = False
        rc = runner(
            sub_args,
            strict_manual_placeholders,
            migrate_exemption=migrate_exemption,
        )
        results.append((fw, agents_dir, rc))

    failed = [(fw, rc) for fw, _, rc in results if rc != 0]
    print("\n--- Multi-surface update summary ---")
    for fw, agents_dir, rc in results:
        rel = _rel_pos(agents_dir, project_root)
        status = "OK" if rc == 0 else f"FAILED (exit {rc})"
        print(f"  {fw:<16} {rel:<28} {status}")
    return 1 if failed else 0


__all__ = [
    "add_all_surfaces_arguments",
    "detect_installed_surfaces",
    "emit_single_surface_drift_warning",
    "run_all_surfaces",
    "single_surface_drift_warning",
    "surface_version_drift_lines",
]
