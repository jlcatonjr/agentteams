# `fences` — AgentTeamsModule

[Section-fencing](../section-fencing-guide.md) internals: the `AGENTTEAMS:BEGIN/END` regexes, `MergeResult`, fenced-region
extraction, the fenced-content merge, shrink detection, and lost-fence sidecars.

> *Source: `agentteams/fences.py`*

---

Carved from [`emit.py`](emit.md) (CH-07 line ceiling) and re-exported there, so `drift`, [`fence_inject`](fence-inject.md),
and tests resolve these symbols from `agentteams.emit` unchanged.

## Key surface
- `MergeResult` — outcome of a single fenced-content merge (replaced/added/orphaned/preserved
  sections, parse errors, shrink notices, lost-fence bodies).
- `_extract_fenced_regions(content)` — map of `section_id → fenced body` (or an error string). It parses with
  `unfenced.validate_fences(content, orphan_end="ignore")`, the parser the `--term-check` gate also uses
  (strictly), so both judge a file's fences alike.
- `unfenced.validate_fences(text, *, orphan_end="refuse")` — the fences as `FenceSpan` character offsets
  (`sid`, `start`, `body_start`, `body_end`, `end`), or the first problem: a nested BEGIN, a mismatched END, an
  unclosed BEGIN, a repeated section id, and (unless `orphan_end="ignore"`) an END outside any fence.
  `unfenced.FENCE_BEGIN_RE` / `FENCE_END_RE` are the public marker patterns (the `_`-prefixed names remain as
  aliases for one release).
- `_merge_fenced_content(...)` — re-render only the template-owned fenced regions, preserving
  user content outside fences; honors the shrink policy.
- `_detect_fence_shrink(...)` — heuristic that flags a regenerated fence body as materially
  shorter / less specific than the on-disk body (list-item / path / backtick-ident loss).
- `_write_lost_fence_sidecars(...)` — persist pre-merge bodies of shrunk fences for recovery.
- `redact_live_data(text)` — blanks the parts of a rendered file that legitimately differ on every
  run (live-feed fence bodies, the `Generated at:` stamp) so snapshot/golden comparisons can cover
  the rest of the file byte-for-byte.
