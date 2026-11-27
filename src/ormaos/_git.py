"""The version of the code that a recording ran: the git commit, and whether
there were uncommitted changes.

It is read by the parent, before the program starts. ``ormaos run`` asks
``git``. A ``with ormaos.record():`` block starts no program inside the
program it records: it reads the commit from the files of ``.git`` and says
that the uncommitted changes were not checked.

What is kept: the commit (a hash), whether there were uncommitted changes, in
how many files, and a hash of those changes, so that two recordings can be
told to have run the same changes. No file name, no branch name, no content.
"""

import hashlib
import os
import re
import subprocess
from typing import Any

_HASH = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
_TIMEOUT = 5.0


def _nothing(reason: str) -> dict[str, Any]:
    return {
        "commit": None,
        "dirty": None,
        "changed_files": None,
        "changes": None,
        "not_read": reason,
    }


def _git(cwd: str, *args: str) -> bytes | None:
    """The output of one read-only git command; None when it failed."""
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"  # `git status` then writes nothing
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=_TIMEOUT,
        check=False,
    )
    return done.stdout if done.returncode == 0 else None


def read(cwd: str) -> dict[str, Any]:
    """Ask git, for ``ormaos run``. Never raises."""
    try:
        inside = _git(cwd, "rev-parse", "--is-inside-work-tree")
        if inside is None or inside.strip() != b"true":
            return _nothing("the working directory is not inside a git repository")
        head = _git(cwd, "rev-parse", "HEAD")
        commit = head.decode("ascii", "replace").strip() if head else ""
        if not _HASH.fullmatch(commit):
            return _nothing("the git repository has no commit")
        out: dict[str, Any] = {**_nothing(""), "commit": commit, "not_read": None}
        status = _git(cwd, "status", "--porcelain")
        if status is None:
            out["not_read"] = "uncommitted changes: `git status` did not answer"
            return out
        lines = [line for line in status.splitlines() if line.strip()]
        out["dirty"] = bool(lines)
        out["changed_files"] = len(lines)
        if lines:
            changed = _git(cwd, "diff", "HEAD")
            if changed is not None:
                digest = hashlib.sha256(status + b"\0" + changed)
                out["changes"] = digest.hexdigest()[:16]
        return out
    except FileNotFoundError:
        return _nothing("`git` was not found")
    except subprocess.TimeoutExpired:
        return _nothing(f"`git` did not answer in {_TIMEOUT:.0f} seconds")
    except Exception as err:
        return _nothing(f"`git` could not be asked ({type(err).__name__})")


def _text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read(4096).strip()


def from_files(cwd: str) -> dict[str, Any]:
    """Read the commit from the files of ``.git``, for a block: no program is
    started. Never raises."""
    unchecked = (
        "uncommitted changes: not checked, because that needs `git` and a "
        "`with ormaos.record():` block starts no program inside yours"
    )
    try:
        folder = os.path.abspath(cwd)
        while not os.path.exists(os.path.join(folder, ".git")):
            parent = os.path.dirname(folder)
            if parent == folder:
                return _nothing("the working directory is not inside a git repository")
            folder = parent
        git = os.path.join(folder, ".git")
        if os.path.isfile(git):  # a worktree or a submodule
            git = os.path.normpath(
                os.path.join(folder, _text(git).removeprefix("gitdir:").strip())
            )
        common = git
        if os.path.isfile(os.path.join(git, "commondir")):
            common = os.path.normpath(
                os.path.join(git, _text(os.path.join(git, "commondir")))
            )
        commit = _text(os.path.join(git, "HEAD"))
        if commit.startswith("ref:"):
            ref = commit.removeprefix("ref:").strip()
            commit = ""
            for base in (git, common):
                if os.path.isfile(os.path.join(base, ref)):
                    commit = _text(os.path.join(base, ref))
                    break
            packed = os.path.join(common, "packed-refs")
            if not commit and os.path.isfile(packed):
                with open(packed, encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        value, _, name = line.strip().partition(" ")
                        if name == ref:
                            commit = value
                            break
        if not _HASH.fullmatch(commit):
            return _nothing("the git commit could not be read from the files of .git")
        return {**_nothing(unchecked), "commit": commit}
    except Exception as err:
        return _nothing(f"the files of .git could not be read ({type(err).__name__})")
