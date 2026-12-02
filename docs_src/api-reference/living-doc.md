# `living_doc` — Living-Document Conformance

> *Source: `agentteams/living_doc.py`*

Constitutional Rule 7 says agent documentation "must not accumulate stale content."
This module finds the one violation of that rule which is unambiguously detectable:
**dated content in unfenced agent prose** — snapshots, archaeology and fix logs that
record a moment rather than a standing instruction.

Carved out of [`audit.py`](audit.md) to hold that module under the CH-07 line ceiling.

## Why the scope is *unfenced* prose only

A date inside an [`AGENTTEAMS:*` fence](fences.md) is module-generated and expected — build
timestamps, threat-intelligence snapshots, work-summary tables. A date in prose the
operator wrote is the thing Rule 7 forbids.

That distinction is what makes the check worth having. Scanning **all** agent prose
produced 65 signals at roughly 1.5% precision; restricting to unfenced prose produced
1 signal at 100%. The gate for shipping this check was that a hit means something, and
only the narrow scope cleared it.

## API

### `unfenced_spans(text) -> list[tuple[int, int]]`

Return the regions of *text* that lie **outside** every `AGENTTEAMS:BEGIN … END`
fence.

**Args:**

- `text` (`str`) — Full document text.

**Returns:** `list[tuple[int, int]]` — `(start, end)` character-offset spans, in document order.

### `find_dated_prose(file_map, agent_ext=".agent.md") -> list[tuple[str, str, str]]`

Find dated content in unfenced prose across a set of documents. Scoped to agent
files: paths ending in `.agent.md`, and files directly in the agents directory
that end in `agent_ext` (so a Claude, Goose or Codex team is checked when the
audit passes its extension). `README.md` and the instruction files never count,
and paths containing `references/` or `.reference.` are excluded. In a recipe or
TOML agent only the learned-notes block and the Project-Specific regions are
read; the rest of the file is structure, not prose.

**Args:**

- `file_map` (`dict[str, str]`) — `{path: content}`, paths relative to the agents directory.
- `agent_ext` (`str`) — the framework's agent-file extension (`.agent.md`, `.md`, `.yaml`, `.toml`).

**Returns:** `list[tuple[str, str, str]]` — `(path, matched_date, containing_line)` per
finding.

## Constants

- `FENCE_RE` — Matches `AGENTTEAMS:BEGIN`/`END` markers, used to compute the unfenced
  complement.
- `DATE_RE` — Matches the date forms that appear in practice (ISO `2026-07-29`).

## Integration

`audit.py` registers each finding as a `WARNING` with code `LIVING-DOC`, whose message
names the policy and directs the fix — *move it to a reference file* — rather than
merely reporting the match. Findings are advisory: a warning never fails a build.

Exercised by `tests/test_living_doc_and_cycles.py`.

## See also

- [`feature_audit`](feature-audit.md) — a sibling conformance check that likewise reports rather than gates.
