"""front_matter_merge.py — three-way merge of a generated file's YAML front matter.

Carved out of ``fences`` on the third CH-07 breach of the day. The seam is not arbitrary: front
matter is the one part of a generated file that **cannot be fenced**, because YAML must be the
literal first bytes and a fence marker is an HTML comment. It therefore needs an entirely
different mechanism — a three-way comparison against the last-emitted baseline — and that
mechanism shares nothing with the fence machinery beyond two regexes.

Splitting here means "why is front matter handled differently?" is answered by the module
boundary and this docstring, rather than reconstructed from a thousand-line file.

``fences`` re-exports these names, so no existing import changed.
"""

from __future__ import annotations

import re

#: Matches the whole YAML front-matter block, including its delimiters.
_YAML_FM_RE = re.compile(r"^(---\n.+?\n---\n)", re.DOTALL)

#: Matches a top-level `key: value` line inside a front-matter block.
_FM_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(.*)$", re.MULTILINE)


#: Front-matter keys excluded from drift reporting because they are project-interpolated by
#: construction: every generated file's `name`/`description` embeds {PROJECT_NAME}, so they
#: differ between template and render in EVERY file. Reporting them would make the notice fire
#: universally, and a notice that fires on everything gets muted — which is the same silence
#: this detection exists to end.
_DRIFT_EXEMPT_FRONT_MATTER_KEYS: frozenset[str] = frozenset({"name", "description"})

#: Matches a top-level `key: value` line inside a YAML front-matter block. Deliberately not a
#: YAML parse: front matter here is flat scalars plus inline lists, PyYAML is a test-only
#: dependency, and this module is on the stdlib-only base install path.
_FM_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(.*)$", re.MULTILINE)


def _front_matter_keys(content: str) -> dict[str, str]:
    """Return the top-level front-matter keys of ``content`` mapped to their raw values.

    A block-style value (``key:`` alone on its line, with indented lines below it — the shape
    ``agents:``/``handoffs:`` render in whenever the list is non-trivial) is captured in full,
    not just its first line. A single-line regex applied to the whole block, as this function
    used before, matches only the ``key:`` line itself: ``(.*)`` stops at end-of-line, and the
    indented continuation lines don't start with a letter, so they never become part of the
    match. That silently produced ``{"agents": ""}`` — an empty value indistinguishable from a
    genuinely-empty key — which then round-tripped straight back out through
    :func:`_render_front_matter` and blanked the block on disk the moment any *other*
    front-matter key changed on the same file (issue #131). Scanning line-by-line and
    accumulating each key's indented continuation lines keeps the block's raw text intact so it
    round-trips unchanged when nothing about it actually differs.

    Args:
        content: A full file body, with or without a YAML front-matter block.

    Returns:
        ``{key: raw_value}`` for the first front-matter block, or ``{}`` when there is none. A
        block-style value's raw text is prefixed with ``\\n`` (its continuation lines, verbatim)
        so :func:`_render_front_matter` can tell it apart from a same-line scalar.
    """
    match = _YAML_FM_RE.match(content)
    if not match:
        return {}
    # match.group(1) is "---\n<body>\n---\n"; splitting on "\n" always leaves the opening
    # delimiter at index 0 and the closing delimiter followed by a trailing "" at the end.
    body_lines = match.group(1).split("\n")[1:-2]

    keys: dict[str, str] = {}
    current_key: str | None = None
    current_scalar = ""
    block_lines: list[str] = []

    def _flush() -> None:
        if current_key is None:
            return
        # A line only proves this key is block-style if it is INDENTED and carries real
        # (non-blank) content — a genuine YAML block item is always indented under its key.
        # Two failure modes were found under adversarial review of earlier versions of this
        # fix, both from treating any non-key line as block-content proof:
        #   - a blank line trailing a same-line scalar (`name: A\n\ntools: [...]`) — `[""]`
        #     is truthy, so `name` flipped into a phantom empty block;
        #   - an unindented comment line trailing a same-line scalar (`name: A\n# note\n
        #     tools: [...]`) — non-blank but not part of any block, same phantom-block result.
        # Both discarded the scalar's real value, reproducing the exact class of loss this
        # function exists to close. Blank or comment lines that genuinely sit inside an
        # already-proven block (between two indented list items) are still preserved verbatim.
        is_block = any(
            raw_line.strip() and raw_line[:1] in (" ", "\t") for raw_line in block_lines
        )
        keys[current_key] = ("\n" + "\n".join(block_lines)) if is_block else current_scalar.strip()

    for line in body_lines:
        top_level = _FM_KEY_RE.match(line)
        if top_level:
            _flush()
            current_key, current_scalar, block_lines = top_level.group(1), top_level.group(2), []
        elif current_key is not None:
            block_lines.append(line)
    _flush()
    return keys


