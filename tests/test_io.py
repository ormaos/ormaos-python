"""I/O recording: sqlite3, files, subprocesses, HTTP, and the verb `io`."""

import json
import os
import secrets
import sys
from collections.abc import Callable
from typing import Any

import pytest

from conftest import Workdir
from ormaos._iorec import sql_shape

SERVER = """\
import http.server, threading

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"ok": true}'
        self.send_response(404 if self.path.startswith("/missing") else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *args):
        pass

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_address[1]}"
"""

PROGRAM = """\
import csv, json, os, pathlib, sqlite3, subprocess, sys

def database(secret):
    conn = sqlite3.connect("shop.db")  # connect
    conn.execute("CREATE TABLE item (name TEXT, price INT)")  # create
    with conn:
        conn.execute("INSERT INTO item VALUES (?, ?)", (secret, 42))  # insert
        rows = [("a", 1), ("b", 2), ("c", 3)]
        conn.executemany("INSERT INTO item VALUES (?, ?)", rows)  # many
    query = f"SELECT * FROM item WHERE name = '{secret}' AND price > 41"
    conn.execute(query).fetchall()  # select
    conn.close()

def files(secret):
    with open("notes.txt", "w") as handle:  # open-w
        handle.write(secret)  # write
        json.dump({"key": secret}, handle)  # dump
    with open("notes.txt") as handle:  # open-r
        handle.read()  # read
    with open("notes.txt") as handle:  # open-iter
        list(csv.reader(handle))
    pathlib.Path("notes.txt").read_text()  # pathlib

def processes(secret):
    subprocess.run([sys.executable, "-c", "pass", secret], check=True)  # spawn
    os.system("true " + secret)  # system

SECRET = os.environ["PLANTED"]
database(SECRET)
files(SECRET)
processes(SECRET)
print("done")
"""


def recorded(work: Workdir, source: str, *options: str, **env: str) -> Any:
    work.write("program.py", source)
    result = work.cli("run", *options, "--", sys.executable, "program.py", env=env)
    assert result.returncode == 0, result.stderr
    return result


def ask(work: Workdir, *args: str) -> dict[str, Any]:
    answer = work.cli(*args, "--json")
    assert answer.returncode == 0 and answer.stderr == "", answer.stdout
    doc: dict[str, Any] = json.loads(answer.stdout)
    assert doc["version"] == 1
    return doc


