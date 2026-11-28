"""`with ormaos.record():` records a block of a script or of a notebook cell."""

import json
import secrets
import sys

from conftest import Workdir

APP = """\
import os, subprocess, sys
import ormaos

def before():
    return 1

def work(items):
    try:
        int("x")
    except ValueError:
        pass
    return len(items)

def after():
    return 2

before()
with ormaos.record({options}) as rec:
    print("total", work(["a", "b"]))
    inside = os.environ.get("ORMAOS_DIR")
    {child}
after()
print("name", rec.name, "reason", rec.reason)
print("inside", inside == rec.directory, "left", "ORMAOS_DIR" in os.environ)
"""
CHILD = (
    'subprocess.run([sys.executable, "-c", "def child(n): return n\\nchild(3)"], '
    "check=True)"
)


def app(options: str = "", child: str = "pass") -> str:
    return APP.format(options=options, child=child)


def test_a_block_is_recorded_and_the_script_runs_unchanged(work: Workdir) -> None:
    work.write("app.py", app())
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout.splitlines() == [
        "total 2",
        "name r1 reason None",
        "inside True left False",
    ]
    recording = work.last()
    assert recording.header["mode"] == "record"
    assert recording.header["command"] == [sys.executable, "app.py"]
    assert recording.complete
    # The one thing the block changes in the program is said in the recording.
    (note,) = recording.not_collected
    assert "ORMAOS_DIR, ORMAOS_PATH and ORMAOS_IO in os.environ" in note["reason"]
    # Only what ran inside the block: not `before`, not `after`.
    assert [call["fn"] for call in recording.calls] == ["work"]
    (exc,) = recording.exceptions
    assert exc["type"] == "ValueError" and exc["swallowed"] is True
    (process,) = recording.processes
    assert process.header["started_by"] == "record"

    shown = work.cli("show")
    assert shown.returncode == 0
    lines = shown.stdout.splitlines()
    assert lines[0].startswith("r1 record() block in ")
    assert lines[-1].startswith("next: ormaos exceptions r1:e1")
    doc = json.loads(work.cli("show", "--json").stdout)
    assert doc["complete"] is True and doc["context"]["mode"] == "record"
    assert doc["context"]["exit_code"] is None


def test_python_started_inside_the_block_is_in_the_same_recording(
    work: Workdir,
) -> None:
    work.write("app.py", app(child=CHILD))
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0
    recording = work.last()
    assert recording.number == 1 and recording.complete
    first, second = recording.processes
    assert second.parent == first.index and second.header["started_by"] == "run"
    assert [call["fn"] for call in second.calls] == ["<module>", "child"]


def test_two_blocks_make_two_recordings(work: Workdir) -> None:
    source = """\
import ormaos

def one():
    return 1

def two():
    return 2

with ormaos.record():
    one()
with ormaos.record(summary=True):
    two()
"""
    work.write("app.py", source)
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0
    assert result.stderr.splitlines()[0].startswith("ormaos: r2 record() block in ")
    assert len(result.stderr.splitlines()) <= 5
    names = json.loads(work.cli("list", "--json").stdout)["recordings"]
    assert [entry["recording"] for entry in names] == ["r2", "r1"]
    one = json.loads(work.cli("tree", "r1", "--json").stdout)
    two = json.loads(work.cli("tree", "r2", "--json").stdout)
    assert [node["fn"] for node in one["nodes"]] == ["one"]
    assert [node["fn"] for node in two["nodes"]] == ["two"]