def _detect_front_matter_drift(new_rendered: str, existing_on_disk: str) -> list[str]:
    """Report front-matter keys whose template value differs from the on-disk one.

    Front matter lies outside every AGENTTEAMS fence, so merge preserves the on-disk version
    verbatim. That is correct — it is how a project keeps its own edits — but it also means a
    template change to a key like ``tools:`` reaches new teams only, and silently. Verified
    2026-07-30 against two downstream repos: the fenced body updated, the tool grant did not,
    and nothing in the run output said so.

    Scope is deliberately narrow. Only *keys* are compared, never values-as-diff, and
    :data:`_DRIFT_EXEMPT_FRONT_MATTER_KEYS` is skipped. Unfenced *prose* drift is not reported
    at all: prose below the front matter is genuinely user-owned, and without a provenance
    mechanism the format does not have, an edit cannot be told apart from intended authorship.
    Front matter is the case where the template is the de-facto owner and the failure was
    demonstrated.

    Args:
        new_rendered: Freshly rendered file content.
        existing_on_disk: Current on-disk content.

    Returns:
        Human-readable notices, one per drifted key. Empty when nothing drifted.
    """
    fresh = _front_matter_keys(new_rendered)
    current = _front_matter_keys(existing_on_disk)
    if not fresh or not current:
        return []
    notices: list[str] = []
    for key, value in fresh.items():
        if key in _DRIFT_EXEMPT_FRONT_MATTER_KEYS:
            continue
        # The notice carries the exact replacement line. Auto-applying it was designed and then
        # withdrawn: `tools:` is a privilege declaration, so writing it unattended is a
        # privilege-escalation path, and the same command runs against consumer repos — one of
        # which has no version control at all, making a bad write unrecoverable. A human applying
        # a one-line edit they can see is the right cost here.
        if key not in current:
            notices.append(
                f"front matter: template adds {key!r} (absent on disk) — add `{key}: {value}`"
            )
        elif current[key] != value:
            notices.append(
                f"front matter: {key!r} differs — template {value!r}, on disk {current[key]!r}"
                f" — to adopt it, set `{key}: {value}`"
            )
    return notices


#: Front-matter keys that declare CAPABILITY rather than metadata. Excluded from automatic
#: application even when three-way provenance proves the project never edited the key: proving
#: nobody touched `tools:` is not the same as having authority to grant a downstream agent shell
#: access. These are always reported as proposals for a human to apply.
#:
#: Every front-matter key that carries a capability grant, across every framework this module
#: emits. ONE constant, deliberately: the module previously carried two disagreeing sets — this
#: one (which omitted ``allowed-tools``) and ``front_matter_reconcile.CAPABILITY_KEYS`` (which
#: included it). The escalation check below keys on this set, so omitting the key the Claude
#: adapter actually emitted meant a widened Claude grant never reached the check at all. See
#: references/plans/constitutional-redteam-audit-2026-08-06.report.md finding W8.
#:
#: ``front_matter_reconcile`` imports this rather than defining its own.
CAPABILITY_FRONT_MATTER_KEYS: frozenset[str] = frozenset({
    "tools",            # copilot-vscode, and Claude subagents since 2026-08-06
    "allowed-tools",    # Claude subagents before 2026-08-06; still on disk everywhere
    "disallowedTools",  # Claude deny-list
    "capabilities",
    "model",
    "agents",
    # Claude subagent keys that grant capability (self-updating-agents plan, second revision
    # item 7, 2026-10-01): an agent that can edit its own file could add any of these, and the
    # next --update must report it as a capability proposal, never apply it silently.
    "hooks",            # per-agent hook commands: arbitrary shell at tool events
    "mcpServers",       # per-agent MCP servers: new tools/processes
    "permissionMode",   # e.g. bypassPermissions: disables every permission check
    "skills",           # preloaded skills: instructions + scripts
    "memory",           # persistent memory: Claude Code enables Read, Write and Edit for it, whatever `tools` says
})

