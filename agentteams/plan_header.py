"""A small header for plans and reports: what the document is, and whether it is still open.

Plans (``*.plan.md``) and reports (``*.report.md``) pile up, and nothing but reading each one says
which are open, which reached a decision, or what replaced what. This module writes and checks a
short header at the top of the file so that ``grep`` can answer those questions:

    ---
    type: plan
    date: 2026-11-28
    week: 2026-W48
    topic: census slice 2 classify fragments
    state: open
    outcome:
    supersedes:
    ---

``type``, ``date`` and ``week`` are worked out by the tool. ``topic`` (a line of subject words),
``state``, ``outcome`` and ``supersedes`` are the author's. ``state`` is never worked out from the
step table: a plan with an unfinished step is not thereby open, so the author closes it explicitly
and says in one sentence how it ended.

    python -m agentteams.plan_header --new PATH --topic WORDS [--type TYPE] [--date YYYY-MM-DD] [--supersedes PATH]
    python -m agentteams.plan_header --set PATH [--state STATE] [--outcome TEXT] [--topic WORDS] [--supersedes PATH]
    python -m agentteams.plan_header --check PATH [PATH ...]
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

from agentteams.atomicio import read_regular_nofollow, replace_no_follow

#: Header fields, in the order they are written.
FIELDS: tuple[str, ...] = ("type", "date", "week", "topic", "state", "outcome", "supersedes")
#: Fields the tool works out; ``--set`` does not change them.
DERIVED_FIELDS: frozenset[str] = frozenset({"type", "date", "week"})
#: Document types, each with the file-name ending that implies it.
TYPES: dict[str, str] = {"plan": ".plan.md", "report": ".report.md"}
#: The values ``state`` may take. A new document is ``open``.
STATES: tuple[str, ...] = ("open", "closed", "superseded", "abandoned")
#: States that end a document; each needs an ``outcome``.
END_STATES: frozenset[str] = frozenset(STATES) - {"open"}
#: The longest value a field may hold, in characters.
MAX_VALUE: int = 300
#: A document larger than this is refused.
MAX_BYTES: int = 5_000_000
_FENCE = "---"
_WEEK_RE = re.compile(r"^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$")
_PLAIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _./,()-]*$")


class HeaderError(ValueError):
    """A header that cannot be written or does not pass the check."""


def _read(path: Path) -> str:
    try:
        return read_regular_nofollow(path, MAX_BYTES).decode("utf-8")
    except FileNotFoundError:
        raise
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise HeaderError(f"{path} cannot be read as a regular UTF-8 file of at most {MAX_BYTES} bytes: {exc}") from exc


def _split(text: str) -> tuple[list[str] | None, str]:
    """The header's lines (without the two fences) and the rest of *text*; ``None`` when there is no header."""
    lines = text.split("\n")
    if not lines or lines[0].rstrip("\r") != _FENCE:
        return None, text
    for number in range(1, len(lines)):
        if lines[number].rstrip("\r") == _FENCE:
            return [line.rstrip("\r") for line in lines[1:number]], "\n".join(lines[number + 1:])
    raise HeaderError("the header opens with '---' and never closes")


def parse(text: str) -> dict[str, str] | None:
    """The header of a document as a dict, or ``None`` when it has none.

    Args:
        text: The document.

    Returns:
        ``{field: value}`` for every line of the header, in file order; values are unquoted.

    Raises:
        HeaderError: The header never closes, a line is not ``key: value``, a key repeats, or a
            quoted value is not a valid quoted string.
    """
    lines, _ = _split(text)
    if lines is None:
        return None
    fields: dict[str, str] = {}
    for line in lines:
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r"[a-z_]+", key):
            raise HeaderError(f"header line {line!r} is not 'key: value'")
        if key in fields:
            raise HeaderError(f"header field {key!r} appears twice")
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as exc:
                raise HeaderError(f"header field {key!r} has a quoted value that does not parse") from exc
            if not isinstance(value, str):
                raise HeaderError(f"header field {key!r} is not text")
        fields[key] = value
    return fields


def _render(fields: dict[str, str]) -> str:
    out = [_FENCE]
    for key in FIELDS:
        value = fields.get(key, "")
        shown = value if (not value or _PLAIN_RE.match(value)) else json.dumps(value, ensure_ascii=False)
        out.append(f"{key}: {shown}".rstrip())
    out.append(_FENCE)
    return "\n".join(out) + "\n"


