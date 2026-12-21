"""TLS SSLContext helper with macOS system CA bundle fallback.

On macOS ``python.org`` Python.framework installs, ``ssl.get_default_verify_paths().cafile``
can point to a non-existent ``cert.pem`` when ``SSL_CERT_FILE`` is unset. Falling back to
``/etc/ssl/cert.pem`` when it exists keeps full TLS certificate verification enabled without
tripping ``[SEC-GATE/INTEL-FRESHNESS]``.
"""

from __future__ import annotations

import ssl
from pathlib import Path

MACOS_SYSTEM_CAFILE = Path("/etc/ssl/cert.pem")


def fallback_ssl_context(*, macos_cafile: Path = MACOS_SYSTEM_CAFILE) -> ssl.SSLContext | None:
    """Return a verified ``SSLContext`` using ``/etc/ssl/cert.pem`` only when the default cafile is missing."""
    default_cafile = ssl.get_default_verify_paths().cafile
    if (not default_cafile or not Path(default_cafile).is_file()) and macos_cafile.is_file():
        return ssl.create_default_context(cafile=str(macos_cafile))
    return None


def build_ssl_context(*, macos_cafile: Path = MACOS_SYSTEM_CAFILE) -> ssl.SSLContext:
    """Return a verified ``SSLContext``, falling back to ``/etc/ssl/cert.pem`` if the default cafile is missing."""
    ctx = fallback_ssl_context(macos_cafile=macos_cafile)
    return ctx if ctx is not None else ssl.create_default_context()