#: Back-compat alias for the private name this module used before the sets were unified.
_CAPABILITY_FRONT_MATTER_KEYS = CAPABILITY_FRONT_MATTER_KEYS

#: A front-matter list value, e.g. ``['read', 'search']``. Quoted items only — an unquoted or
#: block-style list is not this shape and must not be guessed at.
_FM_LIST_RE = re.compile(r"^\[(.*)\]$", re.DOTALL)
_FM_LIST_ITEM_RE = re.compile(r"""['"]([^'"]+)['"]""")

#: A bare comma-separated scalar, e.g. ``Read, Grep, Bash(python -m agentteams.research:*)`` —
#: the shape Claude subagent front matter uses. Items may contain parentheses, colons, dots and
#: asterisks (scoped Bash permissions), but never a bracket or a quote, which would mean this is
#: really one of the other two shapes.
_FM_SCALAR_LIST_ITEM_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]*(?:\([^()]*\))?$")

#: One indented YAML block-list line, e.g. ``  - read_file`` or ``  - "run_command"`` — the
#: shape Antigravity, Codex and Goose use for ``tools:``. Unbalanced quotes, inline comments,
#: commas or brackets fail closed so malformed entries never appear as parseable grants.
_FM_BLOCK_LIST_ITEM_RE = re.compile(r"""^[ \t]*-[ \t]*(['"]?)([^'"\s#\[\],]+)\1[ \t]*$""")


#: Capability keys whose value is a SCALAR, not a list. `model:` sits in the capability key set
#: because changing it is privileged, but `model: opus` is one value rather than a one-item
#: grant, and reading it as a set would let a model change be scored as a capability widening.
_SCALAR_CAPABILITY_KEYS: frozenset[str] = frozenset({"model"})


def _parse_capability_list(raw: str, *, key: str | None = None) -> frozenset[str] | None:
    """Parse a front-matter capability value into a set of items.

    Used to decide whether a capability change *narrows* or *widens* a grant. The comparison
    must be a parsed-set subset test and never a substring one: ``['read']`` is a substring of
    both ``['read', 'edit']`` and ``['read', 'ed']``, and only the first of those is a real
    narrowing.

    Three shapes are recognised:

    * bracketed and quoted — ``['read', 'search']`` (copilot-vscode);
    * YAML block-list lines — ``\\n  - read_file\\n  - run_command`` (Antigravity, Goose, Codex);
    * bare comma-separated — ``Read, Grep, Glob`` (Claude subagents).

    The second was added 2026-08-06, and indented YAML block-list parsing in v1.7.14 so
    ``--update --merge`` on Antigravity/Goose/Codex teams can detect narrowings and widenings
    fail-closed instead of treating every ``tools:`` block as unparseable.

    Args:
        raw: The raw front-matter value.
        key: The front-matter key the value belongs to, when the caller knows it. It
            disambiguates a bare single token: ``Read`` under ``tools:`` is a one-item grant,
            while ``opus`` under ``model:`` is a scalar. **Without a key a bare single token is
            treated as unparseable**, because guessing wrong in that direction would let a
            model change be scored as a capability widening — and a caller that does not know
            its own key has no business asserting either reading.

    Returns:
        The item set, or ``None`` when the value matches neither shape. ``None`` makes every
        caller fall through to the propose-only path, so an unparseable value can never be read
        as narrowing.
    """
    text = raw.strip()
    if not text:
        return None
    if key is not None and key in _SCALAR_CAPABILITY_KEYS:
        return None

    if "\n" in raw or raw.lstrip(" \t").startswith("-"):
        lines = [line for line in raw.splitlines() if line.strip()]
        if not lines:
            return None
        parsed_block: list[str] = []
        for line in lines:
            bm = _FM_BLOCK_LIST_ITEM_RE.fullmatch(line)
            if bm is None:
                return None
            item = bm.group(2)
            if not _FM_SCALAR_LIST_ITEM_RE.fullmatch(item):
                return None
            parsed_block.append(item)
        return frozenset(parsed_block)

    match = _FM_LIST_RE.fullmatch(text)
    if match:
        items = _FM_LIST_ITEM_RE.findall(match.group(1))
        return frozenset(items) if items else None

    if "[" in text or "]" in text or "'" in text or '"' in text:
        return None  # a malformed list shape, not a scalar list — do not guess

    parts = [p.strip() for p in text.split(",")]
    if not all(parts) or not all(_FM_SCALAR_LIST_ITEM_RE.fullmatch(p) for p in parts):
        return None
    if len(parts) == 1 and key is None:
        return None  # ambiguous without a key — see Args
    return frozenset(parts)


