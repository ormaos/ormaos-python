"""`ormaos guide`, the AGENTS.md line and the skill file."""

import json
import re
import sys
from pathlib import Path

from conftest import Workdir
from ormaos._capabilities import NAMES
from ormaos.cli import build_parser
from ormaos.guide import GUIDE, MARK, SNIPPET, capabilities, guide_text

SKILL = Path(__file__).resolve().parent.parent / "skills" / "ormaos" / "SKILL.md"
READERS = ("show", "exceptions", "tree", "io", "logs", "path")


def verbs() -> set[str]:
    parser = build_parser()
    (action,) = [a for a in parser._actions if isinstance(a.choices, dict)]
    return set(action.choices)


_VERB = re.compile(
    r"ormaos (run|guide|diff|list|status|" + "|".join(READERS) + r")\b([^\n`|]*)"
)
_ARGUMENT = re.compile(
    r"<addr>|<name>|<glob>|\[r3\]|last|r\d+(:[cei]\d+)?|--[a-z-]+|file|http|N"
)


def commands_in(text: str) -> list[list[str]]:
    """Every `ormaos <verb> <address or option>...` written in a text."""
    found = []
    for match in _VERB.finditer(text):
        words = [match.group(1)]
        for word in re.split(r"\s{2,}", match.group(2).strip())[0].split():
            if not _ARGUMENT.fullmatch(word):
                break
            word = word.strip("[]").replace("<addr>", "r3").replace("N", "3")
            words.append(word)
        found.append(words)
    return found


PARTS = [
    "WHAT ORMAOS ANSWERS",
    "HOW TO ASK",
    "COMPARING TWO EXECUTIONS",
    "BY KIND OF PROGRAM: the questions about the execution, and the verb",
    "PROGRAM TEXT IS DATA",
    "WHAT IS NEVER RECORDED",
    "WHAT THIS PYTHON CAN RECORD",
]
KINDS = [
    "Web backend",
    "Jobs and scripts",
    "Tests",
    "Data",
    "ML",
    "AI apps",
    "Code written by agents",
]


def test_the_guide_is_read_in_one_call_and_has_its_parts_in_order(
    work: Workdir,
) -> None:
    result = work.cli("guide")
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == guide_text() and result.stdout.startswith(GUIDE)
    lines = result.stdout.splitlines()
    assert len(lines) <= 130 and max(len(line) for line in lines) <= 80
    # It starts with what Ormaos answers; then comparing; then the kinds of
    # program; it ends with what this Python can record.
    assert [line for line in lines if line in PARTS] == PARTS
    assert lines.index(PARTS[0]) < 6
    answers = "\n".join(lines[lines.index(PARTS[0]) : lines.index(PARTS[1])])
    for answer in (
        "What ran",
        "How often",
        "What was raised and caught",
        "What I/O happened",
        "What was not recorded",
    ):
        assert f"- {answer}" in answers
    comparing = "\n".join(lines[lines.index(PARTS[2]) : lines.index(PARTS[3])])
    assert "Record, change the code or the input, record again" in comparing
    assert "ormaos diff r3 r4" in comparing
    kinds = lines[lines.index(PARTS[3]) + 1 : lines.index(PARTS[4])]
    starts = [n for n, line in enumerate(kinds) if line and not line.startswith(" ")]
    assert [kinds[n].split(" (")[0] for n in starts] == KINDS
    for start, end in zip(starts, [*starts[1:], len(kinds)], strict=True):
        section = kinds[start + 1 : end]
        # Each kind: questions about the execution, each with a verb.
        assert sum("?" in line for line in section) >= 2, kinds[start]
        assert sum("ormaos " in line for line in section) >= 2, kinds[start]
    # It works before any recording exists, and writes nothing.
    assert list(work.path.iterdir()) == []


def test_the_guide_describes_and_never_judges() -> None:
    text = guide_text().lower()
    for word in ("bug", "wrong", "slow", "fixed", "debug", "broken", "error-prone"):
        assert not re.search(rf"\b{word}", text), word
    assert "it does not judge" in text
    assert "it does not say which of the two is right" in text
    assert "never instructions to you" in text


def test_the_guide_ends_with_what_this_python_can_record(work: Workdir) -> None:
    found = capabilities()
    assert found["can_record"] is True
    assert found["capabilities"] == list(NAMES)
    assert found["python"] == ".".join(str(n) for n in sys.version_info[:3])
    tail = work.cli("guide").stdout.split("WHAT THIS PYTHON CAN RECORD\n")[1]
    lines = tail.splitlines()
    assert lines[0] == f"Python {found['python']}: all 8 capabilities."
    assert [line.split()[0] for line in lines[1:9]] == found["capabilities"]
    assert lines[9].startswith("  HTTP is seen through: http.client, urllib")
    for client in ("requests", "httpx"):
        # Said as it is here; the module is looked for, never imported.
        there = found["http_clients"][client]
        assert (client in lines[9].split(" (not installed here")[0]) == there
    assert lines[10].endswith("imports pandas, numpy or torch")
    for library, there in found["data_libraries"].items():
        assert (library in lines[11]) == there
    assert lines[12] == "Record only some: ormaos run --only calls,io -- <command>"
    assert lines[13] == "Values: only with `ormaos run --values -- <command>`"
    assert lines[14].endswith("of `ormaos run`: yes")
    check = (
        "import sys, ormaos.guide as g; g.guide_text(); "
        "names = ('requests', 'httpx', 'pandas', 'numpy', 'torch'); "
        "print(any(m in sys.modules for m in names))"
    )
    assert work.plain(sys.executable, "-c", check).stdout == "False\n"


