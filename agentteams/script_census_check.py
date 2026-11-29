"""The recurrence check of the script census: which families and fragments recur, and which are new.

Step five of a script-consolidation review (``references/script-consolidation.reference.md``), reached as
``python -m agentteams.script_census check``. It reads an inventory on stdin, applies the repository's family
and fragment rules (:mod:`agentteams.script_census_rules`), and reports every family and every fragment found in
at least ``--threshold`` scripts (default 3):

    signal<TAB>key<TAB>count<TAB>paths

``signal`` is ``family-recurrence`` or ``fragment-recurrence``. Scripts with identical bytes count once: copies
are ``mark-copies``' business, not recurrence. The content of each script is hashed here, from its bytes; the
inventory's ``sha256`` column is text from stdin and is not used.

What it prints is evidence for a judgment (CH-08), not a conformance check. Two files let a repository say what
it already knows:

- ``--declared FILE`` lists recurrences that are intended, each with a reason. They are counted on stderr and
  never printed or failed.
- ``--baseline FILE`` holds the recurrences already seen, keyed by content (the scripts' SHA-256), so renaming
  a file does not change it. Only a recurrence the baseline does not hold, or one with scripts whose content it
  has not seen, is printed, and then the exit status is 1.

``--write-baseline FILE`` is the only write. It is refused when a location it would hold is absolute (a home path
would land in the file), starts with a backslash or a drive letter, has a ``..`` component or is longer than
:data:`MAX_LOCATION`, or when the secret scanner finds anything in the rule names or paths it would hold.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from agentteams.atomicio import replace_no_follow
from agentteams.script_census import CensusError, read_row
from agentteams.script_census_rules import classify, fragments, read_json, row_location

#: The two signals, in the order they are printed.
SIGNALS: tuple[str, ...] = ("family-recurrence", "fragment-recurrence")
#: A family or fragment found in at least this many distinct scripts is a recurrence.
THRESHOLD: int = 3
#: The columns ``check`` prints.
CHECK_COLUMNS: tuple[str, ...] = ("signal", "key", "count", "paths")
#: Format version written into a baseline.
BASELINE_VERSION: int = 1
#: The longest location a baseline may hold, in characters.
MAX_LOCATION: int = 4096


@dataclass
class Recurrence:
    """One family or fragment found in at least the threshold number of distinct scripts."""

    signal: str
    key: str
    paths: list[str]
    content: list[str]  # sorted distinct SHA-256 of the scripts' bytes

    @property
    def count(self) -> int:
        """Distinct scripts, by content."""
        return len(self.content)

    @property
    def id(self) -> str:
        """``signal:key``, the name a declared entry or a baseline uses."""
        return f"{self.signal}:{self.key}"


def recurrences(rows: Iterable[dict[str, str]], config: dict[str, Any], *, threshold: int = THRESHOLD,
                max_bytes: int, timeout: float) -> tuple[list[Recurrence], int]:
    """Every family and fragment found in at least *threshold* distinct scripts.

    Args:
        rows: Inventory rows (at least ``path`` and ``root``).
        config: A configuration from :func:`script_census_rules.load_config`.
        threshold: The least number of distinct scripts that makes a recurrence; at least 2.
        max_bytes: Files larger than this are not read.
        timeout: Seconds allowed for each of the two matching passes (families, then fragments), so the
            whole check can take twice as long.

    Returns:
        ``(found, unreadable)``: recurrences ordered by signal and then key, each with its paths sorted,
        and the number of scripts that could not be read. ``unclassified`` is never a family recurrence, and a
        script that cannot be read counts toward none: it has no content to compare.

    Raises:
        CensusError: *threshold* is below 2, a row is not an inventory row, or matching is refused (see
            :func:`script_census_rules.classify`).
    """
    check_threshold(threshold)
    listed = [dict(row) for row in rows]
    content: dict[str, str] = {}
    for row in listed:  # read_row refuses a row with no path or root before anything is matched
        data = read_row(row, max_bytes)
        if data is not None:
            content[row_location(row)] = hashlib.sha256(data).hexdigest()
    groups: dict[tuple[str, str], set[str]] = {}
    classified, unreadable = classify(listed, config, max_bytes=max_bytes, timeout=timeout)
    for row in classified:
        if row["family"] != "unclassified":
            groups.setdefault(("family-recurrence", row["family"]), set()).add(row_location(row))
    found, _ = fragments(listed, config, max_bytes=max_bytes, timeout=timeout)
    for hit in found:
        groups.setdefault(("fragment-recurrence", hit["fragment"]), set()).add(hit["path"])
    out = []
    for (signal, key), paths in sorted(groups.items(), key=lambda item: (SIGNALS.index(item[0][0]), item[0][1])):
        readable = sorted(p for p in paths if p in content)
        distinct = sorted({content[p] for p in readable})
        if len(distinct) >= threshold:
            out.append(Recurrence(signal, key, readable, distinct))
    return out, unreadable


def check_threshold(threshold: object) -> None:
    """Refuse a threshold that is not a whole number of at least 2.

    Args:
        threshold: The value to check.

    Raises:
        CensusError: It is not an ``int`` of at least 2.
    """
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 2:
        raise CensusError("the threshold must be a whole number of at least 2")


def load_declared(path: Path | str | None) -> dict[str, str]:
    """Read a declared-recurrence file: ``{"recurrences": [{"signal": …, "key": …, "reason": …}]}``.

    Args:
        path: The file, or ``None`` for none.

    Returns:
        ``{"signal:key": reason}``.

    Raises:
        CensusError: The file cannot be read, or an entry lacks a known signal, a key or a reason.
    """
    if path is None:
        return {}
    data = read_json(path, "declared-recurrence file")
    entries = data.get("recurrences") if isinstance(data, dict) else None
    if not isinstance(entries, list) or set(data) != {"recurrences"}:
        raise CensusError(f"{path}: expected an object with one key, 'recurrences', holding a list")
    declared: dict[str, str] = {}
    for number, entry in enumerate(entries, start=1):
        if not (isinstance(entry, dict) and set(entry) == {"signal", "key", "reason"}
                and entry["signal"] in SIGNALS and all(isinstance(entry[k], str) and entry[k].strip()
                                                       for k in ("key", "reason"))):
            raise CensusError(f"{path}: entry {number} needs exactly 'signal' ({' or '.join(SIGNALS)}), "
                              "'key' and a non-empty 'reason'")
        declared[f"{entry['signal']}:{entry['key']}"] = entry["reason"]
    return declared


def baseline_from(found: Sequence[Recurrence], declared: dict[str, str], *, threshold: int) -> dict[str, Any]:
    """The baseline that holds *found*, less what is declared.

    Args:
        found: Recurrences from :func:`recurrences`.
        declared: Declarations from :func:`load_declared`.
        threshold: The threshold *found* was made with.

    Returns:
        A JSON-ready dict: ``version``, ``threshold`` and ``recurrences`` keyed by ``signal:key``,
        each with its distinct ``content`` hashes and, for a reader, its ``paths``.
    """
    return {"version": BASELINE_VERSION, "threshold": threshold,
            "recurrences": {r.id: {"content": r.content, "paths": r.paths} for r in found if r.id not in declared}}


def write_baseline(baseline: dict[str, Any], path: Path | str) -> None:
    """Write a baseline, after refusing anything that should not be committed.

    Args:
        baseline: From :func:`baseline_from`.
        path: The JSON file to write. It is replaced in one step, never through a symbolic link.

    Raises:
        CensusError: A location in it is absolute, starts with a backslash or a drive letter, has a ``..``
            component or is longer than :data:`MAX_LOCATION`; or the secret scanner finds anything in its keys or
            locations (the content hashes are this module's own digests and are not scanned).
        OSError: The file cannot be written.
    """
    from agentteams.scan import scan_content

    for entry in baseline["recurrences"].values():
        for where in entry["paths"]:
            outside = (where.startswith(("/", "\\")) or PureWindowsPath(where).drive
                       or ".." in PurePosixPath(where.replace("\\", "/")).parts)
            if outside or len(where) > MAX_LOCATION:
                raise CensusError(f"the baseline would hold {where[:80]!r}, which is absolute, outside the "
                                  f"repository or longer than {MAX_LOCATION} characters; make the inventory with "
                                  "relative roots inside the repository")
    text = json.dumps(baseline, indent=2, sort_keys=True) + "\n"
    # Scan what came from the repository: the keys (rule names) and the paths. The content hashes are
    # SHA-256 digests this module computed, and to the scanner every one looks like a credential.
    scanned = "\n".join(f"{key} {where}" for key, entry in baseline["recurrences"].items() for where in entry["paths"])
    findings = scan_content(scanned, str(path))
    if findings:
        kinds = ", ".join(sorted({f.category for f in findings}))
        raise CensusError(f"the secret scanner found {len(findings)} item(s) ({kinds}) in the baseline; "
                          "nothing was written")
    replace_no_follow(Path(path), text)


def load_baseline(path: Path | str, *, threshold: int) -> dict[str, list[str]]:
    """Read a baseline written by :func:`write_baseline`.

    Args:
        path: The file.
        threshold: The threshold of the current run; it must equal the baseline's.

    Returns:
        ``{"signal:key": [content hashes]}``.

    Raises:
        CensusError: The file cannot be read, is not a baseline, or was made with another threshold.
    """
    data = read_json(path, "baseline")
    held = data.get("recurrences") if isinstance(data, dict) else None
    if not isinstance(held, dict) or data.get("version") != BASELINE_VERSION:
        raise CensusError(f"{path} is not a census baseline (version {BASELINE_VERSION})")
    if data.get("threshold") != threshold:
        raise CensusError(f"{path} was made with threshold {data.get('threshold')}, this run uses {threshold}")
    out: dict[str, list[str]] = {}
    for key, entry in held.items():
        content = entry.get("content") if isinstance(entry, dict) else None
        if not (isinstance(content, list) and all(isinstance(c, str) for c in content)):
            raise CensusError(f"{path}: entry {key!r} has no 'content' list")
        out[key] = content
    return out


def compare(found: Sequence[Recurrence], declared: dict[str, str],
            baseline: dict[str, list[str]]) -> tuple[list[Recurrence], list[Recurrence], list[str], list[str]]:
    """Sort recurrences into new, held, and declared, and name what has gone.

    Args:
        found: From :func:`recurrences`.
        declared: From :func:`load_declared`.
        baseline: From :func:`load_baseline` (empty when there is none).

    Returns:
        ``(new, held, declared_found, stale)``. A recurrence is new when the baseline does not hold it or it
        has a script whose content the baseline has not seen. ``stale`` names baseline entries that no longer
        recur, to drop at the next ``--write-baseline``.
    """
    new, held, declared_found = [], [], []
    for r in found:
        if r.id in declared:
            declared_found.append(r.id)
        elif r.id in baseline and set(r.content) <= set(baseline[r.id]):
            held.append(r)
        else:
            new.append(r)
    present = {r.id for r in found}
    return new, held, declared_found, sorted(k for k in baseline if k not in present)


__all__ = ["BASELINE_VERSION", "CHECK_COLUMNS", "MAX_LOCATION", "Recurrence", "SIGNALS", "THRESHOLD", "baseline_from",
           "check_threshold", "compare", "load_baseline", "load_declared", "recurrences", "write_baseline"]
