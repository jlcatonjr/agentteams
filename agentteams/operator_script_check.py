"""operator_script_check.py — static checker for operator shell scripts.

Checks operator-run bash/sh scripts (both generated handoff scripts and hand-authored operator scripts)
against four non-interactive / single-approval rules without executing them:

* ``PROMPTS`` — at most one upfront confirmation prompt (``read ... -p`` / ``read ... < /dev/tty``,
  ``confirm`` / ``ask`` / ``ask_word`` calls, ``select`` loops, and interactive ``git commit`` missing a
  non-interactive message/no-edit flag), excluding shell function definition bodies.
* ``PAGER`` — requires ``GIT_PAGER=cat``, ``PAGER=cat``, ``GH_PAGER=cat``, and ``GH_PROMPT_DISABLED=1``
  to be effectively exported across the script.
* ``EDITOR`` — requires ``GIT_EDITOR``, ``EDITOR``, and ``VISUAL`` to be effectively exported as ``true``,
  ``:``, or ``/usr/bin/true``.
* ``VIEWER`` — flags interactive pagers/editors (``less``, ``more``, ``most``, ``nano``, ``vi``, ``vim``,
  ``view``, ``nvim``, ``emacs``, ``pico``, path-qualified forms, ``$EDITOR``/``$VISUAL``/``$PAGER``/
  ``$GIT_PAGER`` in command position, and ``git -p`` / ``git --paginate``).

Explicit ``# operator-script-check: allow <RULE> <reason>`` directives in real shell comments (never inside
strings or heredoc bodies, and never without a non-empty reason) convert matching findings to ``ALLOWED``.

CLI
---
    python -m agentteams.operator_script_check FILE_OR_DIR [FILE_OR_DIR ...]

Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

#: Supported rule identifiers checked by :func:`check_text` and :func:`check_path`.
RULES: tuple[str, ...] = ("PROMPTS", "PAGER", "EDITOR", "VIEWER")

_VIEWER_COMMANDS: frozenset[str] = frozenset({
    "less", "more", "most", "nano", "vi", "vim", "view", "nvim", "emacs", "pico",
})
_VIEWER_VAR_RE = re.compile(
    r"^\$(?:EDITOR|VISUAL|PAGER|GIT_PAGER)$|^\$\{(?:EDITOR|VISUAL|PAGER|GIT_PAGER)(?:[:?+=-].*)?\}$"
)
_ALLOWED_EDITORS: frozenset[str] = frozenset({"true", ":", "/usr/bin/true"})
_REQUIRED_PAGER_EXPORTS: tuple[tuple[str, str], ...] = (
    ("GIT_PAGER", "cat"),
    ("PAGER", "cat"),
    ("GH_PAGER", "cat"),
    ("GH_PROMPT_DISABLED", "1"),
)
_REQUIRED_EDITOR_VARS: tuple[str, ...] = ("GIT_EDITOR", "EDITOR", "VISUAL")

_ALLOW_DIRECTIVE_RE = re.compile(r"^#\s*operator-script-check:\s*allow\s+([A-Za-z_]+)\s+(\S.*)$")
_VAR_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_FUNC_PAREN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\)$")
_CMD_WRAPPERS: frozenset[str] = frozenset({"command", "exec", "sudo", "builtin", "nohup"})
_CMD_PREFIX_KEYWORDS: frozenset[str] = frozenset({"if", "elif", "while", "until", "then", "do", "else", "!"})
_GIT_GLOBAL_VALUE_FLAGS: frozenset[str] = frozenset({
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--exec-path", "--config-env",
})
_COMMENT_PREV_CHARS = frozenset({"", "\n", " ", "\t", ";", "&", "|", "(", ")", "{", "}", "<", ">"})
_REDIR_WITH_ARG = frozenset({"<", ">", ">>", "<>", ">|", "&>", "&>>", "<<", "<<-", "<<<"})


@dataclass(frozen=True)
class ScriptFinding:
    """One rule finding or explicit allow record from :func:`check_text`.

    Attributes:
        rule: One of :data:`RULES` (``PROMPTS``, ``PAGER``, ``EDITOR``, ``VIEWER``).
        message: Human-readable explanation of the finding.
        allowed_reason: Non-empty reason when allowed via ``# operator-script-check: allow``, else ``""``.
        line: 1-based line number associated with the finding (``1`` for script-wide export checks).
    """

    rule: str
    message: str
    allowed_reason: str = ""
    line: int = 0


@dataclass(frozen=True)
class _AllowDirective:
    line: int
    is_inline: bool
    rule: str
    reason: str


@dataclass(frozen=True)
class _ScanResult:
    stripped: str
    blanked: str
    allows: tuple[_AllowDirective, ...]


@dataclass(frozen=True)
class _WordTok:
    text: str
    start: int
    end: int
    line: int
    kind: str


def _parse_heredoc_delim(text: str, pos: int) -> tuple[str, bool, int] | None:
    """Parse ``<<DELIM`` / ``<<-DELIM`` / ``<<'DELIM'`` starting at *pos*, or return ``None``."""
    n = len(text)
    if text[pos:pos + 2] != "<<" or text[pos:pos + 3] == "<<<":
        return None
    j = pos + 2
    strip_tabs = j < n and text[j] == "-"
    j += int(strip_tabs)
    while j < n and text[j] in (" ", "\t"):
        j += 1
    if j >= n or text[j] in "\n;|&()<>":
        return None
    delim_chars: list[str] = []
    while j < n and text[j] not in " \t\n;|&()<>":
        ch = text[j]
        if ch in ("'", '"'):
            quote, j = ch, j + 1
            while j < n and text[j] != quote:
                if quote == '"' and text[j] == "\\" and j + 1 < n and text[j + 1] in ('"', "\\", "$", "`"):
                    j += 1
                delim_chars.append(text[j])
                j += 1
            j += int(j < n)
        elif ch == "\\" and j + 1 < n and text[j + 1] != "\n":
            delim_chars.append(text[j + 1])
            j += 2
        else:
            delim_chars.append(ch)
            j += 1
    return "".join(delim_chars), strip_tabs, j


def _is_comment_start(text: str, pos: int) -> bool:
    """True when ``#`` at *pos* starts a real shell comment (not ``$#``, ``${#...}``, or mid-word)."""
    if pos == 0:
        return True
    prev = text[pos - 1]
    return prev != "$" and not (pos >= 2 and text[pos - 2:pos] == "${") and prev in _COMMENT_PREV_CHARS


