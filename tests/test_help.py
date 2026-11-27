"""Every verb's `--help` has an example; color is for a terminal only and
never with NO_COLOR; the exit codes are the ones the README lists."""

import os
import pty
import re
import select
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import Workdir, clean_env
from ormaos.cli import EXAMPLES, build_parser
from ormaos.render import paint, use_color

README = Path(__file__).resolve().parent.parent / "README.md"
VERBS = sorted(EXAMPLES)
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def test_there_is_an_example_for_every_verb() -> None:
    parser = build_parser()
    (action,) = [a for a in parser._actions if isinstance(a.choices, dict)]
    assert sorted(action.choices) == VERBS


@pytest.mark.parametrize("verb", VERBS)
def test_the_help_of_a_verb_ends_with_an_example_that_works(
    work: Workdir, verb: str
) -> None:
    result = work.cli(verb, "--help")
    assert result.returncode == 0 and result.stderr == ""
    head, _, tail = result.stdout.partition("\nexample")
    assert head.startswith("usage: ormaos") and tail
    examples = [line.strip() for line in tail.splitlines()[1:] if line.strip()]
    assert examples == list(EXAMPLES[verb])
    parser = build_parser()
    for example in examples:
        words = shlex.split(example)
        assert words[:2] == ["ormaos", verb]
        if verb == "run":
            words = [*words[: words.index("--") + 1], "true"]
        assert parser.parse_args(words[1:]).verb == verb
    # The general help says where to start.
    assert "start here:\n  ormaos guide\n" in work.cli("--help").stdout
    assert list(work.path.iterdir()) == []


CODE = "def f():\n    raise KeyError('k')\ntry:\n    f()\nexcept KeyError:\n    pass\n"


def in_a_terminal(work: Workdir, env: dict[str, str], *args: str) -> str:
    """The output of `ormaos <args>` when its stdout is a terminal."""
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen(
            [sys.executable, "-m", "ormaos", *args],
            cwd=work.path,
            env=clean_env({"TERM": "xterm", **env}),
            stdin=subprocess.DEVNULL,
            stdout=slave,
            stderr=subprocess.DEVNULL,
        )
        os.close(slave)
        slave = -1
        chunks = []
        while True:
            ready, _, _ = select.select([master], [], [], 30)
            if not ready:
                break
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break  # the other end is closed
            if not chunk:
                break
            chunks.append(chunk)
        proc.wait(timeout=30)
    finally:
        os.close(master)
        if slave >= 0:
            os.close(slave)
    return b"".join(chunks).decode("utf-8").replace("\r\n", "\n")


def test_color_only_in_a_terminal_and_never_with_no_color(work: Workdir) -> None:
    work.write("code.py", CODE)
    work.python("code.py")
    plain = work.cli("exceptions", "r1", env={"TERM": "xterm"})
    assert "\x1b" not in plain.stdout  # a pipe: no color

    env = dict.fromkeys(("NO_COLOR",), "")  # empty: as if not set
    colored = in_a_terminal(work, env, "exceptions", "r1")
    assert "\x1b[1m" in colored and "\x1b[36mr1:e1\x1b[0m" in colored
    assert "\x1b[2mnext: " in colored
    # The same answer, with color added and nothing else changed.
    assert ESCAPE.sub("", colored) == plain.stdout

    for env in ({"NO_COLOR": "1"}, {"TERM": "dumb"}):
        assert in_a_terminal(work, env, "exceptions", "r1") == plain.stdout
    # JSON has no color, in a terminal too.
    assert "\x1b" not in in_a_terminal(work, {}, "exceptions", "r1", "--json")


def test_color_rules_and_the_painted_lines() -> None:
    class Terminal:
        def isatty(self) -> bool:
            return True

    class Pipe:
        def isatty(self) -> bool:
            return False

    assert use_color(Terminal(), {"TERM": "xterm"}) is True
    assert use_color(Terminal(), {"NO_COLOR": ""}) is True
    assert use_color(Terminal(), {"NO_COLOR": "1"}) is False
    assert use_color(Terminal(), {"TERM": "dumb"}) is False
    assert use_color(Pipe(), {}) is False
    lines = ["ormaos: r1 exit 0", "ormaos: swallowed 2x KeyError [r1:e1]"]
    painted = paint(lines, "ormaos: ")
    assert painted[0] == "\x1b[2mormaos: \x1b[0m\x1b[1mr1 exit 0\x1b[0m"
    assert painted[1].endswith("[\x1b[36mr1:e1\x1b[0m]")
    assert [ESCAPE.sub("", line) for line in painted] == lines


def test_the_exit_codes_are_the_ones_the_readme_lists(work: Workdir) -> None:
    text = README.read_text(encoding="utf-8")
    section = text.split("## Exit codes\n")[1].split("\n## ")[0]
    for code in ("`0`", "`1`", "`2`", "`126`", "`127`", "128 plus"):
        assert code in section

    work.write("code.py", CODE)
    work.write("three.py", "import sys\nsys.exit(3)\n")
    # `run`: the exit code of the command, whatever was recorded.
    assert work.python("code.py").returncode == 0
    assert work.python("three.py").returncode == 3
    missing = work.cli("run", "--", "no-such-program-here")
    assert missing.returncode == 127
    work.write("not_a_program.txt", "x")
    assert work.cli("run", "--", "./not_a_program.txt").returncode == 126
    killed = work.python(
        "-c", "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"
    )
    assert killed.returncode == 128 + 15
    # A reading verb: 0 with an answer, 1 when the question has no answer.
    assert work.cli("show", "r1").returncode == 0
    assert work.cli("list").returncode == work.cli("status").returncode == 0
    assert work.cli("guide").returncode == 0
    for question in (["show", "r99"], ["tree", "r1:c999"], ["path", "r1:c1"]):
        for form in ([], ["--json"]):
            assert work.cli(*question, *form).returncode == 1, question
    assert work.cli("diff", "r1", "r1").returncode == 1
    # 2: the command line itself is not understood.
    for wrong in (["nothing"], ["tree", "--depth", "x"], ["run"], ["show", "--lim"]):
        assert work.cli(*wrong).returncode == 2, wrong
    assert work.cli("run", "--only", "nope", "--", "true").returncode == 2
    assert work.cli("tree", "r1", "--json", "--depth", "x").returncode == 2
