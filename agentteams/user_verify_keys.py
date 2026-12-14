"""user_verify_keys.py — the one loader of the operator's user-level Ed25519 verify keys, with key retirement.

The user store ``~/.config/agentteams/verify-keys/`` (:data:`agentteams.mcp_direct_grants.VERIFY_KEYS_DIR`) holds the
public keys that verify MCP-direct grants, vulnscan grants, known-finding entries, publish grants and escalation
resolutions. Every one of those verifiers loads its key through :func:`load_verify_key`, never by reading the store
itself (``tests/test_key_retirement_user_store.py`` greps for a second reader).

* **Custody** (the strictest of the loaders this replaced): the directory's own final component is ``lstat``-ed and
  must be a real directory you own that is not group- or world-writable; each file is opened ``O_NOFOLLOW |
  O_NONBLOCK``, ``fstat``-ed, and must be a regular file you own that is not group- or world-writable, at most
  :data:`MAX_BYTES`. A key id must match :data:`KEY_ID_RE`.
* **Retirement** (:mod:`agentteams.cli.key_retirement`'s snapshot rule): a key is matched by its BYTES, never its id
  or file name. A user-store record ``<key_id>.retired.json`` applies to every user-store key whose bytes equal those
  of ``<key_id>.pub.pem`` beside it. A signature under a retired key verifies only when its sha256 is listed in every
  applicable record.
* **Which key verifies a user-store record:** a user-store key. ``signed_by`` must name ``<signer>.pub.pem`` in the
  user store, passing custody, whose bytes differ from the retired key's and that no record (user-store, or a team
  store of the current project) retires. A record signed by the retired key itself, under any name, is refused. The
  record is byte-for-byte the team-store record the verb wrote, so its ``binding`` names that team dir; the user
  store has no team dir to compare it with, so the binding is covered by the signature but not compared.
* **Team stores of the current project** come from fixed context only: the caller's project root, else the git root
  enclosing the current directory; never from a path inside the document being verified (a vulnscan grant's
  ``governance_dir`` is signed content and is not used). Their records that retire the same bytes apply too, and a
  key they retire with no user-store record refuses (the user store was not migrated: re-run
  ``--retire-verify-key``, which copies the existing record without re-signing). Without project context only
  user-store records apply.
* **Several records narrow:** the snapshot is the intersection of every applicable record (user and team); a
  disagreement is named in the refusal.
* **Fail-closed:** a malformed, unreadable or non-verifying record, or failed custody, refuses (RuntimeError). An
  orphaned record (its ``<key_id>.pub.pem`` is missing, so the bytes it retires are unknown) refuses every verify
  from the store: otherwise deleting ``OLD.pub.pem`` would un-retire an alias copy of the key. Keep ``OLD.pub.pem``.
* **Trust boundary:** whoever can write the user store can delete a record or replace a key, so custody of that
  directory (above) is the boundary; nothing here defends against its owner.
* **Migration:** a key retired before this module existed is covered in the user store only once
  ``--retire-verify-key OLD --key-id NEW`` is re-run, which copies the existing team-store record (no signing).
* **Extra project roots:** a caller with no repository of its own (vulnscan under launchd or cron) passes the
  operator's enrolled roots (``extra_roots``), read from the operator's own config, never from a signed document.

Stdlib only (``cryptography`` is the lazily imported ``signing`` extra).
"""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

#: A user-store key id (the strictest of the former loaders' rules).
KEY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
#: The largest key or record file read.
MAX_BYTES = 65536


def store_dir() -> Path:
    """The user verify-key store, expanded (``mcp_direct_grants.VERIFY_KEYS_DIR``, read at call time).

    Returns:
        The directory path.
    """
    from agentteams import mcp_direct_grants

    return Path(os.path.expanduser(mcp_direct_grants.VERIFY_KEYS_DIR))


def dir_problem(directory: Path) -> str | None:
    """Why the store directory may not be trusted (its own final component, via ``lstat``), or None.

    Args:
        directory: The store directory.

    Returns:
        A short reason, or None.
    """
    try:
        st = os.lstat(directory)
    except OSError as exc:
        return f"cannot stat ({exc})"
    if stat.S_ISLNK(st.st_mode):
        return "is a symlink — refused"
    if not stat.S_ISDIR(st.st_mode):
        return "is not a directory — refused"
    if st.st_uid != os.getuid() or st.st_mode & 0o022:
        return "is not owned by you or is group/world-writable — refused"
    return None


