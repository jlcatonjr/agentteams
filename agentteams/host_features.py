"""Host-feature subselectors for per-target emission gating.

Subselectors are namespaced as ``<ns>:<feature>`` tokens, where ``ns`` is one
of ``claude``, ``copilot-vscode``, ``copilot-cli``, or
``bridge:<source>-to-<target>``. Default emission is unchanged when no
features are selected — every feature gate is opt-in.

The parsed feature set lives on the manifest as ``host_features`` (list of
strings). Downstream emitters call :func:`is_enabled` to decide whether to
emit optional artifacts (settings.json hooks, schedule routines, MCP config,
CSV<->Todo projection, etc.). This module is pure and dependency-free.
"""

from __future__ import annotations

import os
import shutil
import sys
from typing import Iterable

_VALID_NAMESPACES = frozenset(
    {
        "claude",
        "copilot-vscode",
        "copilot-cli",
        "goose",
        "codex",
        "grok",
        "antigravity",
        "bridge:copilot-vscode-to-claude",
        "bridge:copilot-vscode-to-copilot-cli",
        "bridge:copilot-cli-to-claude",
        "bridge:copilot-vscode-to-goose",
        "bridge:claude-to-goose",
        "bridge:copilot-cli-to-goose",
    }
)

_KNOWN_FEATURES: dict[str, frozenset[str]] = {
    "claude": frozenset({"hooks", "subagents", "schedule", "mcp", "critic", "cache-split", "todo-projection", "parallelize", "sandbox"}),
    "copilot-vscode": frozenset({"chat-modes", "inline-yaml-handoffs"}),
    "copilot-cli": frozenset({"manifest-routing"}),
    # goose: `mcp` wires operator-specified mcp_servers[] into recipes as opt-in
    # extensions (Goose already grants CLI via the `developer` builtin, so this is never
    # a default). `sandbox` (P1-1, 2026-08-27) gates the macOS Seatbelt confinement
    # emission (frameworks/_goose_sandbox_emit.py): confined/exclusive expand to
    # `goose:sandbox` (see _sandbox_token_for). The token is platform-independent — it
    # records the confinement REQUEST. Goose has no NATIVE OS sandbox, so ENFORCEMENT is:
    # macOS → Apple Seatbelt (emitted sandbox.sb + the GOOSE_SANDBOX config example);
    # Linux → the framework-neutral bwrap launcher `sandbox/confine-run.sh` (emitted for any
    # framework, manual-wire — surfaced via the non-fatal manual-wire advisory); Windows → no
    # emittable boundary, so the request degrades to the fatal privilege_profile_advisory
    # (honest fail-closed). The `goose` namespace lands here ahead of the goose bridge phase
    # (goose-integration.plan §5); bridge `goose:` tokens are still owed.
    "goose": frozenset({"mcp", "sandbox"}),
    # codex: `mcp` wires operator-specified mcp_servers[] into .codex/config.toml
    # (codex_mcp_emit.py). That module has always parsed the literal "codex:mcp" token
    # itself, but the token could never reach it: CLI parsing validates against this
    # table first (see host-features.md audit, api-doc-conformity-sweep, 2026-08-14) —
    # this entry was simply never added when codex support landed elsewhere, so the
    # token was rejected before emission. `sandbox` (Phase 1a, 2026-10-08):
    # confined/exclusive expand to `codex:sandbox` (see _sandbox_token_for), which gates
    # the operator-run `.codex/confined-run.example.sh` (Linux + macOS). Codex's own
    # sandbox cannot nest inside the framework-neutral launcher `sandbox/confine-run.sh`,
    # so that example runs Codex with `--sandbox danger-full-access` INSIDE the launcher,
    # and the launcher is the boundary. Codex ignores a custom agent's `sandbox_mode`
    # (spawned agents inherit the session's sandbox) and needs a writable CODEX_HOME that
    # every agent command shares, so per-role limits on Codex stay INSTRUCTION-LEVEL only, except
    # under write_policy "orchestrator-only", where the runner turns on a generated PreToolUse role
    # gate that limits spawned agents to read-only tools (harness-level, Phase 1b).
    # Like goose:sandbox, the token records the REQUEST; generation cannot verify that
    # Codex is actually launched through the example.
    # `wasm-auto-approve` (WP-C 2026-11-09; shipping it signed by the operator, Rule 15): the agentteams_wasm
    # table gets default_tools_approval_mode = "auto" instead of "prompt", so `codex exec` under workspace-write
    # runs run_wasm without the approval prompt. Opt-in per project, never a shipped default; operator servers
    # always keep "prompt" (codex_mcp_emit). Turning it on is the constraint-relaxing mcp-approval-auto:codex
    # effect: a governed workspace needs its own Ed25519-signed decision (sandbox_relaxation_gate, WP-C2).
    "codex": frozenset({"mcp", "sandbox", "wasm-auto-approve"}),
    # grok (Phase 2, 2026-10-14; plan tmp/by-week/2026-W42 §12): `mcp` splices operator-specified
    # mcp_servers[] into the project .grok/config.toml (grok_config_emit.py). `sandbox`: confined/exclusive
    # expand to `grok:sandbox` (see _sandbox_token_for), which gates the .grok/sandbox.toml profile, the
    # [permission] deny block, the operator-run .grok/confined-run.example.sh and the advisory hook gate (shim). A project can define a
    # profile but never activate one, so the token records the REQUEST; every Grok control is DECLARED.
    "grok": frozenset({"mcp", "sandbox"}),
    "antigravity": frozenset({"mcp", "sandbox", "hooks"}),
    # C-4 (2026-08-26): `sandbox` removed from the bridge namespaces. The bridge writes only
    # subagent stubs into a foreign repo and never emits a `sandbox` settings block (bridge.py
    # wires subagents/hooks/schedule/cache-split/… but not sandbox), so accepting a
    # `bridge:…:sandbox` token gave the operator a *validating* token that confined nothing —
    # a silent false-confinement signal. Privilege scoping is a native, workspace-scoped
    # emission and an explicit non-goal of a bridge (bridge-refresh-safety.md); the token is
    # dropped so requesting bridge confinement now fails loudly instead of no-op'ing.
    "bridge:copilot-vscode-to-claude": frozenset(
        {"subagents", "hooks", "schedule", "mcp", "critic", "cache-split", "todo-projection", "parallelize"}
    ),
    "bridge:copilot-vscode-to-copilot-cli": frozenset({"manifest-routing"}),
    "bridge:copilot-cli-to-claude": frozenset({"subagents", "hooks"}),
    # goose-target bridges: `mcp` wires selected MCP servers into the emitted
    # bridge-orchestrator recipe (opt-in). `subagents` additionally emits one thin
    # stub recipe per source agent into .goose/recipes/ (pointers to the canonical
    # source; opt-in, default off). The `developer` (CLI) extension is always
    # emitted by the bridge recipe regardless of these tokens.
    "bridge:copilot-vscode-to-goose": frozenset({"mcp", "subagents"}),
    "bridge:claude-to-goose": frozenset({"mcp", "subagents"}),
    "bridge:copilot-cli-to-goose": frozenset({"mcp", "subagents"}),
}


