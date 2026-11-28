"""Values, recorded only when asked for (``ormaos run --values``).

Ormaos records shapes, never values. A person can ask for the values of one
recording: then the arguments and the results of the calls and the messages
of the exceptions are written too, with these limits:

- Only values that can be written without running code of the program:
  ``None``, ``bool``, ``int``, ``float``, ``str``, and a ``list``, ``tuple``,
  ``set``, ``frozenset`` or ``dict`` of those (two levels, the first items).
  An object of any other type keeps its shape only: its ``repr`` is code of
  the program.
- Every value is cut at a size limit (``ORMAOS_MAX_VALUE`` characters).
- What is likely a secret is written as ``***``: a value whose name says so
  (``token``, ``key``, ``password``, ``secret``, ``auth``, ...), the user and
  password of a URL, ``name=value`` pairs with such a name inside a text, and
  long random strings (keys, hashes, UUIDs, JWTs).

Masking is a best effort on names and forms. A recording made with values
holds data of the program: it says so in its header.

This module is imported only in a process that records values.
"""

import os
import re
from itertools import islice
from typing import Any

MASK = "***"
MAX_ITEMS = 10


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ[name]))
    except (KeyError, ValueError):
        return default


MAX_CHARS = _int_env("ORMAOS_MAX_VALUE", 200)

# Names that say the value is a secret: of an argument, of a dict key, of the
# function that returns it.
_SECRET_WORDS = (
    "token",
    "secret",
    "password",
    "passwd",
    "passphrase",
    "pwd",
    "auth",
    "credential",
    "cookie",
    "session",
    "signature",
    "private",
    "bearer",
    "apikey",
    "api_key",
    "access_key",
    "otp",
    "ssn",
)
_URL_USER = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/\s@]+@")
_PAIR = re.compile(
    r"(?i)\b([\w.\-]*(?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_\-]?key|"
    r"access[_\-]?key|auth\w*|credential\w*|cookie|session\w*|signature)"
    r"[\w.\-]*)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&\"']+)"
)
_SCHEME = re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9_\-.+/=~]{8,}")
_KNOWN = re.compile(
    r"\b(?:sk-[A-Za-z0-9_\-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}|github_pat_\w{8,}|"
    r"xox[abprs]-[A-Za-z0-9\-]{8,}|AKIA[0-9A-Z]{12,}|"
    r"eyJ[\w\-]+\.[\w\-]+\.[\w\-]*)"
)
_LONG = re.compile(r"[A-Za-z0-9_\-+=]{20,}")
_HEX = frozenset("0123456789abcdefABCDEF-")

# What the header of a recording with values says.
HEADER = {
    "recorded": True,
    "of": "arguments and results of calls, messages of exceptions",
    "types": "None, bool, int, float, str, and list, tuple, set, frozenset, "
    "dict of those (two levels, the first items); other types keep their "
    "shape only",
    "max_chars": MAX_CHARS,
    "masked": "values named like a secret (token, key, password, secret, "
    "auth, ...), the user and password of a URL, name=value pairs with such "
    "a name, long random strings; written as ***",
}


def secret_name(name: object) -> bool:
    """Does the name say that the value is a secret?"""
    if type(name) is not str:
        return False
    low = name.lower()
    if any(word in low for word in _SECRET_WORDS):
        return True
    return low == "key" or low.endswith("key") or low.startswith("key_")


def _random_looking(text: str) -> bool:
    if len(text) >= 32 and all(ch in _HEX for ch in text):
        return True  # a hash, a UUID
    digits = sum(ch.isdigit() for ch in text)
    lower = any(ch.islower() for ch in text)
    upper = any(ch.isupper() for ch in text)
    if digits >= 2 and lower and upper:
        return True
    return digits >= 6 and (lower or upper)


def _mask_long(found: "re.Match[str]") -> str:
    text = found.group()
    return MASK if _random_looking(text) else text


def mask_text(text: str) -> str:
    """The text with what is likely a secret replaced by ``***``."""
    text = _URL_USER.sub(lambda found: f"{found.group(1)}{MASK}@", text)
    text = _PAIR.sub(lambda found: f"{found.group(1)}{found.group(2)}{MASK}", text)
    text = _SCHEME.sub(lambda found: f"{found.group(1)} {MASK}", text)
    text = _KNOWN.sub(MASK, text)
    return _LONG.sub(_mask_long, text)


def _cut(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    return text[:MAX_CHARS] + f"...[{len(text)} characters]"


def _text(value: str) -> str:
    # Cut first to a size that bounds the work, mask, then cut for good: a
    # secret is never half shown at the cut.
    return _cut(
        mask_text(value[: MAX_CHARS * 4])
        if len(value) > MAX_CHARS
        else mask_text(value)
    )


def _plain(value: object, depth: int) -> Any:
    """The value as JSON can hold it, masked and cut; ``_SKIP`` when it is of
    a type that is not written.

    A type is compared with ``is``, never with ``==`` or ``in``: those call
    the ``__eq__`` of a metaclass, which is code of the program."""
    tp = type(value)
    if value is None or tp is bool:
        return value
    if tp is int:
        if value.bit_length() > 256:  # type: ignore[attr-defined]
            return _SKIP
        return value
    if tp is float:
        if value != value or value in (float("inf"), float("-inf")):
            return repr(value)
        return value
    if tp is str:
        return _text(value)  # type: ignore[arg-type]
    if depth >= 2:
        return _SKIP
    if tp is list or tp is tuple or tp is set or tp is frozenset:
        out = []
        written = False
        for item in islice(value, MAX_ITEMS):  # type: ignore[call-overload]
            inner = _plain(item, depth + 1)
            written = written or inner is not _SKIP
            out.append(_TYPE_ONLY if inner is _SKIP else inner)
        if out and not written:
            return _SKIP  # nothing in it is of a type that is written
        if len(value) > MAX_ITEMS:  # type: ignore[arg-type]
            out.append(f"...[{len(value)} items]")  # type: ignore[arg-type]
        return out
    if tp is dict:
        pairs: dict[str, Any] = {}
        for key, item in islice(value.items(), MAX_ITEMS):  # type: ignore[attr-defined]
            shown = _plain(key, 2)
            name = _TYPE_ONLY if shown is _SKIP else str(shown)
            if secret_name(key):
                pairs[name] = MASK
                continue
            inner = _plain(item, depth + 1)
            pairs[name] = _TYPE_ONLY if inner is _SKIP else inner
        if len(value) > MAX_ITEMS:  # type: ignore[arg-type]
            pairs["..."] = f"[{len(value)} items]"  # type: ignore[arg-type]
        return pairs
    return _SKIP


_SKIP: Any = object()
_TYPE_ONLY = "<another type>"


def add_value(found: dict[str, Any], value: object, name: object = None) -> None:
    """Add ``value`` to the shape ``found``, when it is of a type that is
    written. ``name`` is what the value is called: the argument, or the
    function that returns it."""
    if secret_name(name):
        found["value"] = MASK
        found["masked"] = "name"
        return
    try:
        shown = _plain(value, 0)
    except RuntimeError:  # a container changed by another thread meanwhile
        return
    if shown is not _SKIP:
        found["value"] = shown
