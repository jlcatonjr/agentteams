# `control_plane_field` — AgentTeamsModule

The brief field `control_plane_protect`: opt-in control-plane write protection for every framework a brief renders, without the orchestrator-only tool narrowing.

> *Source: `agentteams/control_plane_field.py`*

---

## Why the field exists

`write_policy: "orchestrator-only"` scoped by `write_policy_frameworks` leaves a natively rendered framework outside the list without the control-plane write protection, while a hub sync of the same brief protects it. Setting `"control_plane_protect": true` in the brief turns the protection on for every framework the brief renders.

The field only ever adds protection. It is read with `is True`, so `false` behaves exactly like an absent field, and a manifest built from a brief without the field stays byte-identical. The protection is emitted only with an OS sandbox; on a cooperative team (no sandbox requested) the field has no effect, and `--doctor` says so.

## Public API

### `FIELD`

The brief and team-manifest key, `"control_plane_protect"`.

### `checked_value(brief)`

Return `True` only when the brief sets the field to the JSON boolean `true`; `False` when it is absent or `false`. Raises `ValueError` naming the field for any value that is not a boolean (`"true"`, `0`, `1`, `null`).

### `manifest_fields(brief)`

Return the entries to merge into the team manifest: `{"control_plane_protect": True}` when the field is set, otherwise `{}`. Raises `ValueError` as `checked_value` does.

### `doctor_lines(brief, frameworks)`

Return the `--doctor` notices for the field, as WARN and INFO lines (never a FAIL):

- `write_policy: "orchestrator-only"` is scoped away from a framework rendered here and the field is not set, so that framework's control plane is unprotected natively.
- The field is set but the brief requests no OS sandbox, so it has no effect.
- The field is set on a framework the orchestrator-only runner does not cover: deny rules are emitted for Claude and Goose, nothing changes for Codex (its confined runner already protects `.agentteams`), and the field is advisory where no rule is emitted (for example Grok).

Raises `ValueError` for a non-boolean field or an invalid `privilege_profile` / `os_sandbox`.