class HostFeatureError(ValueError):
    """Raised when a subselector token is malformed or unknown."""


def parse_tokens(raw: str | None) -> list[str]:
    """Parse a CSV string of subselectors into a normalized, deduped list.

    Empty / None input returns ``[]`` (default emission).
    Unknown namespaces or features raise :class:`HostFeatureError`.
    """
    if not raw:
        return []
    tokens: list[str] = []
    seen: set[str] = set()
    for raw_tok in raw.split(","):
        tok = raw_tok.strip()
        if not tok:
            continue
        validate(tok)
        if tok in seen:
            continue
        seen.add(tok)
        tokens.append(tok)
    return tokens


def validate(token: str) -> None:
    """Validate a single ``<ns>:<feature>`` token; raise on error."""
    # Namespace may itself contain a colon (bridge:src-to-tgt), so split on
    # the last colon to separate feature from namespace.
    if ":" not in token:
        raise HostFeatureError(
            f"host feature token {token!r} must be of the form <namespace>:<feature>"
        )
    ns, feature = token.rsplit(":", 1)
    if ns not in _VALID_NAMESPACES:
        valid = ", ".join(sorted(_VALID_NAMESPACES))
        raise HostFeatureError(
            f"unknown host-feature namespace {ns!r} in token {token!r}; valid: {valid}"
        )
    known = _KNOWN_FEATURES.get(ns, frozenset())
    if feature not in known:
        valid = ", ".join(sorted(known)) or "(none defined)"
        raise HostFeatureError(
            f"unknown feature {feature!r} for namespace {ns!r}; valid: {valid}"
        )


def is_enabled(features: Iterable[str], namespace: str, feature: str) -> bool:
    """Return True iff ``<namespace>:<feature>`` is in the active set."""
    target = f"{namespace}:{feature}"
    return target in set(features)


#: Host-feature tokens each privilege_profile expands to. ``cooperative`` expands to
#: nothing (today's behavior, no OS boundary). ``confined`` and ``exclusive`` both request
#: the Claude sandbox (same token). They diverge at EMISSION, not here: ``exclusive`` adds
#: OS read-exclusion (``denyRead`` of protected paths — P3a) in ``claude._build_sandbox_block``
#: and triggers the P3b inbound-hardening advisory. The read-exclusion seals THIS team's
#: reads (outbound); the inbound "others can't read my tree" property is operator filesystem
#: hardening, which agentteams advises but does not enforce.
_PROFILE_FEATURE_TOKENS: dict[str, tuple[str, ...]] = {
    "cooperative": (),
    "confined": ("claude:sandbox",),
    "exclusive": ("claude:sandbox",),
}


