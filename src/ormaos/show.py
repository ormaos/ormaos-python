"""The overview of one recording, as a JSON document.

Used by ``ormaos show --json`` and by ``ormaos run --json-out``. It is
bounded: counts and groups, never every call. Facts only. It ends with the
addresses for the next question.
"""

import os
from typing import Any

from ormaos._data import mark
from ormaos.recording import (
    FORMAT,
    IO_FIELDS,
    ROOT,
    Process,
    Record,
    Recording,
    recording_numbers,
)
from ormaos.summary import (
    TAKEN,
    display_path,
    swallowed_groups,
    taken_counts,
    taken_groups,
    taken_phrase,
)

VERSION = 1
MAX_GROUPS = 10
MAX_ADDRESSES = 5
MAX_IO_GROUPS = 5


class NotFound(Exception):
    """The recording asked for does not exist."""


def find(ref: str, root: str = ROOT) -> str:
    """The directory of a recording: ``last``, ``r3`` or ``3``."""
    numbers = recording_numbers(root)
    if not numbers:
        raise NotFound(f"no recordings in {root}; make one with `ormaos run -- <cmd>`")
    if ref == "last":
        return os.path.join(root, f"r{numbers[-1]}")
    text = ref.removeprefix("r")
    if not text.isdigit() or int(text) not in numbers:
        known = (
            f"r{numbers[0]}..r{numbers[-1]}" if len(numbers) > 1 else f"r{numbers[0]}"
        )
        raise NotFound(f"no recording {ref!r} in {root} (there: {known})")
    return os.path.join(root, f"r{int(text)}")


def _seconds(nanoseconds: Any) -> float | None:
    if isinstance(nanoseconds, int):
        return round(nanoseconds / 1e9, 6)
    return None


def _where(place: dict[str, Any], cwd: str) -> dict[str, Any]:
    out = {
        "file": display_path(str(place.get("file", "?")), cwd),
        "line": place.get("line"),
        "fn": place.get("fn"),
    }
    if "user" in place:
        out["user_code"] = place["user"]
    return out


def _process(proc: Process) -> dict[str, Any]:
    header = proc.header
    end = proc.end or {}
    return {
        "process": proc.index,
        "parent_process": proc.parent,
        "pid": header.get("pid"),
        "ppid": header.get("ppid"),
        "forked": header.get("forked"),
        "started_by": header.get("started_by"),
        "started": header.get("started"),
        "capabilities": header.get("capabilities"),
        "python": header.get("python"),
        "executable": header.get("executable"),
        "argv": header.get("argv"),
        "complete": proc.end is not None,
        "ended": None
        if proc.end is not None
        else {**(proc.ending or {"signal": None, "by": None}), "lost": proc.lost},
        "ended_text": None if proc.end is not None else proc.ending_text,
        "written_until_s": _seconds(proc.written_until),
        "duration_s": _seconds(end.get("dur")),
        "cpu_user_s": end.get("cpu_user"),
        "cpu_system_s": end.get("cpu_system"),
        "max_rss_kb": end.get("max_rss_kb"),
        "threads": end.get("threads") or len(proc.call_threads),
        "tasks": len(proc.call_tasks),
        "calls": proc.n_calls,
        "exceptions": len(proc.exceptions),
    }


def taken_entry(group: list[Record], cwd: str, addresses: int) -> dict[str, Any]:
    """One origin of exceptions that the interpreter took without a handler."""
    first = group[0]
    return {
        "type": first.get("type"),
        "how": first.get("how"),
        "ended": taken_phrase(first.get("how")),
        "count": len(group),
        "raised_at": _where(first.get("origin", {}), cwd),
        "addresses": [exc["addr"] for exc in group[:addresses]],
    }


