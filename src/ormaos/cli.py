"""The ``ormaos`` command line."""

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from typing import Any, NoReturn

from ormaos import __version__
from ormaos._capabilities import NAMES as CAPABILITIES
from ormaos._capabilities import choose

_ADDRESS_HELP = (
    "`last` (the default), a recording such as r3, or an address inside one: "
    "r3:c42 (a call), r3:e5 (an exception), r3:i7 (an io event), "
    "r3:l2 (a logging record)"
)


_RECORDING_HELP = "`last` (the default), or a recording such as r3"


class _Parser(argparse.ArgumentParser):
    """With ``--json`` on the command line, usage errors are JSON too. An
    option must be written in full: `--json` is never read as `--json-out`."""

    argv: Sequence[str] = ()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(*args, **kwargs)

    def error(self, message: str) -> NoReturn:
        if "--json" in _Parser.argv:
            from ormaos.verbs import error_document

            doc = error_document(message, ["ormaos --help"])
            print(json.dumps(doc, indent=2))
            raise SystemExit(2)
        super().error(message)


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _not_negative(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _example(*commands: str) -> dict[str, Any]:
    """The end of a verb's `--help`: one or two commands to copy."""
    word = "example:" if len(commands) == 1 else "examples:"
    return {
        "epilog": word + "".join(f"\n  {command}" for command in commands),
        "formatter_class": argparse.RawDescriptionHelpFormatter,
    }


# One example per verb, shown by its `--help`.
EXAMPLES = {
    "run": ("ormaos run -- python job.py", "ormaos run --only calls,io -- pytest"),
    "show": ("ormaos show r3", "ormaos show last --full"),
    "tree": ("ormaos tree r3:c42 --depth 1", "ormaos tree r3 --function check_order"),
    "exceptions": ("ormaos exceptions r3", "ormaos exceptions r3:e5"),
    "path": ("ormaos path r3:e5 --limit 12",),
    "io": ("ormaos io r3:c42 --kind sqlite",),
    "logs": ("ormaos logs r3", "ormaos logs r3:c42 --dropped"),
    "diff": ("ormaos diff r3 r4",),
    "list": ("ormaos list --limit 5",),
    "status": ("ormaos status --json",),
    "guide": ("ormaos guide", "ormaos guide --agents-md --write"),
}


def _reader(
    commands: Any, name: str, summary: str, description: str, limit: int | None
) -> argparse.ArgumentParser:
    verb: argparse.ArgumentParser = commands.add_parser(
        name, help=summary, description=description, **_example(*EXAMPLES[name])
    )
    verb.add_argument(
        "address",
        nargs="?",
        default="last",
        help=_RECORDING_HELP if name == "show" else _ADDRESS_HELP,
    )
    verb.add_argument("--json", action="store_true", help="print JSON on stdout")
    if limit is not None:
        verb.add_argument(
            "--limit",
            type=_positive,
            default=limit,
            metavar="N",
            help=f"show at most N entries (default {limit})",
        )
        verb.add_argument(
            "--offset",
            type=_not_negative,
            default=None,
            metavar="N",
            help="skip the first N entries",
        )
    return verb


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="ormaos",
        description=(
            "Records what happened inside a Python execution and shows it: "
            "what ran, how often, what was raised and caught, what I/O "
            "happened, what was not recorded. You, or your coding agent, "
            "decide whether that is what should have happened."
        ),
        epilog="start here:\n  ormaos guide\n  ormaos run -- python job.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ormaos {__version__}",
    )
    commands = parser.add_subparsers(dest="verb", metavar="<verb>")
    run = commands.add_parser(
        "run",
        help="run a command and record the Python processes it starts",
        usage=(
            "ormaos run [--path SCOPE] [--only CAPABILITIES] [--no-io] "
            "[--values] [--json-out FILE] -- <command> [args...]"
        ),
        description=(
            "Runs the command unchanged, records the Python processes it "
            "starts into .ormaos/, prints a summary of at most 5 lines on "
            "stderr, and exits with the command's exit code."
        ),
        **_example(*EXAMPLES["run"]),
    )
    run.add_argument(
        "--only",
        metavar="CAPABILITIES",
        help=(
            "record only these capabilities, separated by commas, out of: "
            + ", ".join(CAPABILITIES)
            + " (context is always recorded; path also needs --path; path, "
            "dataframes and tensors need calls)"
        ),
    )
    run.add_argument(
        "--values",
        action="store_true",
        help=(
            "also record values: arguments and results of calls and messages "
            "of exceptions, cut at a size limit, with likely secrets written "
            "as ***. Never recorded without this option"
        ),
    )
    run.add_argument(
        "--path",
        action="append",
        default=[],
        metavar="SCOPE",
        help=(
            "also record line by line inside SCOPE: file.py, file.py:function "
            "or function (can be given more than once)"
        ),
    )
    run.add_argument(
        "--no-io",
        action="store_true",
        help="do not record I/O (database, files, subprocesses, HTTP)",
    )
    run.add_argument(
        "--json-out",
        metavar="FILE",
        help="also write the overview of the recording to FILE, as JSON",
    )
    run.add_argument("command", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    show = _reader(
        commands,
        "show",
        "show the overview of a recording",
        "Shows the overview of a recording from .ormaos/: what ran, the counts, "
        "the swallowed and the uncaught exceptions, the I/O that was repeated "
        "by line of code, and where to look next.",
        None,
    )
    show.add_argument(
        "--full",
        action="store_true",
        help=(
            "also the header, the context of every process and every "
            "not_collected note with its reason, in full"
        ),
    )
    tree = _reader(
        commands,
        "tree",
        "show the calls below an address",
        "Shows the call tree below a recording or a call: the shape of the "
        "arguments and of the result, where each call is, how long it took.",
        30,
    )
    tree.add_argument(
        "--depth",
        type=_not_negative,
        default=2,
        metavar="N",
        help="how many levels below the address (default 2)",
    )
    tree.add_argument(
        "--file",
        metavar="GLOB",
        help=(
            "only the calls of the files that match, as a flat list: "
            "'inventory.py', 'app/*.py' (the path as shown, or the file name)"
        ),
    )
    tree.add_argument(
        "--function",
        metavar="NAME",
        help=(
            "only the calls of this function, as a flat list: check_order, "
            "Order.total, or a glob such as 'check_*'"
        ),
    )
    _reader(
        commands,
        "exceptions",
        "show the exceptions of an address, swallowed first",
        "For a recording or a call: its exceptions, swallowed first. For one "
        "exception: where it was raised, the calls it left, where it was handled.",
        20,
    )
    _reader(
        commands,
        "path",
        "show the lines a call ran, in order",
        "Shows line by line what a call ran, with the calls it made and the "
        "exceptions it handled in between. Lines exist only for calls inside "
        "the scope given to `ormaos run --path`.",
        40,
    )
    io = _reader(
        commands,
        "io",
        "show the I/O of an address: database, files, subprocesses, HTTP",
        "For a recording or a call: what I/O it did, grouped by what was done "
        "and by the line of your code that caused it. For one io event: where "
        "it happened. Statements, paths and URLs are shown without values.",
        20,
    )
    io.add_argument(
        "--kind",
        choices=("sqlite", "file", "subprocess", "http"),
        help="show only this kind of I/O",
    )
    logs = _reader(
        commands,
        "logs",
        "show the logging records of an address, also the ones the level dropped",
        "For a recording or a call: what was logged through `logging`, grouped "
        "by level, logger, message template and the line of your code that "
        "asked for it, with the records the level of the logger dropped. For "
        "one record: where it was asked for. Arguments are never shown.",
        20,
    )
    logs.add_argument(
        "--level",
        metavar="NAME",
        help="show only this level: DEBUG, INFO, WARNING, ERROR, CRITICAL",
    )
    logs.add_argument(
        "--dropped",
        action="store_true",
        help="show only the records the level of the logger dropped",
    )
    diff = commands.add_parser(
        "diff",
        help="show what two recordings did differently",
        description=(
            "Compares two recordings: the calls, the exceptions, the I/O and "
            "the logging records that one has and the other has not, or has "
            "more of, and the DataFrames and tensors at the calls. Events are "
            "matched by where they are in the code (file, function, line) and "
            "by order, never by address. It says when the two ran different "
            "versions of the code. Differences are described, not judged."
        ),
        **_example(*EXAMPLES["diff"]),
    )
    diff.add_argument("a", help="a recording: r3, 3 or last")
    diff.add_argument("b", help="the other recording")
    diff.add_argument("--json", action="store_true", help="print JSON on stdout")
    diff.add_argument(
        "--limit",
        type=_positive,
        default=20,
        metavar="N",
        help="show at most N differences of each kind (default 20)",
    )
    listing = commands.add_parser(
        "list",
        help="list the recordings, newest first",
        description=(
            "Lists the recordings in .ormaos/, newest first: when, its state "
            "(complete, incomplete, in progress), how it ended, how long, the "
            "counts, the command."
        ),
        **_example(*EXAMPLES["list"]),
    )
    listing.add_argument("--json", action="store_true", help="print JSON on stdout")
    listing.add_argument(
        "--limit",
        type=_positive,
        default=10,
        metavar="N",
        help="show at most N recordings (default 10)",
    )
    listing.add_argument(
        "--offset",
        type=_not_negative,
        default=0,
        metavar="N",
        help="skip the N newest recordings",
    )
    status = commands.add_parser(
        "status",
        help="what ormaos can do here, and what is in .ormaos/ now",
        description=(
            "Shows the version, whether this Python can record, whether a "
            "recording is running now, the limits of a recording, the space "
            ".ormaos/ uses, how many recordings there are, the last one, and "
            "the ones in progress or left incomplete."
        ),
        **_example(*EXAMPLES["status"]),
    )
    status.add_argument("--json", action="store_true", help="print JSON on stdout")
    guide = commands.add_parser(
        "guide",
        help="how to use ormaos, for a coding agent (start here)",
        description=(
            "Prints the guide for a coding agent, in one call: what Ormaos "
            "answers, how to compare two executions, the questions each kind "
            "of program asks, what this Python can record."
        ),
        **_example(*EXAMPLES["guide"]),
    )
    guide.add_argument("--json", action="store_true", help="print JSON on stdout")
    guide.add_argument(
        "--agents-md",
        action="store_true",
        help="print one line to add to the AGENTS.md of a project, and nothing else",
    )
    guide.add_argument(
        "--write",
        nargs="?",
        const="AGENTS.md",
        metavar="FILE",
        help=(
            "with --agents-md: show the change, then add the line to FILE "
            "(default AGENTS.md). Without this flag no file is touched."
        ),
    )
    return parser


def _guide(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    from ormaos.guide import agents_md, guide_document
    from ormaos.summary import PREFIX
    from ormaos.verbs import error_document

    if args.write is not None and not args.agents_md:
        parser.error("--write needs --agents-md")
    if not args.agents_md:
        doc = guide_document()
        print(json.dumps(doc, indent=2) if args.json else doc["text"], end="")
        if args.json:
            print()
        return 0
    try:
        doc = agents_md(args.write)
        content = doc.pop("content", None)
        if not args.json:
            # The change is shown first, then made.
            print(doc["diff"] if args.write is not None else doc["snippet"], end="")
            if args.write is None:
                print()
            sys.stdout.flush()
        if content is not None:
            with open(args.write, "w", encoding="utf-8") as handle:
                handle.write(content)
    except BrokenPipeError:
        raise  # stdout is closed: see `main`
    except OSError as err:
        message = f"cannot change {args.write} ({type(err).__name__})"
        if args.json:
            print(json.dumps(error_document(message), indent=2))
        else:
            print(PREFIX + message, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(doc, indent=2))
    elif args.write is not None:
        done = f"added the line to {args.write}" if doc["changed"] else doc["note"]
        print(PREFIX + done, file=sys.stderr)
    return 0


_NOT_THIS_FORM = (
    "cannot read the recording: a record in it is not in the form this "
    "version writes ({})"
)


def _answer(build: Callable[[], dict[str, Any]], as_json: bool) -> int:
    """Print one answer: JSON or text on stdout; an error in the same form."""
    from ormaos.recording import NotThisForm
    from ormaos.render import paint, render, use_color
    from ormaos.show import NotFound
    from ormaos.summary import PREFIX
    from ormaos.verbs import Problem, error_document

    code = 0
    try:
        doc = build()
    except Problem as err:
        doc, code = error_document(str(err), err.commands), 1
    except NotFound as err:
        doc, code = error_document(str(err), ["ormaos run -- <command>"]), 1
    except OSError as err:
        doc, code = (
            error_document(f"cannot read the recording ({type(err).__name__})"),
            1,
        )
    except NotThisForm as err:
        doc, code = error_document(str(err), ["ormaos list"]), 1
    except Exception as err:
        # A recording that something else wrote or damaged: said, never a
        # traceback.
        doc, code = (
            error_document(_NOT_THIS_FORM.format(type(err).__name__), ["ormaos list"]),
            1,
        )
    if as_json:
        print(json.dumps(doc, indent=2))
        return code
    if not code:
        try:
            lines = render(doc)
        except Exception as err:
            # The document was built from a record with a part of a kind the
            # text cannot show. `--json` still answers.
            doc, code = error_document(_NOT_THIS_FORM.format(type(err).__name__)), 1
    if code:
        lines = [PREFIX + line for line in render(doc)]
        if use_color(sys.stderr, os.environ):
            lines = paint(lines, PREFIX)
        for line in lines:
            print(line, file=sys.stderr)
    else:
        if use_color(sys.stdout, os.environ):
            lines = paint(lines)
        for line in lines:
            print(line)
    return code


def _read(args: argparse.Namespace) -> int:
    from ormaos import verbs
    from ormaos.recording import load
    from ormaos.show import document, find

    cwd = os.getcwd()

    def build() -> dict[str, Any]:
        if args.verb == "show":
            name, inside, _ = args.address.partition(":")
            if inside:
                target = verbs.resolve(args.address)
                raise verbs.Problem(
                    f"`show` takes a recording; {target.address} is inside one",
                    [f"ormaos show {target.recording.name}"],
                )
            # An overview: read line by line, no call is kept in memory.
            return document(load(find(name), overview=True), cwd, full=args.full)
        target = verbs.resolve(args.address)
        if args.verb == "tree":
            return verbs.tree(
                target,
                cwd,
                args.limit,
                args.depth,
                args.offset or 0,
                args.file,
                args.function,
            )
        if args.verb == "exceptions":
            return verbs.exceptions(target, cwd, args.limit, args.offset or 0)
        if args.verb == "io":
            return verbs.io(target, cwd, args.limit, args.offset or 0, args.kind)
        if args.verb == "logs":
            return verbs.logs(
                target, cwd, args.limit, args.offset or 0, args.level, args.dropped
            )
        return verbs.path(target, cwd, args.limit, args.offset)

    return _answer(build, args.json)


def _diff(args: argparse.Namespace) -> int:
    from ormaos import verbs
    from ormaos.diff import diff

    def build() -> dict[str, Any]:
        sides = []
        names = [ref.partition(":")[0] for ref in (args.a, args.b)]
        for ref in (args.a, args.b):
            target = verbs.resolve(ref)
            if target.kind != "recording":
                raise verbs.Problem(
                    f"`diff` takes two recordings; {target.address} is inside one",
                    [f"ormaos diff {names[0]} {names[1]}"],
                )
            sides.append(target.recording)
        return diff(sides[0], sides[1], args.limit)

    return _answer(build, args.json)


# What a shell reports for a command that a closed pipe ended: 128 + SIGPIPE.
CLOSED_PIPE = 141


def _closed_pipe() -> int:
    """Whoever read our stdout is gone (`ormaos tree r1 | head`). Nothing is
    said, and what Python still holds for stdout goes nowhere, so that it
    does not complain about it when it exits."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError):
        pass
    return CLOSED_PIPE


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line. A reading verb whose stdout is closed while it
    writes ends quietly with ``CLOSED_PIPE``; `run` is not touched by this:
    its exit code is the command's."""
    parser = build_parser()
    _Parser.argv = sys.argv[1:] if argv is None else argv
    args = parser.parse_args(argv)
    if args.verb == "run":
        return _main(args, parser)
    try:
        code = _main(args, parser)
        sys.stdout.flush()
    except BrokenPipeError:
        return _closed_pipe()
    return code


def _main(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    if args.verb == "run":
        command = list(args.command)
        if command and command[0] == "--":
            command = command[1:]
        if not command:
            parser.error("run needs a command: ormaos run -- <command> [args...]")
        only = None
        if args.only is not None:
            try:
                only = choose(args.only, args.path, not args.no_io)
            except ValueError as err:
                parser.error(f"--only: {err}")
        from ormaos.runner import run

        return run(
            command,
            json_out=args.json_out,
            path=args.path,
            io=not args.no_io and (only is None or "io" in only),
            only=only,
            values=args.values,
        )
    if args.verb in ("show", "tree", "exceptions", "path", "io", "logs"):
        return _read(args)
    if args.verb == "diff":
        return _diff(args)
    if args.verb == "guide":
        return _guide(args, parser)
    if args.verb == "list":
        from ormaos.listing import list_document

        return _answer(lambda: list_document(args.limit, args.offset), args.json)
    if args.verb == "status":
        from ormaos.listing import status_document

        return _answer(status_document, args.json)
    parser.print_help()
    return 0