#: Frameworks whose confinement request is their own ``<framework>:sandbox`` token (all others: ``claude:sandbox``).
_OWN_SANDBOX_TOKEN = frozenset({"goose", "codex", "grok", "antigravity"})


def _sandbox_token_for(framework: str | None) -> str:
    """Return the sandbox host-feature token a confined/exclusive profile expands to.

    The ``_PROFILE_FEATURE_TOKENS`` table carries the ``claude:sandbox`` token because
    Claude Code was the first (and long the only) framework with an agentteams-configured
    OS sandbox. P1-1 makes the expansion framework-aware: ``goose`` maps to its own
    ``goose:sandbox`` token (macOS Seatbelt via ``GOOSE_SANDBOX``, emitted by
    ``frameworks/_goose_sandbox_emit.py``), and ``codex`` (Phase 1a, 2026-10-08) maps to
    ``codex:sandbox`` (the operator-run ``.codex/confined-run.example.sh``, which runs Codex
    inside the neutral launcher), and ``grok`` (Phase 2, 2026-10-14) maps to ``grok:sandbox`` (the
    ``.grok/sandbox.toml`` profile, the ``[permission]`` block, ``.grok/confined-run.example.sh`` and the
    advisory hook gate). Every other framework (and a missing
    framework) keeps ``claude:sandbox`` — preserving the historical framework-agnostic
    behavior: the token is harmless on a framework whose emitter never reads it, and the
    unenforceable-host request is surfaced by :func:`privilege_profile_advisory` either
    way. Note this is platform-INDEPENDENT: the token records the confinement REQUEST;
    :func:`is_sandbox_capable` decides whether the current OS can ENFORCE it.
    """
    return f"{framework}:sandbox" if framework in _OWN_SANDBOX_TOKEN else "claude:sandbox"


#: The privilege_profile values the schema accepts. ``None`` is not in the set because a
#: missing profile is not a typo — it defaults to :data:`DEFAULT_PRIVILEGE_PROFILE` (see
#: :func:`validate_privilege_profile`). Any OTHER unrecognized value IS a typo and must
#: fail closed (CC-6): silently downgrading ``"exclusve"`` to unconfined looks like the
#: operator requested confinement while granting none.
VALID_PRIVILEGE_PROFILES: frozenset[str] = frozenset(_PROFILE_FEATURE_TOKENS)

#: The default privilege_profile a missing/empty field normalizes to. As of 2026-W39 this
#: is ``"confined"`` (was ``"cooperative"``): sandbox write-confinement is ENABLED BY
#: DEFAULT for every qualifying provider — enforcing hosts (Claude on macOS/Linux; Goose on
#: macOS Seatbelt; any framework, Codex and Copilot included, via the Linux+macOS neutral
#: launcher) emit their OS boundary; hosts with no emittable boundary (native Windows and
#: other non-Linux, non-macOS hosts, except Claude) degrade to the
#: :func:`privilege_profile_advisory`, never a silent no-op. This is constraint-TIGHTENING
#: and INERT UNTIL MERGED (agentteams emits a settings/config EXAMPLE, never writes the
#: operator's live settings.json / ~/.config/goose/config.yaml). Opt out of the OS boundary
#: by setting ``os_sandbox: "off"`` in the brief (or ``privilege_profile: "cooperative"``,
#: which also changes the gate hook and write-policy behaviour). Changing this constant is the
#: single source of truth for the default (schema ``default`` mirrors it for documentation).
DEFAULT_PRIVILEGE_PROFILE: str = "confined"


def validate_privilege_profile(profile: str | None) -> str:
    """Return the normalized privilege_profile, hard-erroring on an unknown value (CC-6).

    Args:
        profile: The requested profile, or ``None``. ``None`` and ``""`` normalize to
            :data:`DEFAULT_PRIVILEGE_PROFILE` (``"confined"`` as of 2026-W39 — a missing
            profile is a default, not a mistake). Any other value not in
            :data:`VALID_PRIVILEGE_PROFILES` raises.

    Returns:
        The validated profile string (one of :data:`VALID_PRIVILEGE_PROFILES`).

    Raises:
        ValueError: ``profile`` is a non-empty value that is not a recognized profile.
    """
    normalized = profile or DEFAULT_PRIVILEGE_PROFILE
    if normalized not in VALID_PRIVILEGE_PROFILES:
        allowed = ", ".join(sorted(VALID_PRIVILEGE_PROFILES))
        raise ValueError(
            f"unknown privilege_profile {profile!r}; expected one of: {allowed}. "
            "Refusing to silently downgrade an unrecognized profile to unconfined."
        )
    return normalized