def _swallowed(group: list[Record], cwd: str) -> dict[str, Any]:
    first = group[0]
    origins: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for exc in group:
        origin = exc.get("origin", {})
        key = (origin.get("file"), origin.get("line"), origin.get("fn"))
        if key not in origins:
            origins[key] = {**_where(origin, cwd), "count": 0}
        origins[key]["count"] += 1
    return {
        "type": first.get("type"),
        "count": len(group),
        "handled_at": _where(first.get("handled", {}), cwd),
        "raised_at": list(origins.values())[:MAX_GROUPS],
        "addresses": [exc["addr"] for exc in group[:MAX_ADDRESSES]],
    }


def io_entry(event: Record, cwd: str) -> dict[str, Any]:
    """One I/O event, or the first of a group, as the documents show it."""
    entry: dict[str, Any] = {"io_kind": event.get("kind"), "op": event.get("op")}
    for name in IO_FIELDS:
        if name in event:
            entry[name] = event[name]
    if entry["io_kind"] in ("file", "sqlite") and isinstance(entry.get("target"), str):
        entry["target"] = display_path(entry["target"], cwd)
    if event.get("query"):
        entry["query_string"] = "not recorded"
    entry["at"] = _where(event, cwd)
    return entry


def _io_groups(recording: Recording, cwd: str) -> tuple[list[dict[str, Any]], int]:
    """The I/O that was repeated, by what was done and by the line of user
    code that caused it: the largest groups first. And how many more."""
    groups = [
        group
        for proc in recording.processes
        for group in proc.io_groups.values()
        if group[0] > 1
    ]
    groups.sort(key=lambda group: -group[0])
    shown = [
        {**io_entry(group[1], cwd), "count": group[0], "first": group[2]}
        for group in groups[:MAX_IO_GROUPS]
    ]
    return shown, max(0, len(groups) - MAX_IO_GROUPS)


def code_version(recording: Recording) -> dict[str, Any]:
    """The git commit the recording ran, and whether there were uncommitted
    changes, as the parent read them before the program started."""
    git = recording.header.get("git")
    if not isinstance(git, dict):
        return {
            "commit": None,
            "dirty": None,
            "changed_files": None,
            "changes": None,
            "not_read": "the recording was made by a version of ormaos that did "
            "not read the git commit",
        }
    return {
        "commit": git.get("commit") if isinstance(git.get("commit"), str) else None,
        "dirty": git.get("dirty") if isinstance(git.get("dirty"), bool) else None,
        "changed_files": git.get("changed_files"),
        "changes": git.get("changes") if isinstance(git.get("changes"), str) else None,
        "not_read": git.get("not_read"),
    }


def _code_notes(code: dict[str, Any]) -> list[dict[str, Any]]:
    if not code["not_read"]:
        return []
    what = (
        "whether the code had uncommitted changes"
        if code["commit"]
        else "the git commit of the code"
    )
    return [{"what": what, "reason": code["not_read"], "about": "code"}]


def values_recorded(recording: Recording) -> dict[str, Any]:
    """Whether the recording was made with values, and with what limits: as
    its headers say."""
    for proc in recording.processes:
        said = proc.header.get("values")
        if isinstance(said, dict) and said.get("recorded"):
            return dict(said)
    return {"recorded": recording.values or recording.header.get("values") is True}


def _nonfinite(recording: Recording, cwd: str) -> list[dict[str, Any]]:
    """The first calls that received or returned an array or a tensor with
    NaN or inf."""
    found = [entry for proc in recording.processes for entry in proc.nonfinite]
    return [
        {"address": entry.get("addr"), **_where(entry, cwd), "args": entry["values"]}
        for entry in found[:MAX_ADDRESSES]
        if entry.get("addr")
    ]