#: Front-matter keys that name the SAME field across framework/upstream-doc generations, newest
#: first. When a template declares the new key and the deployed file carries only the old one,
#: the merge renames in place rather than adding a second, contradictory declaration.
#:
#: NOT restricted to capability keys despite the historical name below — the mechanism only
#: renames, it never reads :data:`CAPABILITY_FRONT_MATTER_KEYS`. ``user-invocable`` (P3,
#: 2026-08-15) is the first non-capability entry; the notice text branches on capability-ness
#: (see :func:`_migrate_superseded_keys`) so a UI-visibility toggle isn't described as a "grant".
_KEY_SUCCESSION: tuple[tuple[str, str], ...] = (
    ("tools", "allowed-tools"),
    ("user-invocable", "user-invokable"),
)


def _migrate_superseded_keys(
    fresh: dict[str, str], current: dict[str, str]
) -> tuple[dict[str, str], list[str], set[str]]:
    """Rename a deployed front-matter key when the template has moved to its successor.

    Front matter is preserved verbatim by ``--update --merge``, so a change to the *name* of a
    key would otherwise never reach a deployed team: the file would keep the old key forever,
    and if the new key were merely added the file would carry two declarations with nothing
    saying which the runtime honours.

    The rename is provenance-keyed and narrow. It fires only when the template declares the
    successor key and the deployed file carries only the superseded one. **The value is carried
    across untouched** — the template owns the key's NAME, the project owns its VALUE, and a
    rename must not become a back door for silently applying a template's value.

    Args:
        fresh: Front-matter keys of the freshly rendered file.
        current: Front-matter keys of the on-disk file.

    Returns:
        ``(migrated_current, notices, renamed)``. ``migrated_current`` is a copy; ``current`` is not
        mutated. ``renamed`` holds the successor keys that were renamed in.
    """
    migrated = dict(current)
    notices: list[str] = []
    renamed: set[str] = set()
    for new_key, old_key in _KEY_SUCCESSION:
        if new_key in fresh and old_key in migrated and new_key not in migrated:
            value = migrated.pop(old_key)
            migrated[new_key] = value
            renamed.add(new_key)
            if old_key in CAPABILITY_FRONT_MATTER_KEYS:
                notices.append(
                    f"front matter: capability key {old_key!r} renamed to {new_key!r} "
                    f"(value preserved: {value!r}). {old_key!r} is not read by this "
                    f"framework's runtime, so the grant it declared was never enforced."
                )
            else:
                notices.append(
                    f"front matter: key {old_key!r} renamed to {new_key!r} "
                    f"(value preserved: {value!r}). {old_key!r} is not recognised by this "
                    f"framework's runtime, so its value was never honoured."
                )
    return migrated, notices, renamed