def _checked_store() -> Path:
    directory = store_dir()
    unsafe = dir_problem(directory)
    if unsafe:
        raise RuntimeError(f"verify-keys directory {directory}: {unsafe}")
    return directory


def _read(path: Path, what: str) -> bytes:
    """Read one store file under custody (raises FileNotFoundError when absent, RuntimeError otherwise)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise
    except OSError as exc:   # ELOOP: a symlink
        raise RuntimeError(f"{what} {path} could not be opened safely (symlink?): {exc}") from exc
    with os.fdopen(fd, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise RuntimeError(f"{what} {path} is not a regular file")
        if st.st_uid != os.getuid() or st.st_mode & 0o022:
            raise RuntimeError(f"{what} {path} is not owned by you or is group/world-writable")
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise RuntimeError(f"{what} {path} is larger than {MAX_BYTES} bytes")
    return data


def _key(directory: Path, key_id: str) -> tuple[bytes, bytes] | None:
    """``(pem bytes, raw key bytes)`` of ``<key_id>.pub.pem`` in the store, or None when absent."""
    from agentteams.cli import key_retirement as kr

    path = directory / f"{key_id}.pub.pem"
    try:
        pem = _read(path, "verify key")
    except FileNotFoundError:
        return None
    return pem, kr.material_from_pem(pem, str(path))


def _user_records(directory: Path) -> list[str]:
    """Key ids of the ``*.retired.json`` records in the store whose stem is a valid key id."""
    from agentteams.cli import key_retirement as kr

    names = [p.name for p in kr.list_store(directory, kr.RECORD_SUFFIX, "verify-keys directory")]
    ids = [n[: -len(kr.RECORD_SUFFIX)] for n in names]
    return [i for i in ids if KEY_ID_RE.fullmatch(i) and kr.KEY_ID_RE.fullmatch(i)]


def _user_retiring(directory: Path, key: bytes) -> list[str]:
    """Ids of the user-store records whose ``<id>.pub.pem`` holds ``key``'s bytes (an orphaned record raises)."""
    from agentteams.cli import key_retirement as kr

    found = []
    for rid in _user_records(directory):
        held = _key(directory, rid)
        if held is None:
            raise RuntimeError(f"the user-store retirement record {rid}{kr.RECORD_SUFFIX} is orphaned: {rid}.pub.pem "
                               "is missing beside it, so the key it retires (under any other name) cannot be "
                               f"recognised; restore {rid}.pub.pem in {directory}. Every verify from the user store "
                               "is refused until then (fail-closed)")
        if held[1] == key:
            found.append(rid)
    return found


def project_context(project_root: Path | None) -> Path | None:
    """The project whose team stores' retirement records apply: ``project_root``, else the cwd's git root.

    Args:
        project_root: The caller's project root, or None.

    Returns:
        The root, or None when there is no project context (only user-store records then apply).
    """
    if project_root is not None:
        return Path(project_root)
    try:
        here = Path.cwd().resolve()
    except OSError:
        return None
    for d in (here, *here.parents):
        if os.path.lexists(d / ".git"):
            return d
    return None