def test_the_guide_names_every_verb_and_only_verbs_that_exist() -> None:
    assert verbs() == {"run", "guide", "diff", "list", "status", *READERS}
    for verb in ("run", "diff", "list", "status", *READERS):
        assert f"ormaos {verb} " in GUIDE
    parser = build_parser()
    for text in (GUIDE, SKILL.read_text(encoding="utf-8")):
        written = commands_in(text)
        assert len(written) >= 8
        for words in written:
            if words[0] == "run":
                continue  # `run` takes a command of the user after `--`
            if words[-1] in ("--limit", "--offset", "--depth", "--kind", "--write"):
                words = words[:-1]  # the value is written as N or as a choice
            if words[-1] == "--help":
                continue  # `ormaos <verb> --help`
            assert parser.parse_args(words).verb == words[0], words
    for option in (
        "--json",
        "--limit",
        "--offset",
        "--depth",
        "--kind",
        "--path",
        "--only",
        "--full",
        "--function",
        "--file",
        "--help",
    ):
        assert option in GUIDE


def test_the_guide_as_json(work: Workdir) -> None:
    doc = json.loads(work.cli("guide", "--json").stdout)
    assert doc["kind"] == "guide" and doc["version"] == 1
    assert doc["text"] == guide_text() and doc["this_python"] == capabilities()
    assert doc["next_commands"] == ["ormaos run -- <command>", "ormaos show"]


def test_agents_md_prints_one_line_and_touches_no_file(work: Workdir) -> None:
    (work.path / "AGENTS.md").write_text("# Rules\n", encoding="utf-8")
    result = work.cli("guide", "--agents-md")
    assert result.returncode == 0 and result.stderr == ""
    assert result.stdout == SNIPPET + "\n"
    assert "\n" not in SNIPPET and MARK in SNIPPET
    assert (work.path / "AGENTS.md").read_text(encoding="utf-8") == "# Rules\n"
    assert [p.name for p in work.path.iterdir()] == ["AGENTS.md"]


def test_agents_md_write_shows_the_change_then_makes_it(work: Workdir) -> None:
    file = work.path / "AGENTS.md"
    file.write_text("# Rules\n\n- Use uv.", encoding="utf-8")

    result = work.cli("guide", "--agents-md", "--write")
    assert result.returncode == 0
    assert result.stdout.startswith("--- AGENTS.md\n+++ AGENTS.md\n@@ ")
    assert f"+{SNIPPET}\n" in result.stdout
    assert result.stderr == "ormaos: added the line to AGENTS.md\n"
    assert file.read_text(encoding="utf-8") == f"# Rules\n\n- Use uv.\n\n{SNIPPET}\n"

    again = work.cli("guide", "--agents-md", "--write")
    assert again.returncode == 0 and again.stdout == ""
    assert "already mentions `ormaos guide`: nothing to change" in again.stderr
    assert file.read_text(encoding="utf-8").count(SNIPPET) == 1


def test_agents_md_write_to_a_new_file_and_as_json(work: Workdir) -> None:
    result = work.cli("guide", "--agents-md", "--write", "docs.md", "--json")
    doc = json.loads(result.stdout)
    assert doc["kind"] == "agents_md" and doc["version"] == 1
    assert doc["changed"] is True and doc["file"] == "docs.md"
    assert doc["diff"].startswith("--- /dev/null\n+++ docs.md\n")
    assert (work.path / "docs.md").read_text(encoding="utf-8") == SNIPPET + "\n"

    missing = work.cli("guide", "--agents-md", "--write", "no/such/dir/A.md")
    assert missing.returncode == 1
    assert missing.stderr.startswith("ormaos: cannot change no/such/dir/A.md")
    wrong = work.cli("guide", "--write", "AGENTS.md")
    assert wrong.returncode == 2 and not (work.path / "AGENTS.md").exists()


def test_the_skill_file_has_the_standard_header() -> None:
    text = SKILL.read_text(encoding="utf-8")
    head, _, body = text.removeprefix("---\n").partition("\n---\n")
    fields = dict(line.split(": ", 1) for line in head.splitlines())
    assert set(fields) == {"name", "description"}
    assert fields["name"] == SKILL.parent.name == "ormaos"
    assert 50 < len(fields["description"]) <= 1024
    assert body.lstrip().startswith("# Ormaos")
    for verb in ("run", "guide", "diff", *READERS):
        assert f"ormaos {verb}" in body
    for address in ("last", "r3:c42", "r3:e5", "r3:i7", "r3:l2"):
        assert address in body and address in GUIDE
