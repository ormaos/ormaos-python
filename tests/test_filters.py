"""`ormaos tree --file <glob>` and `--function <name>`, `ormaos show --full`,
and the I/O that `show` groups by the line of code that caused it."""

import json
import sys
from collections.abc import Callable
from typing import Any

from conftest import Workdir

HELPERS = """\
import sqlite3

class Store:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE item (name, n)")

    def get(self, name):
        return self.db.execute("SELECT n FROM item WHERE name = ?", (name,))  # select

    def put(self, name, n):
        self.db.execute("INSERT INTO item VALUES (?, ?)", (name, n))  # insert

def check(name):
    if name.startswith("bad"):
        raise ValueError(name)
    return name
"""

APP = """\
from pkg.helpers import Store, check

def handle(store, name):
    check(name)
    store.get(name)
    store.put(name, 1)

def main():
    store = Store()
    for n in range(12):
        try:
            handle(store, ("bad" if n % 4 == 0 else "ok") + str(n))
        except ValueError:
            pass
    with open("out.txt", "w") as out:
        out.write("x")

main()
"""


def record(work: Workdir) -> None:
    (work.path / "pkg").mkdir()
    work.write("pkg/__init__.py", "")
    work.write("pkg/helpers.py", HELPERS)
    work.write("app.py", APP)
    assert work.python("app.py").returncode == 0


def ask(work: Workdir, *args: str) -> dict[str, Any]:
    result = work.cli(*args, "--json")
    assert result.stderr == ""
    doc: dict[str, Any] = json.loads(result.stdout)
    return doc


def test_tree_function_lists_every_call_of_a_function(work: Workdir) -> None:
    record(work)
    doc = ask(work, "tree", "r1", "--function", "check")
    assert doc["kind"] == "tree" and doc["filter"] == {
        "file_glob": None,
        "function": "check",
    }
    assert doc["matched"] == 12 and doc["raised"] == 3 and doc["by_fn"] == {"check": 12}
    assert len(doc["nodes"]) == 12 and {n["fn"] for n in doc["nodes"]} == {"check"}
    assert all(n["depth"] == 0 and n["file"] == "pkg/helpers.py" for n in doc["nodes"])
    assert [n["out"] for n in doc["nodes"][:2]] == ["raised", "returned"]
    assert doc["matches_not_shown"] == 0

    # The last part of a qualified name, the whole name, or a glob.
    assert ask(work, "tree", "r1", "--function", "get")["matched"] == 9
    assert ask(work, "tree", "r1", "--function", "Store.get")["matched"] == 9
    assert ask(work, "tree", "r1", "--function", "Store.*")["by_fn"] == {
        "Store.get": 9,
        "Store.put": 9,
        "Store.__init__": 1,
    }
    none = ask(work, "tree", "r1", "--function", "nothing")
    assert none["matched"] == 0 and none["nodes"] == []
    text = work.cli("tree", "r1", "--function", "nothing").stdout.splitlines()
    assert text[0] == f"r1: 0 of the {none['looked_at']} calls match --function nothing"

    lines = work.cli("tree", "r1", "--function", "check", "--limit", "5").stdout
    said = lines.splitlines()
    assert said[0] == (
        f"r1: 12 of the {doc['looked_at']} calls match --function check "
        "(12 check; 3 raised)"
    )
    assert said[1].startswith(
        f"{doc['nodes'][0]['address']} check(name: str[4]) -> raised"
    )
    assert said[6] == "... 7 more: --offset 5"
    assert said[-1].split(" | ")[2] == "ormaos tree r1 --offset 5 --function check"
    more = ask(
        work, "tree", "r1", "--function", "check", "--limit", "5", "--offset", "5"
    )
    assert [n["address"] for n in more["nodes"]] == [
        n["address"] for n in doc["nodes"][5:10]
    ]


def test_tree_file_takes_a_glob_and_works_below_a_call(work: Workdir) -> None:
    record(work)
    whole = ask(work, "tree", "r1", "--file", "pkg/*.py", "--limit", "100")
    # 12 check, 9 get, 9 put, 1 __init__, and the module and the class body.
    assert whole["matched"] == len(whole["nodes"]) >= 31
    assert {n["file"] for n in whole["nodes"]} == {"pkg/helpers.py", "pkg/__init__.py"}
    # The file name alone matches too; a glob that matches nothing matches none.
    named = ask(work, "tree", "r1", "--file", "helpers.py", "--limit", "100")
    assert {n["file"] for n in named["nodes"]} == {"pkg/helpers.py"}
    assert named["matched"] == whole["matched"] - 1
    assert ask(work, "tree", "r1", "--file", "app.py")["by_fn"] == {
        "handle": 12,
        "<module>": 1,
        "main": 1,
    }
    assert ask(work, "tree", "r1", "--file", "*.txt")["matched"] == 0

    # Both at once, below one call only.
    handles = ask(work, "tree", "r1", "--function", "handle")["nodes"]
    good = next(n for n in handles if n["out"] == "returned")
    below = ask(work, "tree", good["address"], "--file", "pkg/*", "--function", "put")
    assert below["root"] == good["address"] and below["matched"] == 1
    assert below["ancestors"][-1]["fn"] == "main"
    text = work.cli("tree", good["address"], "--file", "pkg/*", "--function", "put")
    lines = text.stdout.splitlines()
    assert lines[0].startswith("inside: ")
    assert lines[1] == (
        f'{good["address"]}: 1 of the 4 calls matches --file "pkg/*" and '
        "--function put (1 Store.put; 0 raised)"
    )


