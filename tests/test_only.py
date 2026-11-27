"""`ormaos run --only <capabilities>` and `ormaos.record(only=...)`."""

import json
import sys
from typing import Any

import pytest

from conftest import Workdir

APP = """\
import sqlite3

def load(key):
    return {}[key]

def work():
    try:
        load("a")
    except KeyError:
        pass
    db = sqlite3.connect(":memory:")
    db.execute("select 1")

work()
print("done")
"""


def recorded(work: Workdir, *options: str) -> dict[str, Any]:
    work.write("app.py", APP)
    plain = work.plain(sys.executable, "app.py")
    result = work.cli("run", *options, "--", sys.executable, "app.py")
    # The program runs the same, whatever is recorded.
    assert result.returncode == plain.returncode == 0
    assert result.stdout == plain.stdout == "done\n"
    assert result.program_stderr == plain.stderr
    doc: dict[str, Any] = json.loads(work.cli("show", "--json").stdout)
    return doc


def always(doc: dict[str, Any]) -> dict[str, str]:
    return {n["what"]: n["reason"] for n in doc["not_collected"] if n.get("always")}


def test_only_calls_leaves_exceptions_and_io_out(work: Workdir) -> None:
    doc = recorded(work, "--only", "calls")
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == ["context", "calls"]
    assert doc["context"]["only"] == ["context", "calls"]
    assert doc["counts"]["calls"] == 3 and doc["counts"]["exceptions"] == 0
    assert doc["counts"]["io"] == 0
    notes = always(doc)
    assert notes["exceptions"] == (
        "left out when recording: `exceptions` was not among the capabilities "
        "asked for (--only)"
    )
    assert "calls" not in notes and "--only without io" in notes["io"]
    assert "recorded only: context, calls" in work.cli("show").stdout
    tree = json.loads(work.cli("tree", "last", "--json").stdout)
    assert [node["fn"] for node in tree["nodes"]] == ["<module>", "work", "load"]
    shown = work.cli("exceptions", "last")
    assert "  (exceptions were not recorded in this recording)" in shown.stdout
    asked = json.loads(work.cli("exceptions", "last", "--json").stdout)
    assert asked["total"] == 0 and asked["note"].startswith("exceptions were not")


def test_only_exceptions_keeps_them_without_the_calls(work: Workdir) -> None:
    doc = recorded(work, "--only", "exceptions")
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == ["context", "exceptions"]
    assert doc["counts"]["calls"] == 0 and doc["counts"]["exceptions"] == 1
    (group,) = doc["swallowed"]
    assert group["type"] == "KeyError" and group["handled_at"]["fn"] == "work"
    assert "calls" in always(doc)
    one = json.loads(work.cli("exceptions", "last:e1", "--json").stdout)
    assert one["status"] == "swallowed" and one["raised_at"]["fn"] == "load"
    assert one["left_calls"] == [] and one["handled_in"] is None
    tree = work.cli("tree", "last")
    assert tree.returncode == 0
    assert "  (calls were not recorded in this recording)" in tree.stdout


def test_only_context_records_the_processes_and_nothing_inside(work: Workdir) -> None:
    doc = recorded(work, "--only", "context")
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == ["context"] and process["complete"] is True
    assert doc["complete"] is True and doc["context"]["exit_code"] == 0
    assert doc["counts"] == {
        "processes": 1,
        "calls": 0,
        "exceptions": 0,
        "swallowed": 0,
        "uncaught": 0,
        "taken_by_interpreter": 0,
        "io": 0,
        "logs": 0,
        "logs_dropped": 0,
        "dataframes": 0,
        "tensors": 0,
        "tensors_nonfinite": 0,
    }
    assert {"calls", "exceptions", "io"} <= set(always(doc))


def test_only_takes_a_list_and_io_keeps_its_line_of_code(work: Workdir) -> None:
    doc = recorded(work, "--only", "io, context")
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == ["context", "io"]
    assert doc["counts"]["calls"] == 0 and doc["io"] == {"sqlite": 2}
    io = json.loads(work.cli("io", "last", "--json").stdout)
    assert [g["at"]["fn"] for g in io["groups"]] == ["work", "work"]