def expand_privilege_profile(profile: str | None, framework: str | None = None) -> list[str]:
    """Return the host-feature tokens a privilege_profile implies.

    Args:
        profile: One of ``cooperative``, ``confined``, ``exclusive`` (or ``None`` → treated
            as :data:`DEFAULT_PRIVILEGE_PROFILE`). An unknown value expands to ``[]``. Callers that
            parse operator input should first run :func:`validate_privilege_profile` so an
            unrecognized profile fails closed rather than silently expanding to nothing.
        framework: The target framework id. ``confined``/``exclusive`` expand to that
            framework's sandbox token (``goose`` → ``goose:sandbox``, ``codex`` →
            ``codex:sandbox``); ``None`` or any other
            framework keeps ``claude:sandbox`` (the historical default). This is a REQUEST,
            platform-independent — enforceability is decided by :func:`is_sandbox_capable`.

    Returns:
        The list of ``<ns>:<feature>`` tokens to union into the active feature set.
    """
    base = _PROFILE_FEATURE_TOKENS.get(profile or DEFAULT_PRIVILEGE_PROFILE, ())
    if not base:
        return []
    token = _sandbox_token_for(framework)
    return [token if tok == "claude:sandbox" else tok for tok in base]


def is_sandbox_capable(framework_id: str, platform: str | None = None) -> bool:
    """Return True iff agentteams can emit an OS-enforced sandbox for ``framework_id`` HERE.

    This is the single, platform-aware decision function behind the emit-vs-fail-closed
    gating:

    * **Linux — framework-NEUTRAL, any framework.** agentteams emits a provider-agnostic
      ``bwrap`` launcher (repo-root ``sandbox/confine-run.sh``, via ``_linux_sandbox_emit.py``:
      read-only root + rootless netns + NoNewPrivs + credential read-exclusion) that wraps ANY
      process, so Linux enforceability does not depend on the framework. This is deliberately
      not goose-gated and not ``.goose/``-pathed (operator correction 2026-08-31: no harness
      preference in agentteams). Enforcement-VERIFIED on a live kernel (baseAgent
      ``layerc-escape-tests.sh`` [5][6], 6/6, incl. a real ``goose`` process).
    * **macOS — framework-NEUTRAL, any framework (2026-W36).** The SAME launcher's
      ``build_macos`` branch (``sandbox-exec`` + a generated Seatbelt profile, RLIMIT_CPU/NPROC
      caps, a loopback-only proxy DNS contract, a non-exhaustive setuid-exec denylist) is emitted
      for ANY framework via ``macos_sandbox_output_files``, so like Linux the boundary does not
      depend on the framework. It is manual-wire (not auto-applied) and ENFORCEMENT-UNVERIFIED
      until ``mac-escape-tests.sh`` passes UNNESTED on the target box — both surfaced by
      :func:`privilege_profile_advisory`, never silent.
    * ``claude`` — always capable (Claude Code configures its own Seatbelt/bubblewrap
      sandbox on macOS/Linux; native Windows degrades to advisory inside Claude Code's own
      behavior, which agentteams still emits a block for).
    * ``goose`` — on **macOS** additionally has a native Apple Seatbelt path (``sandbox-exec`` +
      ``GOOSE_SANDBOX``, emitted by ``_goose_sandbox_emit.py``); macOS is already covered
      framework-neutrally above. On **Windows** there is no emittable OS boundary, so a
      confined/exclusive goose team there fails closed / advises (honest fail-closed).
    * anything else — capable on Linux/macOS (launcher), not on Windows/other.

    Args:
        framework_id: The target framework id.
        platform: Override for the platform string (defaults to live ``sys.platform``).
            Supplied by tests to exercise the Linux/Windows branch deterministically.

    Returns:
        Whether an OS boundary can be emitted for this framework on this platform.
    """
    plat = sys.platform if platform is None else platform
    if plat.startswith("linux"):
        # Framework-neutral: the emitted bwrap launcher wraps any process (correction #2).
        return True
    if plat == "darwin":
        # Framework-neutral on macOS too (2026-W36): the SAME launcher's build_macos branch is
        # emitted for any framework (macos_sandbox_output_files). Manual-wire + enforcement-
        # UNVERIFIED until mac-escape-tests.sh passes unnested — surfaced by the advisory below.
        return True
    if framework_id == "claude":
        return True
    # Remaining platforms are Windows/other: no emittable boundary for goose or anything else.
    return False


