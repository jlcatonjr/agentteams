"""artifacts.py — delivery-receipt / eval-suite / model-routing / memory-index writers.

Extracted verbatim from build_team.py (CH-07). Schema paths resolve through
`cli/schema_cache._schema_path`, which anchors at `parents[1]/schemas` — the
package-bundled `agentteams/schemas` dir shipped in the wheel via `package-data`.
build_team re-exports these so main and tests resolve them unchanged.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentteams.atomicio import _atomic_write_text
from agentteams.backup import BACKUP_DIR_NAME as _BACKUP_DIR_NAME
from agentteams.plan_paths import PLAN_DIR

# Re-exported for build_team's namespace (see module docstring) and tests:
# _require_jsonschema and _SCHEMA_VALIDATOR_CACHE were carved into schema_cache
# but their old import sites resolve through agentteams.cli.artifacts.
from agentteams.cli.schema_cache import (
    _SCHEMA_VALIDATOR_CACHE,
    _load_schema_bytes,
    _require_jsonschema,
    _schema_path,
    _validate_against_schema,
    _validate_cached,
    _vcache_hit,
    _vcache_key,
    _vcache_store,
)
from agentteams.errors import (
    CodeIndexError,
    DeliveryReceiptError,
    EvalSuiteError,
    MemoryIndexError,
    ModelRoutingError,
)

if TYPE_CHECKING:
    from agentteams.codex_mcp_emit import CodexMCPEmissionResult
    from agentteams.mcp_emit import MCPEmissionResult

def _compute_file_hashes(written_abs_paths: list[str], output_dir: Path) -> dict[str, str]:
    """Return a mapping of relative path → 16-char SHA-256 hex for written files.

    Paths are stored relative to output_dir so the build-log is portable.
    """
    import hashlib
    import os
    hashes: dict[str, str] = {}
    for abs_path_str in written_abs_paths:
        abs_path = Path(abs_path_str)
        if not abs_path.exists():
            continue
        try:
            rel = str(abs_path.relative_to(output_dir))
        except ValueError:
            # File is outside output_dir (e.g. ../copilot-instructions.md, or
            # further out still, e.g. .vscode/tasks.json) — os.path.relpath
            # handles any number of ../ segments, unlike relative_to, so the
            # build-log never falls back to a raw absolute path (that would
            # leak the operator's home-directory username into a tracked file).
            rel = os.path.relpath(abs_path, output_dir)
        digest = hashlib.sha256(abs_path.read_bytes()).hexdigest()[:16]
        hashes[rel] = digest
    return hashes
DELIVERY_RECEIPT_REL_PATH = "references/delivery-receipt.json"




def _read_front_matter_or_empty(path: Path) -> dict[str, str]:
    """Return a file's front-matter keys, or ``{}`` when it cannot be read.

    Return-empty rather than except-and-continue: CH-24's ratchet
    (``tests/test_code_hygiene.py::SWALLOW_BASELINE``) counts ``except`` clauses whose body is
    only ``pass``/``continue``, and an unreadable file during baseline collection does not need
    to be one of them.

    Args:
        path: The emitted file to read.

    Returns:
        ``{key: value}``, empty when the file is unreadable.
    """
    from agentteams.fences import _front_matter_keys

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    return _front_matter_keys(text)

def _compute_front_matter_baseline(
    written_abs_paths: list[str],
    output_dir: Path,
    template: dict[str, dict[str, str]] | None = None,
    previous: dict[str, dict[str, str]] | None = None,
) -> dict[str, dict[str, str]]:
    """Record each emitted file's front matter for the three-way merge on later updates.

    Args:
        written_abs_paths: Absolute paths of every file this run wrote, merged or left unchanged.
        output_dir: The agents directory, used to relativise keys.
        template: Each file's front matter in this run's template render. When given, only the values
            agentteams authored are recorded (:func:`agentteams.front_matter_baseline.compute`); when None,
            the front matter as written (the version-1 baseline, which a kept project value pollutes).
        previous: The previous version-2 baseline, carried forward for keys the project holds.

    Returns:
        ``{rel_path: {key: value}}`` for files that have front matter; files without one are
        omitted rather than stored empty, so absence stays distinguishable from "no keys".
    """
    baseline: dict[str, dict[str, str]] = {}
    for abs_path in written_abs_paths:
        path = Path(abs_path)
        if path.suffix != ".md" or not path.is_file():
            continue
        keys = _read_front_matter_or_empty(path)
        if keys:
            rel = _baseline_key(path, output_dir)
            if rel is not None:
                baseline[rel] = keys
    if template is None:
        return baseline
    from agentteams.front_matter_baseline import compute

    return compute(baseline, template, previous)


def _baseline_key(path: Path, output_dir: Path) -> str | None:
    """The build-log key for *path*: POSIX, relative to *output_dir*, never absolute (OI-21).

    A file outside the agents dir (a Claude skill under ``.claude/skills/``) gets the ``../`` form emit already
    uses for such files (``../skills/<slug>/SKILL.md``). Build logs are committed, and an absolute key leaked
    the operator's username and directory layout. That key is also the ``rel_path`` emit looks up, so skills
    now get the same three-way front-matter merge as agent files (capability keys stay proposal-only). A path
    that can't be expressed relatively (another drive) is omitted, which fails safe: no baseline, nothing
    auto-applied.
    """
    try:
        rel = os.path.relpath(path, output_dir)
    except ValueError:  # another drive (Windows): no relative form exists
        return None
    return None if os.path.isabs(rel) else Path(rel).as_posix()

def _sanitized_output_dir(output_dir: Path) -> str:
    """Return a receipt-safe representation of *output_dir*.

    Repo-relative when *output_dir* is inside a git repository (walks up looking
    for `.git`), else just the directory's own name. Never returns an absolute
    path — an absolute path embeds the operator's home directory / OS username,
    which is fine for a private consumer output dir but leaks real machine
    identity when the receipt lands in a tracked, published artifact (e.g. this
    repository's own `examples/*/expected/` fixtures). The schema documents
    `output_dir` as "absolute or repo-relative... informational only", so a
    repo-relative value is fully conformant.
    """
    resolved = output_dir.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return str(resolved.relative_to(candidate))
    return resolved.name


def _write_delivery_receipt(manifest: dict, output_dir: Path) -> Path:
    """Write a P3 delivery receipt attesting that ``--update`` succeeded.

    The receipt is written AFTER the build-log (``_write_run_log``) inside the
    same ``not args.dry_run and result.success`` block, so its
    ``manifest_fingerprint`` always matches the build-log just written. This is
    the "heal first, attest second" ordering (see R3 rationale in
    ``docs_src/delivery-procedure.md``). If the receipt write
    fails after the log is written, the next ``--update`` converges to zero
    drift and re-emits the receipt — the safe failure direction.

    The receipt is excluded from drift detection by construction: it is never
    added to the rendered set, ``output_files``, ``template_hashes``, or
    ``file_hashes``. See ``schemas/delivery-receipt.schema.json`` for the
    contract; see ``docs_src/delivery-procedure.md`` for the procedure and the
    "heal first, attest second" (R3) ordering rationale.

    The payload is validated against ``schemas/delivery-receipt.schema.json``
    at write time (RA2); a non-conforming receipt raises
    ``DeliveryReceiptError`` and is *not* written. Callers treat that as
    non-fatal — the build-log heal stands and the next ``--update`` re-emits.
    """
    from datetime import datetime, timezone

    from agentteams import drift as _drift
    try:
        from agentteams import __version__ as _agentteams_version
    except (ImportError, AttributeError):  # version attr legitimately absent
        _agentteams_version = None

    receipt: dict[str, object] = {
        "artifact_type": "delivery-receipt",
        "receipt_schema_version": "1.0",
        "delivered_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project_name": manifest.get("project_name", ""),
        "framework": manifest.get("framework", ""),
        "manifest_fingerprint": _drift.compute_manifest_fingerprint(manifest),
        "fingerprint_algo_version": _drift.FINGERPRINT_ALGO_VERSION,
        "output_dir": _sanitized_output_dir(output_dir),
    }
    if _agentteams_version:
        receipt["agentteams_version"] = str(_agentteams_version)

    # RA2: validate against the shipped schema before writing. A non-conforming
    # receipt is a real defect we want surfaced — not silently written. A
    # missing jsonschema module degrades to a non-fatal DeliveryReceiptError
    # (see _require_jsonschema) rather than crashing a completed merge.
    schema_bytes = _load_schema_bytes(
        _schema_path("delivery-receipt.schema.json"), DeliveryReceiptError, "delivery receipt"
    )
    _validate_against_schema(
        receipt, schema_bytes, error_cls=DeliveryReceiptError, label="delivery receipt"
    )

    receipt_path = output_dir / DELIVERY_RECEIPT_REL_PATH
    _atomic_write_text(receipt_path, json.dumps(receipt, indent=2) + "\n")
    return receipt_path
EVAL_SUITE_REL_PATH = "references/eval-suite.json"
def _write_eval_suite(manifest: dict, output_dir: Path) -> Path:
    """Emit the framework-neutral eval suite (Cluster A Phase 2, increment 1).

    Mirrors ``_write_delivery_receipt``: build from the manifest, validate
    against ``schemas/eval-suite.schema.json`` before writing, raise
    ``EvalSuiteError`` (a RuntimeError, never OSError) on non-conformance and
    write nothing. Generator-owned artifact at
    ``<output_dir>/references/eval-suite.json``; excluded from drift by
    construction (never added to the rendered set, output_files_map,
    template_hashes, or file_hashes; never read by --check or --update). See
    ``schemas/eval-suite.schema.json`` and ``docs_src`` for the contract.
    """
    from agentteams.eval_suite import build_eval_suite

    suite = build_eval_suite(manifest)

    schema_bytes = _load_schema_bytes(
        _schema_path("eval-suite.schema.json"), EvalSuiteError, "eval suite"
    )
    _validate_against_schema(suite, schema_bytes, error_cls=EvalSuiteError, label="eval suite")

    suite_path = output_dir / EVAL_SUITE_REL_PATH
    _atomic_write_text(suite_path, json.dumps(suite, indent=2) + "\n")
    return suite_path
MODEL_ROUTING_REL_PATH = "references/model-routing.json"
#: Where the strict agent-privilege switch is emitted, relative to the team root. The
#: security gate reads this at enforcement time; an ABSENT file is treated as OFF (a
#: workspace that predates the feature is never surprised into fail-closed behavior).
from agentteams.signing_switch import SWITCH_REL as AGENT_PRIVILEGE_REL_PATH  # noqa: E402  (single home)


def _write_agent_privilege_config(manifest: dict, output_dir: Path) -> Path | None:
    """Emit ``references/agent-privilege.json`` carrying the enforce-signing switch.

    Framework-neutral (the security gate that reads it is framework-neutral). Written on
    every generate/update so the switch is explicit in the team; the value is
    ``manifest['enforce_decision_signing']`` (defaulted true in ``analyze.build_manifest``
    when the brief does not set it). Returns the switch path, or ``None`` when the manifest
    carries no switch (older manifests — nothing to emit). An existing switch is rewritten only
    when the pipeline owns it (``signing_switch.apply_switch``); a true -> false change and a
    kept, divergent switch each print a notice the fleet treats as a REVIEW reason.

    Args:
        manifest: The team manifest.
        output_dir: The team root.

    Returns:
        The switch path, or ``None`` when there is no switch to emit.

    Raises:
        OSError: The write failed, or the switch / ``references/`` is a symlink.
    """
    if "enforce_decision_signing" not in manifest:
        return None
    from agentteams.signing_switch import NATIVE_NOTE, apply_switch

    # Tracks the description on every render, but only for a switch the pipeline owns: a
    # hand-written / marker-less one is kept and reported (signing_switch, 2026-10-11).
    outcome = apply_switch(output_dir, bool(manifest.get("enforce_decision_signing")), NATIVE_NOTE)
    for line in outcome.notices:
        print(line)
    return outcome.path


#: Where the management-authority config is emitted, relative to the team root. Names this
#: repo's management-repo status and the manager teams authorized to issue signed directives;
#: read alongside the authorized-managers roster and the management-directives ledger. An
#: ABSENT file means "no management authority declared" (the byte-identical-when-off default).
MANAGEMENT_AUTHORITY_REL_PATH = "references/management-authority.json"


def _write_management_authority_config(output_dir: Path, manifest: dict) -> Path | None:
    """Emit ``references/management-authority.json`` (+ roster + ledger stub) for a management repo.

    Opt-in and byte-identical-when-off, exactly like :func:`_write_agent_privilege_config` and the
    other manifest-gated writers (``enforce_decision_signing`` / ``workspace_write_roots``): emits
    NOTHING unless the manifest declares management authority, so an existing team that predates the
    feature is untouched. Two triggers:

    * ``authorized_managers`` non-empty OR ``is_management_repo`` true → write the
      ``management-authority.json`` switch (``is_management_repo`` + ``authorized_managers`` + a
      one-line note);
    * ``authorized_managers`` non-empty → ALSO write the authorized-managers roster
      (:data:`management_directives.AUTHORIZED_MANAGERS_REL`, header ``#`` comment lines then one
      manager team-id per line) and create a header-only management-directives ledger stub
      (:data:`management_directives.MGMT_DIRECTIVES_LOG_REL`, the ``,``-joined
      :data:`management_directives.MGMT_DIRECTIVE_COLUMNS` header) — but ONLY if the ledger does
      not already exist, so a re-emit NEVER clobbers a ledger that already holds signed rows.

    Args:
        output_dir: The team root.
        manifest: The team manifest (reads ``is_management_repo`` and ``authorized_managers``).

    Returns:
        The written config path, or ``None`` when the manifest declares no management authority
        (neither field set) — nothing is written in that case.
    """
    from agentteams.cli import management_directives as _md

    authorized = manifest.get("authorized_managers") or []
    is_mgmt = bool(manifest.get("is_management_repo"))
    if not authorized and not is_mgmt:
        return None

    payload = {
        "is_management_repo": is_mgmt,
        "authorized_managers": list(authorized),
        "note": (
            "Management-repository endowment: names this repo's management status and the "
            "manager teams authorized to issue signed, scoped management directives. See "
            "references/instruction-authority.reference.md."
        ),
    }
    config_path = output_dir / MANAGEMENT_AUTHORITY_REL_PATH
    _atomic_write_text(config_path, json.dumps(payload, indent=2) + "\n")

    if authorized:
        roster_path = output_dir / _md.AUTHORIZED_MANAGERS_REL
        roster_lines = [
            "# Authorized manager teams for this managed repository.",
            "# One manager team-id per line; '#' comments and blank lines are ignored.",
            "# A signed management directive is honoured only if its manager_team is listed here.",
            *[str(manager) for manager in authorized],
        ]
        _atomic_write_text(roster_path, "\n".join(roster_lines) + "\n")

        # Header-only ledger stub — but NEVER clobber an existing ledger (it holds signed rows).
        ledger_path = output_dir / _md.MGMT_DIRECTIVES_LOG_REL
        if not ledger_path.exists():
            _atomic_write_text(ledger_path, ",".join(_md.MGMT_DIRECTIVE_COLUMNS) + "\n")

    return config_path


def _write_model_routing(manifest: dict, output_dir: Path) -> Path:
    """Emit the framework-neutral model-routing contract (F6, opt-in).

    Called ONLY when ``--cost-routing`` is set. Same RA2 contract as
    ``_write_eval_suite``: pure build → schema-validate against
    ``schemas/model-routing.schema.json`` → raise ``ModelRoutingError``
    (RuntimeError, never OSError) and write nothing on non-conformance.
    Generator-owned, drift-excluded by construction (``.json``; never in
    output_files_map/template_hashes/file_hashes; never read by --check or
    --update). Does NOT modify any rendered agent file.
    """
    from agentteams.model_routing import build_routing_contract

    contract = build_routing_contract(manifest)

    schema_bytes = _load_schema_bytes(
        _schema_path("model-routing.schema.json"), ModelRoutingError, "model-routing contract"
    )
    _validate_against_schema(
        contract, schema_bytes, error_cls=ModelRoutingError, label="model-routing contract"
    )

    contract_path = output_dir / MODEL_ROUTING_REL_PATH
    _atomic_write_text(contract_path, json.dumps(contract, indent=2) + "\n")
    return contract_path


def _write_mcp_servers(manifest: dict, project_root: Path) -> "MCPEmissionResult":
    """Emit the INERT ``.claude/mcp-servers.agentteams.json`` (opt-in).

    Called only when an MCP host-feature token is enabled and the manifest carries
    operator-SPECIFIED ``mcp_servers[]`` (report §5.4/§6). Unlike the sibling
    writers, the output base is the PROJECT ROOT (not the agents ``output_dir``)
    because this is a Claude-Code-host config location, deliberately NOT named
    ``.mcp.json`` — it provisions nothing.

    Reuses ``agentteams.mcp_emit.emit_mcp_artifact``, which validates each server
    against ``schemas/mcp-server.schema.json``, refuses inline-secret-shaped
    ``credential_ref`` values, records ``activation_status`` fail-closed, and
    defaults ``overwrite=False`` so operator authorization records are never
    clobbered on re-run (the refresh-vs-never-clobber rule, report §6.4). Returns
    the ``MCPEmissionResult`` so the caller can surface written/blocked/errors.
    Drift-excluded by construction (``.json``; never in
    output_files_map/template_hashes/file_hashes).
    """
    from agentteams.mcp_emit import emit_mcp_artifact

    return emit_mcp_artifact(
        servers=manifest.get("mcp_servers", []) or [],
        features=manifest.get("host_features", []) or [],
        output_root=project_root,
    )


class PrivilegeConfinementError(RuntimeError):
    """A confined/exclusive profile was requested on a host that cannot OS-enforce it.

    Raised (P1-2) when generation is set to fail closed and the run has no sandbox-capable
    target to enforce the requested confinement. Carries a message that names the
    ``--allow-unenforced-confinement`` opt-out.
    """


from agentteams.cli.sandbox_relaxation_gate import SandboxRelaxationError  # noqa: E402
from agentteams.cli.write_root_policy import WriteRootPolicyError  # noqa: E402

#: Every refusal :func:`finalize_privilege_wiring` raises for the operator to act on; ``cli/generate.py`` prints it
#: and exits 1 (P1-2 unenforced host, follow-up #2 write roots, P00/P15 sandbox relaxation).
PRIVILEGE_WIRING_ERRORS: tuple[type[Exception], ...] = (
    PrivilegeConfinementError, WriteRootPolicyError, SandboxRelaxationError)


def resolve_host_features_and_advise(
    manifest: dict, explicit_tokens: list[str], framework_id: str,
    *, allow_unenforced: bool = True,
) -> None:
    """Set ``manifest['host_features']`` and surface any unenforceable-confinement advisory.

    Unions the explicit ``--target-host-features`` tokens with the ``privilege_profile``
    expansion (confined/exclusive → the target framework's sandbox token: ``claude:sandbox``,
    ``goose:sandbox`` for goose, or ``codex:sandbox`` for codex; cooperative adds nothing and
    never strips an explicit token), prints the active feature list, and — when a confinement request cannot be
    OS-enforced on this framework/platform — records the gap.

    Fail-closed posture (P1-2): when ``allow_unenforced`` is ``False`` and confinement is
    requested that this framework cannot enforce, raise :class:`PrivilegeConfinementError`
    instead of merely warning — so a ``confined``/``exclusive`` request on a non-sandbox
    host (Goose/Codex/Copilot/native Windows) cannot silently no-op. When
    ``allow_unenforced`` is ``True`` (the default, preserving fleet/convert/render callers),
    it prints a WARNING and appends a ``privilege-profile-unenforced-host`` advisory.

    Args:
        manifest: The team manifest (mutated in place: ``host_features`` and possibly
            ``advisories``).
        explicit_tokens: Tokens parsed from ``--target-host-features``.
        framework_id: The target framework id (e.g. ``claude``, ``goose``).
        allow_unenforced: When ``False``, an unenforceable confinement request raises
            rather than degrading to an advisory. The interactive ``generate`` path passes
            the negation of ``--allow-unenforced-confinement`` here.

    Returns:
        None.

    Raises:
        PrivilegeConfinementError: ``allow_unenforced`` is ``False`` and the requested
            confinement cannot be OS-enforced on ``framework_id``.
    """
    from agentteams.cli.os_sandbox_switch import OsSwitchError, resolve_os_switch
    from agentteams.host_features import privilege_profile_advisory

    try:  # P00: the dedicated OS switch (cli/os_sandbox_switch.py)
        state = resolve_os_switch(manifest, explicit_tokens, framework_id)
    except OsSwitchError as exc:
        raise PrivilegeConfinementError(str(exc)) from exc
    advisory = privilege_profile_advisory(
        manifest.get("privilege_profile"), framework_id, manifest["host_features"], requested=state.os
    )
    if advisory is not None:
        # Only the UNENFORCEABLE-host advisory is fail-closed: there is no boundary to emit, so
        # proceeding would ship an inert config that looks protective. The Linux manual-wire
        # advisory is NON-FATAL — enforcement is genuinely available (the emitted launcher), it
        # just is not auto-applied — so it always warns + persists and never raises, regardless of
        # allow_unenforced. Fail-closing on it would wrongly refuse an enforceable Linux target.
        fatal = advisory["code"] == "privilege-profile-unenforced-host"
        if fatal and not allow_unenforced:
            raise PrivilegeConfinementError(
                advisory["message"]
                + " Refusing to emit an unenforced boundary (fail-closed). Re-run with "
                "--allow-unenforced-confinement to proceed with the advisory instead, or "
                "target the 'claude' framework for OS-enforced confinement."
            )
        print(f"  WARNING: {advisory['message']}", file=sys.stderr)
        manifest.setdefault("advisories", []).append(advisory)


def finalize_privilege_wiring(
    manifest: dict, explicit_tokens: list[str], framework_id: str, project_root: Path,
    *, allow_unenforced: bool = True, team_dir: Path | None = None,
    accepted_write_roots: list[str] | None = None, dry_run: bool = False, os_sandbox_cli: str | None = None,
    brief_confined_programs: Any = None,
    wasm_sandbox_cli: str | None = None,
) -> None:
    """Resolve host features + advisory, then widen the sandbox by held grants (P1+P2).

    The single privilege-wiring entry point for the generate flow: unions
    host-feature tokens with the privilege_profile expansion and surfaces the
    unenforceable-host advisory (Stage 1), then merges any cross-workspace grants this
    team holds into the sandbox write roots (P2). Ordering matters — grant-widening
    runs after host-feature resolution so it can see whether the sandbox is on.

    Args:
        manifest: The team manifest (mutated: host_features, advisories, workspace_write_roots).
        explicit_tokens: Tokens from --target-host-features.
        framework_id: The target framework id.
        project_root: The holder workspace root (holds the capability-grants ledger).
        allow_unenforced: Forwarded to :func:`resolve_host_features_and_advise`; when
            ``False``, an unenforceable confinement request raises rather than warning.
        team_dir: The run's ``output_dir`` (holder TEAM dir): grant roster + verify keys.
        accepted_write_roots: ``--accept-write-root`` values (operator argv only).
        dry_run: ``--dry-run``: the sandbox-relaxation gate checks without consuming a decision,
            registering an exception or retiring one.
        os_sandbox_cli: ``--os-sandbox`` (operator argv), carried as the transient
            ``sandbox_state.OS_SANDBOX_CLI_KEY`` (never read from input, never persisted).
        brief_confined_programs: The brief's ``confined_programs`` (WASM plan P12): with the operator file (which
            wins, as at the runner) it fills ``SandboxExceptions.wasm_programs`` / ``os_programs`` for the gate.
        wasm_sandbox_cli: ``--wasm-sandbox`` (operator argv), carried as the transient
            ``wasm_config.WASM_SANDBOX_CLI_KEY`` (P01; ``cli/wasm_sandbox_switch.py``).

    Raises:
        PrivilegeConfinementError: Unenforceable confinement (P1-2), an invalid ``os_sandbox``
            value, ``--os-sandbox off`` with an explicit ``*:sandbox`` token, or an invalid
            ``wasm_sandbox`` / ``--wasm-sandbox`` value or WASM grant (P01).
        WriteRootPolicyError: A refused or unaccepted write root (follow-up #2), or
            ``write_policy: orchestrator-only`` with the OS sandbox switched off.
        SandboxRelaxationError: Turning the OS sandbox or WASM off, or widening a WASM grant, in a
            governed workspace without the operator's Ed25519-signed decision (Rule 15, P15 gate).
        ValueError: An unknown MCP catalogue id (the catalogue expansion also adds the selected catalogue
            servers to ``manifest["mcp_servers"]``; see ``agentteams.mcp_catalog.expand``).
    """
    from agentteams.cli import write_root_policy
    from agentteams.sandbox_state import OS_SANDBOX_CLI_KEY

    if os_sandbox_cli is not None:
        manifest[OS_SANDBOX_CLI_KEY] = os_sandbox_cli
    # R6 review condition 3: the agentteams_runner server installs two levels above the agents dir, so with grants
    # that dir must be the framework's canonical one; its grandparent is then the project root the runner checks.
    canonical = {"claude": (".claude", "agents"), "goose": (".goose", "recipes")}.get(framework_id)
    if (manifest.get("write_policy") == "orchestrator-only" and manifest.get("mcp_grants") and team_dir is not None
            and canonical and Path(team_dir).resolve().parts[-2:] != canonical):
        raise write_root_policy.WriteRootPolicyError(
            f"mcp_grants need the agents directory to be the project's {'/'.join(canonical)}; this --output would "
            "install the agentteams_runner server outside the project")
    brief_roots = write_root_policy.begin(manifest, project_root)
    from agentteams.gate_policy import GatePolicyRenderError, manifest_policy

    try:  # #456: an invalid project gate policy stops the render before anything is written (fail closed)
        manifest_policy(manifest)
    except GatePolicyRenderError as exc:
        raise PrivilegeConfinementError(str(exc)) from exc
    from agentteams.cli.wasm_sandbox_switch import (WasmSwitchError, advise_wasm, apply_wasm_switch,
                                                    report_wasm_wiring)

    try:  # P01: --wasm-sandbox and the WASM half, validated before anything reads the state (needs the root)
        apply_wasm_switch(manifest, wasm_sandbox_cli, project_root=project_root, team_dir=team_dir)
    except WasmSwitchError as exc:
        raise PrivilegeConfinementError(str(exc)) from exc
    resolve_host_features_and_advise(
        manifest, explicit_tokens, framework_id, allow_unenforced=allow_unenforced
    )
    # MCP catalogue: needs host_features (which MCP tokens are on) and the roster, so it runs here.
    from agentteams.mcp_catalog import expand as _expand_mcp_catalog

    for notice in _expand_mcp_catalog(manifest, framework_id):
        print(f"  \u2139  MCP catalogue: {notice}")
    from agentteams import write_policy as _write_policy
    from agentteams.sandbox_state import effective_sandbox_state

    state = effective_sandbox_state(manifest)
    if _write_policy.enabled(manifest) and not state.os:
        # P00 D6 (Rule 12): the brief case is refused in write_policy.resolve; this catches --os-sandbox off.
        raise write_root_policy.WriteRootPolicyError(
            'write_policy "orchestrator-only" needs the session sandbox: --os-sandbox off turns it off')
    advise_wasm(manifest, state, framework_id)  # P01 D6: composition notices (never an enforcement claim)
    try:  # P11: [WASM-WIRING] line + wasm_wiring record; widened grants refused on shared-copy hosts
        report_wasm_wiring(manifest, state, framework_id, team_dir=team_dir)
    except ValueError as exc:
        raise PrivilegeConfinementError(str(exc)) from exc
    from agentteams.cli.os_sandbox_switch import engage_relaxation_gate

    gated = engage_relaxation_gate(manifest, state, framework_id, project_root, team_dir=team_dir, dry_run=dry_run,
                                   brief_confined_programs=brief_confined_programs)
    grant_roots = apply_held_grants_to_write_roots(manifest, project_root, team_dir=team_dir)
    coordination_roots = apply_coordination_roots_to_write_roots(manifest)
    write_root_policy.enforce(
        manifest, framework_id=framework_id, brief_roots=brief_roots, grant_roots=grant_roots,
        coordination_roots=coordination_roots, accepted=accepted_write_roots,
        confined=_confinement_active(manifest), sandbox_states=gated[:2] if gated else None,
        sandbox_exceptions=gated[2] if gated else None,
        sandbox_profile_would_emit=manifest.get("privilege_profile") in {"confined", "exclusive"},
    )
    _advise_exclusive_inbound_hardening(manifest, framework_id)


def _advise_exclusive_inbound_hardening(manifest: dict, framework_id: str) -> None:
    """Surface the P3b inbound-hardening advisory for an `exclusive` team on a sandbox host.

    P3a (read-exclusion) seals this team's OUTBOUND reads, but the user-facing "exclusive
    domain" goal — keeping OTHER teams/processes OUT of this workspace — is inbound and is
    NOT something agentteams enforces. So when `exclusive` is selected on a sandbox-capable
    target (Claude, or goose on macOS — ``is_sandbox_capable``), print and persist an
    advisory pointing at the operator OS filesystem hardening, mirroring the honest
    `privilege_profile_advisory` discipline (never a silent claim of protection). No-op for
    other profiles/hosts (unenforced-host is already warned by resolve_host_features_and_advise).

    Args:
        manifest: The team manifest (mutated: possibly ``advisories``).
        framework_id: The target framework id.
    """
    from agentteams.host_features import is_sandbox_capable
    from agentteams.sandbox_state import os_sandbox_requested

    # P00 row 11: the advisory claims read-exclusion WAS emitted, so it also needs the OS boundary on.
    if (manifest.get("privilege_profile") != "exclusive" or not is_sandbox_capable(framework_id)
            or not os_sandbox_requested(manifest)):
        return
    message = (
        "privilege_profile=exclusive emitted OS read-exclusion (this team cannot READ the "
        "protected paths) — this is OUTBOUND only. To keep OTHER teams/processes OUT of this "
        "workspace (the inbound 'exclusive domain' property), apply OS filesystem hardening "
        "yourself: restrict the workspace to your user (chmod 700 + chown), and optionally run "
        "this team's harness under a dedicated macOS user account. agentteams cannot enforce "
        "this; see the Cross-team exclusion section of the workspace-privilege-scoping docs."
    )
    print(f"  NOTE (P3b, advisory): {message}", file=sys.stderr)
    manifest.setdefault("advisories", []).append(
        {"code": "privilege-profile-exclusive-inbound-hardening", "message": message}
    )


def apply_held_grants_to_write_roots(
    manifest: dict, project_root: Path, *, team_dir: Path | None = None,
) -> list[str]:
    """Widen a confined team's sandbox write roots by the cross-workspace grants it holds (P2).

    When the Claude sandbox is active for this team, read the workspace's grant ledger
    for valid grants whose ``holder_team`` is this team's ``team_id`` and merge their
    target paths into ``manifest['workspace_write_roots']`` — so the emitted
    ``allowWrite`` covers the granted foreign paths. This is the sole enforcement path:
    a grant is inert until the holder is (re)generated, and an agent cannot widen its own
    OS boundary at runtime. No-op unless the sandbox is on.

    PR-E: only Ed25519-signed grants widen, verified against ``team_dir`` (this run's
    ``output_dir`` — in a multi-framework project, the team whose ``--output`` the update
    targets): its ``references/authorized-verify-keys/`` store and its approver roster. No
    project-root roster fallback. With no ``team_dir`` nothing is applied (fail-closed).

    Args:
        manifest: The team manifest (mutated: ``workspace_write_roots`` extended).
        project_root: The holder workspace root (holds ``references/capability-grants.log.csv``).
        team_dir: The holder TEAM dir (roster + verify-key store).

    Returns:
        The list of granted paths that were added (empty when none / sandbox off).
    """
    from agentteams.frameworks.claude import _sandbox_feature_enabled
    from agentteams.cli.grants import GRANT_LOG_REL, GrantError, granted_write_roots

    if not _sandbox_feature_enabled(manifest):
        return []
    holder = (manifest.get("team_id") or "").strip()
    if not holder:
        return []
    if team_dir is None:
        if (project_root / GRANT_LOG_REL).exists():
            print("  NOTE: no holder team dir given; capability grants are not applied "
                  "(fail-closed).", file=sys.stderr)
        return []
    try:
        extra = granted_write_roots(project_root, holder_team=holder, team_dir=team_dir)
    except GrantError as exc:
        print(f"  WARNING: capability-grant ledger unreadable, no grants applied: {exc}", file=sys.stderr)
        return []
    if not extra:
        return []
    roots = list(manifest.get("workspace_write_roots") or ["."])
    added = [r for r in extra if r not in roots]
    manifest["workspace_write_roots"] = roots + added
    if added:
        print(f"  Applied {len(added)} capability grant(s) to sandbox allowWrite: {', '.join(added)}")
    return added


def _confinement_active(manifest: dict) -> bool:
    """Return True iff any OS confinement is requested for this team.

    The effective OS-sandbox state (``sandbox_state.os_sandbox_requested(manifest)``, P00): with
    no ``os_sandbox`` switch, True when ``privilege_profile`` is ``confined``/``exclusive`` or any
    ``host_features`` token ends in ``:sandbox``, as before. Used to gate write-root widening:
    when nothing is confined, ``workspace_write_roots`` is inert (no sandbox consumes it), so we
    leave the manifest byte-identical to baseline.
    """
    from agentteams.sandbox_state import os_sandbox_requested

    return os_sandbox_requested(manifest)


def apply_coordination_roots_to_write_roots(manifest: dict) -> list[str]:
    """Union declared ``coordination_write_roots`` into the sandbox write roots (Phase 2).

    Cross-repo coordination writes a sibling repo's ledgers / request artifacts; when this
    team is confined, those sibling roots must be bound into the sandbox or a write there is
    kernel-denied (and on Linux an unbound bind path crashes bwrap init entirely). This merges
    the operator-*declared* coordination roots into ``workspace_write_roots`` at the same point
    capability grants are merged, so every emitter (Claude allowWrite, Goose Seatbelt, the
    Linux confine-run.sh launcher) sees them.

    Provenance note: a *declared* coordination root is operator config and is strictly weaker
    than an *authenticated* capability grant (which is signed). Both feed the same union; the
    distinction is logged so a future Phase can require a grant for roots outside the operator's
    own repos. No-op unless confinement is active AND coordination roots are declared.

    Args:
        manifest: The team manifest (mutated: ``workspace_write_roots`` extended).

    Returns:
        The list of coordination roots that were added (empty when none / not confined).
    """
    declared = manifest.get("coordination_write_roots") or []
    if not declared or not _confinement_active(manifest):
        return []
    roots = list(manifest.get("workspace_write_roots") or ["."])
    added = [str(r) for r in declared if str(r) not in roots]
    if not added:
        return []
    manifest["workspace_write_roots"] = roots + added
    print(
        f"  Applied {len(added)} declared coordination write-root(s) to sandbox allowWrite "
        f"(operator config, unsigned): {', '.join(added)}"
    )
    return added


def _emit_mcp_servers_if_enabled(manifest: dict, project_root: Path) -> None:
    """Emit the inert MCP server artifact when an MCP host-feature token is on.

    Opt-in mirror of the ``_write_model_routing`` gate: fires only when
    ``mcp_enabled(host_features)`` AND the manifest carries operator-specified
    ``mcp_servers[]``. Best-effort like the sibling artifact writers — never
    raises into the build. Surfaces what was written, which servers still need
    operator security authorization before activation, and any non-conformant
    servers that were skipped.
    """
    from agentteams.mcp_emit import mcp_enabled

    features = manifest.get("host_features", []) or []
    if not mcp_enabled(features) or not manifest.get("mcp_servers"):
        return
    try:
        res = _write_mcp_servers(manifest, project_root)
    except OSError as exc:
        print(f"  !  MCP server artifact write failed: {exc}", file=sys.stderr)
        return
    for path in res.written:
        print(f"  ✓  Emitted inert MCP server definitions: {path}")
    if res.activation_blocked:
        print(
            "  ⚠  MCP servers needing operator security authorization before "
            f"activation: {', '.join(res.activation_blocked)}"
        )
    for err in res.errors:
        print(f"  !  MCP server skipped (non-conformant): {err}", file=sys.stderr)


def _write_codex_mcp_servers(manifest: dict, project_root: Path) -> "CodexMCPEmissionResult":
    """Splice wirable MCP servers into ``.codex/config.toml`` (open-items
    remediation OPEN-6). Output base is the PROJECT ROOT, same convention as
    ``_write_mcp_servers``, since this is a Codex-host config location.

    Unlike the Claude sidecar, ``.codex/config.toml`` is a real, live config
    Codex reads to launch servers — reuses ``codex_mcp_emit.emit_codex_mcp_config``,
    which applies Goose's stricter first-party/read-only/no-review-required
    auto-wire bar rather than Claude's inert-write bar, and text-splices only
    the ``[mcp_servers.*]`` tables. A content-preservation check verifies the
    rest of a hand-authored config.toml (sandbox/profile settings, comments)
    is unchanged before writing, refusing the write rather than risk silent
    data loss if not.
    """
    from agentteams.codex_mcp_emit import emit_codex_mcp_config
    from agentteams.frameworks._wasm_wiring import codex_first_party_tables

    return emit_codex_mcp_config(
        servers=manifest.get("mcp_servers", []) or [],
        features=manifest.get("host_features", []) or [],
        output_root=project_root,
        first_party_tables=codex_first_party_tables(manifest),  # WASM plan P11: the shared agentteams_wasm copy
    )


def _emit_host_mcp_artifacts_if_enabled(manifest: dict, project_root: Path) -> None:
    """Emit every host's MCP artifact whose feature token is active — the one
    call site's worth of pipeline wiring, so adding a future host's MCP
    emitter never means touching generate.py's 3 call sites again."""
    _emit_mcp_servers_if_enabled(manifest, project_root)
    _emit_codex_mcp_if_enabled(manifest, project_root)
    _emit_grok_config_if_enabled(manifest, project_root)
    from agentteams.sandbox_projection import emit_projection  # P20: the projected model-substrate switch

    emit_projection(manifest, project_root)

    from agentteams.cli.wasm_sandbox_switch import install_wasm_binary

    install_wasm_binary(manifest, project_root)  # WASM plan P11: the bundle's binary file (emit writes text only)
    from agentteams.cli.wasm_sandbox_switch import report_wasm_enforcement

    report_wasm_enforcement(manifest, project_root)  # WASM plan P13: per-provider verdict + [WASM-ENFORCEMENT]
    from agentteams.cli.coord_provision import auto_provision_coord

    auto_provision_coord(manifest, project_root)
    if manifest.get("x_discourse"):
        from agentteams import _x_discourse

        out_hint = Path(manifest["_cli_output"]) if manifest.get("_cli_output") else None
        _x_discourse.emit_project_artifacts(
            manifest, project_root, output_dir=out_hint, dry_run=False, overwrite=bool(manifest.get("_cli_overwrite"))
        )


def _emit_grok_config_if_enabled(manifest: dict, project_root: Path) -> None:
    """Write the agentteams-managed block of ``.grok/config.toml`` when ``grok:mcp`` or ``grok:sandbox`` is on.

    Host-scoped like the Codex splice: fires on the feature tokens, whatever ``--framework`` renders. The block
    carries wired ``[mcp_servers.*]`` (``grok:mcp``) and the control-plane ``[permission]`` deny rules
    (``grok:sandbox``); see ``agentteams/grok_config_emit.py``.
    """
    from agentteams.frameworks._wasm_wiring import GROK_EXAMPLE, grok_kept_tables
    from agentteams.grok_config_emit import emit_grok_config, grok_mcp_enabled, grok_sandbox_enabled
    from agentteams.wasm_mcp import SERVER_NAME

    features = manifest.get("host_features", []) or []
    on = grok_sandbox_enabled(features) or (grok_mcp_enabled(features) and manifest.get("mcp_servers"))
    # With both features off, still call through when a config exists, so a stale managed block is reported.
    if not on and not (project_root / ".grok" / "config.toml").is_file():
        return
    try:
        keep = grok_kept_tables(manifest)
    except ValueError as exc:  # no system python3, or a malformed WASM setting: fall back to replacing (reported)
        print(f"  ⚠  Cannot compute the {SERVER_NAME} table to keep in .grok/config.toml: {exc}", file=sys.stderr)
        keep = None
    try:
        res = emit_grok_config(servers=manifest.get("mcp_servers", []) or [], features=features,
                               output_root=project_root, keep_if_exact=keep)
    except (OSError, ValueError) as exc:  # ValueError: the existing managed block does not parse
        print(f"  !  Grok config write failed: {exc}", file=sys.stderr)
        return
    for path in res.written:
        what = ", ".join(x for x, on in (("mcp_servers", bool(res.wired)), ("permission", res.permission_written)) if on)
        print(f"  ✓  Wrote agentteams-managed Grok config ({what}): {path}")
    if res.not_wired:
        blocked = ", ".join(f"{sid} ({reason})" for sid, reason in res.not_wired.items())
        print(f"  ⚠  MCP servers not auto-wired into .grok/config.toml: {blocked}")
    if res.kept_unmanaged:
        print(f"  ✓  Kept the merged [mcp_servers.*] {', '.join(res.kept_unmanaged)} in .grok/config.toml: it equals "
              f"this render's {GROK_EXAMPLE}")
    others = [sid for sid in res.dropped_unmanaged if sid != SERVER_NAME]
    if SERVER_NAME in res.dropped_unmanaged:
        print(f"  ⚠  The merged [mcp_servers.{SERVER_NAME}] in .grok/config.toml was replaced: it does not equal this "
              f"render's {GROK_EXAMPLE} (or WASM is off). Check the example against a fresh render, then merge it "
              f"again outside the agentteams-managed block. Do not add {SERVER_NAME} to mcp_servers[].")
    if others:
        print(f"  ⚠  Pre-existing [mcp_servers.*] entries not declared to agentteams were replaced: "
              f"{', '.join(others)} (add them to mcp_servers[] to keep them)")
    for note in res.notices:
        print(f"  ⚠  {note}")
    for err in res.errors:
        print(f"  !  Grok config not written: {err}", file=sys.stderr)


def _emit_codex_mcp_if_enabled(manifest: dict, project_root: Path) -> None:
    """Emit the Codex MCP config splice when the codex:mcp host-feature token is on.

    Mirrors ``_emit_mcp_servers_if_enabled``'s gate/best-effort shape. Fires
    independently of which ``--framework`` this generate call is rendering —
    like the Claude sidecar, this is a host-scoped artifact (which local
    tools read MCP config from), not a per-framework rendering output.
    """
    from agentteams.codex_mcp_emit import codex_mcp_enabled

    from agentteams.frameworks._wasm_wiring import codex_first_party_tables

    features = manifest.get("host_features", []) or []
    if not (codex_mcp_enabled(features) and manifest.get("mcp_servers")) and not codex_first_party_tables(manifest):
        return
    try:
        res = _write_codex_mcp_servers(manifest, project_root)
    except OSError as exc:
        print(f"  !  Codex MCP config write failed: {exc}", file=sys.stderr)
        return
    for path in res.written:
        print(f"  ✓  Spliced Codex MCP server config: {path}")
    if res.not_wired:
        blocked = ", ".join(f"{sid} ({reason})" for sid, reason in res.not_wired.items())
        print(f"  ⚠  MCP servers not auto-wired into config.toml: {blocked}")
    if res.dropped_unmanaged:
        print(
            "  ⚠  Pre-existing [mcp_servers.*] entries not declared to agentteams were "
            f"replaced: {', '.join(res.dropped_unmanaged)} (hand-author these outside "
            "the agentteams-managed block, or add them to mcp_servers[] to keep them)"
        )
    if res.preserved_security_keys:  # #11: a planted config.toml would be carried forward
        print(f"  ⚠  Kept existing Codex keys ({', '.join(res.preserved_security_keys)}) in "
              ".codex/config.toml: confirm you wrote them.", file=sys.stderr)
    for err in res.errors:
        print(f"  !  MCP server skipped (non-conformant): {err}", file=sys.stderr)
MEMORY_INDEX_REL_PATH = "references/memory-index.json"
MEMORY_INDEX_EXTRA_DOC_NAMES = ("CHANGELOG.md", "README.md", "build-team-plan.md")
#: Directory names that are scratch, cache or snapshot — never durable sources.
#:
#: The memory index had no exclusion of any kind, so every recursive ``*.md`` scan
#: swept them in. With ``memory_index_extra_dirs: ["examples"]`` declared, that
#: pulled in ``examples/*/expected/.agentteams-backups/**`` — **1488 backup snapshot
#: files, 83% of a 2120-document index**, and grew the committed artifact to 51 MB
#: while ``_memory_index_sources`` documented the opposite.
#:
#: Backup snapshots are near-duplicates of the canonical documents beside them, so
#: they do not merely bloat the index: they dilute BM25 scoring and let a query
#: return an old copy of a document instead of the document.
#:
#: **This is the fifth copy of this vocabulary in the package** — ``backup.py``
#: (`_BACKUP_DIR_NAME`), ``fleet.py``, ``baseline.py`` (`_DEFAULT_EXCLUDE_NAMES`) and
#: an inline check in ``audit.py`` all encode a version of it. That duplication is a
#: CH-05 defect in its own right; consolidating it touches fleet and baseline
#: behaviour and is logged rather than done here.
_SCRATCH_DIR_NAMES: frozenset[str] = frozenset({
    _BACKUP_DIR_NAME,
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".venv",
    "venv",
    "node_modules",
})


def _is_durable_source(path: Path) -> bool:
    """True when no component of *path* is a scratch/cache/snapshot directory.

    Args:
        path: Candidate source file.

    Returns:
        Whether the file is eligible for indexing.
    """
    return not (_SCRATCH_DIR_NAMES & set(path.parts))


def _durable(paths: Iterable[Path]) -> list[Path]:
    """Filter *paths* to durable sources, preserving order."""
    return [p for p in paths if _is_durable_source(p)]


def _memory_index_root(manifest: dict, output_dir: Path) -> Path:
    """Resolve the project root the memory index is built against.

    Extracted from :func:`_memory_index_sources`, which already derived it, so the
    build, staleness and incremental-update paths cannot disagree about what the
    index's relative paths are relative *to*. Three call sites computing this
    independently is how a stored relative path ends up resolving nowhere.

    Args:
        manifest: Team manifest; ``existing_project_path`` wins when present.
        output_dir: The agents directory (``<project>/.github/agents`` or
            ``<project>/.claude/agents`` in the standard layout).

    Returns:
        The project root.
    """
    epp = manifest.get("existing_project_path")
    return Path(epp) if epp else output_dir.parent.parent


def _memory_index_sources(manifest: dict, output_dir: Path, notes: list[str] | None = None) -> list[Path]:
    """Collect durable text sources for the memory index (F8).

    RSR1-aware: durable, project-local sources only. Scratch, cache and snapshot
    directories are excluded by name (``_SCRATCH_DIR_NAMES``) from **every**
    recursive scan, including consumer-declared ``memory_index_extra_dirs``.

    Work summaries and tracked ``plans/`` come first. Gitignored or unclassifiable files are left out (``finish_sources``),
    except under ``workSummaries/`` and ``references/plans/`` (local, yet the durable history
    this index serves) and files named in ``memory_index_extra_files``;
    ``memory_index_include_ignored: true`` keeps all.

    Separately, an operator may *opt in* to dropping specific durable sources via
    the manifest's ``memory_index_exclude`` (project-relative paths/globs). That is
    a deliberate, declared choice — e.g. when durable content has been relocated to
    a private repository and must not be embedded in the committed, public index —
    and is distinct from the automatic scratch rule above: it removes exactly what
    the operator names, nothing by inference. *notes* collects build notices. Prefers ``existing_project_path`` (the
    operator's explicit signal of the project root, e.g. when ``--output``
    is non-standard); falls back to inferring from ``output_dir`` when
    absent (standard layout: ``<project>/.github/agents`` or
    ``<project>/.claude/agents``).
    """
    project_root = _memory_index_root(manifest, output_dir)
    sources: list[Path] = []
    for history in ("workSummaries", PLAN_DIR):  # work summaries and tracked plans: the durable history substrate
        ws = project_root / history
        if ws.is_dir():
            sources.extend(_durable(sorted(ws.rglob("*.md"))))
    # Top-level durable docs.
    for name in MEMORY_INDEX_EXTRA_DOC_NAMES:
        p = project_root / name
        if p.exists() and p.is_file():
            sources.append(p)
    # Additional durable authored docs.
    docs_src = project_root / "docs_src"
    if docs_src.exists() and docs_src.is_dir():
        sources.extend(_durable(sorted(docs_src.glob("*.md"))))
    refs = project_root / "references"
    if refs.exists() and refs.is_dir():
        sources.extend(_durable(sorted(refs.rglob("*.md"))))
    # Consumer-declared extra index dirs / globs (W22 recall-first follow-up).
    # Each entry is a project-relative string treated as:
    #   - a glob pattern if it contains '*' or '?' (expanded literally), or
    #   - a directory otherwise (recursively scanned for *.md).
    # Safety: reject absolute paths, traversal that escapes project_root, and
    # symlinked escapes (post-glob realpath check).
    extra, extras = manifest.get("memory_index_extra_dirs"), {}
    if isinstance(extra, list):
        try:
            project_root_resolved = project_root.resolve()
        except OSError:
            project_root_resolved = project_root
        for raw in extra:
            if not isinstance(raw, str) or not raw.strip():
                continue
            if Path(raw).is_absolute():
                continue
            is_glob = any(ch in raw for ch in "*?[")
            try:
                if is_glob:
                    candidates = _durable(sorted(project_root.glob(raw)))
                else:
                    target = (project_root / raw)
                    if not (target.exists() and target.is_dir()):
                        continue
                    try:
                        target.resolve().relative_to(project_root_resolved)
                    except (ValueError, OSError):
                        continue
                    candidates = _durable(sorted(target.rglob("*.md")))
            except (OSError, ValueError):
                continue
            for c in candidates:
                if not c.is_file() or c.suffix != ".md":
                    continue
                try:
                    real = Path(os.path.realpath(c))
                    real.relative_to(project_root_resolved)
                except (ValueError, OSError):
                    continue
                extras.setdefault(raw, []).append(c)
    from agentteams.memory_index_surfaces import finish_sources  # named files, gitignore, excludes

    return finish_sources(manifest, project_root, sources, extras, notes)
MEMORY_INDEX_VCACHE_REL_PATH = "references/memory-index.vcache"


def _memory_index_schema_path() -> Path:
    """The trusted, package-bundled memory-index schema (monkeypatched in tests
    to simulate a schema/package upgrade)."""
    return _schema_path("memory-index.schema.json")


def _validate_memory_index_bytes(
    index: dict[str, object], index_bytes: bytes | list[bytes], output_dir: Path | None
) -> None:
    """Validate *index* against the bundled schema, consulting the sidecar cache
    when *output_dir* is given. Central validator for both read and write paths;
    ``output_dir=None`` forces a full, uncached validation.

    ``index_bytes`` must be the exact bytes read from / to be written to disk so
    the key matches on the next read (C5); a sharded index passes its manifest
    and part bytes as a list (``memory_index_store``).
    """
    chunks = list(index_bytes) if isinstance(index_bytes, list) else [index_bytes]
    schema_bytes = _load_schema_bytes(
        _memory_index_schema_path(), MemoryIndexError, "memory index"
    )
    sidecar = (output_dir / MEMORY_INDEX_VCACHE_REL_PATH) if output_dir is not None else None
    _validate_cached(
        index, chunks, schema_bytes,
        error_cls=MemoryIndexError, label="memory index",
        sidecar_path=sidecar, artifact_type="memory-index-vcache",
    )


def _read_memory_index(output_dir: Path, *, cache: bool = True) -> dict[str, object]:
    """Load and parse references/memory-index.json (single file or shards) from output_dir.

    With ``cache=False`` the validation runs in full and the ``memory-index.vcache`` sidecar is neither read nor
    written, so a read-only command (``--query-index``) writes nothing.

    Raises RuntimeError when the file, or any shard it lists, is missing or invalid.
    """
    from agentteams.memory_index_store import orphan_part_files, read_memory_index_payload

    index, chunks = read_memory_index_payload(output_dir / MEMORY_INDEX_REL_PATH)
    _validate_memory_index_bytes(index, chunks, output_dir if cache else None)
    if orphans := orphan_part_files(output_dir / MEMORY_INDEX_REL_PATH):  # older writer left them
        print(f"  !  {len(orphans)} unused memory-index.part-*.json file(s) beside a single-file "
              "index (an older agentteams rewrote it?); --refresh-index removes them.", file=sys.stderr)
    return index


def _validate_memory_index_schema(index: dict[str, object]) -> None:
    """Validate a parsed memory-index payload against its schema (no cache).

    Retained as the incremental-update path's ``validate_index`` callback, which
    is invoked with only the parsed dict. Always runs a full validation
    (fail-open); the cached fast path is :func:`_validate_memory_index_bytes`.
    """
    _validate_memory_index_bytes(index, b"", None)
def _run_refresh_index(manifest: dict, output_dir: Path, *, explicit_output: bool = False) -> int:
    """Rebuild memory-index.json on every surface of the project that has one (baseAgent P5).

    The copies are built from the same sources, so they agree afterwards; each keeps its framework stamp. This
    surface is rebuilt when it has an index, when ``--output`` named it, or when no surface has one yet, so a bare
    refresh never creates an index for a provider the project doesn't use. Surfaces in the brief's
    ``frozen_surfaces`` are left alone. Every result is printed; any failure exits 1.
    """
    from agentteams.memory_index_surfaces import index_surfaces, surface_framework

    root = _memory_index_root(manifest, output_dir)
    frozen = manifest.get("frozen_surfaces") or None
    others = [d for d in index_surfaces(root, frozen) if d.resolve() != output_dir.resolve()]
    own = explicit_output or (output_dir / MEMORY_INDEX_REL_PATH).is_file() or not others
    targets = ([output_dir] if own else []) + others
    failed = 0
    for n, target in enumerate(targets):
        stamped = manifest if own and n == 0 else {**manifest, "framework": surface_framework(target, root)}
        try:
            path = _write_memory_index(stamped, target, report=n == 0)
            index = _read_memory_index(target)
        except (OSError, MemoryIndexError) as exc:
            failed += 1
            print(f"  ✗  Memory index NOT refreshed: {target / MEMORY_INDEX_REL_PATH} ({exc})", file=sys.stderr)
            continue
        print(f"  ✓  Refreshed memory index: {path}")
        print(f"     Indexed {int(index.get('N', 0))} document(s) from {int(index.get('source_count', 0))} "
              "source file(s).")
    if failed:
        print(f"  ✗  {failed} of {len(targets)} memory index cop(ies) not refreshed; the copies now disagree. "
              "Fix the cause and re-run --refresh-index.", file=sys.stderr)
    return 1 if failed else 0
def _run_query_index(
    manifest: dict, output_dir: Path, query: str, k: int, strategy: str = "lexical"
) -> int:
    """Query the memory index and print ranked hits. Nothing is rebuilt: a stale index is reported.

    A current ``local.db`` answers a lexical query (:mod:`agentteams.cli.local_db_commands`); otherwise
    memory-index.json does, exactly as when there is no ``local.db``.

    The one write is opt-in: with ``memory_index_query_log: true`` in the brief, the query is appended to the
    self-ignoring local log (:mod:`agentteams.memory_index_query_log`).

    When this surface has no index, another surface's copy of the project is queried instead (baseAgent P6).
    """
    from agentteams.cli.local_db_commands import query_local_db

    root = _memory_index_root(manifest, output_dir)
    hits = query_local_db(manifest, output_dir, query, k, strategy)
    if hits is None:
        hits = _query_json_index(manifest, output_dir, root, query, k, strategy)
    from agentteams.memory_index_query_log import maybe_record  # opt-in (brief), local, self-ignoring (R7)
    maybe_record(manifest, root, query, k=k, strategy=strategy, hits=hits)
    print(f"Query: {query!r}")
    from agentteams.memory_index import RETRIEVAL_CONTENT_AUTHORITY

    print(f"  ({RETRIEVAL_CONTENT_AUTHORITY})")
    if not hits:
        print("  No matching documents found.")
        return 1
    for idx, hit in enumerate(hits, start=1):
        print(
            f"  {idx}. score={hit['score']:.6f} confidence={hit['confidence']}  {hit['title']}\n"
            f"     path: {hit['path']}\n"
            f"     snippet: {hit['snippet']}"
        )
    return 0


def _query_json_index(
    manifest: dict, output_dir: Path, root: Path, query: str, k: int, strategy: str
) -> list[dict[str, Any]]:
    """Hits from memory-index.json (this surface's, else another's), with a stderr notice when it is stale."""
    from agentteams.memory_index_surfaces import index_surfaces
    from agentteams.memory_index import index_staleness, query_index

    if not (output_dir / MEMORY_INDEX_REL_PATH).is_file():
        others = index_surfaces(root)
        if others:
            print(f"  ℹ  No memory index at {output_dir / MEMORY_INDEX_REL_PATH}; querying "
                  f"{others[0] / MEMORY_INDEX_REL_PATH}.", file=sys.stderr)
            output_dir = others[0]
    index = _read_memory_index(output_dir, cache=False)
    reason = index_staleness(index, _memory_index_sources(manifest, output_dir), root=root, complete_sources=True)
    if reason:
        print(f"  !  The memory index is stale ({reason}), so results may miss recent changes. A query never "
              "rebuilds it; run `agentteams --refresh-index` (it rebuilds every surface's copy).", file=sys.stderr)

    return query_index(index, query, k=k, strategy=strategy)


def _write_memory_index(manifest: dict, output_dir: Path, *, report: bool = True) -> Path:
    """Emit the additive lexical memory index (F8).

    Always emitted (no opt-in flag): the index is *additive* to the existing
    work-summary documents, never a replacement. Empty source list ⇒ an
    empty-but-schema-valid index (a freshly generated team has no history
    yet; later --update runs accumulate it). Same RA2 contract as the other
    generator-owned artifacts: pure build → schema-validate at write time →
    raise ``MemoryIndexError`` (RuntimeError, never OSError) on
    non-conformance, write nothing → non-fatal at the call site →
    drift-excluded by construction.
    """
    from agentteams.memory_index import build_memory_index
    from agentteams.memory_index_incremental import try_incremental_sed_update
    from agentteams.memory_index_store import (
        encode_memory_index, is_legacy_layout, write_encoded_index,
    )

    index_path = output_dir / MEMORY_INDEX_REL_PATH
    incremental_enabled = os.getenv("AGENTTEAMS_MEMORY_INDEX_INCREMENTAL_SED", "").strip() == "1"

    # The sed path patches the legacy indent=2 single-file layout line by line; it has
    # no anchors in the compact or sharded layout, which take the full rebuild below.
    if incremental_enabled and index_path.exists() and not is_legacy_layout(index_path):
        print("  !  Incremental memory-index update skipped (compact/sharded layout); full rebuild.")
    elif incremental_enabled and index_path.exists():
        try:
            current = _read_memory_index(output_dir)
            result = try_incremental_sed_update(
                index_path=index_path,
                index=current,
                sources=_memory_index_sources(manifest, output_dir),
                root=_memory_index_root(manifest, output_dir),
                project_name=manifest.get("project_name", ""),
                framework=manifest.get("framework", ""),
                validate_index=_validate_memory_index_schema,
            )
            if result.applied:
                return index_path
            print(
                "  !  Incremental memory-index update skipped "
                f"({result.reason}); falling back to full rebuild."
            )
        except (OSError, MemoryIndexError, RuntimeError) as exc:
            print(
                "  !  Incremental memory-index update failed "
                f"({exc}); falling back to full rebuild."
            )

    sources = _memory_index_sources(manifest, output_dir, notes := [])
    if report:  # baseAgent P7: say what the default sources leave out, and what an open entry sweeps in
        from agentteams.memory_index_surfaces import coverage_notices

        for notice in notes + coverage_notices(manifest, _memory_index_root(manifest, output_dir), sources):
            print(f"  ℹ  Memory index: {notice}")
    index = build_memory_index(
        sources,
        project_name=manifest.get("project_name", ""),
        framework=manifest.get("framework", ""),
        root=_memory_index_root(manifest, output_dir),
    )

    # Compact line layout, sharded above the size cap (memory_index_store). Each file
    # is written atomically, shards before the manifest; the bytes validated here are
    # the bytes written, so the next read hits the validation cache (C5).
    encoded = encode_memory_index(index)
    _validate_memory_index_bytes(index, list(encoded.chunks), output_dir)
    write_encoded_index(index_path, encoded)
    return index_path



# Code & API index artifacts carved to cli/code_index_artifacts.py (CH-07 length ceiling).
# Re-exported so cli/generate.py, git_hooks.py, build_team and tests resolve them here unchanged.
from agentteams.cli.code_index_artifacts import (  # noqa: E402,F401
    CODE_INDEX_REL_DIR,
    CODE_INDEX_VCACHE_REL_PATH,
    _code_index_project_root,
    _code_index_schema_bytes,
    _code_index_sources,
    _extra_dir_candidates,
    _load_json_or_none,
    _read_code_index,
    _refresh_existing_code_index,
    _resolve_or_self,
    _run_query_code_index,
    _run_refresh_code_index,
    _validate_code_index_schema,
    _within_root,
    _write_code_index,
    _write_code_index_partition,
)


def _run_agent_conformance_check(args: Any) -> int:
    """Portable entrypoint for the ≤24h framework-conformance check (`agentteams --agent-check`).

    Operates on the MODULE-tree root — where the framework-research snapshot and ledger live (the same
    root :func:`agentteams.framework_research.build_framework_placeholders` reads) — so the snapshot and
    ledger stay co-located regardless of the team output dir. It never fetches and never edits adapter
    code (Constitutional C-4); it records only a small best-effort local ledger and degrades safely
    (no crash) when the module tree is read-only. See ``references/provider-adapter-refresh.procedure.md`` §7.
    """
    from agentteams import framework_conformance as _fc

    repo_root = Path(_fc.__file__).resolve().parents[1]
    kwargs: dict[str, Any] = {}
    window = getattr(args, "agent_check_window_hours", None)
    if window is not None:
        kwargs["window_hours"] = window
    if getattr(args, "agent_check_force", False):
        kwargs["window_hours"] = 0.0
    result = _fc.run_agent_conformance_check(repo_root, **kwargs)
    print(_fc.render_agent_check_report(result))
    return 0


def _run_retrieval_utility_modes(args: Any, manifest: dict, output_dir: Path) -> int | None:
    """Dispatch the memory-index and code-index utility modes (no template render).

    Returns an exit code when one of ``--hydrate-local-db`` / ``--refresh-index`` / ``--query-index`` /
    ``--refresh-code-index`` / ``--query-code`` ran, else ``None`` so the caller
    continues the normal generate/update flow.
    """
    if getattr(args, "hydrate_local_db", False):
        from agentteams.cli.local_db_commands import run_hydrate_local_db

        return run_hydrate_local_db(manifest, output_dir, dry_run=bool(getattr(args, "dry_run", False)))
    if getattr(args, "refresh_index", False):
        try:
            return _run_refresh_index(manifest, output_dir, explicit_output=bool(getattr(args, "output", None)))
        except (OSError, MemoryIndexError) as exc:
            print(f"Memory index refresh failed: {exc}", file=sys.stderr)
            return 1
    if getattr(args, "query_index", None):
        try:
            return _run_query_index(
                manifest, output_dir, args.query_index, args.query_k,
                strategy=args.query_strategy,
            )
        except (OSError, MemoryIndexError) as exc:
            print(f"Memory index query failed: {exc}", file=sys.stderr)
            return 1
    if getattr(args, "refresh_code_index", False):
        try:
            return _run_refresh_code_index(manifest, output_dir)
        except (OSError, CodeIndexError) as exc:
            print(f"Code index refresh failed: {exc}", file=sys.stderr)
            return 1
    if getattr(args, "query_code", None):
        try:
            return _run_query_code_index(
                manifest, output_dir, args.query_code, args.code_query_k,
                strategy=args.code_query_strategy, kind=args.code_kind,
            )
        except (OSError, CodeIndexError) as exc:
            print(f"Code index query failed: {exc}", file=sys.stderr)
            return 1
    return None