def test_only_path_needs_calls_and_a_scope(work: Workdir) -> None:
    doc = recorded(work, "--only", "calls,path", "--path", "work")
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == ["context", "calls", "path"]
    paths = json.loads(work.cli("path", "last", "--json").stdout)
    assert [f["fn"] for f in paths["functions"]] == ["work"]


@pytest.mark.parametrize(
    ("options", "said"),
    [
        (
            ["--only", "calls,bogus"],
            "--only: unknown capability 'bogus': the capabilities are context, "
            "calls, exceptions, path, io",
        ),
        (["--only", ""], "--only: no capability given: the capabilities are "),
        (["--only", "path"], "--only: `path` needs `calls`"),
        (["--only", "calls,path"], "--only: `path` needs a scope"),
        (["--only", "calls", "--path", "work"], "--only: a path scope was given"),
        (["--only", "io", "--no-io"], "--only: `io` was asked for and turned off"),
    ],
)
def test_a_wrong_choice_is_rejected_before_anything_runs(
    work: Workdir, options: list[str], said: str
) -> None:
    work.write("app.py", APP)
    result = work.cli("run", *options, "--", sys.executable, "app.py")
    assert result.returncode == 2 and result.stdout == ""  # the program did not run
    assert said in result.stderr
    assert not (work.path / ".ormaos").exists()


def test_the_choice_reaches_the_child_processes(work: Workdir) -> None:
    work.write(
        "parent.py",
        "import subprocess, sys\n"
        "def start():\n"
        "    subprocess.run([sys.executable, 'child.py'], check=True)\n"
        "start()\n",
    )
    work.write("child.py", "def inner():\n    return 1\ninner()\n")
    work.cli("run", "--only", "calls", "--", sys.executable, "parent.py")
    doc = json.loads(work.cli("show", "--json").stdout)
    assert [p["capabilities"] for p in doc["context"]["processes"]] == [
        ["context", "calls"],
        ["context", "calls"],
    ]
    assert doc["counts"]["calls"] == 4 and doc["counts"]["io"] == 0


BLOCK = """\
import os
import sqlite3
import ormaos

def load(key):
    return {{}}[key]

def work():
    try:
        load("a")
    except KeyError:
        pass
    sqlite3.connect(":memory:").execute("select 1")

before = os.environ.get("ORMAOS_CAPABILITIES")
with ormaos.record(only={only!r}) as rec:
    during = os.environ.get("ORMAOS_CAPABILITIES")
    work()
print(rec.name, before, during, os.environ.get("ORMAOS_CAPABILITIES"))
"""


@pytest.mark.parametrize(
    ("only", "capabilities", "env"),
    [
        ("calls,io", ["context", "calls", "io"], "context,calls,io"),
        (["exceptions"], ["context", "exceptions"], "context,exceptions"),
    ],
)
def test_record_only(
    work: Workdir, only: object, capabilities: list[str], env: str
) -> None:
    work.write("block.py", BLOCK.format(only=only))
    result = work.plain(sys.executable, "block.py")
    assert result.returncode == 0 and result.stderr == ""
    # The variable is there during the block, and gone after it.
    assert result.stdout == f"r1 None {env} None\n"
    doc = json.loads(work.cli("show", "--json").stdout)
    (process,) = doc["context"]["processes"]
    assert process["capabilities"] == capabilities
    assert doc["context"]["only"] == capabilities
    assert (doc["counts"]["calls"] > 0) == ("calls" in capabilities)
    assert (doc["counts"]["exceptions"] > 0) == ("exceptions" in capabilities)
    assert (doc["counts"]["io"] > 0) == ("io" in capabilities)
    (note,) = [n for n in doc["not_collected"] if "its environment" in n["what"]]
    assert (
        "ORMAOS_PATH, ORMAOS_IO and ORMAOS_CAPABILITIES in os.environ"
        in (note["reason"])
    )


