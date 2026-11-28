# `slugs`

The shared slug and safe-name checks. Two spellings recur across the package: an **agent slug** (lower-case
letters, digits and hyphens, not starting with a hyphen) and a **safe name** (letters, digits, `.`, `_` and `-`,
not starting with punctuation; the CAI and canonical-format slugs that become path components). A stdlib-only
leaf. Integrity-pinned, because pinned gates (`sandbox_tokens`, `sandbox_state`, `wasm_config`, the adopt merge
gate, the Codex WASM gate) import it.

Both patterns carry no `^`/`$` anchors and are applied with `fullmatch` only: `re.match` with a `$`-anchored
pattern accepts `"agent\n"`, because `$` also matches just before a final newline.

> *Source: `agentteams/slugs.py`*

## Constants

- `AGENT_SLUG_RE` — `[a-z0-9][a-z0-9-]*`.
- `SAFE_NAME_RE` — `[A-Za-z0-9][A-Za-z0-9._-]*`.

## Functions

### `is_agent_slug(value, *, max_len=None)`

True when `value` is a `str` and the whole string is an agent slug no longer than `max_len` (no cap when
`None`). `sandbox_handoff` caps at 80, the `--framework wasm` team loader at 64.

### `is_safe_name(value)`

True when `value` is a `str` and the whole string matches `SAFE_NAME_RE`.

## Local patterns kept on purpose

`cli/routing_at_risk` keeps its own capped slug, because the same fragment is composed into its mention
patterns; `update_lock` keeps its own, because it validates a comma-joined slug list.
