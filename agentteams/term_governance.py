"""term_governance.py — the governance term register and its two checks over agentteams' templates (#548 PR B; beta).

**Status: beta** (outside SemVer; see ``STABILITY.md``). The register is ``agentteams/data/governance-terms.json``
(schema ``agentteams-term-register``, read by :mod:`agentteams.term_index`). It reads templates only; a generated
team is checked with ``agentteams --term-check`` against its own register.

The two checks:

* **Register and bare tiers.** Every term in :data:`REQUIRED` needs an entry with a definition. "Tier" has
  several senses; only the authority sense may be written bare ("Tier 2"), and only in the templates the
  register's ``allow`` list names for ``authority-tier``. Everywhere else a tier number carries its qualifier
  ("source tier 1", "risk tier 2"), the first word of a ``* tier`` label. Text in a code span is a quoted
  literal and is not read.
* **Restatement identity.** Text between ``<!-- term-restatement: C-n -->`` and ``<!-- /term-restatement -->``
  must be byte-identical to that principle's bullet in the fenced ``constitutional_core`` of
  :data:`CORE_FILES`, and the core files must agree with each other. A plain citation, "(C-5)", is not a
  restatement. Every copy listed in :data:`MARKED` must carry its markers, so deleting them is a finding
  rather than a silent opt-out.

CEILING (do not soften): matching finds forms, not senses. An unmarked paraphrase of a principle passes, and a
qualified label is trusted to be used in its sense. Python: >=3.11; 3.10 best-effort, not tested.
Standard library only; nothing here writes a file.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from agentteams.term_index import NEUTRAL_SCHEMA, register_text_problems

__all__ = ["CORE_FILES", "MARKED", "REGISTER", "REQUIRED", "TEMPLATES", "bare_tier_findings", "canonical_principle",
           "check_templates", "load_register", "register_findings", "restatement_findings"]

_HERE = Path(__file__).resolve().parent
REGISTER = _HERE / "data" / "governance-terms.json"
TEMPLATES = _HERE / "templates"
REQUIRED = ("authority-tier", "source-tier", "fetch-tier", "capture-tier", "risk-tier", "rule-tier",
            "governed-workspace", "c-1", "c-2", "c-3", "c-4", "c-5")
#: The templates whose fenced ``constitutional_core`` holds the canonical text of C-1..C-5.
CORE_FILES = ("copilot-instructions.template.md", "universal/orchestrator.template.md")
#: Restatements that must stay marked: template -> principle ids.
MARKED = {"universal/instruction-authority.reference.template.md": ("C-5",)}

_TIER = re.compile(r"\btiers?[ -]?(?=\d)", re.IGNORECASE)
_WORD_BEFORE = re.compile(r"([A-Za-z]+)[ -]$")
_CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1", re.DOTALL)
_CORE = re.compile(r"<!-- AGENTTEAMS:BEGIN constitutional_core v=\d+ -->\n(.*?)<!-- AGENTTEAMS:END constitutional_core -->",
                   re.DOTALL)
_OPEN = re.compile(r"<!-- term-restatement: (\S+) -->\n")
_CLOSE = "<!-- /term-restatement -->"


def load_register(path: Path = REGISTER) -> dict:
    """Read the governance register.

    Args:
        path: The register file.

    Returns:
        The parsed register.

    Raises:
        OSError: The file cannot be read.
        ValueError: It is not JSON, or not a JSON object.
    """
    reg = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(reg, dict):
        raise ValueError("the governance register is not a JSON object")
    return reg


def register_findings(reg: dict) -> list[tuple[str, str]]:
    """Schema problems, plus every required term that is missing or has no definition.

    Args:
        reg: The parsed register.

    Returns:
        ``(code, message)`` findings; ``SCHEMA`` (and the term index's other load codes) or ``GOVREG``.
    """
    if reg.get("schema") != NEUTRAL_SCHEMA:
        return [("SCHEMA", f"the governance register must use the schema {NEUTRAL_SCHEMA!r}")]
    found = list(register_text_problems(reg))
    terms = {t.get("id"): t for t in reg.get("terms", []) if isinstance(t, dict)}
    for tid in REQUIRED:
        term = terms.get(tid)
        if term is None or not str(term.get("definition", "")).strip():
            found.append(("GOVREG", f"required term '{tid}' has no register entry with a definition"))
    return found


def _templates(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.template.md") if p.is_file() and not p.is_symlink())


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def bare_tier_findings(root: Path, reg: dict) -> list[tuple[str, str]]:
    """Every tier number with no sense qualifier, in a template where a bare tier is not the authority sense.

    Args:
        root: The templates directory.
        reg: The parsed register (its ``* tier`` labels and ``authority-tier`` allow entries).

    Returns:
        ``("TIER", message)`` findings.
    """
    qualifiers = {t["label"].split()[0].lower() for t in reg.get("terms", [])
                  if isinstance(t, dict) and str(t.get("label", "")).lower().endswith(" tier")}
    bare_ok = {a.get("file") for a in reg.get("allow", []) if isinstance(a, dict) and a.get("term") == "authority-tier"}
    found = []
    for path in _templates(root):
        rel = path.relative_to(root).as_posix()
        if rel in bare_ok:
            continue
        text = _CODE_SPAN.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), path.read_text(encoding="utf-8"))
        for m in _TIER.finditer(text):
            word = _WORD_BEFORE.search(text[max(0, m.start() - 40):m.start()])
            if not (word and word.group(1).lower() in qualifiers):
                found.append(("TIER", f"{rel}:{_line(text, m.start())}: a bare tier number outside the authority "
                                      f"sense; qualify it ({', '.join(sorted(q + ' tier' for q in qualifiers))})"))
    return found


def canonical_principle(text: str, pid: str) -> str | None:
    """One principle's bullet in the fenced ``constitutional_core`` of a template.

    Args:
        text: The template text.
        pid: The principle id, ``C-1`` to ``C-5``.

    Returns:
        The bullet, from ``- **C-n `` to the line before the next bullet or the fence end, with its final line
        break; ``None`` when the fence or the bullet is absent.
    """
    core = _CORE.search(text)
    if not core:
        return None
    lines, out = core.group(1).splitlines(keepends=True), []
    for line in lines:
        if out and (line.startswith("- ") or not line.strip()):
            break
        if out or line.startswith(f"- **{pid} "):
            out.append(line)
    return "".join(out) or None


def restatement_findings(root: Path) -> list[tuple[str, str]]:
    """Marked restatements that differ from the fenced core, and fenced cores that differ from each other.

    Args:
        root: The templates directory.

    Returns:
        ``("RESTATE", message)`` findings.
    """
    cores = {rel: (root / rel).read_text(encoding="utf-8") for rel in CORE_FILES if (root / rel).is_file()}
    found = [("RESTATE", f"{rel}: the core file is missing") for rel in CORE_FILES if rel not in cores]
    canon: dict[str, str | None] = {}
    for pid in sorted({p for ids in MARKED.values() for p in ids} | {f"C-{n}" for n in range(1, 6)}):
        copies = {rel: canonical_principle(text, pid) for rel, text in cores.items()}
        if None in copies.values() or len(set(copies.values())) > 1:
            found.append(("RESTATE", f"{pid}: the fenced constitutional cores ({', '.join(CORE_FILES)}) are missing "
                                     "it or disagree"))
        canon[pid] = next(iter(copies.values()), None)
    for path in _templates(root):
        rel, text = path.relative_to(root).as_posix(), path.read_text(encoding="utf-8")
        seen = set()
        for m in _OPEN.finditer(text):
            pid, end = m.group(1), text.find(_CLOSE, m.end())
            where = f"{rel}:{_line(text, m.start())}"
            seen.add(pid)
            if pid not in canon:
                found.append(("RESTATE", f"{where}: unknown principle {pid!r} in a term-restatement marker"))
            elif end < 0 or _OPEN.search(text, m.end(), end):
                found.append(("RESTATE", f"{where}: the {pid} restatement has no closing marker"))
            elif text[m.end():end] != canon[pid]:
                found.append(("RESTATE", f"{where}: the marked {pid} restatement differs from the fenced "
                                         "constitutional core; copy the core's bullet exactly"))
        found += [("RESTATE", f"{rel}: the {pid} restatement lost its term-restatement markers")
                  for pid in MARKED.get(rel, ()) if pid not in seen]
    return found


def check_templates(root: Path = TEMPLATES, register: Path = REGISTER) -> list[tuple[str, str]]:
    """Run both checks over a templates directory.

    Args:
        root: The templates directory.
        register: The governance register.

    Returns:
        Every finding, ``(code, message)``; empty when the templates pass.

    Raises:
        OSError: A file cannot be read.
        ValueError: The register is not a JSON object.
    """
    reg = load_register(register)
    return register_findings(reg) + bare_tier_findings(root, reg) + restatement_findings(root)


def main(argv: list[str] | None = None) -> int:
    """``python -m agentteams.term_governance [TEMPLATES_DIR]``: print the findings.

    Args:
        argv: Arguments; the optional templates directory.

    Returns:
        0 when nothing is found, 1 on a finding.
    """
    args = sys.argv[1:] if argv is None else argv
    found = check_templates(Path(args[0]) if args else TEMPLATES)
    for code, msg in found:
        print(f"  DEFECT[{code}] {msg}")
    print(f"governance terms: {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