#: Frameworks for which agentteams can emit OS-enforced write-confinement on THIS host.
#: On **Linux** every framework qualifies framework-neutrally (the emitted bwrap launcher
#: wraps any process), so on a Linux host both sampled ids below resolve True. Claude Code
#: always qualifies (native Seatbelt/bubblewrap). Goose additionally qualifies on **macOS**
#: (Apple Seatbelt via GOOSE_SANDBOX); on **Windows** a confined/exclusive goose profile
#: still degrades to the privilege_profile_advisory (honest fail-closed). This set only
#: samples ("claude", "goose") for backward compatibility — the authoritative, framework-
#: complete decision path is :func:`is_sandbox_capable` (which returns True for ANY framework
#: on Linux); prefer calling it directly over reading this convenience set.
SANDBOX_CAPABLE_FRAMEWORKS: frozenset[str] = frozenset(
    fw for fw in ("claude", "goose") if is_sandbox_capable(fw)
)


#: Honest descriptor of the macOS resource-cap augmentation the emitted launcher carries
#: (``build_macos`` branch, 2026-W36). This is the single source of truth for "what macOS augments
#: vs. what it deliberately WON'T do"; it is the value a team manifest's ``mac_resource_caps`` field
#: records, and the advisory/docs are kept in step with it. Each entry states the flag, the kernel
#: mechanism (or lack of one), and the HONEST ceiling — never a confined claim the OS does not
#: enforce. There is deliberately NO syscall-filtering entry (operator decision 2026-W36: seccomp-
#: grade policy is a Linux host / Layer B concern, never emitted here).
MAC_RESOURCE_CAPS: dict[str, dict[str, str]] = {
    # Tier A — in-core, unprivileged, kernel-enforced.
    "cpu_max": {
        "flag": "--cpu-max SEC",
        "tier": "A",
        "mechanism": "RLIMIT_CPU via ulimit -t (per-PROCESS cpu-second cap, SIGXCPU->SIGKILL)",
        "status": "enforced",
        "ceiling": "per-process, NOT an aggregate/tree quota; DoS-bounding, not a fair-share throttle",
    },
    # Tier B — interface only; isolates a tenant ONLY under an operator-provisioned dedicated uid.
    "nproc_max": {
        "flag": "--nproc-max N",
        "tier": "B",
        "mechanism": "RLIMIT_NPROC via ulimit -u (per-UID)",
        "status": "conditional",
        "ceiling": "isolates a tenant ONLY under a dedicated uid; on a shared uid it is a self-DoS "
        "knob, not isolation. The launcher NEVER drops uid (no sudo/launchctl) — provisioning is OOB",
    },
    # Tier C — fail-honest; accepted for interface parity but enforces NOTHING on macOS.
    "mem_max": {
        "flag": "--mem-max MiB",
        "tier": "C",
        "mechanism": "none (RLIMIT_AS/DATA/RSS broken on arm64; taskpolicy fires only under pressure)",
        "status": "uncapped",
        "ceiling": "memory is UNCAPPED on bare macOS; the launcher warns LOUDLY and proceeds. A hard "
        "cap requires a VM / container / Linux host (Layer B)",
    },
}


def os_sandbox_mechanism_available(platform: str | None = None) -> bool | None:
    """Probe whether the LIVE host actually has the OS mechanism to enforce a boundary (C3).

    :func:`is_sandbox_capable` answers "can agentteams EMIT a boundary type for this
    framework/platform" — it does NOT check whether the mechanism to run it is present. On a
    Linux host without ``bwrap`` (or with unprivileged user namespaces disabled), or a macOS
    host without ``sandbox-exec``, the emitted launcher/profile enforces NOTHING, yet nothing
    warned (audit 2026-W39, adversarial SEV-2 / security F8). This probe closes that gap.

    It is a LIVE-host probe (binaries + kernel knobs), so it is only meaningful for the actual
    running platform. Callers pass ``platform=None`` (or the live value) to consult it; a
    hypothetical platform override returns ``None`` (unknown — do not guess another host).

    Args:
        platform: Platform string; defaults to live ``sys.platform``. A value that differs
            from the live platform yields ``None`` (cannot probe a host we are not on).

    Returns:
        ``True`` if the enforcing mechanism is present, ``False`` if it is provably absent,
        ``None`` when it cannot be determined (non-live platform, or an unrecognized OS).
    """
    plat = sys.platform if platform is None else platform
    if plat != sys.platform:
        return None  # cannot probe a platform we are not running on
    if plat == "darwin":
        return shutil.which("sandbox-exec") is not None
    if plat.startswith("linux"):
        if shutil.which("bwrap") is None:
            return False
        # Unprivileged user namespaces must be available for rootless bwrap. Check the common
        # kernel knobs; absence of the file (older kernels) is treated as "unknown", not False.
        for knob in ("/proc/sys/kernel/unprivileged_userns_clone",
                     "/proc/sys/user/max_user_namespaces"):
            if _read_kernel_knob(knob) == "0":
                return False
        return True
    return None  # unrecognized OS — unknown


