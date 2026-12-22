"""_coord_keyring.py — Keyring management, provisioning, and pinned-team key loading for ``agentteams.coord``."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow

#: Default keyring root outside all repository git trees.
DEFAULT_KEYRING_DIR: Path = Path.home() / ".config" / "agentteams" / "keys"

#: Environment variable overriding the keyring directory for CLI/MCP encryption.
KEYRING_DIR_ENV: str = "AGENTTEAMS_COORD_KEYRING_DIR"

#: Allowed post-quantum KEM identifiers.
KEM_ALGS: tuple[str, ...] = ("x25519-mlkem768", "ml-kem-1024")


def resolve_keyring_dir(keyring_dir: Path | str | None) -> Path:
    """Expand *keyring_dir* (defaulting to ``Path.home() / '.config' / 'agentteams' / 'keys'``)."""
    if keyring_dir is None:
        return Path.home() / ".config" / "agentteams" / "keys"
    return Path(str(keyring_dir)).expanduser()


def assert_keyring_outside_git(keyring_dir: Path) -> None:
    """Refuse keyring paths located inside any git working tree."""
    resolved = keyring_dir.expanduser().resolve()
    for parent in (resolved, *resolved.parents):
        if (parent / ".git").exists():
            raise ValueError(
                f"Keyring directory {keyring_dir} must not live inside a git repository (found .git at {parent})."
            )


def pq_crypto_available() -> tuple[bool, str]:
    """Return ``(True, version)`` when vetted PQ-HPKE + ML-DSA-87 support is available, else ``(False, reason)``."""
    try:
        import cryptography
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem, x25519
        from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, MLKEM768X25519PrivateKey, Suite

        _ = (AEAD.AES_256_GCM, KDF.HKDF_SHA256, KEM.MLKEM768_X25519, KEM.MLKEM1024, Suite)
        _ = (
            MLKEM768X25519PrivateKey,
            mlkem.MLKEM768PrivateKey,
            mlkem.MLKEM1024PrivateKey,
            mldsa.MLDSA87PrivateKey,
            x25519.X25519PrivateKey,
        )
    except (ImportError, AttributeError, OSError) as exc:
        return False, str(exc)
    try:
        mlkem.MLKEM768PrivateKey.generate()
        return True, getattr(cryptography, "__version__", "unknown")
    except (UnsupportedAlgorithm, RuntimeError, OSError) as exc:
        return False, str(exc)


def _require_pq_crypto() -> None:
    import sys

    cc = sys.modules.get("agentteams._coord_crypto")
    probe = getattr(cc, "pq_crypto_available", pq_crypto_available) if cc is not None else pq_crypto_available
    ok, detail = probe()
    if not ok:
        raise RuntimeError(
            f"Vetted PQ cryptography (cryptography==50.0.2 with OpenSSL PQ-HPKE/ML-DSA-87) is unavailable: {detail}"
        )


def _write_key_file(path: Path, data: bytes, *, mode: int) -> None:
    """Write a key file with explicit permissions and ``O_NOFOLLOW`` protection."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags, mode)
    try:
        if os.name == "posix":
            os.fchmod(fd, mode)
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def _ensure_team_key_dir(keyring_dir: Path, team: str) -> Path:
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    root = resolve_keyring_dir(keyring_dir)
    assert_keyring_outside_git(root)
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked keyring root: {root}")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink():
        raise ValueError(f"Refusing symlinked keyring root: {root}")
    os.chmod(root, 0o700)
    team_dir = root / clean_team
    if team_dir.is_symlink():
        raise ValueError(f"Refusing symlinked team keyring dir: {team_dir}")
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if team_dir.is_symlink():
        raise ValueError(f"Refusing symlinked team keyring dir: {team_dir}")
    os.chmod(team_dir, 0o700)
    return team_dir