def problems(fields: dict[str, str] | None, path: Path | str) -> list[str]:
    """What is wrong with a parsed header, as sentences; an empty list when it passes.

    Args:
        fields: A header from :func:`parse`, or ``None`` for a document without one.
        path: The document, used to check ``type`` against the file name and ``week`` against a
            ``by-week/YYYY-Www`` folder in the path.

    Returns:
        One sentence per problem.

    Raises:
        Nothing.
    """
    if fields is None:
        return ["no header"]
    found: list[str] = []
    for key in fields:
        if key not in FIELDS:
            found.append(f"unknown field {key!r}")
    for key in FIELDS:
        if key not in fields:
            found.append(f"field {key!r} is missing")
    for key, value in fields.items():
        if len(value) > MAX_VALUE:
            found.append(f"{key!r} is longer than {MAX_VALUE} characters")
        if any(ord(ch) < 32 for ch in value):
            found.append(f"{key!r} holds a control character")
    kind = fields.get("type", "")
    if "type" in fields and kind not in TYPES:
        found.append(f"type {kind!r} is not one of {', '.join(TYPES)}")
    implied = _implied_type(path)
    if implied and kind in TYPES and kind != implied:
        found.append(f"type is {kind!r} but the file name ends in {TYPES[implied]}")
    date = fields.get("date", "")
    if "date" in fields:
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            found.append(f"date {date!r} is not YYYY-MM-DD")
    week = fields.get("week", "")
    if "week" in fields and not _WEEK_RE.match(week):
        found.append(f"week {week!r} is not YYYY-Www")
    folder = _folder_week(path)
    if folder and _WEEK_RE.match(week) and week != folder:
        found.append(f"week is {week} but the file is under by-week/{folder}")
    if "topic" in fields and not fields["topic"]:
        found.append("topic is empty")
    state = fields.get("state", "")
    if "state" in fields and state not in STATES:
        found.append(f"state {state!r} is not one of {', '.join(STATES)}")
    if state in END_STATES and not fields.get("outcome"):
        found.append(f"state is {state} but outcome is empty: say in one sentence how it ended")
    return found


def _implied_type(path: Path | str) -> str | None:
    name = Path(path).name
    return next((kind for kind, ending in TYPES.items() if name.endswith(ending)), None)


def _folder_week(path: Path | str) -> str | None:
    parts = Path(path).parts
    for number, part in enumerate(parts[:-1]):
        if part == "by-week" and _WEEK_RE.match(parts[number + 1]):
            return parts[number + 1]
    return None


def new_header(path: Path | str, *, topic: str, kind: str | None = None, date: datetime.date | None = None,
               supersedes: str = "") -> dict[str, str]:
    """Write a header at the top of a document, creating the file when it does not exist.

    ``type`` comes from the file name (``.plan.md``, ``.report.md``) unless *kind* is given;
    ``week`` from a ``by-week/YYYY-Www`` folder in the path, else from the ISO week of the date.
    The rest of an existing file is kept as it is, below the header.

    Args:
        path: The document.
        topic: A line of subject words.
        kind: The type, when the file name does not imply one (or to state it anyway).
        date: The document's date (default: today).
        supersedes: The document this one replaces, if any.

    Returns:
        The header that was written.

    Raises:
        HeaderError: The document already has a header, the type cannot be worked out, a value
            does not pass the check, or the file cannot be read as a regular file.
        OSError: The file cannot be written, or it is a symbolic link.
    """
    target = Path(path)
    try:
        text = _read(target)
    except FileNotFoundError:
        text = ""
    if _split(text)[0] is not None:
        raise HeaderError(f"{target} already has a header; change it with --set")
    kind = kind or _implied_type(target)
    if kind is None:
        raise HeaderError(f"{target.name} does not end in {' or '.join(TYPES.values())}; give the type")
    day = date or datetime.date.today()
    iso = day.isocalendar()
    fields = {"type": kind, "date": day.isoformat(), "week": _folder_week(target) or f"{iso.year}-W{iso.week:02d}",
              "topic": " ".join(topic.split()), "state": "open", "outcome": "", "supersedes": " ".join(supersedes.split())}
    found = problems(fields, target)
    if found:
        raise HeaderError(f"{target}: " + "; ".join(found))
    replace_no_follow(target, _render(fields) + ("\n" + text.lstrip("\n") if text.strip() else ""))
    return fields