def context_team_dirs(project_root: Path | None, extra_roots: tuple[Path, ...] | list[Path] = ()) -> list[Path]:
    """Every team dir whose retirement records bind keys for this project (``key_retirement.scan_dirs`` of each).

    Args:
        project_root: The caller's project root, or None (then :func:`project_context` decides).
        extra_roots: Further project roots from the operator's own configuration (absent ones are skipped).

    Returns:
        The team dirs, without duplicates; empty without project context.

    Raises:
        RuntimeError: A generated team dir path holds a symbolic link, or ``scan_dirs`` refuses.
    """
    from agentteams.carveouts import TEAM_DIRS
    from agentteams.cli import key_retirement as kr
    from agentteams.cli.clearance_binding import lstat_or_none

    roots = [r for r in (project_context(project_root), *map(Path, extra_roots)) if r is not None]
    dirs: list[Path] = []
    seen: set[Path] = set()
    for root, rel in ((r, rel) for r in roots for rel in TEAM_DIRS):
        candidate, st = root, None
        for part in Path(rel).parts:
            candidate = candidate / part
            st = lstat_or_none(candidate, "team dir")
            if st is None:
                break
            if stat.S_ISLNK(st.st_mode):
                raise RuntimeError(f"generated team dir path {candidate} is a symbolic link, so its retirement "
                                   "records cannot be checked; refusing (fail-closed)")
        if st is None or not stat.S_ISDIR(st.st_mode):
            continue
        for d in kr.scan_dirs(candidate):
            if d.resolve() not in seen:
                seen.add(d.resolve())
                dirs.append(d)
    return dirs


def _team_records(team_dirs: list[Path], key: bytes) -> list[tuple[Path, dict]]:
    """``(team dir, verified record)`` for every team-store record that retires ``key``'s bytes (fail-closed)."""
    from agentteams.cli import key_retirement as kr

    found: dict[tuple[Path, str], tuple[Path, dict]] = {}
    for d in team_dirs:
        for td, rid in kr.applicable_records(d, key):
            if (td.resolve(), rid) in found:
                continue
            try:
                doc = kr.verified_record(td, rid)
            except RuntimeError as exc:
                raise RuntimeError(f"the team-store retirement record of {rid!r} in {td} cannot be trusted: {exc}; "
                                   "every signature under that key is refused (fail-closed)") from exc
            if doc is not None:
                found[(td.resolve(), rid)] = (td, doc)
    return list(found.values())


def verify_user_record(directory: Path, doc: dict, retired: bytes, team_dirs: list[Path]) -> None:
    """Verify a validated user-store record under a user-store key that is neither the retired key nor retired.

    Args:
        directory: The user store.
        doc: A record that passed ``key_retirement.validate``.
        retired: The raw bytes of the key the record retires.
        team_dirs: The current project's team dirs (:func:`context_team_dirs`); their records count too.

    Raises:
        RuntimeError: The signer is absent, fails custody, holds the retired key's bytes or is itself retired, or
            the signature does not verify.
    """
    from agentteams.cli import key_retirement as kr
    from agentteams.cli.signed_ledger import ed25519_verify

    signer = doc["signed_by"]
    held = _key(directory, signer) if KEY_ID_RE.fullmatch(signer) else None
    if held is None:
        raise RuntimeError(f"its signer {signer!r} has no {signer}.pub.pem in {directory}")
    pem, signer_key = held
    if signer_key == retired:
        raise RuntimeError(f"it is signed by {signer!r}, which is the same key as {doc['key_id']!r}; a key cannot "
                           "sign its own retirement")
    if _user_retiring(directory, signer_key) or any(kr.applicable_records(d, signer_key) for d in team_dirs):
        raise RuntimeError(f"it is signed by {signer!r}, which is itself retired")
    try:
        ok = ed25519_verify(pem.decode("utf-8"), kr.signed_values(doc), doc["signature"])
    except (ValueError, RuntimeError) as exc:
        raise RuntimeError(f"its signature cannot be verified: {exc}") from exc
    if not ok:
        raise RuntimeError(f"its signature does not verify under {signer!r}")


def verified_user_record(directory: Path, rid: str, retired: bytes, team_dirs: list[Path]) -> dict:
    """Read (under custody), validate and verify the user-store record ``<rid>.retired.json``.

    Args:
        directory: The user store.
        rid: The record's key id.
        retired: The raw bytes of ``<rid>.pub.pem``.
        team_dirs: The current project's team dirs.

    Returns:
        The verified record.

    Raises:
        RuntimeError: The record fails custody, is malformed or does not verify.
    """
    from agentteams.cli import key_retirement as kr

    path = directory / f"{rid}{kr.RECORD_SUFFIX}"
    try:
        doc = kr.validate(json.loads(_read(path, "retirement record").decode("utf-8")), rid)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"retirement record {path} cannot be read: {exc}") from exc
    verify_user_record(directory, doc, retired, team_dirs)
    return doc