def test_many_blocks_leave_one_hook_and_no_recorder_behind(work: Workdir) -> None:
    # An audit hook and an at-fork hook cannot be removed: a block must not
    # add one of its own, or the program gets slower with every block.
    source = """\
import gc
import os
import sys

added = {"audit": 0, "fork": 0}
real_audit, real_fork = sys.addaudithook, os.register_at_fork

def count_audit(hook):
    added["audit"] += 1
    real_audit(hook)

def count_fork(**hooks):
    added["fork"] += 1
    real_fork(**hooks)

sys.addaudithook, os.register_at_fork = count_audit, count_fork

import ormaos

def work():
    with open(__file__) as handle:
        return len(handle.read())

with ormaos.record():
    work()
first = dict(added)
for _ in range(19):
    with ormaos.record():
        work()

from ormaos._recorder import Recorder

gc.collect()
alive = sum(1 for obj in gc.get_objects() if type(obj) is Recorder)
print(first["audit"], added["audit"] - first["audit"], added["fork"] - first["fork"])
print(alive)
pid = os.fork()
if pid == 0:
    os._exit(0)
os.waitpid(pid, 0)
"""
    work.write("app.py", source)
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0 and result.stderr == ""
    # One audit hook with the first block, none after it; no recorder kept.
    assert result.stdout == "1 0 0\n0\n"
    listed = json.loads(work.cli("list", "--json").stdout)
    assert listed["total"] == 20
    # Every block still recorded its own I/O.
    for name in ("r1", "r20"):
        doc = json.loads(work.cli("io", name, "--json").stdout)
        assert doc["total"] == 2, doc


def test_path_and_io_options(work: Workdir) -> None:
    work.write("data.txt", "x\n")
    source = """\
import ormaos

def read():
    with open("data.txt") as handle:
        text = handle.read()
    return text

with ormaos.record(path="read", io={io}):
    read()
"""
    work.write("app.py", source.format(io=True))
    assert work.plain(sys.executable, "app.py").returncode == 0
    recording = work.last()
    (call,) = recording.calls
    assert len(call["path"]) >= 3
    assert [event["kind"] for event in recording.io] == ["file", "file"]
    assert recording.processes[0].header["capabilities"] == [
        "context",
        "calls",
        "exceptions",
        "path",
        "io",
        "logs",
        "dataframes",
        "tensors",
    ]

    work.write("app.py", source.format(io=False))
    assert work.plain(sys.executable, "app.py").returncode == 0
    recording = work.last()
    assert recording.number == 2 and recording.io == []
    assert "io" not in recording.processes[0].header["capabilities"]


def test_a_block_under_ormaos_run_is_part_of_that_recording(work: Workdir) -> None:
    work.write("app.py", app())
    result = work.python("app.py")

    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        "total 2",
        "name r1 reason already recording",
        "inside True left True",
    ]
    recording = work.last()
    assert recording.number == 1 and recording.header["mode"] == "run"
    fns = [call["fn"] for call in recording.calls]
    assert fns == ["<module>", "before", "work", "after"]


def test_an_exception_of_the_block_goes_through_unchanged(work: Workdir) -> None:
    source = """\
import ormaos

def fail():
    raise KeyError("missing")

try:
    with ormaos.record():
        fail()
except KeyError as err:
    print("caught", type(err).__name__, err.args)
"""
    work.write("app.py", source)
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == "caught KeyError ('missing',)\n"
    recording = work.last()
    assert recording.complete and recording.end is not None
    assert recording.end["raised"] is True
    (call,) = recording.calls
    assert (call["fn"], call["out"]) == ("fail", "raised")
    (exc,) = recording.exceptions
    # It left the block: not swallowed, and no handler was seen in the block.
    assert exc["type"] == "KeyError" and "swallowed" not in exc
    assert exc["end"] == "no_handler_seen" and "handled" not in exc


def test_fail_open_when_the_recording_cannot_be_made(work: Workdir) -> None:
    work.write("not-a-folder", "")
    source = """\
import ormaos

def work():
    return 1

with ormaos.record(root="not-a-folder") as rec:
    print("ran", work())
print("name", rec.name, "reason", rec.reason)
"""
    work.write("app.py", source)
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout.splitlines()[0] == "ran 1"
    assert result.stdout.splitlines()[1].startswith("name None reason cannot start (")
    assert not (work.path / ".ormaos").exists()


