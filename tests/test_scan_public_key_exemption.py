"""The entropy detector does not report the body of a PEM ``PUBLIC KEY`` block that is exactly an Ed25519, X25519,
Ed448 or X448 public key, and still reports everything else that sits between such headers."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest

from agentteams._scan_public_hashes import is_public_identifier, public_key_body_spans
from agentteams.scan import _check_line, scan_content, scan_directory

BEGIN, END = "-----BEGIN PUBLIC KEY-----", "-----END PUBLIC KEY-----"
#: An opaque secret-shaped token that the context-free detector reports as high.
SECRET = "Zx9Qm2Lp7Rt4Vw8Ky3Nb6Hd1Jf5Gs0Ac"


def _bytes(n: int, seed: bytes = b"k") -> bytes:
    """Deterministic key material, built at run time so this file carries no key-shaped literal."""
    out = b""
    while len(out) < n:
        out += hashlib.sha256(seed + bytes([len(out) % 251])).digest()
    return out[:n]


def _tlv(tag: int, value: bytes) -> bytes:
    n = len(value)
    size = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + (bytes([n]) if n < 0x80 else bytes([0x80 | len(size)]) + size) + value


def _spki(oid_hex: str, key: bytes, params: bytes = b"") -> bytes:
    return _tlv(0x30, _tlv(0x30, _tlv(0x06, bytes.fromhex(oid_hex)) + params) + _tlv(0x03, b"\x00" + key))


ED25519 = _spki("2b6570", _bytes(32))
ACCEPTED = {"ed25519": ED25519, "x25519": _spki("2b656e", _bytes(32)),
            "ed448": _spki("2b6571", _bytes(57)), "x448": _spki("2b656f", _bytes(56))}
RSA_2048 = _spki("2a864886f70d010101", _tlv(0x30, _tlv(0x02, b"\x00\xc1" + _bytes(255)) + _tlv(0x02, b"\x01\x00\x01")),
                 params=_tlv(0x05, b""))
EC_P256 = _spki("2a8648ce3d0201", b"\x04" + _bytes(64), params=_tlv(0x06, bytes.fromhex("2a8648ce3d030107")))
#: PKCS#8 Ed25519 private key: version INTEGER first, where a public key has its algorithm SEQUENCE.
PKCS8_ED25519 = _tlv(0x30, _tlv(0x02, b"\x00") + _tlv(0x30, _tlv(0x06, bytes.fromhex("2b6570")))
                     + _tlv(0x04, _tlv(0x04, _bytes(32, b"priv"))))
REFUSED = {
    "rsa-2048": RSA_2048,                                    # variable-length modulus: could carry anything
    "ec-p256": EC_P256,                                      # variable curve field
    "rsa-512": _spki("2a864886f70d010101", _tlv(0x30, _tlv(0x02, b"\x00\xc1" + _bytes(63)) + _tlv(0x02, b"\x01\x00\x01")),
                     params=_tlv(0x05, b"")),                # two body lines: refused by key type, not by the line cap
    "pkcs8-private": PKCS8_ED25519,
    "junk": _bytes(44, b"junk"),
    "trailing-byte": ED25519 + b"\x00",
    "short-key": _spki("2b6570", _bytes(31)),
    "long-key": _spki("2b6570", _bytes(33)),
    "with-params": _spki("2b6570", _bytes(32), params=_tlv(0x05, b"")),
    "unknown-oid": _spki("2b6572", _bytes(32)),
    "ed448-size-under-ed25519-oid": _spki("2b6570", _bytes(57)),
}


def _pem(der: bytes, begin: str = BEGIN, end: str = END, prefix: str = "", width: int = 64) -> str:
    b64 = base64.b64encode(der).decode()
    body = [b64[i:i + width] for i in range(0, len(b64), width)]
    return "".join(f"{prefix}{line}\n" for line in [begin, *body, end])


def _credentials(text: str, filename: str = "references/authorized-verify-keys/k.pub.pem") -> list:
    return [f for f in scan_content(text, filename) if f.category == "credential"]


def test_fixtures_fire_without_the_headers() -> None:
    """The exemption tests mean something only if these bodies fire on their own."""
    for der in ACCEPTED.values():
        assert _credentials(base64.b64encode(der).decode()[:60] + "\n")
    assert _credentials(f"value {SECRET}\n")


# --- exempt -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(ACCEPTED))
@pytest.mark.parametrize("prefix", ["", "+", "-", " ", "    ", "+  "],
                         ids=["plain", "diff-added", "diff-removed", "diff-context", "indented", "diff-indented"])
def test_public_key_block_is_not_reported(name: str, prefix: str) -> None:
    assert _credentials(_pem(ACCEPTED[name], prefix=prefix)) == []


def test_exemption_does_not_depend_on_the_path() -> None:
    assert _credentials(_pem(ED25519), "notes.md") == []


def test_crlf_file_is_not_reported() -> None:
    assert _credentials(_pem(ED25519).replace("\n", "\r\n")) == []


def test_added_key_file_in_a_git_diff() -> None:
    diff = ("diff --git a/k.pub.pem b/k.pub.pem\nnew file mode 100644\n--- /dev/null\n+++ b/k.pub.pem\n"
            "@@ -0,0 +1,3 @@\n" + _pem(ED25519, prefix="+") + "\\ No newline at end of file\n")
    assert _credentials(diff, "staged.diff") == []


def test_scan_directory_takes_the_same_exemption(tmp_path: Path) -> None:
    """``scan_directory`` reaches the detector through ``_scan_file``, a second call site."""
    agents = tmp_path / ".github" / "agents"
    (agents / "references" / "authorized-verify-keys").mkdir(parents=True)
    (agents / "references" / "authorized-verify-keys" / "k.pub.pem").write_text(_pem(ED25519), encoding="utf-8")
    (agents / "references" / "authorized-verify-keys" / "rsa.pub.md").write_text(_pem(RSA_2048), encoding="utf-8")
    (agents / "notes.md").write_text(_pem(ED25519) + f"value {SECRET}\n", encoding="utf-8")
    flagged = {(Path(f.file).name, f.line) for f in scan_directory(agents).findings if f.category == "credential"}
    assert ("notes.md", 4) in flagged and not any(name == "k.pub.pem" for name, _ in flagged)
    assert any(name == "rsa.pub.md" for name, _ in flagged)


def test_spans_cover_exactly_the_body_lines() -> None:
    lines = _pem(ACCEPTED["ed448"], prefix="+").splitlines()
    spans = public_key_body_spans(lines)
    assert sorted(spans) == [2, 3]
    assert all(lines[n - 1][a:b] == lines[n - 1][1:] for n, (a, b) in spans.items())


# --- still reported ---------------------------------------------------------------------------

def test_private_key_block_is_still_reported() -> None:
    text = _pem(PKCS8_ED25519, "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----")
    messages = {f.message for f in _credentials(text) if f.severity == "high"}
    assert "Possible Private key header detected" in messages and "High-entropy token detected" in messages


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_anything_else_between_public_headers_is_still_reported(name: str) -> None:
    text = _pem(REFUSED[name])
    assert public_key_body_spans(text.splitlines()) == {}
    assert any(f.severity == "high" for f in _credentials(text))


def test_secret_riding_in_an_rsa_modulus_is_still_reported() -> None:
    """The reason RSA is left out: a secret written as is on its own body line of a well-formed RSA key."""
    lines = _pem(RSA_2048).splitlines()
    lines.insert(2, SECRET * 2)
    assert 3 in {f.line for f in _credentials("\n".join(lines) + "\n")}


def test_secret_between_public_headers_is_still_reported() -> None:
    assert _credentials(f"{BEGIN}\n{SECRET}\n{END}\n")


def test_unterminated_or_mismatched_block_is_still_reported() -> None:
    assert _credentials(_pem(ED25519).replace(END + "\n", ""))
    assert _credentials(_pem(ED25519).replace(END, "-----END CERTIFICATE-----"))
    assert _credentials(f"{BEGIN}\n{END}\n" + base64.b64encode(ED25519).decode() + "\n")


def test_block_of_more_than_four_body_lines_is_not_exempt() -> None:
    assert len(public_key_body_spans(_pem(ACCEPTED["ed448"], width=24).splitlines())) == 4
    five_lines = _pem(ACCEPTED["ed448"], width=20)
    assert public_key_body_spans(five_lines.splitlines()) == {}
    assert _credentials(_pem(ACCEPTED["ed448"], width=24)) == []


def test_mixed_prefix_block_is_still_reported() -> None:
    lines = _pem(ED25519, prefix="+").splitlines()
    lines[1] = lines[1][1:]
    assert _credentials("\n".join(lines) + "\n")


def test_other_text_on_a_header_line_voids_the_block() -> None:
    assert _credentials(_pem(ED25519).replace(BEGIN, BEGIN + " x"))


def test_secret_next_to_a_valid_block_is_still_reported() -> None:
    assert [f.line for f in _credentials(_pem(ED25519) + f"value {SECRET}\n")] == [4]


def test_second_token_on_a_body_line_voids_the_block() -> None:
    lines = _pem(ED25519).splitlines()
    lines[1] += "\t" + SECRET
    assert public_key_body_spans(lines) == {}
    assert {f.line for f in _credentials("\n".join(lines) + "\n")} == {2}


def test_token_must_cover_exactly_the_span() -> None:
    body = base64.b64encode(ED25519).decode()
    assert is_public_identifier(body, 0, 60, (0, 60)) and is_public_identifier("+" + body, 0, 61, (1, 61))
    assert not is_public_identifier(body, 0, 60, None)
    assert not is_public_identifier(body, 0, 59, (0, 60)) and not is_public_identifier("x" + body, 0, 61, (1, 61))


def test_keyword_context_line_keeps_the_wider_net() -> None:
    """Only the context-free detector is narrowed: with a secret keyword on the line the span is ignored."""
    body = base64.b64encode(ED25519).decode()
    for line, expected in ((body, 0), (f"token {body}", 1)):
        findings: list = []
        _check_line(line, 1, "k.pem", findings, public_key_span=(len(line) - 60, len(line)))
        assert len([f for f in findings if f.category == "credential"]) == expected, line