def load_verify_key(key_id: str, signature: str, *, project_root: Path | None = None,
                    extra_roots: tuple[Path, ...] | list[Path] = ()) -> str:
    """Return the PEM of user-store key ``key_id`` for verifying ``signature``, applying custody and retirement.

    Args:
        key_id: The signed ``key_id`` naming ``<key_id>.pub.pem``.
        signature: The hex signature about to be verified.
        project_root: The caller's project root (fixed context); None uses the cwd's git root, if any.
        extra_roots: Further project roots from the operator's own configuration (never from a signed document).

    Returns:
        The PEM text.

    Raises:
        RuntimeError: A malformed id or missing key ("no operator verify key"); failed custody; a retirement record
            that is malformed or does not verify; a key retired by the project's team stores with no user-store
            record; or a retired key whose snapshots do not all list ``signature``.
    """
    from agentteams.cli import key_retirement as kr

    directory = store_dir()
    path = directory / f"{key_id}.pub.pem"
    if not isinstance(key_id, str) or not KEY_ID_RE.fullmatch(key_id):
        raise RuntimeError(f"no operator verify key {path} (malformed key id)")
    directory = _checked_store()
    held = _key(directory, key_id)
    if held is None:
        raise RuntimeError(f"no operator verify key {path}")
    pem, key = held
    try:
        user_ids = _user_retiring(directory, key)
        team_dirs = context_team_dirs(project_root, extra_roots)
        team = _team_records(team_dirs, key)
        user = []
        for rid in user_ids:
            try:
                user.append(verified_user_record(directory, rid, key, team_dirs))
            except RuntimeError as exc:
                raise RuntimeError(f"the user-store retirement record {rid}{kr.RECORD_SUFFIX} cannot be trusted: "
                                   f"{exc}; every signature under that key is refused (fail-closed)") from exc
    except FileNotFoundError as exc:   # a file vanished mid-check
        raise RuntimeError(f"verify key {key_id!r}: the store changed while being checked ({exc})") from exc
    if team and not user:
        raise RuntimeError(f"verify key {key_id!r} is retired by the project's team-store record(s) "
                           f"({', '.join(sorted({d['key_id'] for _, d in team}))}) but the user store has no "
                           "retirement record for it; re-run --retire-verify-key to copy the record into the user "
                           "store (fail-closed)")
    if not (team or user):
        return pem.decode("utf-8")
    snapshots = [set(d["signature_sha256"]) for d in user] + [set(d["signature_sha256"]) for _, d in team]
    kept = set.intersection(*snapshots)
    if kr.signature_digest(signature) not in kept:
        note = ""
        if len({frozenset(s) for s in snapshots}) > 1:
            note = (" The user-store and team-store snapshots disagree; the stricter (their intersection) applies, "
                    f"earliest not_after {min(d['not_after'] for d in [*user, *(t for _, t in team)])}.")
        raise RuntimeError(f"verify key {key_id!r} is retired; this signature is not in its operator-signed "
                           f"retirement snapshot (fail-closed).{note}")
    return pem.decode("utf-8")


def user_store_copy(record: dict, retired_key: bytes) -> tuple[Path, str] | None:
    """Where and what the verb writes to carry a verified team-store record into the user store, or None.

    The record is copied unchanged (same fields, same signature). It is written only when the user store holds
    ``<key_id>.pub.pem`` with ``retired_key``'s bytes, and only after it verifies under the user store's own rule
    (:func:`verify_user_record`), so the signer must be provisioned there too.

    Args:
        record: A verified team-store record (all :data:`~agentteams.cli.key_retirement.RECORD_FIELDS`).
        retired_key: The raw bytes of the retired key.

    Returns:
        ``(path, JSON text)``, or None when the user store is absent or holds no key with those bytes.

    Raises:
        RuntimeError: Custody fails; the user store holds those bytes only under another name; or the record does
            not verify against the user store (its signer is absent there, retired or the same key).
    """
    from agentteams.cli import key_retirement as kr

    directory = store_dir()
    if not os.path.lexists(directory):
        return None
    directory = _checked_store()
    names = [p.name[: -len(".pub.pem")] for p in kr.list_store(directory, ".pub.pem", "verify-keys directory")]
    same = [n for n in names if KEY_ID_RE.fullmatch(n) and (h := _key(directory, n)) is not None
            and h[1] == retired_key]
    if not same:
        return None
    key_id = record["key_id"]
    if key_id not in same:
        raise RuntimeError(f"the user store {directory} holds the retired key as {', '.join(same)} but not as "
                           f"{key_id}.pub.pem, so the record cannot name it; copy the key file to {key_id}.pub.pem "
                           "there (or remove it) and re-run")
    doc = kr.validate({k: record[k] for k in kr.RECORD_FIELDS}, key_id)
    verify_user_record(directory, doc, retired_key, [])
    return directory / f"{key_id}{kr.RECORD_SUFFIX}", json.dumps(doc, indent=2, ensure_ascii=True) + "\n"