def generate_team_keys(
    keyring_dir: Path | str,
    team: str,
    *,
    kem: str = "x25519-mlkem768",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate ``0o600`` PQ-HPKE KEM and FIPS 204 ``ML-DSA-87`` signing keys for *team*."""
    _require_pq_crypto()
    if kem not in KEM_ALGS:
        raise ValueError(f"Unsupported KEM {kem!r}; expected one of: {', '.join(KEM_ALGS)}")

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem, x25519

    team_dir = _ensure_team_key_dir(resolve_keyring_dir(keyring_dir), team)
    meta_path = team_dir / f"keymeta-{kem}.json"
    if meta_path.exists() and not overwrite:
        raise FileExistsError(f"Keys for {team!r} ({kem}) already exist at {team_dir}")

    raw_enc = serialization.Encoding.Raw
    raw_priv = serialization.PrivateFormat.Raw
    raw_pub = serialization.PublicFormat.Raw
    no_enc = serialization.NoEncryption()

    pub_hash = hashlib.sha256()
    if kem == "x25519-mlkem768":
        km = mlkem.MLKEM768PrivateKey.generate()
        kx = x25519.X25519PrivateKey.generate()
        km_pub = km.public_key().public_bytes_raw()
        kx_pub = kx.public_key().public_bytes(raw_enc, raw_pub)
        _write_key_file(team_dir / "kem-mlkem768.priv.key", km.private_bytes_raw(), mode=0o600)
        _write_key_file(team_dir / "kem-mlkem768.pub.key", km_pub, mode=0o644)
        _write_key_file(team_dir / "kem-x25519.priv.key", kx.private_bytes(raw_enc, raw_priv, no_enc), mode=0o600)
        _write_key_file(team_dir / "kem-x25519.pub.key", kx_pub, mode=0o644)
        pub_hash.update(km_pub)
        pub_hash.update(kx_pub)
    else:
        k1 = mlkem.MLKEM1024PrivateKey.generate()
        k1_pub = k1.public_key().public_bytes_raw()
        _write_key_file(team_dir / "kem-mlkem1024.priv.key", k1.private_bytes_raw(), mode=0o600)
        _write_key_file(team_dir / "kem-mlkem1024.pub.key", k1_pub, mode=0o644)
        pub_hash.update(k1_pub)

    sig_priv_path = team_dir / "sig-mldsa87.priv.key"
    sig_pub_path = team_dir / "sig-mldsa87.pub.key"
    if overwrite or not sig_priv_path.is_file():
        sig_key = mldsa.MLDSA87PrivateKey.generate()
        sig_pub_bytes = sig_key.public_key().public_bytes_raw()
        _write_key_file(sig_priv_path, sig_key.private_bytes_raw(), mode=0o600)
        _write_key_file(sig_pub_path, sig_pub_bytes, mode=0o644)
    else:
        sig_pub_bytes = read_regular_nofollow(sig_pub_path, max_bytes=65536)

    kid = pub_hash.hexdigest()[:16]
    sig_kid = hashlib.sha256(sig_pub_bytes).hexdigest()[:16]
    meta = {
        "team": team,
        "kem": kem,
        "kid": kid,
        "sig_alg": "ml-dsa-87",
        "sig_kid": sig_kid,
        "created_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    _write_key_file(meta_path, (json.dumps(meta, indent=2) + "\n").encode("utf-8"), mode=0o644)
    return {**meta, "key_dir": str(team_dir)}


def inspect_team_keys(
    keyring_dir: Path | str,
    team: str,
    *,
    kem: str = "x25519-mlkem768",
) -> dict[str, Any]:
    """Inspect key provisioning status for *team* without exposing private key material."""
    if kem not in KEM_ALGS:
        raise ValueError(f"Unsupported KEM {kem!r}; expected one of: {', '.join(KEM_ALGS)}")
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    team_dir = resolve_keyring_dir(keyring_dir) / clean_team
    if not team_dir.is_dir() or team_dir.is_symlink():
        return {"team": clean_team, "kem": kem, "status": "missing", "key_dir": str(team_dir)}

    kem_files = (
        ("kem-mlkem768.priv.key", "kem-mlkem768.pub.key", "kem-x25519.priv.key", "kem-x25519.pub.key")
        if kem == "x25519-mlkem768"
        else ("kem-mlkem1024.priv.key", "kem-mlkem1024.pub.key")
    )
    required = (*kem_files, "sig-mldsa87.priv.key", "sig-mldsa87.pub.key", f"keymeta-{kem}.json")
    missing = [name for name in required if not (team_dir / name).is_file() or (team_dir / name).is_symlink()]
    if missing:
        return {"team": clean_team, "kem": kem, "status": "incomplete", "missing": missing, "key_dir": str(team_dir)}

    meta_raw = read_regular_nofollow(team_dir / f"keymeta-{kem}.json", max_bytes=65536).decode("utf-8")
    meta = json.loads(meta_raw)
    return {
        "team": clean_team,
        "kem": kem,
        "status": "present",
        "kid": str(meta.get("kid") or ""),
        "sig_alg": str(meta.get("sig_alg") or "ml-dsa-87"),
        "sig_kid": str(meta.get("sig_kid") or ""),
        "created_at": str(meta.get("created_at") or ""),
        "key_dir": str(team_dir),
    }


def provision_keyring(
    keyring_dir: Path | str,
    teams: list[str],
    *,
    kem: str = "x25519-mlkem768",
    overwrite: bool = False,
    status_only: bool = False,
) -> dict[str, Any]:
    """Provision or inspect PQ-HPKE + ML-DSA-87 keys for one or more *teams*."""
    if not teams:
        raise ValueError("At least one team slug is required for key provisioning.")
    root = resolve_keyring_dir(keyring_dir)
    if not status_only:
        assert_keyring_outside_git(root)
    results: list[dict[str, Any]] = []
    for team in teams:
        if status_only:
            results.append(inspect_team_keys(root, team, kem=kem))
            continue
        try:
            meta = generate_team_keys(root, team, kem=kem, overwrite=overwrite)
            results.append({**meta, "status": "overwritten" if overwrite else "created"})
        except FileExistsError:
            info = inspect_team_keys(root, team, kem=kem)
            results.append({**info, "status": "skipped"})
    return {
        "keyring_dir": str(root),
        "kem": kem,
        "status_only": status_only,
        "count": len(results),
        "results": results,
    }


def run_keygen_cli(args: Any) -> dict[str, Any]:
    """Execute ``python -m agentteams.coord keygen`` and return the JSON result."""
    from agentteams import coord
    from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

    if args.team and args.teams_file is not None:
        raise ValueError("--team and --teams-file are mutually exclusive")
    if args.team:
        target_teams = [coord._validate_slug(args.team, "team")]
    else:
        tf = (args.teams_file or default_teams_file()).expanduser()
        if not tf.is_file():
            raise FileNotFoundError(f"Teams file not found: {tf.name}")
        target_teams = sorted(load_team_roots_file(tf, require_mode_0600=True))
    kr = args.keyring_dir if args.keyring_dir is not None else resolve_keyring_dir(os.environ.get(KEYRING_DIR_ENV))
    return provision_keyring(kr, target_teams, kem=args.kem, overwrite=args.overwrite, status_only=args.status)


def _read_key_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(f"Key file not found: {path}")
    return read_regular_nofollow(path, max_bytes=131_072)


def _load_recipient_public(keyring_dir: Path, team: str, *, kem: str) -> tuple[Any, str]:
    from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
    from cryptography.hazmat.primitives.hpke import MLKEM768X25519PublicKey

    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    team_dir = resolve_keyring_dir(keyring_dir) / clean_team
    pub_hash = hashlib.sha256()
    if kem == "x25519-mlkem768":
        km_bytes = _read_key_bytes(team_dir / "kem-mlkem768.pub.key")
        kx_bytes = _read_key_bytes(team_dir / "kem-x25519.pub.key")
        pub_hash.update(km_bytes)
        pub_hash.update(kx_bytes)
        km_pub = mlkem.MLKEM768PublicKey.from_public_bytes(km_bytes)
        kx_pub = x25519.X25519PublicKey.from_public_bytes(kx_bytes)
        return MLKEM768X25519PublicKey(km_pub, kx_pub), pub_hash.hexdigest()[:16]
    k1_bytes = _read_key_bytes(team_dir / "kem-mlkem1024.pub.key")
    pub_hash.update(k1_bytes)
    return mlkem.MLKEM1024PublicKey.from_public_bytes(k1_bytes), pub_hash.hexdigest()[:16]


def _assert_pinned_team(clean_team: str, pinned_team: str | None) -> None:
    """Fail closed when a pinned server attempts to load private keys for a different team."""
    if pinned_team is None or not str(pinned_team).strip():
        return
    from agentteams import coord

    clean_pinned = coord._validate_slug(str(pinned_team), "pinned_team")
    if clean_team != clean_pinned:
        raise ValueError(
            f"Refusing private key access for {clean_team!r}: server is pinned to {clean_pinned!r}"
        )


def _load_recipient_private(
    keyring_dir: Path, team: str, *, kem: str, pinned_team: str | None = None,
) -> Any:
    from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
    from cryptography.hazmat.primitives.hpke import MLKEM768X25519PrivateKey

    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    _assert_pinned_team(clean_team, pinned_team)
    team_dir = resolve_keyring_dir(keyring_dir) / clean_team
    if kem == "x25519-mlkem768":
        km_priv = mlkem.MLKEM768PrivateKey.from_seed_bytes(_read_key_bytes(team_dir / "kem-mlkem768.priv.key"))
        kx_priv = x25519.X25519PrivateKey.from_private_bytes(_read_key_bytes(team_dir / "kem-x25519.priv.key"))
        return MLKEM768X25519PrivateKey(km_priv, kx_priv)
    return mlkem.MLKEM1024PrivateKey.from_seed_bytes(_read_key_bytes(team_dir / "kem-mlkem1024.priv.key"))


def _load_signing_private(
    keyring_dir: Path, team: str, *, pinned_team: str | None = None,
) -> tuple[Any, str]:
    from cryptography.hazmat.primitives.asymmetric import mldsa

    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    _assert_pinned_team(clean_team, pinned_team)
    team_dir = resolve_keyring_dir(keyring_dir) / clean_team
    priv = mldsa.MLDSA87PrivateKey.from_seed_bytes(_read_key_bytes(team_dir / "sig-mldsa87.priv.key"))
    pub_bytes = _read_key_bytes(team_dir / "sig-mldsa87.pub.key")
    return priv, hashlib.sha256(pub_bytes).hexdigest()[:16]


def _load_signing_public(keyring_dir: Path, team: str) -> Any:
    from cryptography.hazmat.primitives.asymmetric import mldsa

    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    team_dir = resolve_keyring_dir(keyring_dir) / clean_team
    return mldsa.MLDSA87PublicKey.from_public_bytes(_read_key_bytes(team_dir / "sig-mldsa87.pub.key"))