def test_the_environment_of_the_program_comes_back_as_it_was(work: Workdir) -> None:
    source = """\
import os, sys
import ormaos

def work():
    return 1

os.environ["ORMAOS_DIR"] = "/the/program/set/this"
os.environ["ORMAOS_PATH"] = ""
os.environ.pop("ORMAOS_IO", None)
os.environ["ORMAOS_ONLY"] = "kept"
before = dict(os.environ)

with ormaos.record({options}) as rec:
    work()
    during = {{name: os.environ.get(name) for name in before | {{"ORMAOS_IO": 0}}}}
print("recorded", rec.name)
print("set during", during["ORMAOS_DIR"] == rec.directory, during["ORMAOS_IO"])
print("same after", dict(os.environ) == before)

try:
    with ormaos.record():
        raise KeyError("x")
except KeyError:
    pass
print("same after an exception", dict(os.environ) == before)
print("unset stays unset", "ORMAOS_IO" not in os.environ)
print("empty stays empty", os.environ["ORMAOS_PATH"] == "")
"""
    work.write("app.py", source.format(options='path="work", io=False'))
    result = work.plain(sys.executable, "app.py")
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout.splitlines() == [
        "recorded r1",
        "set during True 0",
        "same after True",
        "same after an exception True",
        "unset stays unset True",
        "empty stays empty True",
    ]
    # Said in the recording, and shown by `show`.
    doc = json.loads(work.cli("show", "r1", "--json").stdout)
    (note,) = [
        n for n in doc["not_collected"] if n["what"].endswith("environment is changed")
    ]
    assert "ORMAOS_DIR, ORMAOS_PATH and ORMAOS_IO" in note["reason"]
    assert "put back" in note["reason"] and "removed if it had none" in note["reason"]
    assert "not collected: the block as it runs without ormaos" in (
        work.cli("show", "r1").stdout
    )

    # A block that cannot record changes nothing either.
    work.write("not-a-folder", "")
    work.write("app.py", source.format(options='root="not-a-folder"'))
    result = work.plain(sys.executable, "app.py")
    assert result.stdout.splitlines()[0] == "recorded None"
    assert result.stdout.splitlines()[2:] == [
        "same after True",
        "same after an exception True",
        "unset stays unset True",
        "empty stays empty True",
    ]


def test_a_notebook_cell_is_user_code(work: Workdir) -> None:
    # IPython and Jupyter compile each cell under a name like this one.
    source = """\
import ormaos

cell = '''
def in_cell(n):
    return n + 1

with ormaos.record():
    in_cell(1)
'''
exec(compile(cell, "<ipython-input-3-0123abcd>", "exec"), globals())
"""
    work.write("app.py", source)
    result = work.plain(sys.executable, "app.py")

    assert result.returncode == 0 and result.stderr == ""
    (call,) = work.last().calls
    assert call["fn"] == "in_cell" and call["file"] == "<ipython-input-3-0123abcd>"


def test_no_value_of_the_block_reaches_the_recording(work: Workdir) -> None:
    planted = f"planted-{secrets.token_hex(10)}"
    source = """\
import os, sys
import ormaos

def keep(value):
    try:
        raise ValueError(value)
    except ValueError:
        return value

with ormaos.record(path="keep"):
    keep(sys.argv[1])
    keep(os.environ["PLANTED_VARIABLE"])
"""
    work.write("app.py", source)
    result = work.plain(
        sys.executable, "app.py", planted, env={"PLANTED_VARIABLE": planted}
    )

    assert result.returncode == 0
    files = [p for p in (work.path / ".ormaos").rglob("*") if p.is_file()]
    assert len(files) >= 3
    for file in files:
        assert planted not in file.read_text(encoding="utf-8"), file.name
    assert "PLANTED_VARIABLE" in work.last().header["env_names"]