def _is_arith_start(text: str, pos: int) -> bool:
    """True when ``((`` at *pos* starts an arithmetic expression ``(( ... ))``."""
    return text[pos:pos + 2] == "((" and text[pos:pos + 3] != "(((" and (pos == 0 or text[pos - 1] in "\n \t;&|({")


def _advance_case_word(case_stack: list[str], word: str, at_cmd: bool) -> bool:
    """Update *case_stack* for *word* and return the resulting ``at_cmd`` state."""
    if case_stack and case_stack[-1] == "WAIT_IN" and word == "in":
        case_stack[-1] = "PATTERN"
        return False
    if case_stack and case_stack[-1] == "PATTERN":
        if word == "esac":
            case_stack.pop()
        return False
    if not at_cmd:
        return False
    if case_stack and case_stack[-1] == "BODY" and word == "esac":
        case_stack.pop()
        return False
    if word == "case":
        case_stack.append("WAIT_IN")
        return False
    if _VAR_ASSIGN_RE.match(word) or word in _CMD_PREFIX_KEYWORDS or word.rsplit("/", 1)[-1] in _CMD_WRAPPERS:
        return True
    return False


def _advance_case_sep(case_stack: list[str], op: str) -> tuple[str, bool]:
    """Update *case_stack* on separator *op*; return ``(token_kind, at_cmd)``."""
    if op == ";;" and case_stack and case_stack[-1] == "BODY":
        case_stack[-1] = "PATTERN"
        return "CASE_SEP", False
    is_pat = bool(case_stack and case_stack[-1] in ("WAIT_IN", "PATTERN"))
    return ("CASE_SEP" if is_pat else "SEP"), (not is_pat)


