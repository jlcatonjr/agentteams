"""memory_index_surfaces.py — the memory index across a project's surfaces, and finding the brief (baseAgent P5–P7).

An instance runs on several providers, and each keeps its own copy of ``references/memory-index.json`` under its
agents directory. Each copy was refreshed only by its own provider's update, so baseAgent's three copies were
built from 77, 103 and 103 of 110 sources. This module:

* finds every surface of a project that holds an index (:func:`index_surfaces`), so ``--refresh-index`` rebuilds
  them together and a query can fall back to another surface's copy;
* finds the brief when a retrieval command names none (:func:`resolve_brief`), or, for a read-only query, names
  one that does not exist, so the recall skill's bare command and the agents' fenced
  ``--description .agentteams/brief.json`` both work;
* reports what the default index sources leave out (:func:`coverage_notices`);
* finishes the source list: named files, gitignored files left out, the operator's excludes, and never anything
  under ``.agentteams/`` (:func:`finish_sources`).

Kept out of :mod:`agentteams.cli.artifacts`, which is over the CH-07 ceiling.

Stdlib only.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

_INDEX_REL = Path("references") / "memory-index.json"
#: Folders that commonly hold deliverables and operator docs outside the default index sources.
_DELIVERABLE_DIRS: tuple[str, ...] = ("Projects", "docs")
#: Gitignored roots the index still reads: local, but the durable history the index exists to serve.
_KEPT_IGNORED_ROOTS: tuple[str, ...] = ("workSummaries/", "references/plans/")
#: Seconds allowed for the one ``git check-ignore`` call of a build.
_GIT_TIMEOUT_S = 10
#: git's own message for a folder outside any repository (read under ``LC_ALL=C``).
_NOT_A_REPO = "not a git repository (or any of the parent directories)"


def brief_candidate(project_root: Path) -> Path | None:
    """The file fleet discovery would take as *project_root*'s brief, before it is parsed: None when there is none, or
    when it is a symlink or resolves outside *project_root*. :func:`resolve_brief` adds the parse and the
    ``existing_project_path`` check. It returns None for a symlinked or out-of-project brief, so a caller that must
    fail closed on a brief that is there but unusable uses :func:`brief_problem` (or :func:`brief_unusable_reason`).

    Args:
        project_root: The project root.

    Returns:
        The candidate path, or ``None``.
    """
    from agentteams.fleet import _resolve_descriptor  # the canonical lookup (redteam F-3)

    path = _resolve_descriptor(project_root)
    if path is None:
        return None
    try:
        if stat.S_ISLNK(path.lstat().st_mode):
            return None
    except OSError:
        return path  # there, but cannot be stat'd: returned so the reader reports it (not is_symlink(), #599)
    return path if path.resolve().is_relative_to(project_root.resolve()) else None


def brief_unusable_reason(project_root: Path) -> str | None:
    """Why the brief fleet discovery found is not this project's, or None (none found, or it is usable).

    Fleet discovery (:func:`agentteams.fleet._resolve_descriptor`) returns the first candidate that is there, so a
    symlinked (dangling or not) or out-of-project ``.agentteams/brief.json`` shadows a later one. Callers that
    reject it must say so rather than silently use no brief (@security review of #599).

    Args:
        project_root: The project root.

    Returns:
        A short reason naming the path, or None.
    """
    from agentteams.fleet import _resolve_descriptor

    path = _resolve_descriptor(project_root)
    if path is None or brief_candidate(project_root) is not None:
        return None
    try:
        kind = "a symbolic link" if stat.S_ISLNK(path.lstat().st_mode) else "outside the project"
    except OSError as exc:
        kind = f"unreadable ({exc.strerror or exc})"
    return f"the brief {path} is {kind}, so it is not this project's brief (and the later candidates are not used)"


def brief_problem(project_root: Path) -> str | None:
    """Why the brief fleet discovery found cannot be used, or None (no brief, or a usable one).

    For callers that apply restrictions from the brief (frozen surfaces, the privilege profile): since #599 an unusable
    first candidate shadows the later ones, so treating it as "no brief" would silently drop the root brief's
    restrictions. Such a caller refuses on a reason (IM-da review of #603).

    Args:
        project_root: The project root.

    Returns:
        A short reason (a symlinked or out-of-project brief, one that cannot be read, parsed or is not a JSON
        object, or one whose ``existing_project_path`` names another project), or None.
    """
    if (reason := brief_unusable_reason(project_root)) is not None:
        return reason
    path = brief_candidate(project_root)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"the brief {path} cannot be read or parsed ({exc})"
    if not isinstance(data, dict):
        return f"the brief {path} is not a JSON object"
    other = data.get("existing_project_path")
    if isinstance(other, str) and other and (project_root / other).resolve() != project_root.resolve():
        return f"the brief {path} names another project ({other!r}), so it is not this project's brief"
    return None


def resolve_brief(project_root: Path) -> Path | None:
    """The project's own brief, found as fleet discovery finds it (:func:`agentteams.fleet._resolve_descriptor`).

    A brief that is a symlink, resolves outside *project_root*, or names another project in
    ``existing_project_path`` is not this project's, and is not used (adversarial review, 2026-11-02).

    Args:
        project_root: The project root.

    Returns:
        The brief, or ``None``.

    Raises:
        Nothing.
    """
    root = project_root.resolve()
    path = brief_candidate(project_root)
    if path is None:
        return None
    try:
        brief = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    other = brief.get("existing_project_path") if isinstance(brief, dict) else None
    if isinstance(other, str) and other and (project_root / other).resolve() != root:
        return None
    return path


def surface_dirs(project_root: Path) -> dict[Path, str]:
    """Each registered framework's agents directory under *project_root*, mapped to its framework.

    From :func:`agentteams.frameworks.registry.agents_dir_for`, so there is no second framework→directory table
    (CH-05). Frameworks that share a directory (copilot-vscode and copilot-cli) keep the first.

    Args:
        project_root: The project root.

    Returns:
        ``{agents_dir: framework}`` in registry order.

    Raises:
        Nothing.
    """
    from agentteams.frameworks.registry import FRAMEWORK_IDS, agents_dir_for

    out: dict[Path, str] = {}
    for framework in FRAMEWORK_IDS:
        out.setdefault(agents_dir_for(framework, project_root), framework)
    return out


def index_surfaces(project_root: Path, frozen: object = None) -> list[Path]:
    """Every agents directory of the project holding a memory index, inside the project and not frozen.

    Args:
        project_root: The project root.
        frozen: The brief's ``frozen_surfaces``. A surface whose directory a frozen surface owns is left out:
            a cross-surface rebuild must not write it.

    Returns:
        The agents directories, in registry order.

    Raises:
        ValueError: *frozen* is not a list of known surface ids.
    """
    from agentteams.cli.frozen_surfaces import frozen_owned_paths, touches_frozen
    from agentteams.confinement import _inside

    frozen_paths = frozen_owned_paths(frozen)
    out: list[Path] = []
    for agents_dir in surface_dirs(project_root):
        rel = agents_dir.relative_to(project_root).as_posix()
        if ((agents_dir / _INDEX_REL).is_file() and _inside(agents_dir, project_root)
                and not touches_frozen(rel + "/", frozen_paths)):
            out.append(agents_dir)
    return out


def surface_framework(agents_dir: Path, project_root: Path) -> str:
    """The framework an index in *agents_dir* is stamped with: the index's own value, else the directory's.

    Args:
        agents_dir: A surface's agents directory.
        project_root: The project root.

    Returns:
        The framework id, or ``""`` when neither is known.

    Raises:
        Nothing.
    """
    try:
        head = json.loads((agents_dir / _INDEX_REL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        head = None  # unreadable: fall back to the directory's framework
    framework = head.get("framework") if isinstance(head, dict) else None
    if isinstance(framework, str) and framework:
        return framework
    return surface_dirs(project_root).get(agents_dir, "")


def _md_files(folder: Path) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        out.extend(Path(dirpath, n) for n in filenames if n.endswith(".md"))
    return out


def coverage_notices(manifest: dict, project_root: Path, sources: list[Path]) -> list[str]:
    """What the index sources leave out or may sweep in, for the build-time report (baseAgent P7).

    Args:
        manifest: The team manifest (``memory_index_extra_dirs`` / ``memory_index_extra_files``).
        project_root: The project root.
        sources: The sources the index is being built from.

    Returns:
        One notice per finding:
        - an ``memory_index_extra_dirs`` entry that is a file (it is skipped; list it under
          ``memory_index_extra_files``) or matches nothing;
        - an ``memory_index_extra_dirs`` directory or open glob, which indexes, and commits snippets of, every
          Markdown file added there later;
        - Markdown under ``Projects/`` or ``docs/`` that the index leaves out.

    Raises:
        Nothing.
    """
    notices: list[str] = []
    for raw in manifest.get("memory_index_extra_dirs") or []:
        if not isinstance(raw, str) or not raw.strip() or Path(raw).is_absolute():
            continue
        is_glob = any(ch in raw for ch in "*?[")
        target = project_root / raw
        if not is_glob and target.is_file():
            notices.append(f"memory_index_extra_dirs entry '{raw}' is a file, so it is skipped; list it under "
                           "memory_index_extra_files instead")
        elif not is_glob and not target.is_dir():
            notices.append(f"memory_index_extra_dirs entry '{raw}' matches nothing")
        else:
            notices.append(f"memory_index_extra_dirs entry '{raw}' indexes every Markdown file added there later, "
                           "and the committed index carries snippets of each; if a later note may hold restricted "
                           "content, list checked documents under memory_index_extra_files instead")
    indexed = {p.resolve() for p in sources}
    for name in _DELIVERABLE_DIRS:
        folder = project_root / name
        if not folder.is_dir():
            continue
        left_out = [p for p in _md_files(folder) if p.resolve() not in indexed]
        if left_out:
            notices.append(f"{len(left_out)} Markdown file(s) under {name}/ are not in the memory index; add checked "
                           "documents with memory_index_extra_files (or a folder with memory_index_extra_dirs), and "
                           "keep results and data folders out with memory_index_exclude")
    return notices


def extra_files(manifest: dict, project_root: Path) -> list[Path]:
    """The ``memory_index_extra_files`` sources: named Markdown files inside the project.

    Each entry is a project-relative path to one ``.md`` file. Globs, absolute paths, directories, missing files and
    any file whose real path leaves the project are skipped.

    Args:
        manifest: The team manifest.
        project_root: The project root.

    Returns:
        The files, in the order listed.

    Raises:
        Nothing.
    """
    from agentteams.confinement import _inside

    out: list[Path] = []
    for raw in manifest.get("memory_index_extra_files") or []:
        if not isinstance(raw, str) or not raw.strip() or Path(raw).is_absolute() or any(ch in raw for ch in "*?["):
            continue
        candidate = project_root / raw
        if candidate.suffix == ".md" and candidate.is_file() and _inside(candidate, project_root):
            out.append(candidate)
    return out


def _git_ignored(project_root: Path, rels: list[str]) -> tuple[set[str], str | None, bool]:
    """Which of *rels* (project-relative posix paths) git ignores, in one ``git check-ignore --stdin -z`` call.

    Read-only and hardened (:func:`agentteams.git_exec.run_git`: no fsmonitor, no hooks), in
    :func:`agentteams.git_exec.scrubbed_env`, with a bounded timeout. Tracked files are never reported.

    Args:
        project_root: The project root (git runs there).
        rels: The paths to test.

    Returns:
        ``(ignored, problem, not_a_repo)``: *problem* says why git gave no answer (missing, timed out, a non-0/1
        exit), else None; *not_a_repo* is True only when git answers that the folder is outside any repository.

    Raises:
        Nothing.
    """
    from agentteams.git_exec import run_git, scrubbed_env

    # Each path goes as "./<rel>": a name starting with ":" would otherwise be read as pathspec magic (":(top)…"
    # matches nothing, so the file reads as not ignored). GIT_LITERAL_PATHSPECS=1 is no fix: check-ignore then
    # refuses every path ("pathspec magic not supported by this command: 'literal'").
    try:
        proc = run_git(project_root, "check-ignore", "--stdin", "-z", hardened=True, env=scrubbed_env(),
                       timeout=_GIT_TIMEOUT_S, text=False, input=b"".join(b"./" + os.fsencode(r) + b"\0" for r in rels))
    except (OSError, subprocess.SubprocessError) as exc:  # git missing or not executable; a hung git (timeout)
        return set(), f"could not run git ({type(exc).__name__})", False
    if proc.returncode in (0, 1):
        return {os.fsdecode(r).removeprefix("./") for r in proc.stdout.split(b"\0") if r}, None, False
    stderr = proc.stderr.decode("utf-8", "replace").strip()
    if _NOT_A_REPO in stderr:
        return set(), None, True
    return set(), f"git check-ignore failed: {stderr.splitlines()[0] if stderr else f'exit {proc.returncode}'}", False


def _in_repository(project_root: Path) -> bool:
    """True when the project root or a folder above it holds a ``.git`` entry (how git itself finds a repository)."""
    real = Path(os.path.realpath(project_root))
    return any(os.path.lexists(folder / ".git") for folder in (real, *real.parents))


def _beyond_link_or_nested(root: Path, rel: str) -> bool:
    """True when *rel* lies beyond a symlinked folder or inside a nested repository or submodule under *root*."""
    folder = root
    for part in rel.split("/")[:-1]:
        folder = folder / part
        if folder.is_symlink() or os.path.lexists(folder / ".git"):
            return True
    return False


def _counted(notices: list[str], count: int, before: str, after: str) -> None:
    """Append ``before + count + after`` to *notices* when *count* is not zero."""
    if count:
        notices.append(f"{before}{count}{after}")


def drop_gitignored(manifest: dict, project_root: Path, sources: list[Path],
                    named: set[Path]) -> tuple[list[Path], list[str]]:
    """Leave gitignored files out of the memory-index sources, so a committed index carries no snippet of them.

    Applies only inside a git repository; ``memory_index_include_ignored: true`` keeps every file. A file is kept when
    its path *and* its real path (a symlink's target; one outside the project is left out) are each exempt or not
    ignored. Exempt: paths under ``workSummaries/`` and ``references/plans/``, and the exact files in *named*
    (``memory_index_extra_files``). Git cannot classify a path beyond a symlinked folder or inside a nested
    repository or submodule, so such a path is left out before git runs. When git gives no answer (missing, timed
    out, refused the repository) every file that needed its answer is left out: inside a repository the index never
    holds an unclassified file. Only git's own "not a git repository" answer keeps the sources unchanged.

    Args:
        manifest: The team manifest.
        project_root: The project root.
        sources: The collected sources.
        named: The exact files the manifest names, exempt by path.

    Returns:
        ``(kept, notices)``: the kept sources in their order, and the build-report notices.

    Raises:
        Nothing.
    """
    if manifest.get("memory_index_include_ignored") is True or not _in_repository(project_root):
        return sources, []
    real_root = Path(os.path.realpath(project_root))
    exempt = {p.relative_to(project_root).as_posix() for p in named if p.is_relative_to(project_root)}
    need: dict[Path, list[str] | None] = {}  # rels git must clear; None: left out already
    outside = unclassifiable = 0
    for path in dict.fromkeys(sources):
        target = Path(os.path.realpath(path))
        if not path.is_relative_to(project_root) or not target.is_relative_to(real_root):
            need[path], outside = None, outside + 1
            continue
        checks: list[str] | None = []
        for root, rel in ((project_root, path.relative_to(project_root).as_posix()),
                          (real_root, target.relative_to(real_root).as_posix())):
            if rel in exempt or rel.startswith(_KEPT_IGNORED_ROOTS) or rel in checks:
                continue
            if _beyond_link_or_nested(root, rel):
                checks, unclassifiable = None, unclassifiable + 1
                break
            checks.append(rel)
        need[path] = checks
    notices: list[str] = []
    _counted(notices, outside, "left out ", " file(s) whose real path is outside the project")
    _counted(notices, unclassifiable, "left out ", " file(s) beyond a symlinked folder or inside a nested repository "
             "or submodule (git cannot classify them); name checked ones in memory_index_extra_files")
    rels = sorted({r for checks in need.values() if checks for r in checks})
    ignored: set[str] = set()
    if rels:
        ignored, problem, not_a_repo = _git_ignored(project_root, rels)
        if not_a_repo:
            return sources, []
        if problem:
            ignored = set(rels)
            _counted(notices, sum(1 for c in need.values() if c), f"git gave no answer ({problem}), so ",
                     " file(s) it had to classify were left out")
        else:
            _counted(notices, sum(1 for c in need.values() if c and ignored.intersection(c)),
                     "skipped ", " gitignored file(s); set memory_index_include_ignored: true to keep them, or "
                     "name them in memory_index_extra_files")
    return [p for p in sources if need[p] is not None and not ignored.intersection(need[p])], notices


def finish_sources(manifest: dict, project_root: Path, sources: list[Path], extras: dict[str, list[Path]],
                   notices: list[str] | None = None) -> list[Path]:
    """Finish the memory-index source list: add the named files, drop gitignored files, apply the operator's excludes.

    Anything under ``.agentteams/`` is left out last, by its real path too, so no brief entry, ``.gitignore`` rule or
    symlink can put the local database, its sidecars or its quarantine into the index. Files reached through ``memory_index_extra_dirs`` pass through :func:`drop_gitignored` like the defaults; each
    entry that loses files gets a notice saying how many, so the operator can name the ones to keep.

    Args:
        manifest: The team manifest.
        project_root: The project root.
        sources: The sources collected from the default roots.
        extras: The sources collected through each ``memory_index_extra_dirs`` entry, by entry.
        notices: When given, the build-report notices are appended to it.

    Returns:
        The final sources.

    Raises:
        Nothing.
    """
    from agentteams.memory_index import apply_memory_index_exclude

    files = extra_files(manifest, project_root)
    flat = [p for group in extras.values() for p in group]
    sources = sources + flat + [f for f in files if f not in sources and f not in flat]
    kept, found = drop_gitignored(manifest, project_root, sources, set(files))
    gone = set(sources) - set(kept)
    for raw, group in extras.items():
        _counted(found, len(gone.intersection(group)), f"memory_index_extra_dirs entry '{raw}' left out ",
                 " file(s) git ignores or cannot classify; name the ones to keep in memory_index_extra_files")
    if notices is not None:
        notices.extend(found)
    exclude = manifest.get("memory_index_exclude")
    if isinstance(exclude, list) and exclude:
        kept = apply_memory_index_exclude(kept, project_root, exclude)
    return [p for p in kept if not _in_local_store(p, project_root)]


def _in_local_store(path: Path, project_root: Path) -> bool:
    """Whether *path* is in ``local.db``'s folder (``.agentteams/``), by its own path or its real one (a symlink into it).

    That folder holds the database, its sidecars and its quarantine: never a source, whatever the brief or ``.gitignore``
    say.
    """
    from agentteams._local_db import DEFAULT_LOCAL_DB_REL
    from agentteams.confinement import _inside

    store = Path(os.path.abspath(project_root)) / DEFAULT_LOCAL_DB_REL.parent
    return Path(os.path.abspath(path)).is_relative_to(store) or _inside(path, store)


__all__ = ["brief_problem", "brief_unusable_reason", "coverage_notices", "drop_gitignored", "extra_files", "finish_sources", "index_surfaces", "resolve_brief", "surface_dirs", "surface_framework"]
