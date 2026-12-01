# `term_governance` **(beta)**

agentteams' own register of governance terms and the two checks it runs over the shipped templates (issue
#548). The module is **beta**: outside SemVer (see `STABILITY.md`). Standard library only; it writes nothing.

> *Source: `agentteams/term_governance.py`; register: `agentteams/data/governance-terms.json`*

---

## The register and the checks

`agentteams/data/governance-terms.json` is agentteams' own register of governance terms, in the neutral schema:
the six senses of "tier" (`authority tier`, `source tier`, `fetch tier`, `capture tier`, `risk tier`,
`rule tier`), `governed workspace`, and the principles C-1 to C-5. `agentteams.term_governance` runs two checks
over the shipped templates (`agentteams/templates/**/*.template.md`) only; a generated team keeps using
`--term-check` with its own register. `tests/test_term_governance.py` runs them on every test run, and
`python -m agentteams.term_governance [TEMPLATES_DIR]` prints the findings (exit `1` on any).

- **Register and bare tiers** (`GOVREG`, `TIER`). Every required term needs an entry with a definition. A tier
  number written without its qualifier ("Tier 2") is read as the authority sense, so it may appear only in the
  templates the register's `allow` list names for `authority-tier`. Anywhere else it is a finding, and the
  fix is the qualifier ("risk tier 2"). Text in a code span is a quoted literal and is not read.
- **Restatement identity** (`RESTATE`). Text between `<!-- term-restatement: C-5 -->` and
  `<!-- /term-restatement -->` must be byte-identical to that principle's bullet in the fenced
  `constitutional_core` of `copilot-instructions.template.md` and `orchestrator.template.md`, which must agree
  with each other. A plain citation, "(C-5)", is not a restatement. A copy the module lists as marked (the C-5
  bullet of the instruction-authority reference) that loses its markers is a finding too.

```python
check_templates(root=TEMPLATES, register=REGISTER) -> list[tuple[str, str]]
register_findings(reg: dict) -> list[tuple[str, str]]
bare_tier_findings(root: Path, reg: dict) -> list[tuple[str, str]]
restatement_findings(root: Path) -> list[tuple[str, str]]
canonical_principle(text: str, pid: str) -> str | None
```

The ceiling is the same as the term index's: an unmarked paraphrase of a principle passes, and a qualified
label is trusted to be used in its sense.

## See also

- [`term_index`](term-index.md): the register schema and the matcher this builds on.