class _ShellScanner:
    """Single-pass shell scanner yielding stripped text, quote-blanked text, and real-comment allows."""

    def __init__(self, text: str) -> None:
        self.norm, self.n = text.replace("\r\n", "\n").replace("\r", "\n"), 0
        self.n = len(self.norm)
        self.stripped: list[str] = []
        self.blanked: list[str] = []
        self.allows: list[_AllowDirective] = []
        self.stack: list[list[object]] = [["TOP", 0]]
        self.pending_heredocs: list[tuple[str, bool]] = []
        self.case_stack: list[str] = []
        self.word_buf: list[str] = []
        self.at_cmd, self.i, self.line, self.line_has_code = True, 0, 1, False

    def _flush_word(self) -> None:
        if self.word_buf:
            self.at_cmd = _advance_case_word(self.case_stack, "".join(self.word_buf), self.at_cmd)
            self.word_buf.clear()

    def emit(self, s_val: str, b_val: str | None = None, *, code: bool = False) -> None:
        self.stripped.append(s_val)
        self.blanked.append(s_val if b_val is None else b_val)
        self.i += len(s_val)
        if code:
            self.line_has_code = True

    def newline(self) -> None:
        self._flush_word()
        _, self.at_cmd = _advance_case_sep(self.case_stack, "\n")
        self.emit("\n")
        self.line += 1
        while self.pending_heredocs and self.i < self.n:
            delim, strip_tabs = self.pending_heredocs.pop(0)
            while self.i < self.n:
                nl = self.norm.find("\n", self.i)
                end = self.n if nl == -1 else nl + 1
                raw = self.norm[self.i:end]
                has_nl = raw.endswith("\n")
                blank = " " * (len(raw) - int(has_nl)) + ("\n" if has_nl else "")
                self.stripped.append(blank)
                self.blanked.append(blank)
                self.i = end
                self.line += int(has_nl)
                if (raw[:-1] if has_nl else raw).lstrip("\t" if strip_tabs else "") == delim:
                    break
        self.pending_heredocs.clear()
        self.line_has_code = False

    def step_quote(self, mode: str) -> None:
        ch = self.norm[self.i]
        if ch == "\n":
            self.newline()
        elif ch == "\\" and self.i + 1 < self.n and mode in ("DOLLAR_SQUOTE", "DQUOTE"):
            if self.norm[self.i + 1] == "\n":
                self.emit("\\\n", " \n")
                self.line, self.line_has_code = self.line + 1, False
                if mode == "DOLLAR_SQUOTE" and self.pending_heredocs:
                    self.i -= 1
                    self.stripped[-1], self.blanked[-1], self.line = "\\", " ", self.line - 1
                    self.newline()
            else:
                self.emit(self.norm[self.i:self.i + 2], "  ", code=True)
        elif (mode in ("SQUOTE", "DOLLAR_SQUOTE") and ch == "'") or (mode == "DQUOTE" and ch == '"'):
            self.emit(ch, code=True)
            self.stack.pop()
        elif mode == "DQUOTE" and (self.norm[self.i:self.i + 3] == "$((" or self.norm[self.i:self.i + 2] == "$(" or ch == "`"):
            tok, next_m = (("$((", "ARITH") if self.norm[self.i:self.i + 3] == "$((" else ("$(", "CMD_SUBST") if self.norm[self.i:self.i + 2] == "$(" else ("`", "BACKTICK"))
            self.emit(tok, code=True)
            self.stack.append([next_m, 0])
            if next_m != "ARITH":
                self.at_cmd = True
        else:
            self.emit(ch, " ", code=True)

    def step_arith(self) -> None:
        ch = self.norm[self.i]
        if ch == "\\" and self.i + 1 < self.n:
            self.emit(self.norm[self.i:self.i + 2])
            if self.norm[self.i - 1] == "\n":
                self.line, self.line_has_code = self.line + 1, False
        elif ch == "(":
            self.stack[-1][1] = int(self.stack[-1][1]) + 1
            self.emit("(")
        elif ch == ")" and int(self.stack[-1][1]) > 0:
            self.stack[-1][1] = int(self.stack[-1][1]) - 1
            self.emit(")")
        elif ch == ")" and self.norm[self.i:self.i + 2] == "))":
            self.emit("))")
            self.stack.pop()
        elif ch == "\n":
            self.emit("\n")
            self.line, self.line_has_code = self.line + 1, False
        else:
            self.emit(ch)

    def step_top(self, mode: str) -> None:
        ch, i = self.norm[self.i], self.i
        if ch == "\\" and i + 1 < self.n:
            nxt = self.norm[i + 1]
            self.emit(self.norm[i:i + 2], code=(nxt != "\n"))
            self.line += int(nxt == "\n")
        elif ch == "#" and _is_comment_start(self.norm, i):
            self._flush_word()
            nl = self.norm.find("\n", i)
            comment = self.norm[i:(self.n if nl == -1 else nl)]
            if (m := _ALLOW_DIRECTIVE_RE.match(comment)) and m.group(1) in RULES:
                self.allows.append(_AllowDirective(self.line, self.line_has_code, m.group(1), m.group(2).strip()))
            self.emit(" " * len(comment))
        elif self.norm[i:i + 2] == "$'" or ch in ("'", '"'):
            self._flush_word()
            tok = "$'" if self.norm[i:i + 2] == "$'" else ch
            self.emit(tok, code=True)
            self.stack.append(["DOLLAR_SQUOTE" if tok == "$'" else "SQUOTE" if ch == "'" else "DQUOTE", 0])
            self.at_cmd = False
        elif self.norm[i:i + 3] == "$((" or self.norm[i:i + 2] == "$(":
            self._flush_word()
            is_arith = self.norm[i:i + 3] == "$(("
            self.emit("$((" if is_arith else "$(", code=True)
            self.stack.append(["ARITH" if is_arith else "CMD_SUBST", 0])
            if not is_arith:
                self.at_cmd = True
        elif ch == "`":
            self._flush_word()
            self.emit("`", code=True)
            self.stack.pop() if mode == "BACKTICK" else self.stack.append(["BACKTICK", 0])
            self.at_cmd = (mode != "BACKTICK")
        elif ch in ("(", ")") and ((self.case_stack and self.case_stack[-1] == "PATTERN") or mode == "CMD_SUBST"):
            self._flush_word()
            if self.case_stack and self.case_stack[-1] == "PATTERN":
                if ch == ")":
                    self.case_stack[-1], self.at_cmd = "BODY", True
            else:
                depth = int(self.stack[-1][1])
                if ch == "(":
                    self.stack[-1][1] = depth + 1
                elif depth > 0:
                    self.stack[-1][1] = depth - 1
                else:
                    self.stack.pop()
            self.emit(ch, code=True)
        elif _is_arith_start(self.norm, i):
            self._flush_word()
            self.emit("((", code=True)
            self.stack.append(["ARITH", 0])
        elif self.norm[i:i + 3] == "<<<":
            self._flush_word()
            self.emit("<<<", code=True)
        elif self.norm[i:i + 2] == "<<" and (parsed := _parse_heredoc_delim(self.norm, i)) is not None:
            self._flush_word()
            self.pending_heredocs.append((parsed[0], parsed[1]))
            self.emit(self.norm[i:parsed[2]], code=True)
        elif ch == "\n":
            self.newline()
        elif self.norm[i:i + 2] in ("&&", "||", ";;") or ch in (";", "&", "|", "{", "}"):
            self._flush_word()
            op = self.norm[i:i + 2] if self.norm[i:i + 2] in ("&&", "||", ";;") else ch
            _, self.at_cmd = (None, False) if op == "}" else _advance_case_sep(self.case_stack, op)
            self.emit(op, code=True)
        elif ch in (" ", "\t"):
            self._flush_word()
            self.emit(ch)
        else:
            self.word_buf.append(ch)
            self.emit(ch, code=True)

    def run(self) -> _ScanResult:
        if self.norm.startswith("#!"):
            nl = self.norm.find("\n")
            shebang = self.norm[:(self.n if nl == -1 else nl + 1)]
            has_nl = shebang.endswith("\n")
            self.emit(shebang, " " * (len(shebang) - int(has_nl)) + ("\n" if has_nl else ""))
            self.line += int(has_nl)
        while self.i < self.n:
            mode = str(self.stack[-1][0])
            if mode in ("SQUOTE", "DOLLAR_SQUOTE", "DQUOTE"):
                self.step_quote(mode)
            elif mode == "ARITH":
                self.step_arith()
            else:
                self.step_top(mode)
        return _ScanResult("".join(self.stripped), "".join(self.blanked), tuple(self.allows))


