"""Turn the JSON document of a verb into a few lines of text.

Facts only, short, and the last line is always ``next:`` with the commands
for the next question. Every string that comes from the recorded program goes
through ``data``: one plain word as it is, anything else quoted on one line.
"""

import json
import re
import time
from typing import Any

from ormaos._data import data, quote

MAX_ARGS = 90

type Doc = dict[str, Any]


def shape_text(shape: Any) -> str:
    """``str[14]``, ``list[40 parse.Order]``, ``dict[3]``, ``int``."""
    if not isinstance(shape, dict):
        return "?"
    name = data(shape.get("type", "?"))
    if "rows" in shape or "dtype" in shape:
        # A DataFrame or Series, an array or a tensor: `DataFrame[30x4]`,
        # `Series[30 float64]`, `ndarray[3x4 float64]`, `Tensor[2x3 float32 cpu]`.
        short = data(str(shape.get("type", "?")).rpartition(".")[2])
        if "cols" in shape:
            return f"{short}[{shape['rows']}x{shape['cols']}]"
        if "rows" in shape:
            return f"{short}[{shape['rows']} {data(shape.get('dtype'))}]"
        inner = f"{_dims(shape)} {data(shape.get('dtype'))}"
        if shape.get("device"):
            inner += f" {data(shape['device'])}"
        return f"{short}[{inner}]"
    if "len" not in shape:
        return name + _value_text(shape)
    inner = str(shape["len"])
    kinds = shape.get("items")
    if isinstance(kinds, dict) and len(kinds) == 1:
        inner += f" {data(next(iter(kinds)))}"
        if shape.get("sampled"):
            inner += f" in the first {shape['sampled']}"
    return f"{name}[{inner}]" + _value_text(shape)


MAX_VALUE = 60
MAX_COLUMNS = 8


def _value_text(shape: Any) -> str:
    """`="ana"`: the value, in a recording made with values. Text of the
    program: always between quotes, on one line."""
    if not isinstance(shape, dict) or "value" not in shape:
        return ""
    value = shape["value"]
    if value is None:
        return ""  # the type says it
    if isinstance(value, bool | int | float):
        return f"={value}"
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return "=" + quote(text, MAX_VALUE)


def _dims(shape: Any) -> str:
    dims = shape.get("shape")
    if not isinstance(dims, list) or not dims:
        return "scalar"
    return "x".join(str(n) for n in dims)


_SKIPPED = {
    "size": "over the size limit",
    "time": "the time limit for counting was reached",
    "device": "not on the CPU",
    "tracing": "torch.jit was tracing",
}


def data_text(shape: Any, columns: int = MAX_COLUMNS) -> str:
    """What is recorded of a DataFrame or Series, an array or a tensor, in
    words; empty for any other shape."""
    if not isinstance(shape, dict):
        return ""
    if "cols" in shape:
        parts = []
        listed = shape.get("columns") or []
        for column in listed[:columns]:
            label = (
                data(column["name"])
                if "name" in column
                else f"(a label of type {data(column.get('label_type'))})"
            )
            part = f"{label} {data(column.get('dtype'))}"
            if "nulls" in column:
                part += f" {column['nulls']} null"
            parts.append(part)
        more = shape["cols"] - min(len(listed), columns)
        if more > 0:
            parts.append(f"... {_plural(more, 'more column')}")
        text = f"{_plural(shape['rows'], 'row')} x {_plural(shape['cols'], 'column')}"
        if parts:
            text += ": " + ", ".join(parts)
        if shape.get("nulls_skipped"):
            text += f" (nulls not counted: {_SKIPPED.get(shape['nulls_skipped'], '?')})"
        return text
    if "rows" in shape:
        text = f"{_plural(shape['rows'], 'row')}, {data(shape.get('dtype'))}"
        if "name" in shape:
            text += f", named {data(shape['name'])}"
        if "nulls" in shape:
            text += f", {shape['nulls']} null"
        if shape.get("nulls_skipped"):
            text += f" (nulls not counted: {_SKIPPED.get(shape['nulls_skipped'], '?')})"
        return text
    if "dtype" in shape:
        text = f"shape {_dims(shape)}, {data(shape.get('dtype'))}"
        if shape.get("device"):
            text += f", {data(shape['device'])}"
        health = shape.get("health")
        if isinstance(health, dict):
            text += f", nan {health.get('nan')}, inf {health.get('inf')}"
            if health.get("min") is not None:
                text += f", min {_number(health['min'])}, max {_number(health['max'])}"
        elif shape.get("health_skipped"):
            reason = _SKIPPED.get(shape["health_skipped"], "?")
            text += f", health not computed ({reason})"
        return text
    return ""