def _merge_front_matter(
    rendered: str,
    on_disk: str,
    baseline: dict[str, str] | None,
) -> tuple[dict[str, str], list[str], list[str]]:
    """Three-way merge of a file's YAML front matter.

    Front matter cannot be fenced — YAML must be the literal first bytes of the file, before any
    HTML comment — so it needs a different mechanism rather than a better fence. Comparing the
    template's value, the on-disk value and the value emitted *last time* distinguishes "the
    project chose this" from "nobody has touched it since generation", which a two-way comparison
    cannot.

    That distinction is the whole point. An earlier `--sync-front-matter` design was withdrawn
    because, without a baseline, applying the template's value would overwrite deliberate project
    choices. With one, the safe subset is provable.

    | template vs baseline | on-disk vs baseline | outcome                          |
    |----------------------|---------------------|----------------------------------|
    | unchanged            | anything            | keep the on-disk value           |
    | changed              | unchanged           | apply the template's value       |
    | changed              | changed             | conflict — keep on-disk, report  |
    | new key              | absent              | add it                           |

    Capability keys (:data:`_CAPABILITY_FRONT_MATTER_KEYS`) are never applied automatically; they
    are reported as proposals however clean their provenance.

    Args:
        rendered: Freshly rendered file content.
        on_disk: Current on-disk content.
        baseline: Front matter as emitted at last generation, or ``None`` when unknown (an older
            build log). Without it nothing is applied — an unknown baseline is treated as
            "the project may have edited everything", which is the conservative reading.

    Returns:
        ``(merged_keys, applied_notices, proposal_notices)``.
    """
    fresh = _front_matter_keys(rendered)
    current = _front_matter_keys(on_disk)
    if not fresh or not current:
        return current, [], []

    # A key the template has RENAMED is migrated before anything else, so the comparisons below
    # see one declaration rather than an old key and a new key that disagree.
    current, key_migrations, renamed_keys = _migrate_superseded_keys(fresh, current)

    merged = dict(current)
    applied: list[str] = list(key_migrations)
    proposals: list[str] = []

    for key, template_value in fresh.items():
        if key in _DRIFT_EXEMPT_FRONT_MATTER_KEYS:
            continue
        disk_value = current.get(key)
        if disk_value == template_value:
            continue

        base_value = baseline.get(key) if baseline else None
        untouched = baseline is not None and disk_value == base_value
        template_moved = baseline is None or base_value != template_value

        # A capability grant that is WIDER on disk than in the template is reported whatever the
        # template did, and this check must precede the `template_moved` early-continue below.
        # The escalation case is exactly "template unchanged, disk widened" — which took that
        # continue and produced no notice at all. Measured 2026-08-01: not merely unapplied, as
        # the review's §4.3 had it, but entirely silent. The merge still does not touch the value;
        # naming it is the whole remediation.
        #
        # "Wider" is any capability the template does not grant (disk − template ≠ ∅), not only a
        # strict superset: `Bash, Read, Write, Edit` against a read-only `Read, Grep, Glob` grants
        # Bash/Write/Edit though it is no superset, and the strict test let exactly that through
        # (IM item 02 / G-04-1). After a key RENAME the old grant was never enforced and now is, so it
        # is reported whatever its provenance. A value either side cannot parse is reported too: a
        # grant nobody can read must not pass silently (fail-closed reporting). `disallowedTools` is
        # a DENY list, so for it the comparison runs the other way (template − disk).
        template_set = disk_set = None
        if key in _CAPABILITY_FRONT_MATTER_KEYS:
            template_set = _parse_capability_list(template_value, key=key)
            disk_set = _parse_capability_list(disk_value or "", key=key)
            renamed = key in renamed_keys
            if (template_set is None or disk_set is None) and disk_value is not None and (
                key not in _SCALAR_CAPABILITY_KEYS
                and (renamed or not (untouched and template_moved) or disk_value.strip() != "")
            ):
                proposals.append(
                    f"front matter: {key!r} is a capability declaration that could not be parsed "
                    f"(template {template_value}, on disk {disk_value!r}), so whether it GRANTS MORE "
                    f"than the template cannot be checked. Review it by hand."
                )
                continue
            if template_set is not None and disk_set is not None:
                extra = sorted((template_set - disk_set) if key == "disallowedTools" else (disk_set - template_set))
            else:
                extra = []
            if extra and (renamed or not (untouched and template_moved)):
                why = (
                    f"it was declared under a superseded key the runtime ignores and is ENFORCED from "
                    f"now on, under {key!r}"
                    if renamed else
                    "this file has been edited since generation, so the wider grant may be a "
                    "deliberate project choice or may be an escalation"
                )
                proposals.append(
                    f"front matter: {key!r} on disk GRANTS MORE than the template — extra: "
                    f"{extra}. Not applied: {why}. Review it, then set `{key}: {template_value}` to "
                    f"revoke. (`agentteams --reconcile-front-matter` lists every front-matter divergence in "
                    f"the team; `--reconcile-apply` applies them, a widening only under a recorded clearance.)"
                )
                continue

        if not template_moved:
            continue                                    # template unchanged; project's value wins

        if key in _CAPABILITY_FRONT_MATTER_KEYS:
            narrowing = (
                template_set is not None
                and disk_set is not None
                and template_set < disk_set          # strict subset, on parsed sets
            )
            if narrowing and untouched:
                merged[key] = template_value
                applied.append(
                    f"front matter: {key!r} narrowed to {template_value} — removed "
                    f"{sorted(disk_set - template_set)} (unmodified since generation)"
                )
            else:
                proposals.append(
                    f"front matter: {key!r} is a capability declaration — template has "
                    f"{template_value}, on disk {disk_value!r}. Not applied automatically; "
                    f"set `{key}: {template_value}` to adopt it."
                )
        elif untouched:
            merged[key] = template_value
            applied.append(
                f"front matter: {key!r} updated to {template_value} "
                f"(unmodified since generation)"
            )
        elif disk_value is None and baseline is not None:
            # Only with a baseline: absent-on-disk could equally mean "deliberately removed",
            # and an unknown baseline must not be read as permission.
            merged[key] = template_value
            applied.append(f"front matter: added {key!r} = {template_value}")
        elif base_value is None:
            # No trusted record of who wrote the on-disk value (no baseline, a key the baseline leaves
            # out, or a legacy block/capability key — see agentteams.front_matter_baseline). Saying
            # "changed in BOTH" here claimed a history nobody recorded.
            proposals.append(
                f"front matter: {key!r} differs from the template — template {template_value}, on disk "
                f"{disk_value!r} — and no baseline records agentteams writing the on-disk value. Kept "
                f"yours; reconcile by hand."
            )
        else:
            proposals.append(
                f"front matter: {key!r} changed in BOTH template and this file — template "
                f"{template_value}, on disk {disk_value!r}. Kept yours; reconcile by hand."
            )
    # A capability key only the deployed file declares (the template has none) is a grant the
    # template never made. The loop above walks template keys only, so it never saw these.
    for key in sorted(set(current) - set(fresh)):
        if key in _CAPABILITY_FRONT_MATTER_KEYS and key not in {"disallowedTools", "model", "allowed-tools"}:
            proposals.append(
                f"front matter: {key!r} on disk GRANTS MORE than the template — the template declares no "
                f"{key!r}, the file has {current[key]!r}. Not applied. Review it, then remove it to revoke."
            )
    return merged, applied, proposals