def _scan_quoted_span(text: str, pos: int) -> tuple[str, str, int, int]:
    """Read one quoted segment (``'...'``, ``$'...'``, ``"..."``) at *pos*."""
    n, raw, unq, newlines = len(text), [], [], 0
    is_dsq = text[pos:pos + 2] == "$'"
    quote = "'" if is_dsq else text[pos]
    prefix = "$'" if is_dsq else quote
    raw.append(prefix)
    i = pos + len(prefix)
    allow_esc = is_dsq or quote == '"'
    while i < n and text[i] != quote:
        if allow_esc and text[i] == "\\" and i + 1 < n:
            raw.append(text[i:i + 2])
            if text[i + 1] == "\n":
                newlines += 1
            elif is_dsq or text[i + 1] in ('"', "\\", "$", "`"):
                unq.append(text[i + 1])
            else:
                unq.append(text[i:i + 2])
            i += 2
        else:
            newlines += int(text[i] == "\n")
            raw.append(text[i])
            unq.append(text[i])
            i += 1
    if i < n and text[i] == quote:
        raw.append(quote)
        i += 1
    return "".join(raw), "".join(unq), i, newlines


def _unquote_word(word: str) -> str:
    """Strip shell quotes and backslash escapes from a single token without raising."""
    out: list[str] = []
    i, n = 0, len(word)
    while i < n:
        if word[i] == "\\" and i + 1 < n:
            if word[i + 1] != "\n":
                out.append(word[i + 1])
            i += 2
        elif word[i:i + 2] == "$'" or word[i] in ("'", '"'):
            _, unq, i, _ = _scan_quoted_span(word, i)
            out.append(unq)
        else:
            out.append(word[i])
            i += 1
    return "".join(out)


def _split_statements_for_exports(stripped: str) -> list[list[str]]:
    """Split *stripped* shell text into statement token lists for export/unset tracking."""
    statements: list[list[str]] = []
    cur_tokens: list[str] = []
    cur_word: list[str] = []
    i, n = 0, len(stripped)
    if stripped.startswith("#!"):
        nl = stripped.find("\n")
        i = n if nl == -1 else nl + 1

    def flush_stmt() -> None:
        if cur_word:
            cur_tokens.append("".join(cur_word))
            cur_word.clear()
        if cur_tokens:
            statements.append(cur_tokens.copy())
            cur_tokens.clear()

    while i < n:
        ch = stripped[i]
        if ch == "\\" and i + 1 < n:
            if stripped[i + 1] != "\n":
                cur_word.append(stripped[i:i + 2])
            i += 2
        elif stripped[i:i + 2] == "$'" or ch in ("'", '"'):
            raw, _, i, _ = _scan_quoted_span(stripped, i)
            cur_word.append(raw)
        elif ch in (" ", "\t"):
            if cur_word:
                cur_tokens.append("".join(cur_word))
                cur_word.clear()
            i += 1
        elif ch in (";", "&", "|", "(", ")", "{", "}", "\n"):
            flush_stmt()
            i += 2 if stripped[i:i + 2] in ("&&", "||", ";;") else 1
        else:
            cur_word.append(ch)
            i += 1
    flush_stmt()
    cleaned: list[list[str]] = []
    for stmt in statements:
        while stmt and stmt[0] in ("then", "do", "else"):
            stmt = stmt[1:]
        if stmt:
            cleaned.append(stmt)
    return cleaned


def _apply_export_args(args: list[str], shell_vars: dict[str, str], exported: set[str], unexport: bool = False) -> None:
    """Process arguments of ``export`` / ``declare -x`` / ``typeset -x``."""
    for raw in args:
        if raw == "--" or (raw.startswith("-") and "=" not in raw):
            continue
        m = _VAR_ASSIGN_RE.match(raw)
        if m:
            name, val = m.group(1), _unquote_word(m.group(2))
            shell_vars[name] = val
            exported.discard(name) if unexport else exported.add(name)
        elif _IDENT_RE.match(name := _unquote_word(raw)):
            exported.discard(name) if unexport else exported.add(name)


def _track_exports(stripped: str) -> dict[str, str]:
    """Return mapping of effectively exported variable names to their final unquoted values."""
    shell_vars: dict[str, str] = {}
    exported: set[str] = set()
    for stmt in _split_statements_for_exports(stripped):
        head = _unquote_word(stmt[0])
        if head == "export":
            _apply_export_args(stmt[1:], shell_vars, exported, unexport="-n" in stmt[1:])
        elif head in ("declare", "typeset"):
            flags = [t for t in stmt[1:] if t.startswith(("-", "+"))]
            if any("x" in f for f in flags):
                _apply_export_args(stmt[1:], shell_vars, exported, unexport=any("+x" in f for f in flags))
        elif head == "unset":
            for raw in stmt[1:]:
                if not raw.startswith("-"):
                    name = _unquote_word(raw)
                    shell_vars.pop(name, None)
                    exported.discard(name)
        elif all(_VAR_ASSIGN_RE.match(tok) for tok in stmt):
            for tok in stmt:
                if (m := _VAR_ASSIGN_RE.match(tok)):
                    shell_vars[m.group(1)] = _unquote_word(m.group(2))
    return {k: shell_vars[k] for k in exported if k in shell_vars}


