"""governance_targets.py — the single source of the governance/trust-ROOT path vocabulary.

Both the effect classifier (``effect_classifier.py``, Workstream D) and the management-directive
denylist (``management_directives.scope_is_allowed``) must agree on *what counts as a trust
root*. Keeping two hand-maintained lists caused exactly the drift the WS-D audit flagged
(Q1): six governance targets the classifier refused were silently accepted on the directive
path. This module is the one place that vocabulary lives, imported by both, so the two paths
can never disagree again.

A *governance / trust root* is a file whose contents decide **who may authorize what** — the
constitution and its mirrors (``CLAUDE.md``, ``copilot-instructions``), the approver/manager rosters, the signing
switches and markers,
the ledgers, the integrity manifest, the authority-ordering reference, and (WS-B/R1) the
Ed25519 verify-key store. A write that targets one of these widens authority; it is never
ordinary project content, so it belongs on the elevated (asymmetric-signed) path and is
refused as a directive scope.

The other surfaces' constitution files (``AGENTS.md``, ``AGENTS.override.md``, ``.goosehints``, ``CLAUDE.local.md``,
``.github/instructions``) are a second, *elevated* class (:func:`target_is_elevated_constitution`; IM item 19). A
write to one is relaxing and never a directive scope, but it is not categorically non-eligible, because frozen-surface
rows name them.

Stdlib-only; imports nothing from ``agentteams.cli`` (so neither importer can form a cycle).
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote

#: Path fragments that name a governance / trust root, matched as a substring of a
#: separator-canonicalized path (see :func:`canon_path`). Chosen so each stem catches its file
#: across spellings (``authorized-verify-keys``, ``authorized_verify_keys``,
#: ``authorizedVerifyKeys``) and locations (root ``CLAUDE.md`` and ``.claude/CLAUDE.md`` both
#: reduce to ``claude.md``). Fail-closed intent: over-matching a benign path only forces the
#: stricter elevated path (never a grant); under-matching a trust root would be fail-open.
GOVERNANCE_TARGET_STEMS: tuple[str, ...] = (
    "verify-key",                  # R1: the Ed25519 verify-key store (the new trust anchor)
    "security-approver",           # the decision-author roster (security-approvers.txt)
    "authorized-manager",          # the management-directive roster
    "enforcement-integrity",       # the integrity manifest
    "agent-privilege",             # the strict-signing switch
    "signing-governed",            # the governed-workspace assertion marker
    "clearance-gates-only",        # the gates-only marker (Ed25519-only clearances, no waivers)
    "management-directive",        # the directive ledger / machinery
    "security-decision",           # the decision ledger
    "claude-md",                   # the constitution (root CLAUDE.md and .claude/CLAUDE.md; dot-folded)
    "copilot-instructions",        # the constitution mirror (VS Code / Copilot)
    "instruction-authority",       # the authority-ordering reference
    "signing-key",                 # any signing-key material path
    "waiver",                      # a security waiver
    "carveouts-json",              # the carve-out registry .agentteams/carveouts.json (agentteams.carveouts)
    "carve-outs-json",             # the same, as CarveOuts.json / carve_outs.json fold (a filename, not a dir name)
    "exception-registry-json",     # the Rule 15 exception registry references/exception-registry.json (sets its own cap)
    "carveout-high-water",         # the carve-out rollback mark references/carveout-high-water.json
    "toolchain-group",             # First-party toolchain group: the operator-signed first-party toolchain group file
    "dev-merge-authorization",     # the operator-signed integration-branch merge authorization (cli/dev_merge)
    # The operator-signed managed-repository merge authorization (cli/managed_merge): the file at any extension, glob
    # or case (a camel-cased .AgentTeams folds to agent-teams), and the same name outside .agentteams/. Never the bare
    # HALT family id, which must stay retractable.
    "agentteams-managed-merge-authorization", "agent-teams-managed-merge-authorization",
    "managed-merge-authorization-json",
)

#: ELEVATED constitution files (IM item 19, G-23-2): the instructions the other surfaces read. A write to one is
#: constraint-relaxing and needs the operator's Ed25519 signature, and a management directive can never scope one,
#: but unlike :data:`GOVERNANCE_TARGET_STEMS` they are NOT categorically non-eligible. ``frozen_surfaces`` declares
#: ``AGENTS.md`` and ``.goosehints`` owned by the codex/goose/agents-md surfaces, so a freeze or unfreeze row lists
#: them. A non-eligible unfreeze could never be signed, and a frozen surface could never be unfrozen (operator ruling
#: 2026-11-14: elevated, not refused). The files:
#:
#: * ``AGENTS.md``: the constitution Codex, Goose, Grok and agents-md read; nested copies count;
#: * ``AGENTS.override.md``: what Codex reads over it;
#: * ``.goosehints``: Goose's pointer to it;
#: * ``CLAUDE.local.md``: folds to ``claude-local-md``, which the ``claude-md`` stem misses;
#: * ``.github/instructions/``: Copilot's path-scoped instructions.
#:
#: The file names are matched as a whole path segment or word, never as a substring. A substring ``agents-md`` would
#: also claim this repository's own adapter (``agentteams/frameworks/agents_md.py``) and docs. Before folding, a
#: target is percent-decoded and split on every character that cannot be part of a file name (slashes, whitespace,
#: ``:``/``#``/``?``, ``@``, ``,``, ``;`` …). So these match: ``AGENTS.md``, ``sub/AGENTS.md``, ``agents_md``,
#: ``AGENTS%2Emd``, ``file:AGENTS.md``, ``AGENTS.md#L1``, ``@AGENTS.md``, ``AGENTS.md,README.md`` and
#: "edit AGENTS.md now". ``agents_md.py`` does not.
ELEVATED_CONSTITUTION_STEMS: tuple[str, ...] = ("goosehints", "github-instructions")
ELEVATED_CONSTITUTION_FILENAMES: frozenset[str] = frozenset({"agents-md", "agents-override-md", "claude-local-md"})
#: Anything that cannot be part of a file name splits a token (@security re-review: ``@AGENTS.md``,
#: ``AGENTS.md,README.md`` and ``AGENTS.md;x`` must match): an allow-list of word characters, ``.`` and ``-``.
_TOKEN_SPLIT = re.compile(r"[^\w.-]+")


def canon_path(path: str) -> str:
    """Return a separator-canonical form of ``path`` for governance-root matching.

    Folds the spellings an attacker (or an ordinary tool) might use for the same file into one:
    Unicode is NFKC-normalized (so compatibility/width variants collapse), a camelCase boundary
    becomes a hyphen, and backslashes, underscores, and any whitespace or dot each become a
    hyphen, with runs of hyphens collapsed; the whole string is lowercased. So
    ``authorizedVerifyKeys``, ``authorized_verify_keys``, ``authorized verify keys`` and
    ``references\\Authorized-Verify-Keys`` all reduce to a string containing
    ``authorized-verify-keys`` (matched by the ``verify-key`` stem — the stems below are written
    with hyphens so a dotted filename like ``CLAUDE.md`` folds to ``claude-md`` and still matches).

    Known residual (bounded, documented): this does NOT reverse separator *removal*
    (``authorizedverifykeys``), percent-encoding, or homoglyph substitution (a Cyrillic
    ``сlaude``). Those evade the stem match, but producing an authorizing row at all requires
    signed-write capability (the keyless threat model), so the residual is defense-in-depth, not a
    keyless bypass. See the WS-D re-review R2.

    Args:
        path: A raw target path or scope string.

    Returns:
        The canonicalized string (empty when ``path`` is empty/whitespace).
    """
    text = unicodedata.normalize("NFKC", (path or "")).strip()
    if not text:
        return ""
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", text)  # camelCase → hyphen boundary
    text = text.lower()
    text = re.sub(r"[\\/\s_.%]+", "-", text)  # separators/whitespace/dots/percent → one hyphen
    return text.strip("-")


def target_is_governance_root(target: str) -> bool:
    """Return True iff ``target`` names a governance / trust root.

    Case- and separator-insensitive substring match of :data:`GOVERNANCE_TARGET_STEMS` against
    :func:`canon_path` of ``target``.

    Args:
        target: A write-target path (or scope string) to test.

    Returns:
        Whether the target is a governance/trust root.

    Raises:
        Nothing.
    """
    normalized = canon_path(target)
    if not normalized:
        return False
    return any(stem in normalized for stem in GOVERNANCE_TARGET_STEMS)


def target_is_elevated_constitution(target: str) -> bool:
    """Return True when ``target`` names an :data:`ELEVATED_CONSTITUTION_STEMS` / ``_FILENAMES`` file (IM item 19).

    Such a write is constraint-relaxing (operator Ed25519) and never a directive scope, but stays eligible.

    Args:
        target: A write-target path (or scope string) to test.

    Returns:
        Whether the target names another surface's constitution file, in any folded spelling.

    Raises:
        Nothing.
    """
    normalized = canon_path(target)
    if not normalized:
        return False
    if any(stem in normalized for stem in ELEVATED_CONSTITUTION_STEMS):
        return True
    tokens = _TOKEN_SPLIT.split(unquote(unicodedata.normalize("NFKC", target)))  # decode first: %2F splits too
    return any(canon_path(tok) in ELEVATED_CONSTITUTION_FILENAMES for tok in tokens)


__all__ = [
    "ELEVATED_CONSTITUTION_FILENAMES",
    "ELEVATED_CONSTITUTION_STEMS",
    "GOVERNANCE_TARGET_STEMS",
    "canon_path",
    "target_is_elevated_constitution",
    "target_is_governance_root",
]