def install_public_key(key_id: str, public: bytes) -> Path:
    """Install an operator public key in the user store, or confirm the same bytes are already there.

    The existing file is read under the store's custody (``O_NOFOLLOW``, owner, mode), never through a link.

    Args:
        key_id: The key id (:data:`KEY_ID_RE`).
        public: The PEM bytes.

    Returns:
        The key file's path.

    Raises:
        RuntimeError: A malformed id, failed custody, or a different key already under that id.
        OSError: The write failed.
    """
    from agentteams.atomicio import write_new_atomic

    if not KEY_ID_RE.fullmatch(key_id or ""):
        raise RuntimeError(f"malformed key_id {key_id!r}")
    directory = store_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = _checked_store()
    path = directory / f"{key_id}.pub.pem"
    try:
        held = _read(path, "verify key")
    except FileNotFoundError:
        write_new_atomic(directory, path.name, public)
        return path
    if held != public:
        raise RuntimeError(f"{path} already holds a different key; use another --key-id")
    return path


__all__ = ["KEY_ID_RE", "MAX_BYTES", "context_team_dirs", "dir_problem", "install_public_key", "load_verify_key", "project_context",
           "store_dir", "user_store_copy", "verified_user_record", "verify_user_record"]


#: Operator anchors the store may hold beside its keys: a fixed allowlist of names, each a small JSON document only
#: an operator-terminal verb writes (collab-watch's ``autosend-activate``, design revision 3 B).
ANCHOR_NAMES = frozenset({"collab-autosend.json"})


def read_anchor(name: str) -> dict | None:
    """Read an operator anchor from the store under the store's custody rules.

    Args:
        name: One of :data:`ANCHOR_NAMES`.

    Returns:
        The parsed JSON object, or None when the file is absent.

    Raises:
        RuntimeError: The name isn't an anchor, the store or the file fails custody, or the file isn't a JSON object.
    """
    if name not in ANCHOR_NAMES:
        raise RuntimeError(f"not an anchor name: {name!r}")
    if not os.path.lexists(store_dir()):   # no store, so no anchor
        return None
    path = _checked_store() / name
    try:
        data = _read(path, "anchor")
    except FileNotFoundError:
        return None
    try:
        doc = json.loads(data.decode("utf-8"))
    except ValueError as exc:
        raise RuntimeError(f"anchor {path} is not JSON") from exc
    if not isinstance(doc, dict):
        raise RuntimeError(f"anchor {path} is not a JSON object")
    return doc


def write_anchor(name: str, doc: dict) -> Path:
    """Write an operator anchor into the store atomically (0600), creating the store (0700) when absent.

    Args:
        name: One of :data:`ANCHOR_NAMES`.
        doc: The JSON object.

    Returns:
        The file's path.

    Raises:
        RuntimeError: The name isn't an anchor, or the store fails custody.
        OSError: The write fails.
    """
    from agentteams.atomicio import write_new_atomic

    if name not in ANCHOR_NAMES:
        raise RuntimeError(f"not an anchor name: {name!r}")
    directory = store_dir()
    if not os.path.lexists(directory):
        os.makedirs(directory, mode=0o700)
    directory = _checked_store()
    return write_new_atomic(directory, name, (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8"))