def _number(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def _node_data(node: Doc) -> list[str]:
    """The lines below a call for each DataFrame, array or tensor it
    received or returned."""
    lines = []
    indent = "  " * node["depth"] + "      "
    named = [(data(key), value) for key, value in node.get("args", {}).items()]
    if node.get("out") == "returned":
        named.append(("returned", node.get("ret")))
    for name, value in named:
        text = data_text(value)
        if text:
            lines.append(f"{indent}{name}: {text}")
    return lines


def duration_text(seconds: Any) -> str:
    if not isinstance(seconds, int | float):
        return ""
    if seconds >= 1:
        return f"{seconds:.2f}s"
    if seconds >= 0.001:
        return f"{seconds * 1e3:.1f}ms"
    return f"{seconds * 1e6:.0f}us"


def _place(where: Any) -> str:
    if not isinstance(where, dict):
        return "?"
    return f"{data(where.get('file', '?'))}:{where.get('line', '?')}"


def _fn(where: Any) -> str:
    return data(where.get("fn")) if isinstance(where, dict) else "?"


def _next(doc: Doc) -> str:
    commands = doc.get("next_commands") or []
    return "next: " + (" | ".join(commands) if commands else "(nothing)")


def _signature(node: Doc) -> str:
    # Cut between arguments, never inside one: a quoted name stays whole.
    parts: list[str] = []
    used = 0
    for key, value in node.get("args", {}).items():
        part = f"{data(key)}: {shape_text(value)}"
        if parts and used + len(part) > MAX_ARGS:
            parts.append("...")
            break
        parts.append(part)
        used += len(part) + 2
    args = ", ".join(parts)
    out = node.get("out")
    if out == "returned":
        tail = f" -> {shape_text(node.get('ret'))}"
    elif out:
        tail = f" -> {out}"
    else:
        tail = ""
    return f"{data(node.get('fn'))}({args}){tail}"


def _who(entry: Doc) -> str:
    """`process 2, thread 3, task 1`: only what is not the first of its kind."""
    parts = []
    if isinstance(entry.get("process"), int) and entry["process"] > 1:
        parts.append(f"process {entry['process']}")
    if isinstance(entry.get("thread"), int) and entry["thread"] > 1:
        parts.append(f"thread {entry['thread']}")
    if entry.get("task") is not None:
        parts.append(f"task {entry['task']}")
    return ", ".join(parts)


def _node_line(node: Doc) -> str:
    parts = [
        f"{'  ' * node['depth']}{node['address']} {_signature(node)}",
        _place(node),
    ]
    took = duration_text(node.get("duration_s"))
    if took:
        parts.append(took)
    if node.get("io"):
        parts.append(f"io {node['io']}")
    if node.get("logs"):
        parts.append(f"logs {node['logs']}")
    where = _who(node)
    if where:
        parts.append(where)
    for group in node.get("handled_here", []):
        parts.append(
            f"[{group['status']} {group['count']}x {data(group['type'])}: "
            f"{group['address']}]"
        )
    if node["calls_below"] and node["depth"] >= 0:
        parts.append(f"calls below: {node['calls_below']}")
    return "  ".join(parts)


def _tree(doc: Doc) -> list[str]:
    lines = []
    if doc.get("ancestors"):
        chain = " > ".join(f"{a['address']} {_fn(a)}" for a in doc["ancestors"])
        lines.append(f"inside: {chain}")
    chosen = doc.get("filter")
    if chosen:
        asked = []
        if chosen.get("file_glob") is not None:
            asked.append(f"--file {data(chosen['file_glob'])}")
        if chosen.get("function") is not None:
            asked.append(f"--function {data(chosen['function'])}")
        where = doc.get("root") or doc["recording"]
        head = (
            f"{where}: {doc['matched']} of the {_plural(doc['looked_at'], 'call')} "
            f"{'matches' if doc['matched'] == 1 else 'match'} {' and '.join(asked)}"
        )
        if doc["matched"]:
            names = ", ".join(f"{n} {data(fn)}" for fn, n in doc["by_fn"].items())
            head += f" ({names}; {doc['raised']} raised)"
        lines.append(head)
    elif not doc["nodes"]:
        lines.append(f"{doc['recording']}: no calls recorded")
    if doc.get("note"):
        lines.append(f"  ({doc['note']})")
    for node in doc["nodes"]:
        lines.append(_node_line(node))
        lines.extend(_node_data(node))
    if doc.get("matches_not_shown"):
        lines.append(
            f"... {doc['matches_not_shown']} more: "
            f"--offset {doc['offset'] + len(doc['nodes'])}"
        )
    for rest in doc.get("not_shown", []):
        names = ", ".join(f"{n} {data(fn)}" for fn, n in rest["by_fn"].items())
        raised = f"; {rest['raised']} raised" if rest["raised"] else ""
        where = rest["parent"] or doc["recording"]
        lines.append(
            f"... {rest['not_shown']} of the {rest['total']} calls directly below "
            f"{where} are not shown ({names}{raised}): --offset {rest['offset']}"
        )
    return lines


def _exception_line(entry: Doc) -> str:
    line = (
        f"{entry['address']} {entry['status']} {data(entry['type'])}"
        f"  raised at {_place(entry['raised_at'])}"
    )
    handled = entry.get("handled_at")
    if handled:
        line += f"  handled at {_place(handled)} in {_fn(handled)}"
    where = _who(entry)
    if where:
        line += f"  {where}"
    return line


def _exceptions(doc: Doc) -> list[str]:
    where = doc["address"]
    if doc.get("scope"):
        where += f" {_fn(doc['scope'])} and the calls below it"
    taken = doc.get("taken_by_interpreter", {})
    head = (
        f"{where}: {_plural(doc['total'], 'exception')} "
        f"({doc['swallowed']} swallowed, {doc['uncaught']} uncaught"
        + "".join(f", {text}" for text in taken.get("counts", []))
        + ")"
    )
    lines = [head]
    if doc.get("note"):
        lines.append(f"  ({doc['note']})")
    lines.extend(_exception_line(entry) for entry in doc["exceptions"])
    # One line per origin for what the interpreter took without a handler.
    for group in taken.get("groups", []):
        raised = group["raised_at"]
        lines.append(
            f"{group['count']}x {data(group['type'])} {group['ended']}, at "
            f"{_place(raised)} in {_fn(raised)}  [{group['addresses'][0]}]"
        )
    if doc["not_shown"]:
        lines.append(
            f"... {doc['not_shown']} more: --offset {doc['offset'] + doc['limit']}"
        )
    return lines


def _exception(doc: Doc) -> list[str]:
    lines = [f"{doc['address']} {data(doc['type'])}: {doc['status']}"]
    raised = doc["raised_at"]
    line = f"  raised at   {_place(raised)} in {_fn(raised)}"
    if doc.get("raised_in"):
        line += f"  [{doc['raised_in']}]"
    if raised.get("user_code") is False:
        seen = doc["seen_at"]
        line += f"  (not your code; first seen at {_place(seen)} in {_fn(seen)})"
    lines.append(line)
    if doc["left_calls"]:
        chain = ", ".join(f"{_fn(c)} [{c['address']}]" for c in doc["left_calls"])
        lines.append(f"  left calls   {chain}")
    handled = doc.get("handled_at")
    if handled:
        line = f"  handled at  {_place(handled)} in {_fn(handled)}"
        if doc.get("handled_in"):
            line += f"  [{doc['handled_in']}]"
        if doc["status"] == "swallowed":
            line += "  and not raised again"
        lines.append(line)
    else:
        lines.append("  handled at  nowhere seen")
    if "replaced_by" in doc:
        lines.append(f"  replaced by {doc['replaced_by']}")
    if "during" in doc:
        lines.append(f"  raised while handling {doc['during']}")
    if "message_value" in doc:
        value = doc["message_value"]
        text = value if isinstance(value, str) else json.dumps(value)
        lines.append(
            f"  message     {quote(text)}  (recorded with --values: cut at a size "
            "limit, likely secrets written as ***)"
        )
    else:
        args = doc.get("args")
        bare = {k: v for k, v in args.items() if k != "value"} if args else args
        lines.append(f"  message     not recorded; args: {shape_text(bare)}")
    logged = doc.get("logs_in_handler")
    if logged:
        lines.append(
            f"  logs        {_plural(logged['count'], 'logging record')} in the "
            f"call that handled it and below ({logged['dropped']} dropped by the "
            f"level)  [{logged['first']}]"
        )
    same = doc["same_type_and_handler"]
    if same["count"] > 1:
        lines.append(
            f"  same type, same handler: {same['count']} in all: "
            + " ".join(same["addresses"])
            + (" ..." if same["count"] > len(same["addresses"]) else "")
        )
    return lines


def _paths(doc: Doc) -> list[str]:
    lines = [
        f"{doc['recording']}: lines recorded in {_plural(doc['total'], 'function')}"
    ]
    for entry in doc["functions"]:
        lines.append(
            f"  {_fn(entry)} {_place(entry)}: {_plural(entry['calls'], 'call')}, "
            f"{entry['steps']} steps  [{' '.join(entry['addresses'])}]"
        )
    if doc["not_shown"]:
        lines.append(
            f"... {doc['not_shown']} more: --offset {doc['offset'] + doc['limit']}"
        )
    return lines


def _path(doc: Doc) -> list[str]:
    call = doc["call"]
    first = doc["offset"] + 1
    last = doc["offset"] + len(doc["steps"])
    head = (
        f"{call['address']} {_fn(call)} {_place(call)}: {doc['total']} steps, "
        f"showing {first}-{last}"
    )
    lines = [head]
    source = doc.get("source")
    if source and source["changed_after_recording"]:
        lines.append(
            f"  ({data(source['file'])} changed after the recording: "
            "the text is of now)"
        )
    width = len(str(last))
    for step in doc["steps"]:
        number = str(step["step"]).rjust(width)
        if "line" in step:
            # The line of source, after a `|`: text of the program, kept on
            # one line.
            text = _source_text(step.get("text", ""))
            lines.append(f"  {number}  {step['line']:>4} | {text}".rstrip())
        elif "call" in step:
            lines.append(
                f"  {number}        call {_fn(step)} [{step['call']}] {step['out']}"
            )
        else:
            lines.append(
                f"  {number}        exception {data(step['type'])} "
                f"[{step['exception']}] "
                f"enters a handler here ({step['status']})"
            )
    if doc["not_shown_after"]:
        lines.append(f"... {doc['not_shown_after']} more steps: --offset {last}")
    if doc["cut_by_limit_when_recording"]:
        lines.append("  (the recording stopped keeping lines: limit reached)")
    return lines


def _source_text(text: Any) -> str:
    """A line of a source file: as it is, with what is not printable escaped."""
    line = str(text).replace("\t", "    ")
    if line.isprintable():
        return line
    return "".join(ch if ch.isprintable() else f"\\x{ord(ch):02x}" for ch in line)


def size_text(size: Any) -> str:
    if not isinstance(size, int):
        return "?"
    if size >= 1_000_000:
        return f"{size / 1e6:.1f} MB"
    if size >= 1_000:
        return f"{size / 1e3:.1f} kB"
    return f"{size} bytes"


def _command(parts: Any) -> str:
    return " ".join(data(part) for part in parts or [])


def code_text(code: Any) -> str:
    """`git commit 75c191a, no uncommitted changes`."""
    if not isinstance(code, dict) or not code.get("commit"):
        reason = code.get("not_read") if isinstance(code, dict) else None
        return f"git commit not read ({reason or 'no reason kept'})"
    text = f"git commit {str(code['commit'])[:10]}"
    if code.get("dirty") is None:
        return text + "; uncommitted changes not checked"
    if not code["dirty"]:
        return text + ", no uncommitted changes"
    files = code.get("changed_files")
    where = f" in {_plural(files, 'file')}" if isinstance(files, int) else ""
    return text + f" with uncommitted changes{where}"


def _plural(count: int, word: str, many: str = "") -> str:
    return f"{count} {word}" if count == 1 else f"{count} {many or word + 's'}"


def _show(doc: Doc) -> list[str]:
    context = doc["context"]
    counts = doc["counts"]
    head = doc["recording"]
    if not doc.get("complete", True):
        head += " (incomplete)"
    code = context.get("exit_code")
    if context.get("mode") == "record" and code is None:
        if context.get("duration_s") is not None:
            head += " record() block"
        else:
            head += " record() block, not ended"
    else:
        head += " no exit code" if code is None else f" exit {code}"
    if context.get("signal"):
        head += f" (signal {context['signal']})"
    if context.get("duration_s") is not None:
        head += f" in {context['duration_s']:.2f}s"
    if counts["processes"]:
        head += (
            f": {_plural(counts['processes'], 'Python process', 'Python processes')}, "
            f"{_plural(counts['calls'], 'call')}, "
            f"{_plural(counts['exceptions'], 'exception')} "
            f"({counts['swallowed']} swallowed, {counts['uncaught']} uncaught"
            + "".join(
                f", {text}"
                for text in doc.get("taken_by_interpreter", {}).get("counts", [])
            )
            + ")"
        )
    else:
        head += ": no Python process recorded"
    lines = [head]
    if doc.get("incomplete"):
        lines.append(
            "incomplete: "
            + "; ".join(doc["incomplete"])
            + ": shown as far as it was written"
        )
    full = bool(doc.get("full"))
    if full:
        lines.extend(_header_lines(doc))
    command = context.get("command")
    if command:
        lines.append("command: " + _command(command))
    if "git" in context:
        lines.append("code: " + code_text(context["git"]))
    if context.get("only"):
        lines.append("recorded only: " + ", ".join(str(n) for n in context["only"]))
    processes = context.get("processes") or []
    if full:
        lines.extend(_process_lines(processes))
    elif len(processes) > 1:
        for proc in processes:
            parent = proc.get("parent_process")
            how = "forked from" if proc.get("forked") else "started by"
            if parent:
                origin = f"{how} process {parent}"
            elif proc["process"] == 1:
                origin = "the first"
            else:
                origin = "started by a process that is not in the recording"
            if proc.get("complete"):
                end = ""
            else:
                written = (
                    "events not written"
                    if (proc.get("ended") or {}).get("lost")
                    else "nothing left to write"
                )
                end = f", {proc.get('ended_text')}, {written}"
            lines.append(
                f"process {proc['process']}: {origin}, "
                f"{_plural(proc['calls'], 'call')}, "
                f"{_plural(proc['exceptions'], 'exception')}{end}"
            )
    for group in doc["swallowed"]:
        raised = group["raised_at"]
        where = _place(raised[0]) if raised else "?"
        if len(raised) > 1:
            where += f" and {_plural(len(raised) - 1, 'other line')}"
        lines.append(
            f"swallowed {group['count']}x {data(group['type'])} at "
            f"{_place(group['handled_at'])} in {_fn(group['handled_at'])}, "
            f"raised at {where}  [{group['addresses'][0]}]"
        )
    if doc["swallowed_groups_not_shown"]:
        lines.append(
            f"... {doc['swallowed_groups_not_shown']} more groups of swallowed"
        )
    for exc in doc["uncaught"]:
        lines.append(
            f"uncaught {data(exc['type'])} raised at {_place(exc['raised_at'])}  "
            f"[{exc['address']}]"
        )
    if doc.get("io"):
        lines.append(f"io: {_plural(counts['io'], 'event')} ({_kinds(doc['io'])})")
    # What was repeated, by the line of user code that caused it.
    for group in doc.get("io_repeated", []):
        lines.append(
            f"io: {group['count']}x {io_label(group)} from {_place(group['at'])}"
            f"  [{group['first']}]"
        )
    if doc.get("io_repeated_not_shown"):
        lines.append(
            f"... {doc['io_repeated_not_shown']} more lines of code repeated io: "
            f"ormaos io {doc['recording']}"
        )
    if doc.get("logs"):
        levels = ", ".join(f"{data(k)} {n}" for k, n in doc["logs"].items())
        lines.append(
            f"logs: {_plural(counts['logs'], 'logging record')} ({levels}), "
            f"{counts.get('logs_dropped', 0)} dropped by the level"
        )
    if counts.get("dataframes"):
        lines.append(
            f"dataframes: a DataFrame or Series was an argument or a result "
            f"{_times(counts['dataframes'])} (rows, columns, dtypes and nulls: "
            "ormaos tree)"
        )
    if counts.get("tensors"):
        line = (
            f"tensors: an array or a tensor was an argument or a result "
            f"{_times(counts['tensors'])}, {counts.get('tensors_nonfinite', 0)} "
            "with NaN or inf"
        )
        for entry in (doc.get("tensors_nonfinite") or [])[:1]:
            names = ", ".join(data(name) for name in entry["args"])
            line += (
                f": {names} of {_fn(entry)} at {_place(entry)}  [{entry['address']}]"
            )
        lines.append(line)
    values = context.get("values") or {}
    if values.get("recorded"):
        limit = values.get("max_chars")
        cut = f"cut at {limit} characters, " if limit else ""
        lines.append(
            f"values: recorded in this recording ({cut}likely secrets written "
            "as ***): it holds data of the program"
        )
    # What was not read of the code version is in the `code:` line.
    specific = [
        note
        for note in doc["not_collected"]
        if not note.get("always") and note.get("about") != "code"
    ]
    for note in specific if full else specific[:5]:
        lines.append(f"not collected: {note['what']}: {note['reason']}")
    always = [note for note in doc["not_collected"] if note.get("always")]
    if full:
        for note in always:
            lines.append(f"never recorded: {note['what']}: {note['reason']}")
    else:
        first = "values"
        if values.get("recorded") and always:
            first = str(always[0]["what"])
        lines.append(
            f"never recorded: {first}, and {max(0, len(always) - 1)} more kinds of "
            "things (`ormaos show --full` lists them with the reason)"
        )
    return lines


def _times(count: int) -> str:
    return "once" if count == 1 else f"{count} times"


def _header_lines(doc: Doc) -> list[str]:
    """`show --full`: the header of the recording."""
    context = doc["context"]
    started = context.get("started")
    when = "?"
    if isinstance(started, int | float):
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started))
    run = (doc.get("headers") or {}).get("run") or {}
    core: Doc = {}
    if isinstance(run.get("core"), dict):
        core = run["core"]
    lines = [
        f"header: format {doc.get('format')}, ormaos {core.get('ormaos', '?')}, "
        f"mode {context.get('mode')}, started {when}, "
        f"platform {context.get('platform')}, in {doc.get('path')}"
    ]
    if context.get("cwd"):
        lines.append("working directory: " + data(context["cwd"]))
    names = context.get("env_names")
    if isinstance(names, list):
        lines.append(
            f"environment: {_plural(len(names), 'variable')}, names only: "
            + " ".join(data(name) for name in names)
        )
    usage = []
    for key, label in (("cpu_user_s", "cpu user"), ("cpu_system_s", "cpu system")):
        if isinstance(context.get(key), int | float):
            usage.append(f"{label} {context[key]:.2f}s")
    if isinstance(context.get("max_rss_kb"), int):
        usage.append(f"largest memory of a process {context['max_rss_kb']} kB")
    if usage:
        lines.append("the command and what it started: " + ", ".join(usage))
    return lines