def _is_populated_block(value: str) -> bool:
    """True when ``value`` is a block-style front-matter value carrying at least one real item.

    A block value comes out of :func:`_front_matter_keys` prefixed with the ``\\n`` sentinel and
    its indented continuation lines. "Populated" means at least one of those lines is non-blank —
    i.e. a genuine ``key:\\n  - item`` roster, not an empty ``key:`` with nothing under it.
    """
    return value.startswith("\n") and any(line.strip() for line in value.splitlines())


def _is_blanked_value(value: str | None) -> bool:
    """True when a merged/rendered front-matter value has collapsed to *empty*.

    Covers every empty shape a bare-scalar block can degrade into on a non-emit path (issue #131
    class): the key dropped entirely (``None``), an empty scalar (``agents: `` → ``""``), an
    empty inline list (``[]``), or a block sentinel with no non-blank items. A partial change
    (fewer items, but still populated) is deliberately NOT blanking — narrowing is handled by the
    capability-merge logic and must not be second-guessed here.
    """
    if value is None:
        return True
    if value.strip() in ("", "[]", "[ ]"):
        return True
    if value.startswith("\n") and not any(line.strip() for line in value.splitlines()):
        return True
    return False


def _restore_blanked_front_matter_blocks(
    new_content: str, existing_content: str
) -> tuple[str, list[str]]:
    """Last line of defense: never let a write BLANK a front-matter block that is populated on disk.

    The three-way merge in :func:`_merge_front_matter` cannot itself blank a populated on-disk
    block (it starts from ``dict(current)`` and only ever *narrows* a capability key on a clean,
    non-empty template). But the empty value that blanked jameslcaton's orchestrator ``agents:``
    roster (28 entries → ``agents: ``) on 2026-08-21 did not originate in that merge — it arrived
    already-empty from a **non-emit path** (fleet/sync/interop re-emit), where a subset-YAML
    parser collapses bare-scalar block items (``- navigator``) to empty while dict-shaped
    ``handoffs:`` items survive. :func:`_render_front_matter` then faithfully rendered the empty.
    The emit-path fix (issue #131) hardened the *text-merge* parser; it does not cover a value
    that was emptied before this module ever saw it.

    This guard closes the class regardless of which upstream parser produced the empty: at the
    point of writing, compare against the real on-disk file and, for any key that is a populated
    block on disk but empty in the content about to be written, **restore the on-disk block and
    emit a loud notice**. It only ever RESTORES (never removes, never applies a template value),
    so it cannot itself cause loss; a genuinely-intended emptying is surfaced for a hand edit.

    Args:
        new_content: The content about to be written.
        existing_content: The current on-disk file.

    Returns:
        ``(guarded_content, notices)``. ``guarded_content is new_content`` unchanged when nothing
        was blanked.
    """
    new_keys = _front_matter_keys(new_content)
    existing_keys = _front_matter_keys(existing_content)
    if not new_keys or not existing_keys:
        return new_content, []
    restored = dict(new_keys)
    notices: list[str] = []
    for key, existing_value in existing_keys.items():
        if not _is_populated_block(existing_value):
            continue
        if _is_blanked_value(new_keys.get(key)):
            restored[key] = existing_value
            item_count = sum(
                1 for line in existing_value.splitlines() if line.strip().startswith("-")
            )
            notices.append(
                f"front matter: refused to blank populated block {key!r} "
                f"({item_count} item(s)) — restored the on-disk value. An upstream render "
                f"produced an empty {key!r}; this is the issue #131 block-collapse class on a "
                f"non-emit (fleet/sync/interop) path. If the emptying was intended, edit the "
                f"file by hand."
            )
    if not notices:
        return new_content, []
    return _render_front_matter(new_content, restored), notices


