"""Security helpers of the local web GUI.

The GUI launches simulation processes, so every request is checked:

* a random per-session **token** (``X-Inveon-Token`` header, or the ``token``
  query parameter for plain ``GET`` links such as downloads), compared in
  constant time;
* the ``Host`` header must name the bound address (blocks DNS rebinding);
* an ``Origin`` header, when present, must be the GUI's own origin (blocks
  cross-site requests); state-changing requests must carry the token in the
  header, which a cross-site page cannot set without a CORS preflight that
  the server refuses;
* request bodies are size-limited;
* files are served only from registered run directories, after resolving
  symlinks (:func:`resolve_within`).

Nothing here executes anything.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
import secrets
from collections.abc import Iterable
from pathlib import Path
from typing import Any

__all__ = [
    "CONFIG_SUFFIXES",
    "MAX_BODY_BYTES",
    "PathRejectedError",
    "allowed_hosts",
    "check_host",
    "check_origin",
    "check_token",
    "clean_text",
    "is_loopback",
    "is_within",
    "new_token",
    "resolve_within",
    "safe_path_component",
    "validate_user_config_path",
]

#: Largest accepted request body (a configuration YAML is a few kB).
MAX_BODY_BYTES = 2 * 1024 * 1024
#: Accepted configuration file suffixes.
CONFIG_SUFFIXES = (".yaml", ".yml")


class PathRejectedError(ValueError):
    """A path is outside the allowed area, missing, or of the wrong type."""


def new_token() -> str:
    """A fresh random session token (URL-safe, 256 bits)."""
    return secrets.token_urlsafe(32)


def check_token(expected: str, given: str | None) -> bool:
    """Constant-time comparison of the session token."""
    if not given or not expected:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), given.encode("utf-8"))


def is_loopback(host: str) -> bool:
    """True for ``localhost`` and loopback IP addresses."""
    h = host.strip("[]").lower()
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def allowed_hosts(bind_host: str, port: int) -> frozenset[str]:
    """``Host`` header values accepted for a server bound to ``bind_host:port``.

    For a loopback bind the usual loopback spellings are accepted; otherwise
    only the bound address itself.
    """
    names: set[str] = set()
    h = bind_host.strip("[]")
    if is_loopback(h) or h in ("", "0.0.0.0", "::"):
        names.update({"localhost", "127.0.0.1", "[::1]"})
    if h in ("", "0.0.0.0", "::"):  # wildcard bind: this machine's own names
        import socket

        try:
            hn = socket.gethostname()
            names.add(hn)
            names.update(socket.gethostbyname_ex(hn)[2])
        except OSError:
            pass
    if ":" in h:
        names.add(f"[{h}]")
    else:
        names.add(h)
    return frozenset(n.lower() + suffix for n in names for suffix in (f":{port}",))


def check_host(header: str | None, allowed: Iterable[str]) -> bool:
    """``Host`` header check (case-insensitive, port required)."""
    if not header:
        return False
    return header.strip().lower() in set(allowed)


def check_origin(header: str | None, allowed: Iterable[str]) -> bool:
    """``Origin`` header check: absent is accepted, otherwise ``http://<host>``."""
    if header is None:
        return True
    origin = header.strip().lower()
    return any(origin == f"http://{h}" for h in allowed)


def is_within(target: str | Path, base: str | Path, pathmod: Any = os.path) -> bool:
    """True if ``target`` equals or lies under ``base`` (both resolved paths).

    Uses ``commonpath`` on case-normalised paths, so it is correct for
    Windows drive letters and case-insensitivity; paths on different drives
    are never "within" each other. ``pathmod`` (``os.path``, or
    ``ntpath``/``posixpath`` in tests) selects the path rules.
    """
    t = pathmod.normcase(pathmod.normpath(str(target)))
    b = pathmod.normcase(pathmod.normpath(str(base)))
    if pathmod.splitdrive(t)[0] != pathmod.splitdrive(b)[0]:
        return False
    try:
        return pathmod.commonpath([t, b]) == b
    except ValueError:  # different drives / mix of absolute and relative
        return False