def _process_lines(processes: list[Doc]) -> list[str]:
    """`show --full`: every Python process, with all its header says."""
    lines = []
    for proc in processes:
        parent = proc.get("parent_process")
        how = "forked from" if proc.get("forked") else "started by"
        origin = f"{how} process {parent}" if parent else "no recorded parent"
        parts = [
            f"process {proc['process']}: pid {proc.get('pid')}, "
            f"parent pid {proc.get('ppid')}, {origin}",
            f"Python {proc.get('python')} at {data(proc.get('executable'))}",
            "recorded: " + ", ".join(str(c) for c in proc.get("capabilities") or []),
            f"{_plural(proc['calls'], 'call')}, "
            f"{_plural(proc['exceptions'], 'exception')}, "
            f"{_plural(proc.get('threads') or 0, 'thread')}, "
            f"{_plural(proc.get('tasks') or 0, 'task')}",
        ]
        took = duration_text(proc.get("duration_s"))
        if took:
            parts.append(f"ran {took}")
        for key, label in (("cpu_user_s", "cpu user"), ("cpu_system_s", "cpu system")):
            if isinstance(proc.get(key), int | float):
                parts.append(f"{label} {proc[key]:.2f}s")
        if isinstance(proc.get("max_rss_kb"), int):
            parts.append(f"largest memory {proc['max_rss_kb']} kB")
        if not proc.get("complete"):
            written = (
                "events not written"
                if (proc.get("ended") or {}).get("lost")
                else "nothing left to write"
            )
            parts.append(f"{proc.get('ended_text')}, {written}")
        lines.append("; ".join(parts))
        argv = proc.get("argv")
        if isinstance(argv, dict) and argv:
            shown = ", ".join(
                f"{data(key)} {data(value)}" for key, value in argv.items()
            )
            lines.append(f"  started as: {shown}")
    return lines