def document(recording: Recording, cwd: str = "", full: bool = False) -> dict[str, Any]:
    header = recording.header
    end = recording.end or {}
    exceptions = recording.exceptions
    first_call = recording.first_call
    groups = swallowed_groups(exceptions)
    uncaught = [exc for exc in exceptions if exc.get("end") == "uncaught"]

    always: list[Record] = []
    for proc in recording.processes:
        for note in proc.header.get("not_collected", []):
            if note not in always:
                always.append(note)
    code = code_version(recording)
    not_collected = [
        {"what": n.get("what"), "reason": n.get("reason")}
        for n in recording.not_collected
    ]
    not_collected += _code_notes(code)
    not_collected += [
        {"what": n.get("what"), "reason": n.get("reason"), "always": True}
        for n in always
    ]

    following = [group[0]["addr"] for group in groups[:MAX_ADDRESSES]]
    following += [exc["addr"] for exc in uncaught[:MAX_ADDRESSES]]
    commands = [f"ormaos exceptions {addr}" for addr in following]
    if first_call:
        following.append(first_call)
        commands.append(f"ormaos tree {first_call}")
    io_by_kind = recording.io_counts
    if io_by_kind:
        following.append(recording.name)
        commands.append(f"ormaos io {recording.name}")

    io_groups, io_groups_not_shown = _io_groups(recording, cwd)
    if io_groups:
        following.append(io_groups[0]["first"])
        commands.append(f"ormaos io {io_groups[0]['first']}")
    logs_by_level = recording.log_counts
    if logs_by_level:
        commands.append(f"ormaos logs {recording.name}")
    nonfinite = _nonfinite(recording, cwd)
    if nonfinite:
        following.append(nonfinite[0]["address"])
        commands.append(f"ormaos tree {nonfinite[0]['address']}")
    doc = {
        "kind": "show",
        "version": VERSION,
        "format": FORMAT,
        "recording": recording.name,
        "path": display_path(recording.path, cwd),
        "complete": recording.complete,
        "incomplete": recording.incomplete_reasons,
        "context": {
            "mode": header.get("mode", "run"),
            "command": header.get("command"),
            "cwd": header.get("cwd"),
            "env_names": header.get("env_names"),
            "platform": header.get("platform"),
            "started": header.get("started"),
            "git": code,
            "only": header.get("only"),
            "values": values_recorded(recording),
            "exit_code": end.get("exit_code"),
            "signal": end.get("signal"),
            "duration_s": _seconds(end.get("dur")),
            "cpu_user_s": end.get("cpu_user"),
            "cpu_system_s": end.get("cpu_system"),
            "max_rss_kb": end.get("max_rss_kb"),
            "processes": [_process(proc) for proc in recording.processes],
        },
        "counts": {
            "processes": len(recording.processes),
            "calls": recording.n_calls,
            "exceptions": len(exceptions),
            "swallowed": sum(1 for exc in exceptions if exc.get("swallowed")),
            "uncaught": len(uncaught),
            "taken_by_interpreter": sum(
                1 for exc in exceptions if exc.get("end") == TAKEN
            ),
            "io": sum(io_by_kind.values()),
            "logs": sum(logs_by_level.values()),
            "logs_dropped": recording.log_dropped,
            "dataframes": recording.data_count("dataframes"),
            "tensors": recording.data_count("tensors"),
            "tensors_nonfinite": recording.data_count("tensors_nonfinite"),
        },
        "taken_by_interpreter": {
            "counts": taken_counts(exceptions),
            "groups": [
                taken_entry(group, cwd, MAX_ADDRESSES)
                for group in taken_groups(exceptions)[:MAX_GROUPS]
            ],
        },
        "io": io_by_kind,
        "io_repeated": io_groups,
        "io_repeated_not_shown": io_groups_not_shown,
        "logs": logs_by_level,
        "tensors_nonfinite": nonfinite,
        "swallowed": [_swallowed(group, cwd) for group in groups[:MAX_GROUPS]],
        "swallowed_groups_not_shown": max(0, len(groups) - MAX_GROUPS),
        "uncaught": [
            {
                "type": exc.get("type"),
                "raised_at": _where(exc.get("origin", {}), cwd),
                "address": exc["addr"],
            }
            for exc in uncaught[:MAX_GROUPS]
        ],
        "not_collected": not_collected,
        "next": following,
        "next_commands": commands,
    }
    if full:
        # The first line of every file of the recording, as it was written.
        doc["full"] = True
        doc["headers"] = {
            "run": recording.raw,
            "processes": [proc.raw for proc in recording.processes],
        }
    return mark(doc)