def _check_pager_editor(exports: dict[str, str]) -> list[ScriptFinding]:
    """Check ``PAGER`` and ``EDITOR`` rules against effective *exports*."""
    findings: list[ScriptFinding] = []
    bad_pager = [
        f"{var} (not exported)" if var not in exports else f"{var}={exports[var]!r} (expected {expected!r})"
        for var, expected in _REQUIRED_PAGER_EXPORTS
        if exports.get(var) != expected
    ]
    if bad_pager:
        findings.append(ScriptFinding("PAGER", "missing or invalid non-interactive pager exports: " + ", ".join(bad_pager), line=1))
    bad_editor = [
        f"{var} (not exported)" if var not in exports else f"{var}={exports[var]!r} (expected true, :, or /usr/bin/true)"
        for var in _REQUIRED_EDITOR_VARS
        if exports.get(var) not in _ALLOWED_EDITORS
    ]
    if bad_editor:
        findings.append(ScriptFinding("EDITOR", "missing or interactive editor exports: " + ", ".join(bad_editor), line=1))
    return findings


def _read_redir(text: str, i: int, prefix: str = "") -> tuple[str, int]:
    """Read redirection operator chars starting at *i*, prepending optional fd *prefix*."""
    start, n = i, len(text)
    while i < n and text[i] in ("<", ">", "&", "-"):
        i += 1
    return prefix + text[start:i], i


def _tokenize_blanked(blanked: str) -> list[_WordTok]:
    """Tokenize *blanked* shell text with quote/substitution parity and ``case`` pattern tracking."""
    tokens: list[_WordTok] = []
    i, n, line = 0, len(blanked), 1
    at_cmd_pos, pending_dquote, skip_next_arg = True, False, False
    paren_stack: list[tuple[str, bool, bool]] = []  # (kind, resumes_dquote, saved_cmd_pos)
    case_stack: list[str] = []  # "WAIT_IN" | "PATTERN" | "BODY"

    def push_word_state(tok: _WordTok) -> None:
        nonlocal at_cmd_pos, skip_next_arg
        if skip_next_arg:
            skip_next_arg = False
        else:
            at_cmd_pos = _advance_case_word(case_stack, tok.text, at_cmd_pos)

    def pop_subst(close_tok: str, kind: str) -> None:
        nonlocal at_cmd_pos, skip_next_arg, i, line, pending_dquote
        _, resumes_dq, at_cmd_pos = paren_stack.pop()
        tokens.append(_WordTok(close_tok, i, i + 1, line, kind))
        skip_next_arg, i = False, i + 1
        if resumes_dq:
            tok, i, line, pending_dquote = _read_word_token(blanked, i, line, in_dquote=True)
            if tok is not None:
                tokens.append(tok)
                push_word_state(tok)

    while i < n:
        ch = blanked[i]
        if ch in (" ", "\t"):
            i += 1
        elif ch == "\\" and i + 1 < n and blanked[i + 1] == "\n":
            line, i = line + 1, i + 2
        elif ch == "\n" or blanked[i:i + 2] in ("&&", "||", ";;") or ch in (";", "&", "|"):
            op = blanked[i:i + 2] if blanked[i:i + 2] in ("&&", "||", ";;") else ch
            kind, at_cmd_pos = _advance_case_sep(case_stack, op)
            tokens.append(_WordTok(op, i, i + len(op), line, kind))
            skip_next_arg, line, i = False, line + int(op == "\n"), i + len(op)
        elif blanked[i:i + 2] == "$(":
            resumes_dq, pending_dquote = pending_dquote, False
            paren_stack.append(("SUBST", resumes_dq, at_cmd_pos))
            tokens.append(_WordTok("$(", i, i + 2, line, "SUBST_OPEN"))
            at_cmd_pos, skip_next_arg, i = True, False, i + 2
        elif ch == "`":
            if paren_stack and paren_stack[-1][0] == "BACKTICK" and not pending_dquote:
                pop_subst("`", "BACKTICK_CLOSE")
            else:
                resumes_dq, pending_dquote = pending_dquote, False
                paren_stack.append(("BACKTICK", resumes_dq, at_cmd_pos))
                tokens.append(_WordTok("`", i, i + 1, line, "BACKTICK_OPEN"))
                at_cmd_pos, skip_next_arg, i = True, False, i + 1
        elif ch == "(":
            if case_stack and case_stack[-1] == "PATTERN":
                tokens.append(_WordTok("(", i, i + 1, line, "CASE_PAREN"))
            else:
                paren_stack.append(("SUBSHELL", False, at_cmd_pos))
                tokens.append(_WordTok("(", i, i + 1, line, "SUBSHELL_OPEN"))
                at_cmd_pos = True
            skip_next_arg, i = False, i + 1
        elif ch == ")":
            if case_stack and case_stack[-1] == "PATTERN":
                case_stack[-1] = "BODY"
                tokens.append(_WordTok(")", i, i + 1, line, "CASE_PAREN"))
                at_cmd_pos, skip_next_arg, i = True, False, i + 1
            elif paren_stack:
                pop_subst(")", "CLOSE_PAREN")
            else:
                tokens.append(_WordTok(")", i, i + 1, line, "CLOSE_PAREN"))
                at_cmd_pos, skip_next_arg, i = True, False, i + 1
        elif ch in ("{", "}"):
            tokens.append(_WordTok(ch, i, i + 1, line, "BRACE_OPEN" if ch == "{" else "BRACE_CLOSE"))
            at_cmd_pos, skip_next_arg, i = (ch == "{"), False, i + 1
        elif ch in ("<", ">"):
            op, end_i = _read_redir(blanked, i)
            tokens.append(_WordTok(op, i, end_i, line, "REDIR"))
            skip_next_arg, i = (op in _REDIR_WITH_ARG), end_i
        else:
            tok, i, line, pending_dquote = _read_word_token(blanked, i, line)
            if tok is not None:
                tokens.append(tok)
                if tok.kind == "REDIR":
                    skip_next_arg = True
                else:
                    push_word_state(tok)
    return tokens