def set_fields(path: Path | str, **changes: str) -> dict[str, str]:
    """Change the author's fields of an existing header; nothing below the header is touched.

    Args:
        path: The document.
        **changes: Any of ``topic``, ``state``, ``outcome``, ``supersedes``.

    Returns:
        The header as written.

    Raises:
        HeaderError: The document has no header, a field is not the author's to set, or the result
            does not pass the check (for example ``state`` closed with no ``outcome``).
        FileNotFoundError: The document does not exist.
        OSError: The file cannot be written, or it is a symbolic link.
    """
    target = Path(path)
    text = _read(target)
    fields = parse(text)
    if fields is None:
        raise HeaderError(f"{target} has no header; write one with --new")
    for key, value in changes.items():
        if key not in FIELDS or key in DERIVED_FIELDS:
            raise HeaderError(f"{key!r} is not a field the author sets")
        fields[key] = " ".join(value.split())
    found = problems(fields, target)
    if found:
        raise HeaderError(f"{target}: " + "; ".join(found))
    replace_no_follow(target, _render(fields) + _split(text)[1])
    return fields


def check(path: Path | str) -> list[str]:
    """What is wrong with a document's header; an empty list when it passes.

    Args:
        path: The document.

    Returns:
        One sentence per problem. A document without a header gives ``["no header"]``.

    Raises:
        FileNotFoundError: The document does not exist.
    """
    target = Path(path)
    try:
        return problems(parse(_read(target)), target)
    except HeaderError as exc:
        return [str(exc)]


def main(argv: list[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: Arguments, or ``None`` for ``sys.argv[1:]``.

    Returns:
        0 when the header was written or every checked document passes; 1 when ``--check`` finds a
        problem; 2 for a request that cannot be carried out.

    Raises:
        Nothing. Refusals are printed to stderr and returned as exit status 2.
    """
    parser = argparse.ArgumentParser(
        prog="python -m agentteams.plan_header",
        description="Write, change or check the header of a plan or report.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", metavar="PATH", help="write a header at the top of PATH (the file may not exist yet)")
    mode.add_argument("--set", metavar="PATH", dest="set_path", help="change the author's fields of PATH's header")
    mode.add_argument("--check", nargs="+", metavar="PATH", help="check the header of each PATH; exit 1 if any fails")
    parser.add_argument("--topic", metavar="WORDS", help="a line of subject words")
    parser.add_argument("--type", choices=sorted(TYPES), dest="kind", help="with --new, when the file name does not say")
    parser.add_argument("--date", metavar="YYYY-MM-DD", help="with --new: the document's date (default: today)")
    parser.add_argument("--state", choices=STATES, help="with --set")
    parser.add_argument("--outcome", metavar="TEXT", help="with --set: one sentence on how it ended")
    parser.add_argument("--supersedes", metavar="PATH", help="the document this one replaces")
    args = parser.parse_args(argv)
    try:
        if args.check:
            if any(v is not None for v in (args.topic, args.kind, args.date, args.state, args.outcome, args.supersedes)):
                raise HeaderError("--check takes paths only")
            failed = 0
            for name in args.check:
                try:
                    found = check(name)
                except FileNotFoundError:
                    found = ["the file does not exist"]
                failed += bool(found)
                print(f"{'FAIL' if found else 'OK'} {name}" + "".join(f"\n  {p}" for p in found))
            return 1 if failed else 0
        if args.new:
            if args.state is not None or args.outcome is not None:
                raise HeaderError("--new writes an open header; close it later with --set")
            if not args.topic:
                raise HeaderError("--new needs --topic")
            try:
                day = datetime.date.fromisoformat(args.date) if args.date else None
            except ValueError as exc:
                raise HeaderError(f"--date {args.date!r} is not YYYY-MM-DD") from exc
            fields = new_header(args.new, topic=args.topic, kind=args.kind, date=day, supersedes=args.supersedes or "")
            print(f"OK {args.new}: {fields['type']}, {fields['week']}, state=open")
            return 0
        if args.kind is not None or args.date is not None:
            raise HeaderError("--type and --date are worked out by --new and cannot be set")
        changes = {k: v for k, v in (("topic", args.topic), ("state", args.state), ("outcome", args.outcome),
                                     ("supersedes", args.supersedes)) if v is not None}
        if not changes:
            raise HeaderError("--set needs at least one of --state, --outcome, --topic, --supersedes")
        fields = set_fields(args.set_path, **changes)
        print(f"OK {args.set_path}: state={fields['state']}")
        return 0
    except FileNotFoundError as exc:
        print(f"Error: {exc.filename or exc} does not exist", file=sys.stderr)
        return 2
    except (HeaderError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


__all__ = ["DERIVED_FIELDS", "END_STATES", "FIELDS", "HeaderError", "MAX_BYTES", "MAX_VALUE", "STATES", "TYPES",
           "check", "main", "new_header", "parse", "problems", "set_fields"]

if __name__ == "__main__":
    sys.exit(main())
