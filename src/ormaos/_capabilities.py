"""The capabilities a recording can have, and the choice of some of them.

``ormaos run --only calls,io`` and ``ormaos.record(only=...)`` record only
the capabilities named. ``context`` is always recorded. The choice reaches
the Python processes of the recording in the environment variable
``ORMAOS_CAPABILITIES``.

``values`` is not one of these names: recording values is asked for apart,
with ``ormaos run --values`` or ``ormaos.record(values=True)``, and is never
on otherwise (``ORMAOS_VALUES`` carries it to the processes).
"""

from collections.abc import Iterable, Sequence

NAMES = (
    "context",
    "calls",
    "exceptions",
    "path",
    "io",
    "logs",
    "dataframes",
    "tensors",
)
ENV = "ORMAOS_CAPABILITIES"
VALUES_ENV = "ORMAOS_VALUES"
# What is described at a call: without the calls there is no place for it.
NEED_CALLS = {
    "path": "the lines are kept with the call that ran them",
    "dataframes": "a DataFrame is described at the call that receives or returns it",
    "tensors": "an array or a tensor is described at the call that receives or "
    "returns it",
}


def split(only: str | Iterable[str]) -> tuple[list[str], list[str]]:
    """The names asked for: the ones that are capabilities, in the usual
    order, and the ones that are not."""
    words = only.split(",") if isinstance(only, str) else list(only)
    asked = [str(word).strip() for word in words if str(word).strip()]
    known = [name for name in NAMES if name in asked]
    unknown = [word for word in dict.fromkeys(asked) if word not in NAMES]
    return known, unknown


def choose(only: str | Iterable[str], path: Sequence[str], io: bool) -> list[str]:
    """The capabilities to record, for a choice written by a person. Raises
    ``ValueError`` with a message that says what to write instead."""
    known, unknown = split(only)
    names = ", ".join(NAMES)
    if "values" in unknown:
        raise ValueError(
            "`values` is not chosen with --only: values are recorded only when "
            "asked for with --values (values=True)"
        )
    if unknown:
        raise ValueError(
            f"unknown capability {', '.join(repr(word) for word in unknown)}: "
            f"the capabilities are {names}"
        )
    if not known:
        raise ValueError(f"no capability given: the capabilities are {names}")
    for name, why in NEED_CALLS.items():
        if name in known and "calls" not in known:
            raise ValueError(f"`{name}` needs `calls`: {why}")
    if "path" in known and not path:
        raise ValueError("`path` needs a scope: give one with --path (path=...)")
    if path and "path" not in known:
        raise ValueError(
            "a path scope was given and `path` is not among the capabilities asked for"
        )
    if "io" in known and not io:
        raise ValueError("`io` was asked for and turned off (--no-io, io=False)")
    if "context" not in known:
        known.insert(0, "context")  # always recorded
    return known
