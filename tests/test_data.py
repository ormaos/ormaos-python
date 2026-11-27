"""`dataframes` and `tensors`: what a frame, an array or a tensor looked like
at each call, and never a cell or a number of it.

The libraries are in the `data` dependency group (`uv sync --group data`).
Without one of them its tests are skipped, unless `ORMAOS_DATA_REQUIRED` is
set (CI sets it on every Python version).
"""

import importlib.util
import json
import os
import secrets
import sys
from typing import Any

import pytest

from conftest import Result, Workdir


def need(*modules: str) -> None:
    for module in modules:
        if importlib.util.find_spec(module) is None:
            message = f"{module} is not installed (uv sync --group data)"
            if os.environ.get("ORMAOS_DATA_REQUIRED"):
                pytest.fail(message)
            pytest.skip(message)


def asked(work: Workdir, *args: str) -> dict[str, Any]:
    answer = work.cli(*args, "--json")
    assert answer.returncode == 0 and answer.stderr == "", answer.stderr
    doc: dict[str, Any] = json.loads(answer.stdout)
    return doc


def record(
    work: Workdir,
    source: str,
    *args: str,
    options: tuple[str, ...] = (),
    env: dict[str, str] | None = None,
) -> Result:
    work.write("app.py", source)
    plain = work.plain(sys.executable, "app.py", *args)
    command = (sys.executable, "app.py", *args)
    result = work.cli("run", *options, "--", *command, env=env)
    # The program computes and prints the same, with and without Ormaos.
    assert result.returncode == plain.returncode == 0, result.stderr
    assert result.stdout == plain.stdout and plain.stdout
    assert result.program_stderr == plain.stderr
    return result


def nodes(work: Workdir, recording: str = "last") -> dict[str, dict[str, Any]]:
    tree = asked(work, "tree", recording, "--depth", "9")
    return {node["fn"]: node for node in tree["nodes"]}


def no_planted_value(work: Workdir, *planted: str) -> None:
    for file in (work.path / ".ormaos").rglob("*"):
        if file.is_file():
            content = file.read_bytes()
            for value in planted:
                assert value.encode() not in content, (value, file.name)
    for verb in (("show",), ("tree", "last"), ("show", "--full")):
        for flags in ((), ("--json",)):
            said = work.cli(*verb, *flags).stdout
            for value in planted:
                assert value not in said, (value, verb)


def notes(work: Workdir) -> dict[str, str]:
    return {n["what"]: n["reason"] for n in asked(work, "show")["not_collected"]}


FRAMES = """\
import sys

import pandas as pd


def clean(frame, label):
    return frame.dropna()


def total(amounts):
    return float(amounts.sum())


rows = int(sys.argv[2])
frame = pd.DataFrame(
    {
        "customer": [sys.argv[1], None, "c", "d"][:rows],
        "amount": [1.5, 271828.25, None, 4.0][:rows],
        "count": [1, 2, 3, 4][:rows],
    }
)
kept = clean(frame, "first")
print(len(kept), total(kept["amount"]))
"""


def test_a_dataframe_has_rows_columns_dtypes_and_nulls_and_no_cell(
    work: Workdir,
) -> None:
    need("pandas")
    planted = f"planted-{secrets.token_hex(10)}"
    record(work, FRAMES, planted, "4")

    found = nodes(work)
    frame = found["clean"]["args"]["frame"]
    assert (frame["type"], frame["rows"], frame["cols"]) == ("pandas.DataFrame", 4, 3)
    assert [c["name"] for c in frame["columns"]] == ["customer", "amount", "count"]
    assert [c["nulls"] for c in frame["columns"]] == [1, 1, 0]
    dtypes = [c["dtype"] for c in frame["columns"]]
    assert dtypes[0] in ("object", "str") and dtypes[1:] == ["float64", "int64"]
    returned = found["clean"]["ret"]
    assert returned["rows"] == 2
    assert [c["nulls"] for c in returned["columns"]] == [0, 0, 0]
    series = found["total"]["args"]["amounts"]
    assert series == {
        "type": "pandas.Series",
        "rows": 2,
        "dtype": "float64",
        "name": "amount",
        "nulls": 0,
    }

    text = work.cli("tree", "last").stdout
    assert "clean(frame: DataFrame[4x3], label: str[5]) -> DataFrame[2x3]" in text
    assert "frame: 4 rows x 3 columns: customer " in text
    assert "amount float64 1 null, count int64 0 null" in text
    assert "returned: 2 rows x 3 columns: " in text
    shown = asked(work, "show")
    assert shown["counts"]["dataframes"] == 3 and shown["counts"]["tensors"] == 0
    assert "dataframes: a DataFrame or Series was an argument or a result 3 times" in (
        work.cli("show").stdout
    )
    # Column names are text of the program; no cell is anywhere.
    assert "args" in asked(work, "tree", "last")["program_data"]["fields"]
    no_planted_value(work, planted, "271828")