def _cut(text: str, size: int) -> str:
    return text if len(text) <= size else text[: size - 3] + "..."


def io_label(entry: Doc, marked: bool = True) -> str:
    """What one I/O event did, in a few words. For a line of text the names
    of the program go through ``data``; ``marked=False`` gives them as they
    are, for a field of a JSON document that is itself marked."""

    def name(value: Any, size: int = 0) -> str:
        return data(value, size) if marked else _cut(str(value), size or 10**9)

    kind, op = entry.get("io_kind"), entry.get("op")
    if kind == "sqlite":
        if op == "connect":
            return f"sqlite connect {name(entry.get('target'))}"
        return f"sqlite {name(entry.get('sql'), 72)}"
    if kind == "file":
        mode = f" ({entry['mode']})" if entry.get("mode") else ""
        tail = f" -> {entry['out']}" if entry.get("out") else ""
        return f"file {op} {name(entry.get('target'))}{mode}{tail}"
    if kind == "subprocess":
        return f"subprocess {op} {name(entry.get('target'))}"
    if kind == "http":
        port = f":{entry['port']}" if entry.get("port") else ""
        url = f"{entry.get('scheme')}://{entry.get('host')}{port}{entry.get('target')}"
        text = name(url)
        if entry.get("query_string"):
            text += "?(not recorded)"
        if entry.get("status") is not None:
            tail = f" -> {entry['status']}"
        else:
            tail = f" -> {entry['out']}" if entry.get("out") else ""
        return f"http {op} {text}{tail}"
    return f"{kind} {op}"