def test_show_groups_repeated_io_by_the_line_of_code(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    record(work)
    doc = ask(work, "show", "r1")
    select, insert = doc["io_repeated"]
    assert select["sql"] == "SELECT n FROM item WHERE name = ?" and select["count"] == 9
    assert select["at"] == {
        "file": "pkg/helpers.py",
        "line": line_of(HELPERS, "select"),
        "fn": "Store.get",
    }
    assert insert["sql"] == "INSERT INTO item VALUES (?, ?)" and insert["count"] == 9
    assert doc["io_repeated_not_shown"] == 0
    # What happened once is not in the groups; the counts have everything.
    assert doc["io"]["file"] == 2 and doc["io"]["sqlite"] > 18
    events = sum(doc["io"].values())
    # The address of a group is the first event of it, as `ormaos io` has it.
    first = ask(work, "io", select["first"])
    assert first["kind"] == "io_event" and first["sql"] == select["sql"]
    assert first["at"]["line"] == select["at"]["line"]
    groups = ask(work, "io", "r1")["groups"]
    assert {g["first"]: g["count"] for g in groups}[insert["first"]] == 9
    assert select["first"] in doc["next"]

    lines = work.cli("show", "r1").stdout.splitlines()
    at = lines.index(f"io: {events} events (sqlite {events - 2}, file 2)")
    assert lines[at + 1] == (
        f'io: 9x sqlite "SELECT n FROM item WHERE name = ?" from '
        f"pkg/helpers.py:{select['at']['line']}  [{select['first']}]"
    )
    assert lines[at + 2].startswith(
        'io: 9x sqlite "INSERT INTO item VALUES (?, ?)" from '
    )
    assert f"ormaos io {select['first']}" in lines[-1]


def test_show_names_only_the_largest_groups_and_says_how_many_more(
    work: Workdir,
) -> None:
    lines = "\n".join(f"    db.execute('select {n}')" for n in range(8))
    work.write(
        "many.py",
        "import sqlite3\ndb = sqlite3.connect(':memory:')\n"
        f"for _ in range(3):\n{lines}\n"
        "for _ in range(7):\n    db.execute('select 100')\n",
    )
    work.python("many.py")
    doc = ask(work, "show", "last")
    assert len(doc["io_repeated"]) == 5 and doc["io_repeated_not_shown"] == 4
    assert doc["io_repeated"][0]["count"] == 7  # the largest first
    assert "... 4 more lines of code repeated io: ormaos io r1" in (
        work.cli("show", "last").stdout.splitlines()
    )


def test_show_full_has_the_header_the_context_and_every_note(work: Workdir) -> None:
    record(work)
    short = work.cli("show", "r1").stdout.splitlines()
    full = work.cli("show", "r1", "--full").stdout.splitlines()
    assert full[0] == short[0] and full[-1] == short[-1]
    assert full[1].startswith("header: format provisional-0, ormaos ")
    assert ", mode run, started 20" in full[1] and full[1].endswith(", in .ormaos/r1")
    assert full[2] == f"working directory: {work.path}"
    assert full[3].startswith("environment: ") and ", names only: " in full[3]
    assert " PATH " in full[3] + " "
    assert any(line.startswith("the command and what it started: ") for line in full)
    process = next(line for line in full if line.startswith("process 1: pid "))
    assert f"Python {sys.version_info[0]}.{sys.version_info[1]}." in process
    assert (
        "; recorded: context, calls, exceptions, io, logs, dataframes, tensors; "
        in process
    )
    assert f" at {sys.executable}; " in process
    assert "  started as: " in full[full.index(process) + 1]
    # Every note, each with its reason: nothing is left behind a count.
    doc = ask(work, "show", "r1", "--full")
    always = [note for note in doc["not_collected"] if note.get("always")]
    assert len(always) > 5
    for note in always:
        assert f"never recorded: {note['what']}: {note['reason']}" in full
    assert not any("more kinds of things" in line for line in full)
    assert any("more kinds of things (`ormaos show --full`" in line for line in short)
    # As JSON: the first line of every file, as it was written.
    assert doc["full"] is True and "headers" not in ask(work, "show", "r1")
    run_file = work.path / ".ormaos" / "r1" / "run.jsonl"
    assert doc["headers"]["run"] == json.loads(run_file.read_text().splitlines()[0])
    (process_header,) = doc["headers"]["processes"]
    assert process_header["kind"] == "process"
    assert process_header["core"]["capabilities"] == [
        "context",
        "calls",
        "exceptions",
        "io",
        "logs",
        "dataframes",
        "tensors",
    ]
    assert "PATH" in doc["context"]["env_names"]


def test_list_gives_the_state_of_each_recording(work: Workdir) -> None:
    record(work)
    work.write("fails.py", "raise SystemExit(3)\n")
    work.python("fails.py")
    doc = ask(work, "list")
    assert [e["state"] for e in doc["recordings"]] == ["complete", "complete"]
    lines = work.cli("list").stdout.splitlines()
    assert "  complete  exit 3  " in lines[1] and "  complete  exit 0  " in lines[2]
    # A recording with no end record whose process is gone: incomplete.
    run_file = work.path / ".ormaos" / "r2" / "run.jsonl"
    run_file.write_text(run_file.read_text().splitlines()[0] + "\n")
    doc = ask(work, "list")
    assert [e["state"] for e in doc["recordings"]] == ["incomplete", "complete"]
    assert "  incomplete  no exit code  " in work.cli("list").stdout.splitlines()[1]