def test_diff_names_the_first_call_where_a_frame_is_not_the_same(
    work: Workdir,
) -> None:
    need("pandas")
    record(work, FRAMES, "ana", "4")
    record(work, FRAMES, "ana", "3")
    record(work, FRAMES, "bia", "3")

    doc = asked(work, "diff", "r1", "r2")
    assert doc["data"]["compared"] is True and doc["data"]["differ"] >= 1
    places = [(d["fn"], d["value"]) for d in doc["data"]["differences"]]
    assert places == [("clean", "frame"), ("clean", "return"), ("total", "amounts")]
    first = doc["data"]["differences"][0]["first_difference"]
    assert (first["nth"], first["a"]["address"]) == (1, "r1:c2")
    assert first["a"]["described"].startswith("4 rows x 3 columns: ")
    assert first["b"]["described"].startswith("3 rows x 3 columns: ")
    text = work.cli("diff", "r1", "r2").stdout
    line = next(ln for ln in text.splitlines() if ln.startswith("data: "))
    assert "the same in both" not in line
    assert "4 rows" in text and "3 rows" in text
    # Other cells, the same rows, columns, dtypes and nulls: nothing to say.
    same = asked(work, "diff", "r2", "r3")
    assert same["data"]["differ"] == 0 and same["data"]["differences"] == []


def test_a_frame_past_the_size_limit_has_no_null_count_and_a_note(
    work: Workdir,
) -> None:
    need("pandas")
    record(work, FRAMES, "ana", "4", env={"ORMAOS_MAX_CELLS": "8"})
    frame = nodes(work)["clean"]["args"]["frame"]
    assert (frame["rows"], frame["cols"]) == (4, 3)
    assert frame["nulls_skipped"] == "size"
    assert all("nulls" not in column for column in frame["columns"])
    # The frame that came back has 6 cells: counted.
    assert "nulls_skipped" not in nodes(work)["clean"]["ret"]
    reason = notes(work)["dataframes: nulls per column of the largest frames"]
    assert "ORMAOS_MAX_CELLS" in reason
    assert "nulls not counted" in work.cli("tree", "last").stdout


def test_dataframes_left_out_are_said_in_not_collected(work: Workdir) -> None:
    need("pandas")
    record(work, FRAMES, "ana", "4", options=("--only", "calls"))
    frame = nodes(work)["clean"]["args"]["frame"]
    assert "rows" not in frame and "columns" not in frame
    assert asked(work, "show")["counts"]["dataframes"] == 0
    assert "`dataframes` was not among the capabilities" in notes(work)["dataframes"]


ARRAYS = """\
import sys

import numpy as np


def scale(values, factor):
    return values * factor


def count(flags, big):
    return int(flags.sum())


values = np.array([[1.5, float(sys.argv[1]), 3.0], [4.0, 77.125, 271828.25]])
scaled = scale(values, 2.0)
print(scaled.shape, count(scaled > 3, np.zeros(50)))
"""


def test_an_array_has_shape_dtype_and_health_and_no_number(work: Workdir) -> None:
    need("numpy")
    record(work, ARRAYS, "nan")
    found = nodes(work)
    values = found["scale"]["args"]["values"]
    assert values == {
        "type": "numpy.ndarray",
        "shape": [2, 3],
        "dtype": "float64",
        "health": {"nan": 1, "inf": 0, "min": 1.5, "max": 271828.25},
        "nonfinite": True,
    }
    assert found["scale"]["ret"]["health"]["nan"] == 1
    flags = found["count"]["args"]["flags"]
    assert (flags["shape"], flags["dtype"]) == ([2, 3], "bool")

    text = work.cli("tree", "last").stdout
    assert "scale(values: ndarray[2x3 float64], factor: float) -> " in text
    assert "values: shape 2x3, float64, nan 1, inf 0, min 1.5, max 271828" in text
    shown = asked(work, "show")
    assert shown["counts"]["tensors"] == 4
    assert shown["counts"]["tensors_nonfinite"] == 2
    first = shown["tensors_nonfinite"][0]
    assert (first["fn"], first["args"]) == ("scale", ["values", "return"])
    overview = work.cli("show").stdout
    assert "tensors: an array or a tensor was an argument or a result 4 times, " in (
        overview
    )
    assert "2 with NaN or inf: values, return of scale at app.py:6" in overview
    assert f"ormaos tree {first['address']}" in shown["next_commands"]
    # Smallest and largest are numbers of the data, and said so; no other
    # number of the array is written.
    no_planted_value(work, "77.125", "154.25")
    reason = notes(work)["tensors: the numbers"]
    assert "those two are numbers of the data" in reason


