"""Values are recorded only when a person asks (`ormaos run --values`,
`ormaos.record(values=True)`), cut at a size limit, with likely secrets
written as `***`."""

import json
import secrets
import sys
from typing import Any

from conftest import Workdir
from ormaos._values import MASK, mask_text, secret_name

SECRETS = ("by_name", "in_dict", "url_user", "url_pass", "pair", "random", "bearer")
SECRETS += ("returned",)


def make_values() -> dict[str, str]:
    """Fake values, made at run time so no secret-looking text is in the repo."""
    made = {name: f"s{secrets.token_hex(4)}" for name in SECRETS}
    made["random"] = secrets.token_hex(20)
    made["plain"] = f"customer-{secrets.token_hex(3)}"
    return made


def program(made: dict[str, str]) -> str:
    return f"""\
import sys


class Order:
    pass


def login(user, password, options, order):
    return len(user)


def connect(url, attempt, ratio, flag, nothing):
    try:
        raise ConnectionError("refused for {made["plain"]} password={made["pair"]} x")
    except ConnectionError:
        return [attempt, "{made["plain"]}"]


def send(value, header, text):
    return None


def session_token():
    return "{made["returned"]}"


options = {{"api_key": "{made["in_dict"]}", "n": 2}}
login("{made["plain"]}", "{made["by_name"]}", options, Order())
url = "https://{made["url_user"]}:{made["url_pass"]}@db.example.com/x"
connect(url, 3, 2.5, True, None)
send("{made["random"]}", "Bearer {made["bearer"]}", "word " * 100)
session_token()
print("done")
"""


def asked(work: Workdir, *args: str) -> dict[str, Any]:
    answer = work.cli(*args, "--json")
    assert answer.returncode == 0 and answer.stderr == "", answer.stderr
    doc: dict[str, Any] = json.loads(answer.stdout)
    return doc


def nodes(work: Workdir) -> dict[str, dict[str, Any]]:
    tree = asked(work, "tree", "last", "--depth", "5")
    return {node["fn"]: node for node in tree["nodes"]}


def everything_written(work: Workdir) -> str:
    files = [p for p in (work.path / ".ormaos").rglob("*") if p.is_file()]
    written = "\n".join(file.read_text(encoding="utf-8") for file in files)
    for verb in (("show",), ("show", "--full"), ("tree", "last"), ("list",)):
        for flags in ((), ("--json",)):
            written += work.cli(*verb, *flags).stdout
    return written + work.cli("exceptions", "last:e1").stdout


def test_without_the_option_no_value_is_recorded(work: Workdir) -> None:
    made = make_values()
    work.write("app.py", program(made))
    result = work.python("app.py")
    assert result.returncode == 0 and result.stdout == "done\n"

    written = everything_written(work)
    for name, value in made.items():
        assert value not in written, name
    doc = asked(work, "show")
    assert doc["context"]["values"] == {"recorded": False}
    (process,) = doc["context"]["processes"]
    assert "values" not in process["capabilities"]
    assert work.last().processes[0].header["values"] is False
    assert all("value" not in shape for shape in nodes(work)["login"]["args"].values())
    assert "values: recorded" not in work.cli("show").stdout


