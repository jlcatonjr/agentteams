"""handoff_words.py — how a handoff command line is read for the trust-root check in ``sandbox_handoff``.

Two things a plain token test gets wrong:

* **Message prose.** ``git commit -m 'update CLAUDE.md wording'`` names a trust root but writes none. The message
  of ``git commit|tag|merge|notes add|append`` (``-m``, ``--message``, ``-m<text>``, ``--message=<text>``) and the
  ``--title`` / ``--body`` of ``gh pr|issue create|edit|comment`` are skipped. Nothing else is: ``-F`` /
  ``--body-file``, ``bash -c`` strings, every other argument, and a message value containing ``$`` or a backtick
  (``"$(…)"`` runs a command) are still checked. A message flag counts only while every word before it in the same
  command is a flag known to take no value, a positional or an attached ``--option=value``: any other option might
  take the next word as its value (``git commit -F -m CLAUDE.md`` commits ``CLAUDE.md``), so the scan stops there.
  A run with a line break or unbalanced quotes skips nothing.
* **Derived writers.** A self-update render (an ``agentteams`` / ``build_team.py`` command with ``--self`` or
  ``--update``, or a prefix argparse expands to one, such as ``--upd``) rewrites the constitution and every agent
  file, whatever the spec says it touches (Rule 15: derived, not declared).

Words are split the way bash splits them closely enough for this check: quotes are removed, control operators and
redirections (``;``, ``&&``, ``|``, ``>``) are words of their own, and ``#`` does not start a comment (bash reads
``x#CLAUDE.md`` as one word). Commands built at run time are out of reach, as for the destructive patterns.

Stdlib only.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

#: An ``agentteams`` / ``build_team.py`` command with ``--self``, ``--update`` or an abbreviation argparse accepts.
_SELF_UPDATE_RENDER = re.compile(
    r"(?:agentteams|build_team\.py)\b[^;&|]*?(?:^|[\s'\"])--(?:u(?:p(?:d(?:a(?:te?)?)?)?)?|self?)(?![\w-])")

#: Characters of a shell control operator or redirection; a word made only of them ends a command.
_OPERATOR_CHARS = frozenset("();<>|&")
_ENV_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)

#: Per verb: the short and long message flags, and the flags known to take no value.
_MESSAGE_VERBS: dict[str, tuple[frozenset[str], frozenset[str], frozenset[str]]] = {
    "git commit": (frozenset({"-m"}), frozenset({"--message"}), frozenset({
        "-a", "--all", "-s", "--signoff", "--amend", "--allow-empty", "--allow-empty-message", "--no-verify",
        "-n", "-q", "--quiet", "-v", "--verbose", "--no-edit"})),
    "git tag": (frozenset({"-m"}), frozenset({"--message"}), frozenset({
        "-a", "--annotate", "-s", "--sign", "-f", "--force"})),
    "git merge": (frozenset({"-m"}), frozenset({"--message"}), frozenset({
        "--no-ff", "--ff-only", "--squash", "--no-edit", "--no-verify", "--no-commit", "-q", "--quiet"})),
    "git notes": (frozenset({"-m"}), frozenset({"--message"}), frozenset({"-f", "--force", "--allow-empty"})),
    "gh": (frozenset(), frozenset({"--title", "--body"}), frozenset({
        "--draft", "-d", "--fill", "-f", "--web", "-w", "--edit-last"})),
}


def _is_operator(word: str) -> bool:
    return bool(word) and set(word) <= _OPERATOR_CHARS


def _is_prose(value: str) -> bool:
    """A message value that runs nothing: not an operator, and no ``$`` or backtick."""
    return not _is_operator(value) and "$" not in value and "`" not in value


def _message_verb(words: list[str]) -> tuple[str, int]:
    """Return the :data:`_MESSAGE_VERBS` key one command starts with and where its arguments begin."""
    i = 0
    while i < len(words) and _ENV_ASSIGNMENT.fullmatch(words[i]):
        i += 1
    head = words[i:]
    if head and Path(head[0]).name == "git":
        k = 1
        while k + 1 < len(head) and head[k] in ("-C", "-c"):
            k += 2
        sub = head[k] if k < len(head) else ""
        if sub in ("commit", "tag", "merge"):
            return f"git {sub}", i + k + 1
        if sub == "notes" and k + 1 < len(head) and head[k + 1] in ("add", "append"):
            return "git notes", i + k + 2
    if (len(head) >= 3 and Path(head[0]).name == "gh" and head[1] in ("pr", "issue")
            and head[2] in ("create", "edit", "comment")):
        return "gh", i + 3
    return "", 0


def _message_values(words: list[str]) -> set[int]:
    """Return the indexes of ``words`` (one command) that hold a message value."""
    verb, k = _message_verb(words)
    if not verb:
        return set()
    short, long_, boolean = _MESSAGE_VERBS[verb]
    skip: set[int] = set()
    while k < len(words):
        word = words[k]
        name, eq, value = word.partition("=")
        if word in short or word in long_:
            if k + 1 < len(words) and _is_prose(words[k + 1]):
                skip.add(k + 1)
            k += 2
        elif eq and name in long_:
            if _is_prose(value):
                skip.add(k)
            k += 1
        elif "-m" in short and word.startswith("-m") and len(word) > 2:
            if _is_prose(word[2:]):
                skip.add(k)
            k += 1
        elif word in boolean or (eq and word.startswith("--")) or not word.startswith("-"):
            k += 1
        else:  # ``--``, an option that may take the next word, or a short-option cluster: stop skipping
            break
    return skip


def command_words(run: str) -> tuple[list[str], set[int]]:
    """Split a handoff command line into words, with the indexes of the message values to skip.

    Args:
        run: One step's command line.

    Returns:
        ``(words, skip)``: the shell words (quotes removed, operators and redirections as their own words, ``#``
        kept as text) and the indexes of the words that are message prose (see the module docstring). A run
        with a line break, or unbalanced quotes (then split on whitespace), skips nothing.
    """
    lexer = shlex.shlex(run, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        return run.split(), set()
    if "\n" in run or "\r" in run:
        return words, set()
    skip: set[int] = set()
    start = 0
    for end in [*(i for i, w in enumerate(words) if _is_operator(w)), len(words)]:
        skip |= {start + i for i in _message_values(words[start:end])}
        start = end + 1
    return words, skip


def is_self_update_render(run: str, words: list[str]) -> bool:
    """Return whether a command line runs a self-update render (``agentteams`` with ``--self`` or ``--update``).

    Args:
        run: The command line as written (catches the command inside a ``bash -c`` string).
        words: Its words from :func:`command_words` (catches a quoted flag such as ``'--self'`` or ``--"self"``).

    Returns:
        True when either form names an ``agentteams`` / ``build_team.py`` command with ``--self``, ``--update`` or
        an abbreviation of either.
    """
    return bool(_SELF_UPDATE_RENDER.search(run) or _SELF_UPDATE_RENDER.search(" ".join(words)))


__all__ = ["command_words", "is_self_update_render"]
