"""The recording says which version of the code ran: the git commit and
whether there were uncommitted changes, read before the program starts.
`show` prints it; `diff` says when the two versions differ."""

import json
import shutil
import subprocess
import sys
from typing import Any

import pytest

from conftest import Workdir, clean_env

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

APP = "def f():\n    return 1\nf()\n"


def git(work: Workdir, *args: str) -> str:
    env = clean_env(
        {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    )
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run(
        ["git", *identity, *args],
        cwd=work.path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def commit(work: Workdir, message: str) -> str:
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", message)
    return git(work, "rev-parse", "HEAD")


def show(work: Workdir, recording: str = "last") -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(work.cli("show", recording, "--json").stdout)
    return doc


def diff(work: Workdir, a: str, b: str) -> tuple[dict[str, Any], list[str]]:
    doc = json.loads(work.cli("diff", a, b, "--json").stdout)
    return doc, work.cli("diff", a, b).stdout.splitlines()


def test_show_and_diff_say_which_code_ran(work: Workdir) -> None:
    git(work, "init", "-q")
    work.write("app.py", APP)
    first = commit(work, "one")

    work.python("app.py")  # r1: the commit, nothing changed
    code = show(work)["context"]["git"]
    assert code == {
        "commit": first,
        "dirty": False,
        "changed_files": 0,
        "changes": None,
        "not_read": None,
    }
    assert f"code: git commit {first[:10]}, no uncommitted changes" in (
        work.cli("show").stdout.splitlines()
    )
    # Reading the version changed nothing in the repository.
    assert git(work, "status", "--porcelain") == ""

    work.python("app.py")  # r2: the same code
    doc, lines = diff(work, "r1", "r2")
    assert doc["code"]["differs"] is False
    assert lines[3] == (
        f"code: the same code version in r1 and r2: git commit {first[:10]}, "
        "no uncommitted changes"
    )

    work.write("app.py", APP + "f()\n")
    work.python("app.py")  # r3: an uncommitted change
    code = show(work)["context"]["git"]
    assert code["commit"] == first and code["dirty"] is True
    assert code["changed_files"] == 1 and len(code["changes"]) == 16
    assert f"code: git commit {first[:10]} with uncommitted changes in 1 file" in (
        work.cli("show").stdout.splitlines()
    )
    doc, lines = diff(work, "r1", "r3")
    assert doc["code"]["differs"] is True
    assert lines[3] == (
        f"code: the two code versions differ: the same git commit {first[:10]}, "
        "and the uncommitted changes are not the same (none in r1, 1 file changed "
        "in r3)"
    )

    work.python("app.py")  # r4: the same uncommitted change
    doc, lines = diff(work, "r3", "r4")
    assert doc["code"]["differs"] is False
    assert lines[3].startswith(
        f"code: the same git commit {first[:10]} and the same uncommitted changes "
    )

    work.write("app.py", APP + "f()\nf()\n")
    work.python("app.py")  # r5: another uncommitted change
    doc, lines = diff(work, "r4", "r5")
    assert doc["code"]["differs"] is True
    assert "the uncommitted changes are not the same" in lines[3]

    second = commit(work, "two")
    work.python("app.py")  # r6: another commit
    doc, lines = diff(work, "r1", "r6")
    assert doc["code"]["differs"] is True
    assert doc["code"]["a"]["commit"] == first
    assert doc["code"]["b"]["commit"] == second
    assert lines[3] == (
        f"code: the two code versions differ: git commit {first[:10]}, no "
        f"uncommitted changes in r1, git commit {second[:10]}, no uncommitted "
        "changes in r6"
    )
    # No file name and no branch name is kept: a hash, a flag and a count.
    header = json.loads(
        (work.path / ".ormaos" / "r6" / "run.jsonl").read_text().splitlines()[0]
    )
    assert set(header["core"]["git"]) == {
        "commit",
        "dirty",
        "changed_files",
        "changes",
        "not_read",
    }


def test_outside_a_repository_the_recording_says_so(work: Workdir) -> None:
    work.write("app.py", APP)
    work.python("app.py", env={"GIT_CEILING_DIRECTORIES": str(work.path.parent)})
    work.python("app.py", env={"GIT_CEILING_DIRECTORIES": str(work.path.parent)})
    doc = show(work)
    reason = "the working directory is not inside a git repository"
    assert doc["context"]["git"]["commit"] is None
    assert doc["context"]["git"]["not_read"] == reason
    assert {
        "what": "the git commit of the code",
        "reason": reason,
        "about": "code",
    } in doc["not_collected"]
    assert f"code: git commit not read ({reason})" in work.cli("show").stdout
    found, lines = diff(work, "r1", "r2")
    assert found["code"]["differs"] is None
    assert found["not_compared"][-1] == {
        "what": "the versions of the code",
        "reason": "no git commit was read in r1 and r2",
    }
    assert lines[-2].endswith(", the versions of the code")
    assert not any(line.startswith("code:") for line in lines)


def test_a_block_reads_the_commit_from_the_files_and_starts_no_program(
    work: Workdir,
) -> None:
    git(work, "init", "-q")
    work.write(
        "block.py",
        "import ormaos, sys\n"
        "started = []\n"
        "def hook(event, args):\n"
        "    if event in ('subprocess.Popen', 'os.system', 'os.posix_spawn'):\n"
        "        started.append(event)\n"
        "sys.addaudithook(hook)\n"
        "with ormaos.record():\n"
        "    pass\n"
        "print('block done', started)\n",
    )
    first = commit(work, "one")
    result = work.plain(sys.executable, "block.py")
    assert result.returncode == 0 and result.stdout == "block done []\n"
    doc = show(work)
    code = doc["context"]["git"]
    assert code["commit"] == first and code["dirty"] is None
    assert "not checked" in code["not_read"] and "starts no program" in code["not_read"]
    assert (
        f"code: git commit {first[:10]}; uncommitted changes not checked"
        in work.cli("show").stdout
    )
    (note,) = [n for n in doc["not_collected"] if n.get("about") == "code"]
    assert note["what"] == "whether the code had uncommitted changes"

    # Packed refs are read too.
    git(work, "pack-refs", "--all")
    work.plain(sys.executable, "block.py")
    assert show(work)["context"]["git"]["commit"] == first
    found, lines = diff(work, "r1", "r2")
    assert found["code"]["differs"] is None
    assert "so the code may differ" in lines[3]