def test_with_the_option_values_are_recorded_and_likely_secrets_are_masked(
    work: Workdir,
) -> None:
    made = make_values()
    work.write("app.py", program(made))
    plain = work.plain(sys.executable, "app.py")
    result = work.cli("run", "--values", "--", sys.executable, "app.py")
    assert result.returncode == plain.returncode == 0
    assert result.stdout == plain.stdout == "done\n"
    assert result.program_stderr == plain.stderr

    # The recording says that it holds values.
    header = work.last().processes[0].header
    assert header["values"]["recorded"] is True and "***" in header["values"]["masked"]
    assert header["capabilities"][-1] == "values"
    doc = asked(work, "show")
    assert doc["context"]["values"]["recorded"] is True
    assert "values: recorded in this recording (cut at 200 characters, " in (
        work.cli("show").stdout
    )
    kept = {n["what"]: n["reason"] for n in doc["not_collected"]}
    assert "values" not in kept
    assert (
        "made with --values"
        in (kept["values of other types, and what is past the size limit"])
    )

    found = nodes(work)
    login = found["login"]["args"]
    assert login["user"] == {"type": "str", "len": 15, "value": made["plain"]}
    assert (login["password"]["value"], login["password"]["masked"]) == (MASK, "name")
    assert login["options"]["value"] == {"api_key": MASK, "n": 2}
    assert "value" not in login["order"]  # another type: its shape only
    assert found["login"]["ret"]["value"] == 15
    connect = found["connect"]["args"]
    assert connect["url"]["value"] == f"https://{MASK}@db.example.com/x"
    assert [connect[name]["value"] for name in ("attempt", "ratio", "flag")] == [
        3,
        2.5,
        True,
    ]
    assert connect["nothing"]["value"] is None
    assert found["connect"]["ret"]["value"] == [3, made["plain"]]
    send = found["send"]["args"]
    assert send["value"]["value"] == MASK
    assert send["header"]["value"] == f"Bearer {MASK}"
    # Cut at the size limit, and said so.
    assert send["text"]["value"] == ("word " * 100)[:200] + "...[500 characters]"
    assert found["session_token"]["ret"]["value"] == MASK

    detail = asked(work, "exceptions", "last:e1")
    assert detail["message_value"] == f"refused for {made['plain']} password={MASK} x"
    text = work.cli("tree", "last", "--depth", "5").stdout
    assert f'login(user: str[15]="{made["plain"]}", password: str[9]="***", ' in text
    assert "value" in asked(work, "tree", "last")["program_data"]["fields"]

    # No planted secret is in any file of the recording, or in any answer.
    written = everything_written(work)
    assert made["plain"] in written
    for name in SECRETS:
        assert made[name] not in written, name


def test_record_takes_values_and_the_default_is_off(work: Workdir) -> None:
    made = make_values()
    source = (
        "import ormaos\n"
        "def f(user, token):\n    return user\n"
        "with ormaos.record({option}):\n"
        f"    f('{made['plain']}', '{made['by_name']}')\n"
    )
    work.write("app.py", source.format(option=""))
    assert work.plain(sys.executable, "app.py").returncode == 0
    assert made["plain"] not in everything_written(work)

    work.write("app.py", source.format(option="values=True"))
    assert work.plain(sys.executable, "app.py").returncode == 0
    args = nodes(work)["f"]["args"]
    assert args["user"]["value"] == made["plain"] and args["token"]["value"] == MASK
    assert made["by_name"] not in everything_written(work)


def test_values_is_not_a_capability_of_only(work: Workdir) -> None:
    work.write("app.py", "print('ran')\n")
    answer = work.cli("run", "--only", "values", "--", sys.executable, "app.py")
    assert answer.returncode != 0 and "--values" in answer.stderr
    assert "Traceback" not in answer.stderr and "ran" not in answer.stdout


def test_an_internal_error_while_writing_a_value_changes_nothing(
    work: Workdir,
) -> None:
    work.write("app.py", program(make_values()))
    env = {"ORMAOS_FAULT": "values"}
    result = work.cli("run", "--values", "--", sys.executable, "app.py", env=env)
    assert (result.returncode, result.stdout) == (0, "done\n")
    reasons = [note["reason"] for note in work.last().not_collected]
    assert any("internal error in ormaos (RuntimeError at " in r for r in reasons)


def test_what_the_mask_takes_and_what_it_leaves() -> None:
    short = secrets.token_hex(4)
    long = secrets.token_hex(24)
    for name in ("token", "API_KEY", "db_password", "client_secret", "Authorization"):
        assert secret_name(name), name
    for name in ("user", "count", "monkey_patch", "label"):
        assert not secret_name(name), name
    assert mask_text(f"postgres://app:{short}@db/x") == f"postgres://{MASK}@db/x"
    assert mask_text(f"retry token={short}, host=db") == f"retry token={MASK}, host=db"
    assert mask_text(f"id {long} end") == f"id {MASK} end"
    plain = "order 17 of customer ana was not found in warehouse-north"
    assert mask_text(plain) == plain
