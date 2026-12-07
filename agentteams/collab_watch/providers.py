"""providers.py — the reviewer's fixed provider list, its vetted Goose releases, and its config block.

Operator rulings (SEC-2026-11-30-collab-watch-reviewer-design, binding):

* **Providers come from a fixed list in code** (:data:`PROVIDERS`): OpenRouter over HTTPS (``openrouter.ai:443``, through
  the CONNECT egress proxy), or a local Ollama reached only through :mod:`agentteams.ollama_filter`. The config names a
  provider by key; it can't set a host, a port or a base URL (condition 1). Adding a provider is a code change and a
  review.
* **Goose releases come from a vetted table in code** (:data:`GOOSE_RELEASES`), each with its publication time, so the
  installer can apply Rule S-10's release cooldown (:func:`check_goose_release`) offline. A release withdrawn after
  vetting is listed in :data:`GOOSE_WITHDRAWN` with why: 1.37.0 was withdrawn (@security HALT
  SEC-2026-12-02-collab-watch-goose-s10) and 1.61.1 vetted in its place. A release that fixes advisories in range of
  a withdrawn one may be admitted inside the cooldown under Rule S-10's security-fix carve-out, only when its record in
  :data:`GOOSE_SECURITY_FIXES` names each advisory (operator ruling OP-2026-12-02-s10-cooldown-security-fix).
* :func:`validate_reviewer` checks the config's ``reviewer`` block (off by default) to the schema
  ``collab-watch-config.schema.json``.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Provider:
    """One provider the reviewer may use.

    Attributes:
        name: The config's key and Goose's ``--provider`` value.
        host: The only host the egress proxy forwards to (``""`` for a loopback provider).
        port: Its port.
        key_env: The one environment variable the provider's key goes in (``""`` when it needs none).
        local: True when the text never leaves the machine (Ollama behind its filter).
        max_internal_retries: The most extra provider requests one Goose run can make on its own (condition 8).
    """

    name: str
    host: str
    port: int
    key_env: str
    local: bool
    max_internal_retries: int

    @property
    def call_units(self) -> int:
        """What one Goose run costs against the run and day caps: ``1 + max_internal_retries`` provider requests.

        Returns:
            The units.

        Raises:
            Nothing.
        """
        return 1 + self.max_internal_retries


#: Goose 1.61.1's internal provider retries, from its source at tag ``v1.61.1`` (``aaif-goose/goose``):
#: ``crates/oi-kit-provider-types/src/retry.rs`` sets ``DEFAULT_MAX_RETRIES = 3`` (OpenRouter uses the default
#: ``RetryConfig``) and allows at most one more request after a credential refresh, independent of it;
#: ``crates/oi-kit-providers/src/ollama.rs`` sets ``OLLAMA_MAX_RETRIES = 10``. Unchanged since 1.37.0; re-check on
#: every vetted Goose release.
MAX_GOOSE_RETRIES = {"openrouter": 3 + 1, "ollama": 10 + 1}
#: The fixed provider list (operator ruling; condition 1). There is no override.
PROVIDERS: dict[str, Provider] = {
    "openrouter": Provider("openrouter", "openrouter.ai", 443, "OPENROUTER_API_KEY", False,
                           MAX_GOOSE_RETRIES["openrouter"]),
    "ollama": Provider("ollama", "", 0, "", True, MAX_GOOSE_RETRIES["ollama"]),
}
#: Why the reviewer refuses off macOS (operator ruling 2026-11-30): the one wording every refusal and health line uses.
MACOS_ONLY = ("the reviewer is macOS only until a network relay can confine a bwrap child to the provider host "
              "(operator ruling 2026-11-30)")
#: Ollama's own loopback address; the reviewer reaches it only through ``ollama_filter`` on another port.
OLLAMA_UPSTREAM = "127.0.0.1:11434"
#: Goose releases vetted for the reviewer, with their publication time (GitHub's ``published_at``). A release not
#: listed here is refused. Vetting a release means checking its ``run`` flags and environment names against the real
#: binary, re-running the selftest barriers and the seatbelt job, and a review. 1.61.1: archive digests and flags
#: checked on aarch64 macOS (SEC-2026-12-02-goose-1.61.1-repin).
GOOSE_RELEASES: dict[str, str] = {
    "1.61.1": "2026-11-26T00:09:20+00:00",
}
#: Releases withdrawn after vetting, with why. A config pinned to one stops reviewing (:func:`goose_refusal`).
GOOSE_WITHDRAWN: dict[str, str] = {
    "1.37.0": ("known vulnerable: GHSA-r5pp-p5r8-466r, GHSA-5pvv-4hwj-j3mj and GHSA-48cx-gcc2-3hmh "
               "(all fixed by 1.61.1; r5pp since 1.44.0); @security HALT SEC-2026-12-02-collab-watch-goose-s10"),
}


@dataclass(frozen=True)
class SecurityFix:
    """Rule S-10's security-fix carve-out for one vetted Goose release.

    Attributes:
        replaces: The withdrawn release whose advisories this release fixes.
        advisories: ``(id, source URL, affected range, patched version)`` for each published advisory whose range
            covers *replaces* and whose earliest fixed release is this one, so no fixed release has cleared the
            cooldown (a test holds the patched version equal to the record's release).
        ruling: The operator ruling and the ``@security`` decision that admitted it.
    """

    replaces: str
    advisories: tuple[tuple[str, str, str, str], ...]
    ruling: str


_GHSA_URL = "https://github.com/aaif-goose/goose/security/advisories/"
#: Releases admitted inside Rule S-10's cooldown because they fix a withdrawn release's advisories. The carve-out lifts
#: only the cooldown: the release must still be in :data:`GOOSE_RELEASES` and not withdrawn. Once the cooldown has run,
#: the record changes nothing and is removed. Advisory data from ``gh api repos/aaif-goose/goose/security-advisories``
#: on 2026-12-02 (``block/goose`` redirects there: the same repository id).
GOOSE_SECURITY_FIXES: dict[str, SecurityFix] = {
    "1.61.1": SecurityFix("1.37.0", (
        ("GHSA-5pvv-4hwj-j3mj", _GHSA_URL + "GHSA-5pvv-4hwj-j3mj", "< 1.61.1", "1.61.1"),
        ("GHSA-48cx-gcc2-3hmh", _GHSA_URL + "GHSA-48cx-gcc2-3hmh", ">= 1.0.0, <= 1.61.0", "1.61.1"),
    ), "OP-2026-12-02-s10-cooldown-security-fix; SEC-2026-12-02-goose-1.61.1-repin"),
}
#: A model id: OpenRouter's ``vendor/model[:variant]`` or an Ollama ``name[:tag]``. No scheme, host or whitespace.
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,99})?(?::[A-Za-z0-9._-]{1,40})?\Z")
VERSION_RE = re.compile(r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}\Z")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")

#: The caps count provider requests (each Goose run costs ``Provider.call_units``): 40 and 250 are 8 and 50 OpenRouter
#: reviews a run and a day.
DEFAULT_REVIEWER: dict[str, Any] = {"enabled": False, "provider": "openrouter", "model": "", "goose": None,
                                    "review_private": False, "max_reviews_per_run": 40, "max_reviews_per_day": 250,
                                    "max_output_tokens": 400, "retries": 0}
_KEYS = {"enabled", "provider", "model", "goose", "review_private", "max_reviews_per_run", "max_reviews_per_day",
         "max_output_tokens", "retries"}


class ReviewerConfigError(ValueError):
    """A ``reviewer`` block collab-watch refuses."""


def goose_refusal(version: str) -> str | None:
    """Why a pinned Goose may not review: withdrawn after vetting, or not vetted at all; None when vetted.

    Args:
        version: A Goose version, as pinned in the config.

    Returns:
        The reason (a withdrawal's advisories and ruling, or that the release isn't vetted), or None for a release in
        :data:`GOOSE_RELEASES` that wasn't withdrawn.

    Raises:
        Nothing.
    """
    if version in GOOSE_WITHDRAWN:
        return f"withdrawn: {GOOSE_WITHDRAWN[version]}"
    if version not in GOOSE_RELEASES:
        return "not a vetted release (dropped from the table, or never in it)"
    return None


def check_goose_release(version: str, now: _dt.datetime) -> str:
    """Apply Rule S-10 to a Goose version: vetted, and out of its release cooldown.

    Args:
        version: The version the installer read from ``goose --version``.
        now: The current time (UTC).

    Returns:
        The release's publication time and the basis it was admitted on: past the cooldown, or inside it under
        the security-fix carve-out (:data:`GOOSE_SECURITY_FIXES`, naming its advisories).

    Raises:
        ReviewerConfigError: The version is withdrawn, isn't in :data:`GOOSE_RELEASES`, or was published less than
            ``agentteams._wasm_pin_update.COOLDOWN_DAYS`` (Rule S-10's one cooldown) days before *now* and has no
            security-fix record.
    """
    from agentteams._wasm_pin_update import COOLDOWN_DAYS

    if version in GOOSE_WITHDRAWN:
        raise ReviewerConfigError(f"Goose {version} is withdrawn: {GOOSE_WITHDRAWN[version]}")
    published = GOOSE_RELEASES.get(version)
    if published is None:
        raise ReviewerConfigError(f"Goose {version!r} is not a vetted release "
                                  f"({', '.join(sorted(GOOSE_RELEASES)) or 'none is vetted yet'}); "
                                  "adding one is a code change and a review")
    ends = _dt.datetime.fromisoformat(published) + _dt.timedelta(days=COOLDOWN_DAYS)
    if now >= ends:
        return f"published {published}; Rule S-10 clear"
    fix = GOOSE_SECURITY_FIXES.get(version)
    if fix is None:
        raise ReviewerConfigError(f"Goose {version} was published {published}, inside the {COOLDOWN_DAYS}-day "
                                  "Rule S-10 cooldown")
    ids = ", ".join(a[0] for a in fix.advisories)
    return (f"published {published}; inside the Rule S-10 cooldown until {ends.date()}, admitted under its "
            f"security-fix carve-out: fixes {ids} in withdrawn {fix.replaces}")


def _int(raw: dict[str, Any], key: str, lo: int, hi: int) -> int:
    value = raw.get(key, DEFAULT_REVIEWER[key])
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ReviewerConfigError(f"reviewer.{key}: must be an integer from {lo} to {hi}")
    return value


def _goose(raw: Any) -> dict[str, str] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != {"path", "version", "sha256"}:
        raise ReviewerConfigError("reviewer.goose: must hold exactly path, version and sha256 (the installer pins it)")
    path, version, sha = raw["path"], raw["version"], raw["sha256"]
    if not isinstance(path, str) or not path.startswith("/") or "\x00" in path:
        raise ReviewerConfigError("reviewer.goose.path: must be an absolute path")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise ReviewerConfigError("reviewer.goose.version: must be a version such as 1.61.1")
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        raise ReviewerConfigError("reviewer.goose.sha256: must be 64 lower-case hex digits")
    return {"path": path, "version": version, "sha256": sha}


def validate_reviewer(raw: Any) -> dict[str, Any]:
    """Validate the config's ``reviewer`` block and fill its defaults.

    Args:
        raw: The block, or None when the config has none.

    Returns:
        The normalized block (off by default).

    Raises:
        ReviewerConfigError: An unknown key, a provider not in :data:`PROVIDERS`, a malformed model, a malformed
            Goose pin, a bound out of range, or ``enabled`` without a model.
    """
    raw = {} if raw is None else raw
    if not isinstance(raw, dict):
        raise ReviewerConfigError("reviewer: must be an object")
    unknown = set(raw) - _KEYS
    if unknown:
        raise ReviewerConfigError(f"reviewer: unknown keys {sorted(unknown)} (a provider's host or URL can't be set)")
    out = dict(DEFAULT_REVIEWER)
    for key in ("enabled", "review_private"):
        if not isinstance(raw.get(key, False), bool):
            raise ReviewerConfigError(f"reviewer.{key}: must be true or false")
        out[key] = raw.get(key, False)
    provider = raw.get("provider", "openrouter")
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ReviewerConfigError(f"reviewer.provider: must be one of {sorted(PROVIDERS)}")
    model = raw.get("model", "")
    if not isinstance(model, str) or (model and not MODEL_RE.match(model)):
        raise ReviewerConfigError("reviewer.model: not a valid model id")
    if out["enabled"] and not model:
        raise ReviewerConfigError("reviewer.model: must be set when the reviewer is enabled")
    out.update(provider=provider, model=model, goose=_goose(raw.get("goose")),
               max_reviews_per_run=_int(raw, "max_reviews_per_run", 1, 100),
               max_reviews_per_day=_int(raw, "max_reviews_per_day", 1, 1000),
               max_output_tokens=_int(raw, "max_output_tokens", 64, 2000),
               retries=_int(raw, "retries", 0, 2))
    return out