def _kinds(by_kind: Doc) -> str:
    return ", ".join(f"{kind} {count}" for kind, count in by_kind.items())


def _io(doc: Doc) -> list[str]:
    where = doc["address"]
    if doc.get("scope"):
        where += f" {_fn(doc['scope'])} and the calls below it"
    head = f"{where}: {_plural(doc['total'], 'io event')}"
    if doc["by_kind"]:
        head += f" ({_kinds(doc['by_kind'])})"
    if doc.get("kind_filter"):
        head += f", showing {doc['kind_filter']}"
    lines = [head]
    if doc.get("note"):
        lines.append(f"  ({doc['note']})")
    for group in doc["groups"]:
        at = group["at"]
        lines.append(
            f"  {group['count']}x {io_label(group)}  at {_place(at)} in {_fn(at)}"
            f"  [{group['first']}]"
        )
    if doc["not_shown"]:
        lines.append(
            f"... {doc['not_shown']} more groups: "
            f"--offset {doc['offset'] + doc['limit']}"
        )
    below = doc.get("calls_directly_below")
    if below:
        parts = []
        for entry in below:
            notes = []
            if entry["raised"]:
                notes.append(f"{entry['raised']} raised")
            notes.append(f"{entry['io']} io" if entry["io"] else "no io")
            parts.append(f"{entry['calls']} {_fn(entry)} ({', '.join(notes)})")
        lines.append("calls directly below: " + ", ".join(parts))
    return lines


