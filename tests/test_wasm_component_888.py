"""Regression and negative tests for @security C1-C9 component-model guest support (#888 / #569)."""

from __future__ import annotations

import os
import types
from pathlib import Path

import pytest

from agentteams import _sandbox_profiles as SP
from agentteams import wasm_exec as W
from tests._wasm_helpers import FakeResolver, project


def _uleb(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _section(sid: int, payload: bytes) -> bytes:
    return bytes([sid]) + _uleb(len(payload)) + payload


def _import_section(names: list[str], *, disc: int = 0x01, extern: bytes = b"\x05\x00") -> bytes:
    body = bytearray(_uleb(len(names)))
    for name in names:
        raw = name.encode("utf-8")
        body += bytes([disc]) + _uleb(len(raw)) + raw + extern
    return _section(0x0A, bytes(body))


def _component(imports: list[str] | None = None, *, nested: bytes | None = None, extra: bytes = b"") -> bytes:
    out = bytearray(W._COMPONENT_HEADER)
    if imports is not None:
        out += _import_section(imports)
    if nested is not None:
        out += _section(0x04, nested)
    out += extra
    return bytes(out)


def _profiles(kind: str | None) -> types.ModuleType:
    mod = types.ModuleType("fake_profiles")
    for name in ("seatbelt_profile", "bwrap_argv", "snapshot_tree", "remove_tree", "refuse_credentials",
                 "ConfinementError"):
        setattr(mod, name, getattr(SP, name))
    mod.available = lambda: kind  # type: ignore[attr-defined]
    return mod


def _fake_wasmtime(tmp_path: Path) -> str:
    p = tmp_path / "bin" / "wasmtime"
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(b"#!/bin/sh\nexit 0\n")
    p.chmod(0o755)
    return os.path.realpath(p)


# --- C1 & C2: profile, max-table-elements, memory halving ----------------------------------------------------------

def test_c1_c2_component_grant_flags_table_cap_and_memory_halving() -> None:
    assert W.GRANT_SPEC["extensions"]["component-max-table-elements"] == W.COMPONENT_MAX_TABLE_ELEMENTS
    # Odd multiple of 64 KiB (3 * 65536 = 196608) halves to 98304 -> rounds down to 1 page (65536).
    lim = W.Limits(fuel=1000, max_memory_bytes=3 * 65536, timeout_s=10)
    flags = W.grant_flags(lim, profile="component", grant_mode=True)
    assert flags[3] == (
        f"fuel=1000,timeout=10s,max-memory-size=65536,{W.GRANT_SPEC['W_fixed']['component']},"
        f"max-table-elements={W.COMPONENT_MAX_TABLE_ELEMENTS}"
    )
    # Refuse < 131072 bytes (128 KiB).
    too_small = W.Limits(fuel=1000, max_memory_bytes=65536, timeout_s=10)
    with pytest.raises(W.WasmExecError, match="131072"):
        W.grant_flags(too_small, profile="component", grant_mode=True)


# --- C3: no mounts / src_files -------------------------------------------------------------------------------------

def test_c3_component_refuses_mounts_and_src_files(tmp_path: Path) -> None:
    comp = tmp_path / "ok.wasm"
    comp.write_bytes(_component(["wasi:cli/stdout@0.2.0", "wasi:io/streams@0.2.0"]))
    mount_grant = W.Grant((W.Mount(W.RUN_SCRATCH, "/scratch", "rw"),), W.DEFAULT_LIMITS)
    with pytest.raises(W.WasmExecError, match="C3"):
        W.prepare(comp, grant=mount_grant)
    with pytest.raises(W.WasmExecError, match="C3"):
        W.prepare(comp, grant=W.COMPUTE_ONLY, src_files={"a.txt": b"hi"})
    with pytest.raises(W.WasmExecError, match="C3"):
        W.build_argv("/abs/wasmtime", str(comp), [], mount_grant, profile="component")


# --- C4 & C5: closed WAVE --invoke grammar and exact 12-element component tail -------------------------------------

def test_c4_wave_encode_decode_roundtrip_and_refusals() -> None:
    assert W.encode_component_invoke([]) == "run([])"
    assert W.decode_component_invoke("run([])") == []
    wave = W.encode_component_invoke(["hello", "world 123", "a-b_c.d/e"])
    assert wave == 'run(["hello", "world 123", "a-b_c.d/e"])'
    assert W.decode_component_invoke(wave) == ["hello", "world 123", "a-b_c.d/e"]

    for bad_arg in ['quote"', "back\\slash", "line\nbreak", "tab\there", "caf\u00e9", "\x00"]:
        with pytest.raises(W.WasmExecError):
            W.encode_component_invoke([bad_arg])

    for bad_wave in [
        'other(["ok"])',
        'run(["a","b"])',       # missing space after comma -> fails round-trip
        'run(["a", ])',         # trailing separator
        'run(["unterminated])',
        'run(["a\\"b"])',       # escape rejected
        'run(["a"]) extra',
    ]:
        with pytest.raises(W.WasmExecError):
            W.decode_component_invoke(bad_wave)


def test_c5_component_tail_exact_shape() -> None:
    argv = W.build_argv("/abs/wasmtime", "/abs/c.wasm", ["a", "b"], W.COMPUTE_ONLY, profile="component")
    assert len(argv) == 12
    assert argv[8:] == ["--invoke", 'run(["a", "b"])', "--", "/abs/c.wasm"]
    W.assert_grant_shape(argv, W.COMPUTE_ONLY, profile="component")

    # --argv0 refused in build_argv and assert_grant_shape
    with pytest.raises(W.WasmExecError, match="argv0"):
        W.build_argv("/abs/wasmtime", "/abs/c.wasm", [], W.COMPUTE_ONLY, argv0="c", profile="component")
    # Trailing args after component path refused
    with pytest.raises(W.WasmExecError):
        W.assert_grant_shape([*argv, "extra"], W.COMPUTE_ONLY, profile="component")
    # Relative component path refused
    with pytest.raises(W.WasmExecError, match="absolute"):
        W.assert_grant_shape([*argv[:11], "rel/c.wasm"], W.COMPUTE_ONLY, profile="component")


# --- C6: stdlib binary import-section allowlist & fail-closed parser -----------------------------------------------

def test_c6_component_import_allowlist_and_nested_empty(tmp_path: Path) -> None:
    allowed = [
        "wasi:cli/environment@0.2.0",
        "wasi:cli/exit@0.2.1",
        "wasi:cli/stdin@0.2.0",
        "wasi:cli/stdout@0.2.0",
        "wasi:cli/stderr@0.2.0",
        "wasi:cli/terminal-input@0.2.0",
        "wasi:io/streams@0.2.0",
        "wasi:clocks/wall-clock@0.2.0",
        "wasi:random/random@0.2.0",
    ]
    nested_empty = _component([])  # nested component with 0 imports
    p = tmp_path / "good.wasm"
    p.write_bytes(_component(allowed, nested=nested_empty))
    prep = W.prepare(p, grant=W.COMPUTE_ONLY)
    assert prep.kind == "component"


@pytest.mark.parametrize("bad_import", [
    "wasi:sockets/tcp@0.2.0",
    "wasi:http/outgoing-handler@0.2.0",
    "wasi:filesystem/types@0.2.0",
    "decide",
    "wasi:cli/run@0.2.0",
    "wasi:cli/stdout@0.3.0",
    "wasi:cli/stdout",
])
def test_c6_refuses_disallowed_imports(tmp_path: Path, bad_import: str) -> None:
    p = tmp_path / "bad.wasm"
    p.write_bytes(_component([bad_import]))
    with pytest.raises(W.WasmExecError, match="C6 allowlist"):
        W.prepare(p, grant=W.COMPUTE_ONLY)


def test_c6_refuses_nested_component_with_imports_and_malformed_sections(tmp_path: Path) -> None:
    # Nested component with any import must be refused
    nested_bad = _component(["wasi:cli/stdout@0.2.0"])
    p = tmp_path / "nested_bad.wasm"
    p.write_bytes(_component(["wasi:cli/stdout@0.2.0"], nested=nested_bad))
    with pytest.raises(W.WasmExecError, match="nested component"):
        W.prepare(p, grant=W.COMPUTE_ONLY)

    # Unrecognized section id (0x0E) fails closed
    p2 = tmp_path / "bad_sec.wasm"
    p2.write_bytes(_component([], extra=_section(0x0E, b"\x00")))
    with pytest.raises(W.WasmExecError, match="unrecognized component section"):
        W.prepare(p2, grant=W.COMPUTE_ONLY)

    # Truncated section fails closed
    p3 = tmp_path / "trunc.wasm"
    p3.write_bytes(W._COMPONENT_HEADER + b"\x0a\x10\x01")
    with pytest.raises(W.WasmExecError, match="exceeds file bounds"):
        W.prepare(p3, grant=W.COMPUTE_ONLY)


# --- C7: OS nesting required ---------------------------------------------------------------------------------------

def test_c7_component_requires_nested_os_confinement(tmp_path: Path) -> None:
    root = project(tmp_path)
    comp = tmp_path / "ok.wasm"
    comp.write_bytes(_component(["wasi:cli/stdout@0.2.0"]))
    prep = W.prepare(comp, grant=W.COMPUTE_ONLY)
    res = FakeResolver(_fake_wasmtime(tmp_path))

    for mode in ("off", "inherited"):
        with pytest.raises(W.WasmExecError, match="nested"):
            W.materialize(prep, ["hi"], project_root=root, os_confine=mode, resolver=res, profiles=_profiles(None))

    with pytest.raises(W.WasmExecError, match="nested"):
        W.materialize(prep, ["hi"], project_root=root, os_confine="auto", resolver=res, profiles=_profiles(None))

    launch = W.materialize(prep, ["hi"], project_root=root, os_confine="auto", resolver=res,
                           profiles=_profiles("seatbelt"))
    try:
        assert launch.os_confinement == "nested"
        assert "--invoke" in launch.argv and 'run(["hi"])' in launch.argv
        assert "--argv0" not in launch.argv
    finally:
        launch.cleanup()


# --- C8: probe component checks ------------------------------------------------------------------------------------

def test_c8_probe_forbidden_http_component_refused() -> None:
    with pytest.raises(W.WasmExecError, match="C6 allowlist"):
        W._check_component_imports(W._FORBIDDEN_HTTP_COMP)