def _read_kernel_knob(path: str) -> str | None:
    """Return a /proc knob's stripped value, or None if it cannot be read (not a swallow:
    a return-based handler, so it does not trip the CH-24 pass/continue ratchet)."""
    try:
        return open(path, encoding="utf-8").read().strip()  # noqa: SIM115 - one-shot read
    except OSError:
        return None


def privilege_profile_advisory(
    profile: str | None,
    framework_id: str,
    host_features: Iterable[str] | None = None,
    *,
    platform: str | None = None,
    mechanism_available: bool | None = None,
    requested: bool | None = None,
) -> dict[str, str] | None:
    """Return an advisory dict when confinement is requested but unenforceable on this host.

    OS-level enforcement exists on a sandbox-capable framework/platform only —
    :func:`is_sandbox_capable`: framework-NEUTRAL on **Linux** and (since 2026-W36) **macOS**
    via the emitted ``confine-run.sh`` launcher, plus ``claude`` on every platform (native Claude
    Code sandbox). On **Windows/other** there is no emittable boundary for any non-``claude``
    framework. A request made either way — via ``privilege_profile`` confined/exclusive OR a
    directly-passed ``claude:sandbox``/``goose:sandbox`` host-feature token — on a target that
    cannot enforce it HERE emits no boundary, so it is advisory only: a state that must be
    surfaced, never silent. Note the two enforceable-but-MANUAL cases (Linux/macOS launcher for a
    non-``claude``/``goose`` framework) get a NON-FATAL manual-wire advisory below, distinct from
    the fatal unenforced-host one.

    Args:
        profile: The active ``privilege_profile`` (``cooperative``/``confined``/``exclusive``).
        framework_id: The target framework id (e.g. ``claude``, ``goose``).
        host_features: The effective host-feature tokens; a direct ``claude:sandbox``,
            ``goose:sandbox`` or ``codex:sandbox`` token here also counts as a confinement
            request. ``None`` is
            treated as empty.
        platform: Override for the platform string (defaults to live ``sys.platform``);
            forwarded to :func:`is_sandbox_capable` so callers/tests can evaluate the
            Linux/Windows branch deterministically.
        mechanism_available: Test/override hook for the live host mechanism probe
            (:func:`os_sandbox_mechanism_available`). ``None`` (default) consults the live
            probe; pass ``True``/``False`` to evaluate the mechanism-unavailable branch
            deterministically without depending on the test host's ``bwrap``/``sandbox-exec``.
        requested: The effective OS-sandbox state when the caller knows it
            (``sandbox_state.effective_sandbox_state(manifest).os``, P00). ``None`` (default)
            infers the request from ``profile`` and the tokens, as before; ``False`` means the
            OS sandbox is switched off, so nothing is requested and no advisory is returned.

    Returns:
        An advisory ``{"code", "message"}`` dict when confinement is requested that the
        target cannot enforce (or the host lacks the enforcing mechanism), else ``None``.
    """
    hf = list(host_features or [])
    sandbox_token = next(
        (t for t in ("claude:sandbox", "goose:sandbox", "codex:sandbox", "grok:sandbox") if t in hf), None
    )
    if requested is None:
        requested = profile in {"confined", "exclusive"} or sandbox_token is not None
    if not requested:
        return None
    how = (
        f"privilege_profile={profile!r}"
        if profile in {"confined", "exclusive"}
        else (sandbox_token or "os_sandbox='on'")
    )
    plat = sys.platform if platform is None else platform

    if not is_sandbox_capable(framework_id, plat):
        # No emittable boundary here (Windows / any non-Linux non-macOS target, or a non-claude
        # framework off Linux+macOS). This is the FATAL advisory: resolve_host_features_and_advise
        # fail-closes on it unless --allow-unenforced-confinement.
        return {
            "code": "privilege-profile-unenforced-host",
            "message": (
                f"{how} requests workspace write-confinement, but agentteams cannot emit an "
                f"OS-level sandbox for the {framework_id!r} framework on this platform "
                f"({plat}). No enforcement is emitted for this target — the request is "
                "ADVISORY ONLY here. OS-enforced confinement is available framework-neutrally "
                "on **Linux** (an emitted provider-agnostic bwrap launcher, "
                "'sandbox/confine-run.sh', wraps any process), on the 'claude' framework "
                "everywhere (Claude Code sandbox), and on the 'goose' framework on macOS "
                "(Apple Seatbelt via GOOSE_SANDBOX). On **Windows** and every other "
                "non-Linux target without a native sandbox, confine from OUTSIDE the process "
                "instead: a container plus seccomp-bpf + Landlock and egress filtering."
            ),
        }

    # C3 (audit 2026-W39): the boundary TYPE is emittable, but does THIS host actually have
    # the mechanism to enforce it? Probe bwrap+userns (Linux) / sandbox-exec (macOS). When the
    # mechanism is provably absent, the emitted launcher/profile enforces NOTHING even if the
    # operator wraps it, so surface a LOUD advisory that names the missing mechanism (never a
    # silent pass). NON-FATAL by default (the boundary is correct; it just needs the mechanism
    # installed) — set --allow-unenforced or install the mechanism. Excludes claude, whose
    # enforcement is Claude Code's own sandbox, not our launcher.
    avail = (
        mechanism_available if mechanism_available is not None
        else os_sandbox_mechanism_available(plat)
    )
    if requested and framework_id != "claude" and avail is False:
        need = "bubblewrap (`bwrap`) + unprivileged user namespaces" if plat.startswith("linux") \
            else "`sandbox-exec`"
        return {
            "code": "privilege-profile-mechanism-unavailable",
            "message": (
                f"{how}: agentteams can emit an OS boundary for {framework_id!r} on this "
                f"platform ({plat}), but the enforcing mechanism is NOT present on this host "
                f"({need} missing/disabled). The emitted launcher/profile will enforce NOTHING "
                "until you install it — do NOT treat a merged/wrapped boundary as confinement "
                "here. Install the mechanism and re-verify, confine from a container, or "
                "re-run with --allow-unenforced-confinement to proceed with this advisory."
            ),
        }

    # Codex (Phase 1a): name the emitted Codex wrapper, and the honest label, in both manual-wire
    # advisories. Generation cannot verify that Codex is launched through it.
    codex_note = (
        " For Codex, run it through '.codex/confined-run.example.sh' (Codex's own sandbox off "
        "inside the launcher, which is the boundary); per-role limits on Codex stay "
        "instruction-level only, except under write_policy orchestrator-only, where a generated role gate "
        "limits spawned agents to read-only tools; agentteams cannot verify how Codex is launched."
        if framework_id == "codex" else ""
    )

    if plat.startswith("linux") and framework_id != "claude":
        # Enforcement IS emittable on Linux (the framework-neutral bwrap launcher), but for every
        # framework EXCEPT claude the launcher is the ONLY emitted boundary and it is NOT
        # auto-applied: it confines nothing until the operator wraps the agent invocation with it.
        # Suppressing all signal here would let an operator who requested `confined`, saw no
        # warning, and found `sandbox/confine-run.sh` believe the team is confined when nothing
        # runs it (the silent false-confinement the bridge tokens were blocked to prevent). So
        # surface a NON-FATAL advisory — enforceable-but-manual, never a fail-closed raise
        # (enforcement is genuinely available). claude is excluded because Claude Code's own native
        # sandbox (the emitted settings block, auto-applied once merged, with its own P1-3 verify)
        # is claude's real boundary — the redundant launcher does not change that, so telling a
        # claude operator "nothing is confined until you wrap the launcher" would be false.
        return {
            "code": "privilege-profile-linux-launcher-manual-wire",
            "message": (
                f"{how}: OS-confinement IS available on Linux — agentteams emitted the "
                "framework-neutral bwrap launcher 'sandbox/confine-run.sh'. But it is NOT "
                "auto-applied: you MUST wrap your agent invocation with it "
                "('sandbox/confine-run.sh --scratch DIR --egress deny -- <your agent cmd>'). "
                "Nothing is confined until you do — the emitted launcher on its own enforces "
                "nothing. For any cross-repo coordination_write_roots, pass each as "
                "'--coord-root <sibling path>' (NOT --writable): --coord-root FAILS CLOSED if the "
                "sibling is missing, whereas --writable would silently create an empty dir and mask "
                "the misconfiguration." + codex_note
            ),
        }

    if plat == "darwin" and framework_id not in {"claude", "goose"}:
        # macOS mirror of the Linux manual-wire advisory (2026-W36). The SAME launcher's
        # build_macos branch IS emitted for these frameworks (macos_sandbox_output_files), so the
        # request is genuinely enforceable-but-manual — a NON-FATAL advisory, never a fail-closed
        # raise. claude/goose are excluded: each has its own auto-applied native macOS boundary
        # (Claude Code Seatbelt; goose GOOSE_SANDBOX via _goose_sandbox_emit), so telling their
        # operators "nothing is confined until you wrap the launcher" would be false. Suppressing
        # signal for the rest would recreate the silent false-confinement the Linux branch exists
        # to prevent. The honest macOS residuals + the enforcement-UNVERIFIED gate ride along so a
        # green "confined" is never implied before the on-host deny test passes.
        return {
            "code": "privilege-profile-macos-launcher-manual-wire",
            "message": (
                f"{how}: OS-confinement IS available on macOS — agentteams emitted the "
                "framework-neutral launcher 'sandbox/confine-run.sh' (build_macos branch: "
                "sandbox-exec + a generated Seatbelt profile, RLIMIT_CPU/NPROC caps, a "
                "loopback-only proxy DNS contract, and a NON-EXHAUSTIVE setuid-exec denylist). "
                "But it is NOT auto-applied: you MUST wrap your agent invocation with it "
                "('sandbox/confine-run.sh --scratch DIR --egress deny -- <your agent cmd>'). "
                "Nothing is confined until you do. HONEST RESIDUALS (macOS): memory is UNCAPPED "
                "(--mem-max is interface-only; a hard cap needs a VM/container/Linux host); NO "
                "syscall filtering is emitted; the setuid denylist is compensating hardening, NOT "
                "no-new-privs; sole-proxy egress is loopback-only (remote-address control lives "
                "out-of-band in PF). And the whole macOS path is ENFORCEMENT-UNVERIFIED until "
                "'sandbox/mac-escape-tests.sh' passes UNNESTED, with its positive controls, on the "
                "target box — wiring-verified is not enforcement-verified." + codex_note
            ),
        }

    if framework_id == "claude" and not (plat.startswith("linux") or plat == "darwin"):
        # claude on native Windows/other (audit 2026-W39, security F2): is_sandbox_capable
        # returns True for claude on every platform (agentteams always emits the settings
        # block), so the fatal branch above is skipped — but Claude Code does NOT OS-enforce
        # the block on native Windows (the emitted block's own comment says so). Returning
        # None here would ship a protective-LOOKING block with no signal (silent
        # false-confinement). Surface a NON-FATAL disclosure instead: the block is emitted
        # but enforcement on this platform depends on Claude Code and is not guaranteed.
        return {
            "code": "privilege-profile-claude-native-windows-advisory",
            "message": (
                f"{how}: agentteams emits the Claude sandbox settings block, but on native "
                f"Windows ({plat}) OS-level enforcement is Claude-Code-dependent and NOT "
                "guaranteed — the block may be advisory only here. Do not treat a merged "
                "block as proof of confinement on this platform; confine from OUTSIDE "
                "(a VM/container) or run under WSL2 (which reports as linux and uses the "
                "emitted bwrap launcher). Re-verify enforcement on the target box."
            ),
        }

    # An emittable boundary that IS wired through the framework's own config — claude on
    # Linux/macOS (native settings-block sandbox, with its own P1-3 verify) and goose on macOS
    # (Seatbelt via the emitted GOOSE_SANDBOX example) — surfaces no extra advisory here.
    return None