def test_diff_says_where_nan_first_appears(work: Workdir) -> None:
    need("numpy")
    record(work, ARRAYS, "2.5")
    record(work, ARRAYS, "nan")
    doc = asked(work, "diff", "r1", "r2")
    assert doc["data"]["differ"] >= 1
    places = [(d["fn"], d["value"]) for d in doc["data"]["differences"]]
    assert places == [("scale", "values"), ("scale", "return")]
    assert (
        "return of scale at app.py:6, call 1: " in work.cli("diff", "r1", "r2").stdout
    )
    text = work.cli("diff", "r1", "r2").stdout
    assert "nan 0" in text and "nan 1" in text
    for word in ("wrong", "fixed", "broken", "should"):
        assert word not in text.lower()


def test_an_array_past_the_size_limit_has_no_health_and_a_note(work: Workdir) -> None:
    need("numpy")
    record(work, ARRAYS, "nan", env={"ORMAOS_MAX_ELEMENTS": "10"})
    found = nodes(work)
    big = found["count"]["args"]["big"]
    assert big == {
        "type": "numpy.ndarray",
        "shape": [50],
        "dtype": "float64",
        "health_skipped": "size",
    }
    assert "health" in found["scale"]["args"]["values"]
    reason = notes(work)["tensors: numeric health of the largest arrays"]
    assert "ORMAOS_MAX_ELEMENTS" in reason
    assert (
        "big: shape 50, float64, health not computed (over the size limit)"
        in work.cli("tree", "last").stdout
    )


TENSORS = """\
import sys

import torch


def forward(batch, weight):
    return batch @ weight


def loss(output, scale):
    return (output * scale).mean()


batch = torch.tensor([[1.5, 2.0], [float(sys.argv[1]), 271828.25]])
weight = torch.nn.Parameter(torch.ones(2, 1, dtype=torch.float64).float())
out = forward(batch, weight)
print(tuple(out.shape), bool(torch.isnan(loss(out, 0.5))))
"""


def test_a_tensor_has_shape_dtype_device_and_health_and_no_number(
    work: Workdir,
) -> None:
    need("torch")
    record(work, TENSORS, "inf")
    found = nodes(work)
    batch = found["forward"]["args"]["batch"]
    assert batch == {
        "type": "torch.Tensor",
        "shape": [2, 2],
        "dtype": "float32",
        "device": "cpu",
        "health": {"nan": 0, "inf": 1, "min": 1.5, "max": "inf"},
        "nonfinite": True,
    }
    weight = found["forward"]["args"]["weight"]
    assert weight["type"] == "torch.nn.parameter.Parameter"
    assert (weight["shape"], weight["device"]) == ([2, 1], "cpu")
    assert weight["health"] == {"nan": 0, "inf": 0, "min": 1.0, "max": 1.0}
    # A result with no dimension: its shape is empty.
    assert found["loss"]["ret"]["shape"] == []

    text = work.cli("tree", "last").stdout
    assert "batch: shape 2x2, float32, cpu, nan 0, inf 1, min 1.5, max inf" in text
    shown = asked(work, "show")
    assert shown["counts"]["tensors"] == 5
    assert shown["tensors_nonfinite"][0]["fn"] == "forward"
    no_planted_value(work, "271828")


def test_tensors_left_out_are_said_in_not_collected(work: Workdir) -> None:
    need("torch")
    record(work, TENSORS, "inf", options=("--only", "calls,dataframes"))
    batch = nodes(work)["forward"]["args"]["batch"]
    assert "health" not in batch and "device" not in batch
    assert asked(work, "show")["counts"]["tensors"] == 0
    assert "`tensors` was not among the capabilities" in notes(work)["tensors"]


def test_a_library_that_was_not_imported_is_never_imported(work: Workdir) -> None:
    source = (
        "import sys\n"
        "def f(a):\n    return a\n"
        "f([1, 2])\n"
        "print(sorted(m for m in ('pandas', 'numpy', 'torch') if m in sys.modules))\n"
    )
    result = record(work, source)
    assert result.stdout == "[]\n"
    counts = asked(work, "show")["counts"]
    assert (counts["dataframes"], counts["tensors"]) == (0, 0)


def test_an_internal_error_while_describing_changes_nothing(work: Workdir) -> None:
    need("numpy")
    record(work, ARRAYS, "nan", env={"ORMAOS_FAULT": "data"})
    reasons = [note["reason"] for note in work.last().not_collected]
    assert any("internal error in ormaos (RuntimeError at " in r for r in reasons)