def _read_dquote_body(blanked: str, i: int, line: int, buf: list[str]) -> tuple[int, int, bool]:
    """Read inside ``"..."`` until closing ``"`` or an unquoted ``$(`` / `` ` ``."""
    n = len(blanked)
    while i < n and blanked[i] != '"':
        if blanked[i:i + 2] == "$(" or blanked[i] == "`":
            return i, line, True
        if blanked[i] == "\\" and i + 1 < n:
            line += int(blanked[i + 1] == "\n")
            buf.append(blanked[i:i + 2])
            i += 2
        else:
            line += int(blanked[i] == "\n")
            buf.append(blanked[i])
            i += 1
    if i < n and blanked[i] == '"':
        buf.append('"')
        i += 1
    return i, line, False


def _read_word_token(blanked: str, i: int, line: int, *, in_dquote: bool = False) -> tuple[_WordTok | None, int, int, bool]:
    """Read one shell word (or fd-prefixed redirection) starting at *i*, handling resumed double quotes."""
    n, start, start_line = len(blanked), i, line
    buf: list[str] = []
    if in_dquote:
        i, line, paused = _read_dquote_body(blanked, i, line, buf)
        if paused:
            tok = _WordTok("".join(buf), start, i, start_line, "WORD") if buf else None
            return tok, i, line, True

    while i < n:
        c = blanked[i]
        if c in (" ", "\t", "\n", ";", "&", "|", "(", ")", "{", "}", "<", ">", "`") or (blanked[i:i + 2] == "$("):
            break
        if c == '"':
            buf.append('"')
            i, line, paused = _read_dquote_body(blanked, i + 1, line, buf)
            if paused:
                return _WordTok("".join(buf), start, i, start_line, "WORD"), i, line, True
        elif blanked[i:i + 2] == "$'" or c == "'":
            raw, _, i, nls = _scan_quoted_span(blanked, i)
            buf.append(raw)
            line += nls
        elif c == "\\" and i + 1 < n:
            if blanked[i + 1] == "\n":
                line, i = line + 1, i + 2
                break
            buf.append(blanked[i:i + 2])
            i += 2
        elif c == "$" and i + 1 < n and blanked[i + 1] == "{":
            buf.append("${")
            i, depth = i + 2, 1
            while i < n and depth > 0:
                depth += 1 if blanked[i] == "{" else -1 if blanked[i] == "}" else 0
                line += int(blanked[i] == "\n")
                buf.append(blanked[i])
                i += 1
        else:
            buf.append(c)
            i += 1
    word_text = "".join(buf)
    if word_text:
        if word_text.isdigit() and i < n and blanked[i] in ("<", ">"):
            redir, end_i = _read_redir(blanked, i, word_text)
            return _WordTok(redir, start, end_i, start_line, "REDIR"), end_i, line, False
        return _WordTok(word_text, start, i, start_line, "WORD"), i, line, False
    return None, i, line, False


def _git_command_parts(args: list[str]) -> tuple[bool, str, list[str]]:
    """Inspect *args* after ``git``; return ``(has_global_pager, subcommand, subcommand_args)``."""
    has_pager, i, n = False, 0, len(args)
    while i < n:
        arg = args[i]
        if arg == "--":
            i += 1
            break
        if arg in ("-p", "--paginate"):
            has_pager, i = True, i + 1
        elif arg in _GIT_GLOBAL_VALUE_FLAGS:
            i += 2
        elif arg.startswith("-"):
            i += 1
        else:
            return has_pager, arg, args[i + 1:]
    return (has_pager, args[i], args[i + 1:]) if i < n else (has_pager, "", [])


def _git_commit_is_noninteractive(commit_args: list[str]) -> bool:
    """True when ``git commit`` has a non-interactive message/no-edit flag."""
    for arg in commit_args:
        if arg == "--":
            break
        if arg in ("-m", "-F", "-C", "--message", "--file", "--no-edit", "--reuse-message") or arg.startswith(("--message=", "--file=", "--reuse-message=")):
            return True
        if arg.startswith("-") and not arg.startswith("--"):
            for ch in arg[1:]:
                if ch in ("m", "F", "C"):
                    return True
                if ch in ("c", "t", "u"):
                    break
    return False


def _read_is_interactive(stmt_tokens: list[str]) -> bool:
    """True when a ``read`` command has ``-p`` (e.g. ``-rp``) or ``< /dev/tty``."""
    before_dd = True
    for i, tok in enumerate(stmt_tokens[1:], start=1):
        if tok == "--":
            before_dd = False
        elif (tok.startswith("<") and "/dev/tty" in tok) or (tok in ("<", "<>") and i + 1 < len(stmt_tokens) and "/dev/tty" in stmt_tokens[i + 1]):
            return True
        elif before_dd and tok.startswith("-") and not tok.startswith("--"):
            for ch in tok[1:]:
                if ch == "p":
                    return True
                if ch in ("d", "n", "N", "t", "u"):
                    break
    return False