def groups(work: Workdir, *args: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = ask(work, "io", *args, "--limit", "100")["groups"]
    return found


def no_secret_in_the_recording(work: Workdir, *values: str) -> None:
    files = [p for p in (work.path / ".ormaos").rglob("*") if p.is_file()]
    assert len(files) >= 3
    for file in files:
        content = file.read_bytes()
        for value in values:
            assert value.encode() not in content, f"{value!r} found in {file.name}"


def test_sqlite_files_and_subprocesses_are_recorded_with_their_line(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    planted = f"planted-{secrets.token_hex(8)}"
    result = recorded(work, PROGRAM, PLANTED=planted)
    assert result.stdout == "done\n"
    assert result.summary[0].endswith(", 23 io")

    found = groups(work, "r1")
    seen = [
        (g["io_kind"], g["op"], g.get("target"), g["count"], g["at"]["line"])
        for g in found
    ]
    line = {mark: line_of(PROGRAM, mark) for mark in (
        "connect", "create", "insert", "many", "select", "open-w", "write", "dump",
        "open-r", "read", "open-iter", "pathlib", "spawn", "system",
    )}  # fmt: skip
    assert seen == [
        ("sqlite", "connect", "shop.db", 1, line["connect"]),
        ("sqlite", "CREATE", "shop.db", 1, line["create"]),
        ("sqlite", "BEGIN", "shop.db", 1, line["insert"]),
        ("sqlite", "INSERT", "shop.db", 1, line["insert"]),
        ("sqlite", "INSERT", "shop.db", 3, line["many"]),
        ("sqlite", "COMMIT", "shop.db", 1, line["insert"] - 1),
        ("sqlite", "SELECT", "shop.db", 1, line["select"]),
        ("file", "open", "notes.txt", 1, line["open-w"]),
        ("file", "write", "notes.txt", 1, line["write"]),
        ("file", "write", "notes.txt", 5, line["dump"]),
        ("file", "open", "notes.txt", 1, line["open-r"]),
        ("file", "read", "notes.txt", 1, line["read"]),
        ("file", "open", "notes.txt", 1, line["open-iter"]),
        ("file", "open", "notes.txt", 1, line["pathlib"]),
        ("file", "read", "notes.txt", 1, line["pathlib"]),
        ("subprocess", "spawn", os.path.basename(sys.executable), 1, line["spawn"]),
        ("subprocess", "system", "shell", 1, line["system"]),
    ]  # replaced below by exact checks when the program name differs
    by_line = {(g["io_kind"], g["at"]["line"], g["op"]): g for g in found}
    select = by_line[("sqlite", line["select"], "SELECT")]
    assert select["sql"] == "SELECT * FROM item WHERE name = ? AND price > ?"
    assert select["table"] == "item" and select["at"]["fn"] == "database"
    assert by_line[("sqlite", line["many"], "INSERT")]["sql"] == (
        "INSERT INTO item VALUES (?, ?)"
    )
    assert by_line[("file", line["open-w"], "open")]["mode"] == "write"
    assert by_line[("file", line["open-r"], "open")]["mode"] == "read"

    no_secret_in_the_recording(work, planted)
    for args in (("io", "r1"), ("show",), ("tree", "r1")):
        assert planted not in work.cli(*args, "--json", "--limit", "100").stdout


def test_io_of_a_call_and_of_one_event(work: Workdir) -> None:
    recorded(work, PROGRAM, PLANTED="x")
    top = ask(work, "tree", "r1")
    database = next(n for n in top["nodes"] if n["fn"] == "database")
    assert database["io"] == 9

    doc = ask(work, "io", database["address"])
    assert doc["kind"] == "io" and doc["scope"]["fn"] == "database"
    assert doc["total"] == 9 and doc["by_kind"] == {"sqlite": 9}
    assert doc["io_in_the_call_itself"] == 9

    whole = ask(work, "io", "r1")
    assert whole["by_kind"] == {"sqlite": 9, "file": 12, "subprocess": 2}
    assert whole["scope"] is None and whole["next"][0] == whole["groups"][0]["first"]
    below = ask(work, "io", "r1:c1")["calls_directly_below"]
    assert [(b["fn"], b["io"]) for b in below] == [
        ("database", 9),
        ("files", 12),
        ("processes", 2),
    ]

    only = ask(work, "io", "r1", "--kind", "subprocess")
    assert [g["op"] for g in only["groups"]] == ["spawn", "system"]
    page = ask(work, "io", "r1", "--limit", "2", "--offset", "1")
    assert len(page["groups"]) == 2 and page["not_shown"] > 0

    many = next(g for g in whole["groups"] if g["count"] == 3)
    event = ask(work, "io", many["first"])
    assert event["kind"] == "io_event" and event["io_kind"] == "sqlite"
    assert event["count"] == 3 and event["call"]["address"] == database["address"]
    assert f"ormaos io {database['address']}" in event["next_commands"]

    text = work.cli("io", "r1").stdout.splitlines()
    assert text[0] == "r1: 23 io events (sqlite 9, file 12, subprocess 2)"
    assert '  3x sqlite "INSERT INTO item VALUES (?, ?)"  at program.py:' in text[5]
    assert text[-1].startswith("next: ormaos io r1:i1 | ")
    one = work.cli("io", many["first"]).stdout
    assert "3 times in a row, at the same line" in one
    assert "parameters  not recorded; literals are shown as ?" in one


def test_the_program_behaves_the_same_with_io_recording(work: Workdir) -> None:
    source = (
        "import sqlite3, sys\n"
        "seen = []\n"
        "conn = sqlite3.connect(':memory:')\n"
        "print(type(conn) is sqlite3.Connection, repr(type(conn)))\n"
        "conn.set_trace_callback(seen.append)\n"
        "conn.execute('create table t (a)')\n"
        "print(seen, open is __builtins__.open, repr(open))\n"
        "with open(__file__) as handle:\n"
        "    print(type(handle).__name__, len(handle.read()))\n"
        "print('warning', file=sys.stderr)\n"
        "conn.execute('select * from missing_table')\n"
    )
    work.write("program.py", source)
    plain = work.plain(sys.executable, "program.py")
    result = work.python("program.py")
    assert plain.returncode == 1 and "no such table" in plain.stderr
    assert result.returncode == plain.returncode
    assert result.stdout == plain.stdout
    assert result.program_stderr == plain.stderr
    # The program set its own trace callback: its statements were its own.
    assert "['create table t (a)']" in result.stdout
    ops = [g["op"] for g in groups(work, "r1")]
    assert ops == ["connect", "open", "read"]


def test_the_program_sets_its_own_trace_callback_later(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    # Ours is set first; then the program sets its own, and later clears it.
    # The program's choice stays, and the recording says where capture stopped.
    source = (
        "import sqlite3\n"
        "seen = []\n"
        "conn = sqlite3.connect(':memory:', isolation_level=None)\n"
        "conn.execute('create table t (a)')\n"
        "conn.set_trace_callback(seen.append)  # sets\n"
        "conn.execute('insert into t values (1)')\n"
        "conn.set_trace_callback(None)\n"
        "conn.execute('insert into t values (2)')\n"
        "other = sqlite3.connect(':memory:', isolation_level=None)\n"
        "other.execute('create table u (b)')\n"
        "sqlite3.Connection.set_trace_callback(other, None)  # clears\n"
        "other.execute('insert into u values (3)')\n"
        "print(seen, conn.execute('select count(*) from t').fetchone())\n"
    )
    work.write("program.py", source)
    plain = work.plain(sys.executable, "program.py")
    result = work.python("program.py")
    assert plain.stdout == "['insert into t values (1)'] (2,)\n"
    assert (result.returncode, result.stdout) == (0, plain.stdout)
    assert result.program_stderr == plain.stderr
    statements = [
        e["sql"] for e in work.last().io if e["kind"] == "sqlite" and "sql" in e
    ]
    assert statements == ["create table t (a)", "create table u (b)"]
    notes = {n["what"]: n["reason"] for n in work.last().not_collected}
    assert len(notes) == 2
    for db, mark in ((1, "sets"), (2, "clears")):
        reason = notes[
            f"io: the statements of sqlite3 connection {db} after this point"
        ]
        assert f"(at program.py:{line_of(source, mark)})" in reason
        assert "its choice was left in place" in reason


def test_a_trace_callback_the_program_had_already_set_is_kept(work: Workdir) -> None:
    # In the second turn of the loop no call site reports to Ormaos any more,
    # so the program sets its callback before Ormaos sets its own. Both run:
    # the program's gets every statement, in order, and Ormaos records them.
    source = (
        "import functools, operator, sqlite3, sys\n"
        "sqlite3.enable_callback_tracebacks(True)\n"
        "seen = []\n"
        "def callback(statement):\n"
        "    seen.append(statement)\n"
        "    if 'boom' in statement:\n"
        "        raise ValueError('from the callback')\n"
        "class Loud:\n"
        "    def __call__(self, statement):\n"
        "        callback(statement)\n"
        "    def __repr__(self):\n"
        "        return 'Loud()'\n"
        "make = functools.partial(sqlite3.connect, ':memory:')\n"
        "set_it = operator.methodcaller('set_trace_callback', Loud())\n"
        "conns = []\n"
        "for _ in range(2):\n"
        "    conn = make()\n"
        "    set_it(conn)\n"
        "    conns.append(conn)\n"
        "conn = conns[1]\n"
        "conn.execute('create table t (a)')\n"
        "conn.executemany('insert into t values (?)', [(1,), (2,)])\n"
        "conn.execute(\"select 'boom'\")\n"
        "print(seen)\n"
        "print(conn.execute('select a from t').fetchall())\n"
    )
    work.write("program.py", source)
    plain = work.plain(sys.executable, "program.py")
    result = work.python("program.py")
    assert "ValueError: from the callback" in plain.stderr
    assert "insert into t values (2)" in plain.stdout
    assert (result.returncode, result.stdout) == (0, plain.stdout)
    assert result.program_stderr == plain.stderr
    statements = [
        (e["sql"], e.get("n"))
        for e in work.last().io
        if e.get("db") == 2 and "sql" in e
    ]
    assert statements == [
        ("create table t (a)", 1),
        ("BEGIN", 1),
        ("insert into t values (?)", 2),
        ("select ?", 1),
        ("select a from t", 1),
    ]
    # sqlite3 prints the traceback of the callback and reads the source for
    # it inside C code: an `open` with no `read` call.
    line = source.count("\n", 0, source.index("conn.execute(\"select 'boom'")) + 1
    assert [n["what"] for n in work.last().not_collected] == [
        f"io: reads of the 1 file opened at program.py:{line}"
    ]


def test_a_connection_is_not_kept_when_its_thread_goes_quiet(work: Workdir) -> None:
    # Threads that run no Python code of their own after connecting: the
    # second one reports nothing to Ormaos, so its connection is given up.
    source = (
        "import functools, sqlite3, threading, time\n"
        "make = functools.partial(sqlite3.connect, ':memory:')\n"
        "for _ in range(3):\n"
        "    thread = threading.Thread(target=make)\n"
        "    thread.start()\n"
        "    thread.join()\n"
        "time.sleep(1.1)\n"
        "print('ok')\n"
    )
    work.write("program.py", source)
    plain = work.plain(sys.executable, "program.py")
    result = work.python("program.py")
    assert (result.returncode, result.stdout) == (0, "ok\n")
    assert result.program_stderr == plain.stderr
    notes = work.last().not_collected
    assert any(
        "ran no Python code of its own for a second" in n["reason"] for n in notes
    )
    whats = [n["what"] for n in notes]
    assert whats[-1] == "io with no line of user code (3 events: 3 sqlite)"
    assert all(w.startswith("io: the statements of sqlite3") for w in whats[:-1])


def notes_of(work: Workdir, source: str) -> dict[str, str]:
    """Run the program plain and recorded; the same behaviour; the notes."""
    work.write("program.py", source)
    plain = work.plain(sys.executable, "program.py")
    for left in ("made.txt", "printed.txt", "rows.csv"):
        (work.path / left).unlink(missing_ok=True)
    result = work.python("program.py")
    assert plain.returncode == 0, plain.stderr
    assert (result.returncode, result.stdout) == (0, plain.stdout)
    assert result.program_stderr == plain.stderr
    return {n["what"]: n["reason"] for n in work.last().not_collected}


def test_a_file_read_or_written_inside_c_code_is_reported(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    source = (
        "import csv\n"
        "with open('made.txt', 'w') as out:  # written by a call\n"
        "    out.write('a,b\\n1,2\\n')\n"
        "with open('made.txt') as handle:  # iterated\n"
        "    print([line.strip() for line in handle])\n"
        "with open('printed.txt', 'w') as out:  # printed\n"
        "    print('x', file=out)\n"
        "with open('rows.csv', 'w', newline='') as out:  # csv writer\n"
        "    csv.writer(out).writerow([1, 2])\n"
        "with open('rows.csv', newline='') as handle:  # csv reader\n"
        "    print(list(csv.reader(handle)))\n"
        "with open('printed.txt') as handle:  # read by a call\n"
        "    print(handle.read())\n"
    )
    notes = notes_of(work, source)
    # `made.txt` is written by a call and never read by one; `rows.csv` is
    # neither; `printed.txt` is read by a call and never written by one.
    reads, writes = "io: reads of the 1 file", "io: writes to the 1 file"
    assert sorted(notes) == [
        f"{reads} opened at program.py:{line_of(source, 'csv reader')}",
        f"{reads} opened at program.py:{line_of(source, 'iterated')}",
        f"{writes} opened at program.py:{line_of(source, 'printed')}",
        f"{writes} opened at program.py:{line_of(source, 'csv writer')}",
    ]
    assert all("inside C code" in reason for reason in notes.values())
    ops = [(g["op"], g["target"]) for g in groups(work, "r1")]
    assert ("write", "made.txt") in ops and ("read", "printed.txt") in ops
    assert ("read", "made.txt") not in ops and ("write", "rows.csv") not in ops


def test_an_open_that_fails_is_marked(work: Workdir) -> None:
    source = (
        "for name in (__file__, __file__, 'missing.txt', 'missing.txt'):\n"
        "    try:\n"
        "        with open(name) as handle:\n"
        "            handle.read()\n"
        "    except FileNotFoundError:\n"
        "        print('missing')\n"
    )
    notes = notes_of(work, source)
    assert notes == {}
    opens = [e for e in work.last().io if e["op"] == "open"]
    assert [(os.path.basename(e["target"]), e.get("out")) for e in opens] == [
        ("program.py", None),
        ("program.py", None),
        ("missing.txt", "raised"),
        ("missing.txt", "raised"),
    ]
    text = work.cli("io", "r1").stdout
    assert "2x file open missing.txt (read) -> raised  at program.py:3" in text


def test_sockets_are_reported(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    source = (
        "import socket\n"
        "server = socket.socket()\n"
        "server.bind(('127.0.0.1', 0))  # bind\n"
        "server.listen()\n"
        "for _ in range(2):\n"
        "    client = socket.create_connection(server.getsockname())  # connect\n"
        "    client.close()\n"
        "server.close()\n"
    )
    notes = notes_of(work, source)
    assert sorted(notes) == [
        f"io: sockets, at program.py:{line_of(source, 'bind')} (once)",
        f"io: sockets, at program.py:{line_of(source, 'connect')} (2 times)",
    ]
    assert all("sockets are not recorded" in reason for reason in notes.values())


def test_directory_operations_are_reported(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    source = (
        "import os\n"
        "os.mkdir('made')  # mkdir\n"
        "for _ in range(3):\n"
        "    names = os.listdir('.')  # listdir\n"
        "os.rename('made', 'moved'); os.rmdir('moved')  # two\n"
        "print('made' in names)\n"
    )
    notes = notes_of(work, source)
    what = "io: directory and file-system operations, at program.py:"
    assert sorted(notes) == [
        f"{what}{line_of(source, 'mkdir')} (once)",
        f"{what}{line_of(source, 'listdir')} (3 times)",
        f"{what}{line_of(source, 'two')} (2 times)",
    ]


def test_reads_and_writes_on_a_file_descriptor_are_reported(
    work: Workdir, line_of: Callable[[str, str], int]
) -> None:
    source = (
        "import os, subprocess, sys\n"
        "fd = os.open('made.txt', os.O_WRONLY | os.O_CREAT)\n"
        "os.write(fd, b'abc')  # write\n"
        "os.close(fd)\n"
        "fd = os.open('made.txt', os.O_RDONLY)\n"
        "print(os.read(fd, 10))  # read\n"
        "os.close(fd)\n"
        "subprocess.run([sys.executable, '-c', 'pass'], check=True)\n"
    )
    notes = notes_of(work, source)
    what = "io: `os.read` and `os.write`, at program.py:"
    fd_notes = sorted(w for w in notes if w.startswith(what))
    assert fd_notes == [
        f"{what}{line_of(source, 'write')} (once)",
        f"{what}{line_of(source, 'read')} (once)",
    ]


def test_io_with_no_line_of_user_code_is_counted(work: Workdir) -> None:
    source = (
        "import os, threading\n"
        "def nothing():\n"
        "    pass\n"
        "nothing()\n"
        "for _ in range(2):\n"
        "    thread = threading.Thread(target=os.listdir, args=('.',))\n"
        "    thread.start()\n"
        "    thread.join()\n"
    )
    notes = notes_of(work, source)
    assert list(notes) == [
        "io with no line of user code "
        "(2 events: 2 directory and file-system operations)"
    ]


def test_io_can_be_turned_off(work: Workdir) -> None:
    recorded(work, PROGRAM, "--no-io", PLANTED="x")
    doc = ask(work, "io", "r1")
    assert doc["total"] == 0 and doc["note"] == "I/O was not recorded in this recording"
    notes = ask(work, "show")["not_collected"]
    assert {
        "what": "io",
        "reason": "I/O recording was turned off (--no-io, or --only without io)",
        "always": True,
    } in notes


def test_what_io_does_not_record_is_listed(work: Workdir) -> None:
    recorded(work, PROGRAM, PLANTED="x")
    notes = {n["what"]: n["reason"] for n in ask(work, "show")["not_collected"]}
    assert "set_trace_callback" not in notes["io: contents"]
    assert (
        "sets the trace callback"
        in (notes["io: sqlite3 statements, after the program sets a trace callback"])
    )
    assert (
        "csv.reader"
        in notes["io: reads and writes of a file that are not a method call"]
    )
    assert "io: results" in notes and "io: other kinds" in notes


def test_an_internal_error_in_io_recording_changes_nothing(work: Workdir) -> None:
    work.write("program.py", PROGRAM)
    plain = work.plain(sys.executable, "program.py", env={"PLANTED": "x"})
    for name in ("shop.db", "notes.txt"):
        (work.path / name).unlink()
    result = work.python("program.py", env={"PLANTED": "x", "ORMAOS_FAULT": "io"})
    assert (result.returncode, result.stdout) == (plain.returncode, plain.stdout)
    assert result.program_stderr == plain.stderr
    reasons = [note["reason"] for note in work.last().not_collected]
    assert any("internal error in ormaos (RuntimeError at" in r for r in reasons)


def test_the_limit_of_io_events_is_reported(work: Workdir) -> None:
    source = (
        "for n in range(50):\n"
        "    open(__file__).close()\n"
        "    open('other.txt', 'a').close()\n"
    )
    work.write("program.py", source)
    work.python("program.py", env={"ORMAOS_MAX_IO": "10"})
    recording = work.last()
    assert len(recording.io) == 10
    assert any("limit of 10 io events" in n["reason"] for n in recording.not_collected)


HTTP = (
    SERVER
    + """\
import os, urllib.request, urllib.error

SECRET = os.environ["PLANTED"]
KEY = {"X-Key": SECRET}
QUERY = "?token=" + SECRET

def with_urllib():
    request = urllib.request.Request(
        BASE + "/orders/7" + QUERY, data=SECRET.encode(), headers=KEY
    )
    urllib.request.urlopen(request).read()  # urllib
    try:
        urllib.request.urlopen(BASE + "/missing")  # urllib-404
    except urllib.error.HTTPError:
        pass

def with_requests():
    import requests
    requests.get(BASE + "/r", params={"token": SECRET}, headers=KEY)  # requests

def with_httpx():
    import asyncio, httpx
    httpx.post(BASE + "/h" + QUERY, content=SECRET, headers=KEY)  # httpx
    async def later():
        async with httpx.AsyncClient() as client:
            await client.get(BASE + "/missing/async")  # httpx-async
    asyncio.run(later())

for name in sys.argv[1:]:
    globals()["with_" + name]()
server.shutdown()
"""
)


def http_events(work: Workdir, *libraries: str) -> list[dict[str, Any]]:
    planted = f"planted-{secrets.token_hex(8)}"
    work.write("program.py", "import sys\n" + HTTP)
    command = [sys.executable, "program.py", *libraries]
    result = work.cli("run", "--", *command, env={"PLANTED": planted})
    assert result.returncode == 0, result.stderr
    no_secret_in_the_recording(work, planted)
    found = groups(work, "r1", "--kind", "http")
    assert planted not in json.dumps(found)
    assert all(g["scheme"] == "http" and g["host"] == "127.0.0.1" for g in found)
    return found


def test_http_with_urllib(work: Workdir, line_of: Callable[[str, str], int]) -> None:
    first, second = http_events(work, "urllib")
    assert (first["op"], first["target"], first["status"]) == ("POST", "/orders/7", 200)
    assert first["query_string"] == "not recorded"
    assert first["at"]["fn"] == "with_urllib"
    assert first["at"]["line"] == line_of(HTTP, "urllib") + 1
    assert (second["op"], second["target"], second["status"]) == (
        "GET",
        "/missing",
        404,
    )
    assert "query_string" not in second
    text = work.cli("io", "r1", "--kind", "http").stdout
    assert "/orders/7?(not recorded) -> 200  at program.py:" in text


def test_http_with_requests(work: Workdir, line_of: Callable[[str, str], int]) -> None:
    pytest.importorskip("requests")
    (event,) = http_events(work, "requests")
    assert (event["op"], event["target"], event["status"]) == ("GET", "/r", 200)
    assert event["query_string"] == "not recorded"
    assert event["at"]["line"] == line_of(HTTP, "requests") + 1


def test_http_with_httpx(work: Workdir, line_of: Callable[[str, str], int]) -> None:
    pytest.importorskip("httpx")
    first, second = http_events(work, "httpx")
    assert (first["op"], first["target"], first["status"]) == ("POST", "/h", 200)
    assert first["query_string"] == "not recorded"
    assert first["at"]["line"] == line_of(HTTP, "httpx") + 1
    assert (second["op"], second["target"]) == ("GET", "/missing/async")
    assert second["status"] == 404 and second["at"]["fn"].endswith("later")


def test_ormaos_itself_imports_no_http_library(work: Workdir) -> None:
    source = (
        "import sys, sqlite3, urllib.request\n"
        "open(__file__).close()\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] in "
        "('requests', 'httpx', 'urllib3')))\n"
    )
    work.write("program.py", source)
    assert work.python("program.py").stdout == "[]\n"


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("select 1", ("SELECT", None, "select ?")),
        (
            "SELECT a, t1.b FROM t1 WHERE a = 'it''s' AND b = 4.5e+3 AND c = x'ff'",
            ("SELECT", "t1", "SELECT a, t1.b FROM t1 WHERE a = ? AND b = ? AND c = ?"),
        ),
        (
            "INSERT OR REPLACE INTO stock (sku) VALUES ('KBD-0101') -- note 'x'",
            ("INSERT", "stock", "INSERT OR REPLACE INTO stock (sku) VALUES (?)"),
        ),
        (
            "/* who */ UPDATE  stock\n SET n = n - 2 WHERE sku = :sku AND k = ?1",
            (
                "UPDATE",
                "stock",
                "UPDATE stock SET n = n - ? WHERE sku = :sku AND k = ?1",
            ),
        ),
        (
            'SELECT "app_item"."id" FROM "app_item" WHERE "app_item"."name" = "bob"',
            (
                "SELECT",
                "app_item",
                'SELECT "app_item"."id" FROM "app_item" WHERE "app_item"."name" = ?',
            ),
        ),
        (
            "DELETE FROM [my table] WHERE a = 'unclosed",
            ("DELETE", None, "DELETE FROM ? WHERE a = ?"),
        ),
        (
            "CREATE TABLE IF NOT EXISTS t2 (a)",
            ("CREATE", "t2", "CREATE TABLE IF NOT EXISTS t2 (a)"),
        ),
        ("COMMIT", ("COMMIT", None, "COMMIT")),
        ("", ("?", None, "")),
    ],
)
def test_the_shape_of_a_statement(
    sql: str, expected: tuple[str, str | None, str]
) -> None:
    assert sql_shape(sql) == expected


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("PRAGMA key = {key}", "PRAGMA key = ?"),
        ("pragma  KEY={key};", "pragma KEY = ?"),
        ("PRAGMA rekey = {key}", "PRAGMA rekey = ?"),
        ("PRAGMA main.key = {key}", "PRAGMA main.key = ?"),
        ('PRAGMA "main".hexkey = {key}', 'PRAGMA "main".hexkey = ?'),
        ("PRAGMA hexrekey({key})", "PRAGMA hexrekey(?)"),
        ("PRAGMA key = 'a' || {key}", "PRAGMA key = ?"),
        ("PRAGMA /* x */ key = {key} -- y", "PRAGMA key = ?"),
        ("ATTACH DATABASE 'other.db' AS other KEY {key}", None),
        ("PRAGMA " + "x" * 300 + ".key = {key}", None),
        ("PRAGMA key", "PRAGMA key"),
        ("PRAGMA journal_mode = WAL", "PRAGMA journal_mode = WAL"),
        ("PRAGMA key_count = 3", "PRAGMA key_count = ?"),
    ],
)
def test_the_key_of_a_database_is_never_in_the_shape(
    sql: str, text: str | None
) -> None:
    # SQLCipher takes the key as a bare word too: it is a literal, not a name.
    key = f"K{secrets.token_hex(8)}"
    verb, table, shaped = sql_shape(sql.format(key=key))
    assert key not in shaped and key not in str(table)
    if text is not None:
        assert (verb, table, shaped) == ("PRAGMA", None, text)


def test_a_pragma_key_of_the_program_is_not_written(work: Workdir) -> None:
    key = f"K{secrets.token_hex(8)}"
    source = f"""\
import sqlite3

def unlock(conn):
    conn.execute("PRAGMA key = {key}")
    conn.execute("PRAGMA rekey = {key}")

unlock(sqlite3.connect(":memory:"))
"""
    work.write("program.py", source)
    assert work.python("program.py").returncode == 0
    files = [p for p in (work.path / ".ormaos").rglob("*") if p.is_file()]
    written = "".join(file.read_text() for file in files)
    assert "PRAGMA key = ?" in written and "PRAGMA rekey = ?" in written
    said = work.cli("io", "last").stdout + work.cli("show", "--json").stdout
    assert key not in written and key not in said


def test_a_long_statement_is_cut() -> None:
    verb, table, text = sql_shape(
        "SELECT " + ", ".join(f"col{n}" for n in range(200)) + " FROM wide"
    )
    assert (verb, table) == ("SELECT", "wide")
    assert len(text) == 200 and text.endswith("...")
