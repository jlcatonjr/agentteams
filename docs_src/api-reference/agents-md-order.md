# `agents_md_order` — governance first in an existing AGENTS.md

> *Source: `agentteams/agents_md_order.py`* (integrity-pinned)

Antigravity reads only the first 24,000 bytes of `AGENTS.md` (`rules_projection.ANTIGRAVITY_BUDGET_BYTES`). A new file
puts governance first; `--update --merge` never reorders an existing one. This module is the opt-in move behind
[`--reorder-agents-md`](../cli-reference.md#-reorder-agents-md), and the position check behind the `--doctor` warning.

| Name | What |
|---|---|
| `GOVERNANCE_FENCE_IDS` | The seven governance fence ids, in the template's order. A test compares them with the template and with a fresh render. |
| `run_reorder_agents_md(project, *, dry_run=False, accept_truncated_project_rules=False) -> int` | The command. `0` on success or nothing to do, `1` on a refusal (nothing written). |
| `reorder(text) -> Reordered` | The new text, the ids moved, and one line per piece of text separated from a rule. `ValueError` when the text cannot be moved safely. Reordering the result again changes nothing. |
| `verify_reorder(old, new) -> None` | Checks, from the two texts alone, that only the governance sections moved. Raises `ValueError` on any other difference, blank lines included. The only addition it accepts is the one blank line `reorder` adds where two pieces of text would otherwise run together. |
| `movable_fences(text) -> list[FenceSpan]` | The strict parse (`unfenced.validate_fences`) plus the move's own refusals: misspelled markers, shared lines, code blocks, open comments, another tool's marked block. |
| `in_place(text) -> bool` | Whether governance already precedes every other fence, in order, within the limit. Unfenced text between the sections is then left alone. |
| `governance_ends(text)`, `governance_overruns(text) -> list[tuple[str, int]]` | Where each governance section ends, in bytes, and those that end past the limit. |
| `sections_past_limit(text) -> list[SectionEnd]` | Every other section that ends past the limit, whether it holds the project's own rules, and the byte span of each guarded line: the write policy, and unfenced text other than the exact notes and headings agentteams generates. The move may not put such a line, or cut it further, past the limit without `--accept-truncated-project-rules`, unless it already started past it. A section with nothing but a generated note is neither. |
| `Reordered`, `SectionEnd` | The result tuples: `text`, `moved`, `separated`; and `name`, `end`, `project_rules`, `guarded`. |
| `REORDER_FLAG`, `ACCEPT_FLAG` | `"--reorder-agents-md"` and `"--accept-truncated-project-rules"`. |

The file is read, backed up and written by [`orphan_fences`](orphan-fences.md)'s `read_agents_md` and
`backup_and_replace`. A file counts as agentteams' own when it starts with a generated notice, or, for a render older than
the notices, when it holds at least one governance section.