def _io_event(doc: Doc) -> list[str]:
    lines = [f"{doc['address']} {io_label(doc)}"]
    if doc["count"] > 1:
        lines.append(f"  {doc['count']} times in a row, at the same line")
    at = doc["at"]
    line = f"  caused at   {_place(at)} in {_fn(at)}"
    if doc.get("call"):
        line += f"  [{doc['call']['address']}]"
    lines.append(line)
    if doc.get("inside"):
        chain = " > ".join(f"{c['address']} {_fn(c)}" for c in doc["inside"])
        lines.append(f"  inside      {chain}")
    if doc.get("io_kind") == "sqlite":
        lines.append(f"  database    {data(doc.get('target'))}")
        if doc.get("op") != "connect":
            lines.append("  parameters  not recorded; literals are shown as ?")
    took = duration_text(doc.get("duration_s"))
    if took:
        lines.append(f"  took        {took}")
    return lines


def log_label(entry: Doc) -> str:
    """`INFO app.sync "kept %s"`: what one logging record is."""
    text = f"{data(entry.get('level'))} {data(entry.get('logger'))} "
    if entry.get("template") is not None:
        text += quote(entry["template"], 72)
    else:
        text += (
            f"(message made at run time, not recorded: "
            f"{shape_text(entry.get('message_shape'))})"
        )
    if entry.get("dropped"):
        text += "  dropped by the level"
    return text


def _logs(doc: Doc) -> list[str]:
    where = doc["address"]
    if doc.get("scope"):
        where += f" {_fn(doc['scope'])} and the calls below it"
    head = f"{where}: {_plural(doc['total'], 'logging record')}"
    if doc["by_level"]:
        levels = ", ".join(f"{data(k)} {n}" for k, n in doc["by_level"].items())
        head += f" ({levels}), {doc['dropped']} dropped by the level"
    asked = []
    if doc.get("level_filter"):
        asked.append(f"level {data(doc['level_filter'])}")
    if doc.get("only_dropped"):
        asked.append("dropped")
    if asked:
        head += ", showing only " + ", ".join(asked)
    lines = [head]
    if doc.get("note"):
        lines.append(f"  ({doc['note']})")
    for group in doc["groups"]:
        at = group["at"]
        lines.append(
            f"  {group['count']}x {log_label(group)}  at {_place(at)} in {_fn(at)}"
            f"  [{group['first']}]"
        )
    if doc["not_shown"]:
        lines.append(
            f"... {doc['not_shown']} more groups: "
            f"--offset {doc['offset'] + doc['limit']}"
        )
    return lines


def _log_record(doc: Doc) -> list[str]:
    lines = [f"{doc['address']} {log_label(doc)}"]
    if doc["count"] > 1:
        lines.append(f"  {doc['count']} times in a row, at the same line")
    at = doc["at"]
    line = f"  asked at    {_place(at)} in {_fn(at)}"
    if doc.get("call"):
        line += f"  [{doc['call']['address']}]"
    lines.append(line)
    if doc.get("inside"):
        chain = " > ".join(f"{c['address']} {_fn(c)}" for c in doc["inside"])
        lines.append(f"  inside      {chain}")
    lines.append(
        "  outcome     dropped: the level of the logger did not let it through"
        if doc.get("dropped")
        else "  outcome     made: the level of the logger let it through "
        "(filters and handlers are not recorded)"
    )
    extra = ", with exception information" if doc.get("exc_info") else ""
    lines.append(f"  arguments   {doc.get('arguments', 0)}, not recorded{extra}")
    return lines


def _in_each(count_a: int, count_b: int, a: str, b: str, word: str = "") -> str:
    """``30 in r1, 36 in r2``; a count of zero reads ``none``."""
    if count_a == count_b:
        return f"{count_a}{word} in both"
    one = f"{count_a}{word}" if count_a else "none"
    other = str(count_b) if count_b else "none"
    return f"{one} in {a}, {other} in {b}"


def _diff_line(entry: Doc, a: str, b: str) -> str:
    """``inventory.py:76`` and, when the line moved, the line in the other."""
    line_a, line_b = entry["a"].get("line"), entry["b"].get("line")
    place = f"{data(entry.get('file'))}:{line_a if line_a is not None else line_b}"
    if line_a is not None and line_b is not None and line_a != line_b:
        place += f" (line {line_b} in {b})"
    return place


def _addresses(entry: Doc) -> str:
    firsts = [entry[side]["first"] for side in ("a", "b") if entry[side].get("first")]
    return f"  [{' '.join(firsts)}]"