def resolve_within(root: str | Path, relative: str) -> Path:
    """Resolve ``relative`` under ``root`` and refuse anything outside it.

    Absolute paths, ``..`` components, NUL bytes and symlinks that resolve
    outside ``root`` are rejected with :class:`PathRejectedError`. The result must
    be an existing regular file.
    """
    if not relative or "\x00" in relative:
        raise PathRejectedError("empty or invalid path")
    rel = Path(relative)
    if rel.is_absolute() or relative.startswith(("/", "\\")):
        raise PathRejectedError("absolute paths are not allowed")
    if any(part == ".." for part in rel.parts):
        raise PathRejectedError("'..' is not allowed")
    base = Path(root).resolve()
    try:
        target = (base / rel).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise PathRejectedError(f"not found: {relative}") from exc
    if not is_within(target, base):
        raise PathRejectedError("path escapes the run directory")
    if not target.is_file():
        raise PathRejectedError(f"not a regular file: {relative}")
    return target


#: Device names Windows reserves in every directory (any extension).
_WINDOWS_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{i}" for i in range(10)}
    | {f"LPT{i}" for i in range(10)}
)


def clean_text(value: Any, max_len: int, *, multiline: bool = False) -> str:
    """Free text typed by the user, made safe to store and display.

    Unicode is NFC-normalised; control characters (and, unless
    ``multiline``, line breaks and tabs) are replaced by spaces; runs of
    spaces collapse; the result is stripped and cut to ``max_len``
    characters. Raises :class:`ValueError` for a non-string.
    """
    import unicodedata

    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("expected a string")
    s = unicodedata.normalize("NFC", value)
    keep = "\n" if multiline else ""
    out = []
    for ch in s.replace("\r\n", "\n").replace("\r", "\n"):
        if ch in keep:
            out.append(ch)
        elif ch == "\t" or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp"):
            out.append(" ")
        else:
            out.append(ch)
    lines = [" ".join(line.split()) for line in "".join(out).split("\n")]
    text = "\n".join(lines).strip()
    return text[:max_len].rstrip()


def safe_path_component(value: str, max_len: int = 40) -> str:
    """A label reduced to a file-name component that is safe everywhere.

    Only ASCII letters, digits, ``-``, ``_`` and ``.`` are kept (anything
    else becomes ``_``); runs of separators collapse; leading and trailing
    dots, dashes and underscores are removed (Windows drops trailing dots);
    Windows device names (``CON``, ``NUL``, ``COM1`` ...) get a ``_``
    suffix. Returns ``""`` when nothing usable is left. Never contains a
    path separator, so it cannot leave the directory it is joined to.
    """
    import re
    import unicodedata

    s = unicodedata.normalize("NFKD", value or "")
    s = "".join(c for c in s if not unicodedata.combining(c))  # e-acute -> e
    s = "".join(c if (c.isascii() and (c.isalnum() or c in "-_.")) else "_" for c in s)
    s = re.sub(r"[_]{2,}", "_", s)
    s = re.sub(r"\.{2,}", ".", s)
    s = s.strip("._-")[:max_len].rstrip("._-")
    if s.split(".")[0].upper() in _WINDOWS_RESERVED:
        s += "_"
    return s


def validate_user_config_path(value: str) -> Path:
    """An explicit, user-typed configuration path: must exist and be YAML."""
    if not value or "\x00" in value:
        raise PathRejectedError("empty path")
    p = Path(value).expanduser()
    if p.suffix.lower() not in CONFIG_SUFFIXES:
        raise PathRejectedError("configuration files must end in .yaml or .yml")
    try:
        r = p.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise PathRejectedError(f"file not found: {value}") from exc
    if not r.is_file():
        raise PathRejectedError(f"not a regular file: {value}")
    return r