def _collect_statement_slice(tokens: list[_WordTok], start_idx: int) -> tuple[int, int]:
    """Return ``(char_end, next_tok_idx)`` for the current command ending before a separator/closing group."""
    depth, j = 0, start_idx
    while j < len(tokens):
        kind = tokens[j].kind
        if kind in ("SUBST_OPEN", "SUBSHELL_OPEN"):
            depth += 1
        elif kind == "CLOSE_PAREN":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and kind in ("SEP", "CASE_SEP", "BRACE_CLOSE"):
            break
        j += 1
    return (tokens[j - 1].end if j > start_idx else tokens[start_idx].end), j


def _is_function_header(tokens: list[_WordTok], idx: int) -> int | None:
    """If *tokens[idx:]* starts a shell function definition, return index of its opening ``{`` token."""
    n, word, j = len(tokens), tokens[idx].text, None
    if word == "function" and idx + 1 < n and tokens[idx + 1].kind == "WORD":
        j = idx + 2 + (2 if idx + 3 < n and tokens[idx + 2].kind == "SUBSHELL_OPEN" and tokens[idx + 3].kind == "CLOSE_PAREN" else 0)
    elif _FUNC_PAREN_RE.match(word):
        j = idx + 1
    elif _IDENT_RE.match(word) and idx + 2 < n and tokens[idx + 1].kind == "SUBSHELL_OPEN" and tokens[idx + 2].kind == "CLOSE_PAREN":
        j = idx + 3
    if j is None:
        return None
    while j < n and tokens[j].text == "\n":
        j += 1
    return j if j < n and tokens[j].kind == "BRACE_OPEN" else None


def _scan_commands(stripped: str, blanked: str) -> list[ScriptFinding]:
    """Scan tokenized *blanked* commands (and *stripped* spans for ``git``) for ``VIEWER`` and ``PROMPTS``."""
    tokens = _tokenize_blanked(blanked)
    findings: list[ScriptFinding] = []
    prompts: list[tuple[int, str]] = []
    interactive_commits: list[int] = []
    at_cmd_pos, subst_stack = True, []
    func_brace_depth, pending_func_brace_idx, skip_next_arg = 0, None, False
    idx, n = 0, len(tokens)

    while idx < n:
        tok = tokens[idx]
        if pending_func_brace_idx is not None and idx == pending_func_brace_idx:
            func_brace_depth, pending_func_brace_idx, at_cmd_pos, idx = 1, None, True, idx + 1
            continue
        if tok.kind == "BRACE_OPEN":
            func_brace_depth, at_cmd_pos = func_brace_depth + int(func_brace_depth > 0), True
        elif tok.kind == "BRACE_CLOSE":
            func_brace_depth, at_cmd_pos = func_brace_depth - int(func_brace_depth > 0), False
        elif tok.kind in ("SEP", "CASE_SEP", "CASE_PAREN"):
            at_cmd_pos = (tok.kind == "SEP") or (tok.kind == "CASE_PAREN" and tok.text == ")")
            skip_next_arg = False
        elif tok.kind in ("SUBST_OPEN", "SUBSHELL_OPEN", "BACKTICK_OPEN"):
            subst_stack.append(at_cmd_pos)
            at_cmd_pos, skip_next_arg = True, False
        elif tok.kind in ("CLOSE_PAREN", "BACKTICK_CLOSE"):
            at_cmd_pos, skip_next_arg = (subst_stack.pop() if subst_stack else True), False
        elif tok.kind == "REDIR":
            skip_next_arg = tok.text in _REDIR_WITH_ARG
        elif skip_next_arg:
            skip_next_arg = False
        elif at_cmd_pos:
            word = tok.text
            if func_brace_depth == 0 and pending_func_brace_idx is None and (brace_idx := _is_function_header(tokens, idx)) is not None:
                pending_func_brace_idx, at_cmd_pos, idx = brace_idx, False, idx + 1
                continue
            if _VAR_ASSIGN_RE.match(word) or word in _CMD_PREFIX_KEYWORDS:
                idx += 1
                continue
            base = word.rsplit("/", 1)[-1]
            if base in _CMD_WRAPPERS:
                j = idx + 1
                while j < n and tokens[j].kind == "WORD" and tokens[j].text.startswith("-"):
                    j += 1
                idx = j
                continue
            at_cmd_pos = False
            if base in _VIEWER_COMMANDS:
                findings.append(ScriptFinding("VIEWER", f"interactive viewer/editor '{word}' in command position", line=tok.line))
            elif _VIEWER_VAR_RE.match(word):
                findings.append(ScriptFinding("VIEWER", f"viewer/editor variable '{word}' in command position", line=tok.line))
            if base == "git":
                end_pos, _ = _collect_statement_slice(tokens, idx)
                stmts = _split_statements_for_exports(stripped[tok.start:end_pos])
                git_tokens = [_unquote_word(t) for t in stmts[0]] if stmts else ["git"]
                has_pager, subcmd, subargs = _git_command_parts(git_tokens[1:])
                if has_pager:
                    findings.append(ScriptFinding("VIEWER", "git pager flag (-p/--paginate) used", line=tok.line))
                if func_brace_depth == 0 and subcmd == "commit" and not _git_commit_is_noninteractive(subargs):
                    prompts.append((tok.line, "git commit"))
                    interactive_commits.append(tok.line)
            elif func_brace_depth == 0:
                if word == "read":
                    _, next_idx = _collect_statement_slice(tokens, idx)
                    if _read_is_interactive([t.text for t in tokens[idx:next_idx] if t.kind in ("WORD", "REDIR")]):
                        prompts.append((tok.line, "read"))
                elif word in ("confirm", "ask", "ask_word"):
                    prompts.append((tok.line, word))
                elif word == "select" and idx + 1 < n and tokens[idx + 1].kind == "WORD" and _IDENT_RE.match(tokens[idx + 1].text):
                    prompts.append((tok.line, "select"))
        idx += 1

    if interactive_commits and len(prompts) == 1:
        findings.append(ScriptFinding("PROMPTS", "interactive git commit without -m/-F/--no-edit/-C/--reuse-message", line=interactive_commits[0]))
    elif len(prompts) > 1:
        summary = ", ".join(f"{kind} (line {ln})" for ln, kind in prompts)
        findings.append(ScriptFinding("PROMPTS", f"{len(prompts)} interactive prompts found (at most 1 allowed): {summary}", line=prompts[1][0]))
    return findings