def _diff_section(doc: Doc, name: str, word: str) -> str:
    section = doc[name]
    if not section["compared"]:
        return f"{name}: not compared ({section['reason']})"
    places = _plural(section["places"], word)
    if not section["differ"]:
        return f"{name}: the same in both ({places})"
    return f"{name}: {section['differ']} of {places} differ"


def _exception_place(entry: Doc, side: str, other: str) -> str:
    raised = f"{data(entry['raised_at'].get('file'))}:{entry[side].get('raised_line')}"
    text = f"raised at {raised}"
    if entry.get("handled_at"):
        handled = data(entry["handled_at"].get("file"))
        text += f", handled at {handled}:{entry[side].get('handled_line')}"
    there = entry[other]
    if there["count"] and (
        there.get("raised_line") != entry[side].get("raised_line")
        or there.get("handled_line") != entry[side].get("handled_line")
    ):
        lines = [str(there.get("raised_line"))]
        if entry.get("handled_at"):
            lines.append(str(there.get("handled_line")))
        text += f" (lines {' and '.join(lines)} in the other)"
    return text


def _diff(doc: Doc) -> list[str]:
    a, b = doc["a"]["recording"], doc["b"]["recording"]
    lines = [f"{a} -> {b}, matched by place in the code and order, not by address"]
    for side in (doc["a"], doc["b"]):
        code = side.get("exit_code")
        lines.append(
            f"  {side['recording']}: "
            + ("no exit code" if code is None else f"exit {code}")
            + f", {_plural(side['calls'], 'call')}, "
            f"{_plural(side['exceptions'], 'exception')}, "
            f"{_plural(side['io'], 'io event')}"
            + (
                f", {_plural(side['logs'], 'logging record')}"
                if side.get("logs")
                else ""
            )
        )
    code = doc.get("code")
    if code and (code["a"].get("commit") or code["b"].get("commit")):
        lines.append(f"code: {code['text']}")
    for item in doc["context"]:
        what = str(item["what"]).replace("_", " ")
        if isinstance(item["a"], list):
            one = _words(item["a"], 60) or "none"
            other = _words(item["b"], 60) or "none"
        else:
            one, other = data(item["a"], 60), data(item["b"], 60)
        lines.append(f"{what}: {one} in {a}, {other} in {b}")
    lines.append(_diff_section(doc, "calls", "place"))
    for entry in doc["calls"]["differences"]:
        text = f"  {_fn(entry)} at {_diff_line(entry, a, b)}: "
        text += _in_each(entry["a"]["count"], entry["b"]["count"], a, b, " calls")
        if entry["a"]["raised"] != entry["b"]["raised"]:
            text += "; " + _in_each(
                entry["a"]["raised"], entry["b"]["raised"], a, b, " raised"
            )
        end = entry.get("first_other_end")
        if end:
            text += (
                f"; call {end['nth']} {end['a']['out']} in {a} and "
                f"{end['b']['out']} in {b}  "
                f"[{end['a']['address']} {end['b']['address']}]"
            )
        else:
            text += _addresses(entry)
        lines.append(text)
    lines.append(_diff_section(doc, "exceptions", "group"))
    for entry in doc["exceptions"]["differences"]:
        side, other = ("a", "b") if entry["a"]["count"] else ("b", "a")
        lines.append(
            f"  {entry['status']} {data(entry['type'])}, "
            f"{_exception_place(entry, side, other)}: "
            + _in_each(entry["a"]["count"], entry["b"]["count"], a, b)
            + _addresses(entry)
        )
    lines.append(_diff_section(doc, "io", "group"))
    for entry in doc["io"]["differences"]:
        lines.append(
            f"  {io_label(entry)}  at {_diff_line(entry, a, b)} in {_fn(entry)}: "
            + _in_each(entry["a"]["count"], entry["b"]["count"], a, b)
            + _addresses(entry)
        )
    if "logs" in doc:
        lines.append(_diff_section(doc, "logs", "group"))
        for entry in doc["logs"]["differences"]:
            lines.append(
                f"  {log_label(entry)}  at {_diff_line(entry, a, b)} in {_fn(entry)}: "
                + _in_each(entry["a"]["count"], entry["b"]["count"], a, b)
                + _addresses(entry)
            )
    if "data" in doc:
        lines.append(_diff_section(doc, "data", "place"))
        for entry in doc["data"]["differences"]:
            first = entry["first_difference"]
            lines.append(
                f"  {data(entry['value'])} of {_fn(entry)} at "
                f"{_diff_line(entry, a, b)}, call {first['nth']}: "
                f"{first['a']['described']} in {a}; "
                f"{first['b']['described']} in {b}  "
                f"[{first['a']['address']} {first['b']['address']}]"
            )
    sections = ("calls", "exceptions", "io", "logs", "data")
    more = sum(doc[name]["not_shown"] for name in sections if name in doc)
    if more:
        lines.append(f"... {more} more differences: --limit {doc['limit'] + more}")
    notes = doc["not_collected"]
    for key, name in (("only_a", a), ("only_b", b)):
        for note in notes[key][:3]:
            lines.append(f"not collected only in {name}: {note['what']}")
        if len(notes[key]) > 3:
            lines.append(f"... and {len(notes[key]) - 3} more only in {name}")
    lines.append(
        "not compared: " + ", ".join(str(n["what"]) for n in doc["not_compared"])
    )
    return lines


def _words(parts: list[Any], size: int) -> str:
    """Words of the program, as many whole ones as fit in ``size``."""
    out: list[str] = []
    used = 0
    for part in parts:
        word = data(part, size)
        if out and used + len(word) > size:
            out.append("...")
            break
        out.append(word)
        used += len(word) + 1
    return " ".join(out)