def merge_profile_features(
    features: Iterable[str], profile: str | None, framework: str | None = None,
    *, os_sandbox: str | None = None,
) -> list[str]:
    """Union explicit feature tokens with a privilege_profile's expansion.

    Order-preserving and idempotent: explicit tokens keep their position and a
    profile-implied token already present is not duplicated. ``cooperative`` adds
    nothing and therefore never strips an explicitly requested ``claude:sandbox``;
    ``os_sandbox="off"`` does (P00: the dedicated switch removes every ``*:sandbox`` token).

    Args:
        features: The explicitly-selected tokens (e.g. from --target-host-features).
        profile: The privilege_profile whose expansion is unioned in.
        framework: The target framework id, forwarded to :func:`expand_privilege_profile`
            so ``goose`` unions ``goose:sandbox`` and ``codex`` unions ``codex:sandbox`` (not
            ``claude:sandbox``). ``None`` keeps
            the historical ``claude:sandbox`` expansion.
        os_sandbox: The effective OS-sandbox switch (P00). ``"off"`` drops every token ending
            ``:sandbox`` (explicit ones included: the caller has already refused an argv
            conflict); ``"on"`` adds the framework's own sandbox token even under
            ``cooperative``; ``None`` (absent) is the historical behaviour, byte-identical.

    Returns:
        The merged, deduped token list.
    """
    merged = list(features)
    for tok in expand_privilege_profile(profile, framework):
        if tok not in merged:
            merged.append(tok)
    if os_sandbox == "off":
        return [t for t in merged if not str(t).endswith(":sandbox")]
    if os_sandbox == "on":
        own = _sandbox_token_for(framework)
        if own not in merged:
            merged.append(own)
    return merged


__all__ = [
    "HostFeatureError",
    "MAC_RESOURCE_CAPS",
    "SANDBOX_CAPABLE_FRAMEWORKS",
    "expand_privilege_profile",
    "is_enabled",
    "is_sandbox_capable",
    "merge_profile_features",
    "parse_tokens",
    "privilege_profile_advisory",
    "validate",
]