def _apply_allows(findings: list[ScriptFinding], allows: tuple[_AllowDirective, ...]) -> list[ScriptFinding]:
    """Attach ``allowed_reason`` to findings matched by explicit real-comment allow directives."""
    if not allows or not findings:
        return findings
    inline_viewer: dict[int, str] = {}
    next_viewer: dict[int, str] = {}
    global_allows: dict[str, str] = {}
    for a in allows:
        if a.rule == "VIEWER":
            (inline_viewer if a.is_inline else next_viewer).setdefault(a.line if a.is_inline else a.line + 1, a.reason)
        else:
            global_allows.setdefault(a.rule, a.reason)
    return [
        ScriptFinding(f.rule, f.message, r, f.line)
        if (r := (inline_viewer.get(f.line) or next_viewer.get(f.line) or "") if f.rule == "VIEWER" else global_allows.get(f.rule, ""))
        else f
        for f in findings
    ]


def check_text(text: str, *, name: str = "<script>") -> list[ScriptFinding]:
    """Check shell script *text* against ``PROMPTS``, ``PAGER``, ``EDITOR``, and ``VIEWER``.

    Args:
        text: Raw shell script contents.
        name: Label for diagnostics (kept for caller parity).

    Returns:
        List of :class:`ScriptFinding` records (both unallowed findings and ``ALLOWED`` records).
    """
    _ = name
    scan = _ShellScanner(text).run()
    findings = _check_pager_editor(_track_exports(scan.stripped))
    findings.extend(_scan_commands(scan.stripped, scan.blanked))
    return _apply_allows(findings, scan.allows)


def check_path(path: Path | str) -> list[ScriptFinding]:
    """Read *path* as UTF-8 and return :func:`check_text` findings.

    Args:
        path: Path to a shell script file.

    Returns:
        List of :class:`ScriptFinding` records.
    """
    p = Path(path)
    return check_text(p.read_text(encoding="utf-8"), name=str(p))


def _resolve_targets(raw_paths: list[str]) -> tuple[list[Path], str | None]:
    """Expand files and directories (``rglob('*.sh')`` sorted); return ``(files, error_msg)``."""
    if not raw_paths:
        return [], "usage: python -m agentteams.operator_script_check FILE_OR_DIR [...]"
    files: list[Path] = []
    for raw in raw_paths:
        p = Path(raw)
        if not p.exists():
            return [], f"path not found: {raw}"
        if p.is_dir():
            found = sorted(f for f in p.rglob("*.sh") if f.is_file())
            if not found:
                return [], f"no *.sh scripts found in directory: {raw}"
            files.extend(found)
        elif p.is_file():
            files.append(p)
        else:
            return [], f"not a regular file or directory: {raw}"
    return files, None


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for checking operator shell scripts.

    Args:
        argv: CLI arguments (defaults to ``sys.argv[1:]``).

    Returns:
        ``0`` when all scripts are clean (or all findings are explicitly ``ALLOWED``),
        ``1`` when one or more unallowed findings exist,
        ``2`` when arguments are missing or a target cannot be resolved/read.
    """
    parser = argparse.ArgumentParser(
        prog="python -m agentteams.operator_script_check",
        description="Check operator shell scripts for interactive prompts, pagers, editors, and viewers.",
    )
    parser.add_argument("paths", nargs="*", metavar="FILE_OR_DIR", help="Script file(s) or directory(ies) to check.")
    args = parser.parse_args(argv)

    files, err = _resolve_targets(args.paths)
    if err is not None:
        print(f"error: {err}", file=sys.stderr)
        return 2

    has_unallowed = False
    for path in files:
        try:
            findings = check_path(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"error: could not read {path}: {exc}", file=sys.stderr)
            return 2
        for finding in findings:
            if finding.allowed_reason:
                print(f"{path}:{finding.line}: ALLOWED [{finding.rule}] {finding.message} (reason: {finding.allowed_reason})")
            else:
                has_unallowed = True
                print(f"{path}:{finding.line}: FAIL [{finding.rule}] {finding.message}")

    if not has_unallowed:
        print(f"OK: checked {len(files)} script(s)")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