def test_record_only_rejects_an_unknown_name_before_the_block(work: Workdir) -> None:
    work.write(
        "block.py",
        "import ormaos\n"
        "try:\n"
        "    ormaos.record(only='calls,nope')\n"
        "except ValueError as err:\n"
        "    print(err)\n"
        "try:\n"
        "    ormaos.record(only=['io'], io=False)\n"
        "except ValueError as err:\n"
        "    print(err)\n",
    )
    result = work.plain(sys.executable, "block.py")
    assert result.returncode == 0 and result.stdout.splitlines() == [
        "unknown capability 'nope': the capabilities are context, calls, "
        "exceptions, path, io, logs, dataframes, tensors",
        "`io` was asked for and turned off (--no-io, io=False)",
    ]
    assert not (work.path / ".ormaos").exists()


def test_unknown_names_in_the_environment_do_not_stop_the_program(
    work: Workdir,
) -> None:
    # Set by hand, with a name that is no capability: the program runs, the
    # known names are used, and the recording says that one was not.
    work.write("app.py", APP)
    result = work.python("app.py", env={"ORMAOS_FOR_TEST": "1"})
    assert result.returncode == 0
    work.write(
        "start.py",
        "import os, subprocess, sys\n"
        "os.environ['ORMAOS_CAPABILITIES'] = 'calls,wrong'\n"
        "subprocess.run([sys.executable, 'app.py'], check=True)\n",
    )
    result = work.python("start.py")
    assert result.returncode == 0 and result.stdout == "done\n"
    doc = json.loads(work.cli("show", "--json").stdout)
    child = doc["context"]["processes"][1]
    assert child["capabilities"] == ["context", "calls"]
    (note,) = [n for n in doc["not_collected"] if n["what"].startswith("the choice")]
    assert note["reason"] == (
        "1 of the names in ORMAOS_CAPABILITIES are not capabilities and were not used"
    )


IO_APP = """\
import sqlite3
import subprocess
import sys


def store(db, n):
    db.execute("INSERT INTO t VALUES (?)", (n,))
    try:
        return db.execute("SELECT n FROM t WHERE n = ?", (n,)).fetchone()[0] // n
    except ZeroDivisionError:
        return None


def main():
    db = sqlite3.connect("app.db")
    db.execute("CREATE TABLE IF NOT EXISTS t (n)")
    db.execute("DELETE FROM t")
    for n in range(5):
        store(db, n)
    db.commit()
    with open("out.txt", "w") as out:
        out.write("x")
    with open("out.txt") as back:
        back.read()
    subprocess.run([sys.executable, "-c", "pass"], check=True)


main()
print("done")
"""

CAPABILITY_SETS = (
    (),
    ("--only", "context,io"),
    ("--only", "io"),
    ("--only", "calls,io"),
    ("--only", "exceptions,io"),
    ("--only", "io,logs"),
    ("--only", "calls,io,dataframes,tensors"),
    ("--values",),
)


def test_the_io_events_are_the_same_whatever_else_is_recorded(work: Workdir) -> None:
    work.write("app.py", IO_APP)
    found = []
    for options in CAPABILITY_SETS:
        result = work.cli("run", *options, "--", sys.executable, "app.py")
        assert result.returncode == 0 and result.stdout == "done\n"
        io = json.loads(work.cli("io", "last", "--json", "--limit", "100").stdout)
        assert io["not_shown"] == 0
        groups = sorted(
            (g["io_kind"], g["op"], g["at"]["line"], g["at"]["fn"], g["count"])
            for g in io["groups"]
        )
        show = json.loads(work.cli("show", "--json").stdout)
        found.append((show["counts"]["io"], io["by_kind"], groups))
    # The same events, from the same lines, the same number of times.
    assert found[0][0] > 15 and set(found[0][1]) == {"sqlite", "file", "subprocess"}
    for options, other in zip(CAPABILITY_SETS[1:], found[1:], strict=True):
        assert other == found[0], options