def _state(entry: Doc) -> str:
    """`complete  exit 0`: the state of the recording, then how it ended."""
    if entry.get("mode") == "record" and entry.get("exit_code") is None:
        ended = "record() block"
    elif entry.get("exit_code") is None:
        ended = "no exit code"
    else:
        ended = f"exit {entry['exit_code']}"
        if entry.get("signal"):
            ended += f" (signal {entry['signal']})"
    return f"{entry.get('state') or '?'}  {ended}"


def _list_line(entry: Doc) -> str:
    counts = (
        f"{_plural(entry['processes'], 'process', 'processes')}, "
        f"{_plural(entry['calls'], 'call')}, "
        f"{_plural(entry['exceptions'], 'exception')} ({entry['swallowed']} swallowed)"
    )
    if entry.get("io"):
        counts += f", {entry['io']} io"
    parts = [entry["recording"], entry.get("started_text") or "?", _state(entry)]
    took = duration_text(entry.get("duration_s"))
    if took:
        parts.append(took)
    parts.append(counts)
    words = [data(part, 60) for part in entry.get("command") or []]
    while len(words) > 1 and len(" ".join(words)) > 60:
        words = words[1:]  # the end says more: the script
        words[0] = "... " + words[0].removeprefix("... ")
    if words:
        parts.append(" ".join(words))
    return "  ".join(parts)


def _unreadable(doc: Doc) -> list[str]:
    return [
        f"{entry['recording']}  cannot be read ({entry['reason']})"
        for entry in doc.get("unreadable", [])
    ]


def _list(doc: Doc) -> list[str]:
    if not doc["total"]:
        return [f"no recordings in {doc['root']}"]
    shown = doc["recordings"]
    lines = [
        f"{_plural(doc['total'], 'recording')} in {doc['root']}, newest first"
        + (f" (showing {len(shown)})" if len(shown) < doc["total"] else "")
    ]
    lines.extend(_list_line(entry) for entry in shown)
    return lines + _unreadable(doc)


def _status(doc: Doc) -> list[str]:
    lines = [
        f"ormaos {doc['ormaos']} on Python {doc['python']} ({data(doc['executable'])})"
    ]
    can = "yes" if doc["can_record"] else "no (needs Python 3.12 or newer)"
    auto = "yes" if doc["starts_in_child_processes"] else "no (ormaos.pth is not there)"
    lines.append(f"this Python can record: {can}; starts by itself under `run`: {auto}")
    now = doc.get("recording_now")
    lines.append(
        f"this command is running inside a recording: {now}"
        if now
        else "this command is not running inside a recording"
    )
    limits = doc.get("limits") or {}
    if limits:
        lines.append(
            "limits when recording, per process: "
            + ", ".join(
                f"{limit['limit']} {name}" for name, limit in limits["kept"].items()
            )
            + " ("
            + ", ".join(limit["set_with"] for limit in limits["kept"].values())
            + ")"
        )
    space = doc.get("space") or {}
    if space:
        text = f"space: {doc['root']} uses {size_text(space['bytes'])}"
        if space.get("largest"):
            big = space["largest"][0]
            text += f"; the largest: {big['recording']}, {size_text(big['bytes'])}"
        lines.append(text + f"; {space['limit_text']}")
    if not doc["recordings"]:
        lines.append(f"no recordings in {doc['root']}")
        return lines
    last = doc["last"]
    lines.append(
        f"{_plural(doc['recordings'], 'recording')} in {doc['root']}; "
        f"last: {last['recording']}, {last.get('started_text') or '?'}, "
        + _state(last).replace("  ", ", ")
    )
    if doc["running"]:
        lines.append("in progress now: " + ", ".join(doc["running"]))
    if doc["incomplete"]:
        lines.append(
            "incomplete (no end record, not running): " + ", ".join(doc["incomplete"])
        )
    return lines + _unreadable(doc)


def _error(doc: Doc) -> list[str]:
    return [str(doc["error"])]


_RENDERERS = {
    "show": _show,
    "tree": _tree,
    "exceptions": _exceptions,
    "exception": _exception,
    "paths": _paths,
    "path": _path,
    "io": _io,
    "io_event": _io_event,
    "logs": _logs,
    "log_record": _log_record,
    "diff": _diff,
    "list": _list,
    "status": _status,
    "error": _error,
}


_ADDRESS = re.compile(r"\br\d+(?::[ceil]\d+)?\b")


def use_color(stream: Any, environ: Any) -> bool:
    """Color only on a terminal, and never when NO_COLOR is set (to anything
    but the empty string) or the terminal is `dumb`."""
    if environ.get("NO_COLOR") or environ.get("TERM") == "dumb":
        return False
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def paint(lines: list[str], prefix: str = "") -> list[str]:
    """The lines for a terminal: the first one bold, the addresses in cyan,
    the `next:` line dim. ``prefix`` (`ormaos: `) is dim on every line."""
    out = []
    for number, line in enumerate(lines):
        body = line.removeprefix(prefix)
        head = f"\x1b[2m{prefix}\x1b[0m" if prefix and body != line else ""
        if body.startswith("next: "):
            body = f"\x1b[2m{body}\x1b[0m"
        elif number == 0:
            body = f"\x1b[1m{body}\x1b[0m"
        else:
            body = _ADDRESS.sub(lambda found: f"\x1b[36m{found.group()}\x1b[0m", body)
        out.append(head + body)
    return out


def render(doc: Doc) -> list[str]:
    """The text answer for a document: its lines, then the ``next:`` line."""
    lines = _RENDERERS[doc["kind"]](doc)
    lines.append(_next(doc))
    return lines
