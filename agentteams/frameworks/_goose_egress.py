"""The Goose egress check for Ollama (@security SEC-2026-11-23-im-sealed-mail-B/C).

A Goose ``exclusive`` profile denies all network except one sanctioned loopback endpoint
(``goose_egress_proxy``). If that endpoint can reach Ollama, the profile is not network-isolated: Ollama's
``/api/pull`` of a model named ``host/ns/x`` connects to ``host`` (measured 2026-11-23). Until a loopback filter
exists, the render warned (#621). Since the filter shipped (:mod:`agentteams.ollama_filter`, @security
SEC-2026-11-24-sealed-mail-1-4-design C7), :func:`ollama_egress_refusal` refuses such a brief at manifest time; the
warning stays as a second line of defence in the emitter.
"""

from __future__ import annotations

import os

#: Ollama's API port (as in the model_providers "ollama" preset). Its ``/api/pull`` of a model named ``host/ns/x``
#: connects to ``host`` (measured 2026-11-23), so an agent that can reach the API has a channel off the machine.
OLLAMA_DEFAULT_PORT = 11434


def _ollama_ports() -> set[int]:
    """11434, plus the port ``OLLAMA_HOST`` names (``host:port``, ``scheme://user@host:port/path?q``, ``[::1]:port``)."""
    netloc = os.environ.get("OLLAMA_HOST", "").strip().split("://", 1)[-1]
    for end in "/?#":
        netloc = netloc.split(end, 1)[0]
    netloc = netloc.rpartition("@")[2]   # drop any user:password
    tail = netloc.rpartition(":")[2]   # a bare "::1" has no port; a bracketed IPv6 host may carry one
    named = _is_port(tail) and (netloc.count(":") == 1 or netloc.startswith("["))
    return {OLLAMA_DEFAULT_PORT, int(tail)} if named else {OLLAMA_DEFAULT_PORT}


def _is_port(text: str) -> bool:
    return text.isascii() and text.isdigit() and 0 < int(text) < 65536


def ollama_egress_warning(endpoint: str | None) -> str | None:
    """The render-time warning when an exclusive profile's sanctioned egress can reach Ollama (@security, 2026-11-23).

    Args:
        endpoint: :func:`_seatbelt_egress_rule`'s result (``localhost``, ``localhost:PORT``, ``*``, ``*:PORT``), or None.

    Returns:
        A one-line warning when the endpoint names an Ollama port or no port (every port); otherwise None.

    Raises:
        Nothing.
    """
    host, sep, port = (endpoint or "").partition(":")
    if not endpoint or (sep and not (_is_port(port) and int(port) in _ollama_ports())):   # "011434" counts
        return None
    where = "every host" if host == "*" else "loopback"
    reach = f"Ollama's port {int(port)} on {where}" if sep else f"every port on {where}, Ollama's included"
    return (f"goose_egress_proxy {endpoint!r} re-allows {reach}: Ollama's /api/pull connects to any registry host, so "
            "the exclusive profile is not network-isolated. Put a loopback filter that allows only the inference routes "
            "in front of Ollama and point goose_egress_proxy at it (see goose-privileges.md).")


def ollama_egress_refusal(endpoint: object) -> str | None:
    """Why an ``exclusive`` Goose brief's ``goose_egress_proxy`` is refused, or None (SEC-2026-11-24, C7).

    The egress may reach Ollama only through :mod:`agentteams.ollama_filter`, which listens on its own loopback port.
    So an egress on an Ollama port, or with no port at all (every port, Ollama's included), is refused. A value the
    emitter wouldn't accept (not ``localhost``/``*`` with an optional port) is left alone: the emitter keeps deny-all
    for it.

    Args:
        endpoint: The brief's ``goose_egress_proxy`` value.

    Returns:
        A refusal message, or None.

    Raises:
        Nothing.
    """
    if not isinstance(endpoint, str) or not endpoint:
        return None
    host, sep, port = endpoint.partition(":")
    if host not in ("localhost", "*") or (sep and not _is_port(port)):
        return None
    if sep and int(port) not in _ollama_ports():
        return None
    reach = f"Ollama's port {int(port)}" if sep else "every port, Ollama's included"
    return (f'goose_egress_proxy {endpoint!r} reaches {reach} under privilege_profile "exclusive": Ollama\'s /api/pull '
            "connects to any registry host, so the profile would not be network-isolated. Run the filter outside the "
            "session (python -m agentteams.ollama_filter --model MODEL --port PORT) and set goose_egress_proxy to "
            '"localhost:PORT"')


def checked_goose_egress(endpoint: object, framework: str, privilege_profile: object) -> object:
    """Return *endpoint* unchanged, after refusing an exclusive Goose egress that reaches Ollama unfiltered.

    Called by ``analyze.build_manifest``, where the brief's ``goose_egress_proxy`` is read, and by ``multi_sync``'s
    projected manifest (F4), so ``sync`` refuses what generation refuses.

    Args:
        endpoint: The brief's ``goose_egress_proxy`` value.
        framework: The framework being rendered; only ``goose`` is checked.
        privilege_profile: The validated profile; only ``exclusive`` is checked.

    Returns:
        *endpoint*.

    Raises:
        ValueError: :func:`ollama_egress_refusal`'s message, for a goose ``exclusive`` render.
    """
    refusal = ollama_egress_refusal(endpoint) if framework == "goose" and privilege_profile == "exclusive" else None
    if refusal:
        raise ValueError(refusal)
    return endpoint