def _render_front_matter(content: str, keys: dict[str, str]) -> str:
    """Return ``content`` with its front-matter block rewritten from ``keys``.

    Key order follows the existing block so a merge never reshuffles a file the project reads.
    A key added by the merge is appended after the ones already present.

    A block-style value (see :func:`_front_matter_keys`) carries a leading ``\\n`` sentinel and
    is written straight after ``key:`` with no separating space, reproducing
    ``key:\\n  - item`` rather than a scalar's ``key: value`` — the latter would leave a stray
    trailing space on the ``key:`` line and, worse, is what let issue #131's already-truncated
    ``""`` render as a visibly blanked key in the first place.

    Args:
        content: The file whose front matter is being rewritten.
        keys: The merged key/value mapping.

    Returns:
        The file with its front matter replaced; unchanged when it has none.
    """
    match = _YAML_FM_RE.match(content)
    if not match:
        return content
    existing_order = list(_front_matter_keys(content))
    ordered = existing_order + [k for k in keys if k not in existing_order]
    body = "\n".join(
        f"{k}:{keys[k]}" if keys[k].startswith("\n") else f"{k}: {keys[k]}"
        for k in ordered
        if k in keys
    )
    return f"---\n{body}\n---\n" + content[match.end():]


def print_merge_notices(notices: list[str]) -> None:
    """Print a merge run's notices to stderr, capability grants beyond the template first.

    Filed under the generic "fenced region(s) shrank" heading, a capability escalation read like a
    routine merge notice (IM item 02 audit), so "GRANTS MORE than the template" notices get their
    own heading.

    Args:
        notices: The run's notices (``EmitResult.notices``).

    Returns:
        None.

    Raises:
        None.
    """
    import sys

    grants = [n for n in notices if "GRANTS MORE than the template" in n]
    others = [n for n in notices if n not in grants]
    if grants:
        print(f"\n  ⚠ {len(grants)} capability grant(s) beyond the template (not applied; review each):",
              file=sys.stderr)
        for note in grants:
            print(f"    Notice: {note}", file=sys.stderr)
    if others:
        print(f"\n  Notice: {len(others)} fenced region(s) shrank during merge:", file=sys.stderr)
        for note in others:
            print(f"    Notice: {note}", file=sys.stderr)
        print(
            "     Review whether the source description needs to be expanded "
            "before re-running, or use --overwrite if the shrink is intended.",
            file=sys.stderr,
        )
