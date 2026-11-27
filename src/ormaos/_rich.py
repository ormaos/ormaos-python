"""Describe a pandas DataFrame or Series, a numpy array and a torch tensor.

For a DataFrame: rows, columns, the name and the dtype of each column and how
many nulls it has. For an array or a tensor: shape, dtype, device, and its
numeric health: how many NaN, how many inf, the smallest and the largest
number. Never the cells, never the numbers themselves.

Rules kept here:

- The libraries are never imported by Ormaos. They are looked up in
  ``sys.modules``: a program that did not import pandas has no DataFrame.
- Only objects whose type is exactly the library's class are described
  (``pandas.DataFrame``, ``pandas.Series``, ``numpy.ndarray``,
  ``torch.Tensor``, ``torch.nn.Parameter``): a subclass could run code of the
  program.
- Only reading methods of the library are called, on a tensor detached from
  its graph. Nothing is computed when it could be seen by the program: while
  ``torch.jit`` traces, or on a tensor that is not on the CPU.
- What is skipped is said in ``not_collected``, once per reason.
- A failure inside the library while describing never stops the recording:
  that object keeps its type only, and the recording says so.
"""

import os
import sys
import time
from collections.abc import Callable
from types import ModuleType
from typing import Any

MAX_COLUMNS = 50
MAX_NAME = 80
MAX_DIMS = 16

_get_module = type.__dict__["__module__"].__get__

NOT_COLLECTED_FRAMES = [
    {
        "what": "dataframes: the cells",
        "reason": "by design: of a pandas DataFrame or Series that a call "
        "receives or returns, only the number of rows and columns, the names "
        "and dtypes of the columns and the nulls per column are recorded. A "
        "column label that is text is recorded as a name (in a frame whose "
        "labels come from the data, a pivot, those labels are in the "
        "recording); a label that is not text is recorded by its type",
    },
    {
        "what": "dataframes: frames that are not an argument or a result",
        "reason": "a frame is described where a call of your code receives or "
        "returns it; not a frame inside a list or a dict, not a local "
        "variable, not a subclass of DataFrame or Series, and nothing when the "
        "program did not import pandas",
    },
]
NOT_COLLECTED_TENSORS = [
    {
        "what": "tensors: the numbers",
        "reason": "by design: of a numpy array or a torch tensor that a call "
        "receives or returns, only the shape, the dtype, the device and the "
        "numeric health are recorded: how many NaN, how many inf, the smallest "
        "and the largest number (those two are numbers of the data)",
    },
    {
        "what": "tensors: numeric health of some arrays",
        "reason": "health is computed for float and integer dtypes, on the "
        "CPU, up to a size limit (listed when one is over it); not for bool, "
        "complex, object or text dtypes, sparse or quantized tensors, "
        "subclasses, arrays inside a list or a dict, and nothing when the "
        "program imported neither numpy nor torch",
    },
]


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ[name]))
    except (KeyError, ValueError):
        return default


def _namespace(name: str) -> dict[str, Any] | None:
    module = sys.modules.get(name)
    if type(module) is not ModuleType:
        return None
    return module.__dict__


def _number(value: Any) -> Any:
    """A smallest or largest number, as JSON can hold it."""
    if type(value) is bool:
        return int(value)
    if type(value) is int:
        return value
    number = float(value)
    if number != number:
        return None
    if number in (float("inf"), float("-inf")):
        return "inf" if number > 0 else "-inf"
    return number


class Rich:
    """Adds to the shape of a value what is known of a DataFrame, an array or
    a tensor. ``note(what, reason)`` writes a ``not_collected`` record."""

    def __init__(
        self, frames: bool, tensors: bool, note: Callable[[str, str], None]
    ) -> None:
        self.frames = frames
        self.tensors = tensors
        self._note = note
        self._noted: set[str] = set()
        self.max_cells = _int_env("ORMAOS_MAX_CELLS", 1_000_000)
        self.max_elements = _int_env("ORMAOS_MAX_ELEMENTS", 1_000_000)
        # The time all the counting may take in one process.
        self._budget = _int_env("ORMAOS_MAX_HEALTH_MS", 2_000) * 1_000_000
        self._spent = 0
        self.n_frames = 0
        self.n_tensors = 0
        self.n_nonfinite = 0

    def reset(self) -> None:
        """In a forked child: its own counts."""
        self.n_frames = self.n_tensors = self.n_nonfinite = 0
        self._spent = 0
        self._noted = set()

    def _once(self, key: str, what: str, reason: str) -> None:
        if key not in self._noted:
            self._noted.add(key)
            self._note(what, reason)

    def _over_budget(self) -> bool:
        if self._spent < self._budget:
            return False
        self._once(
            "budget",
            "nulls per column and numeric health, after this point",
            f"counting them had taken {self._budget // 1_000_000} ms in this "
            "process (set ORMAOS_MAX_HEALTH_MS to change it): from here on a "
            "frame has its rows, columns and dtypes, an array its shape, dtype "
            "and device",
        )
        return True

    def describe(self, value: object, found: dict[str, Any]) -> None:
        """Add to ``found`` (the shape of ``value``) what is known of it."""
        tp = type(value)
        module = _get_module(tp)
        if type(module) is not str:
            return
        head = module[:5]
        try:
            if head == "panda":
                if self.frames:
                    self._pandas(tp, value, found)
            elif head == "numpy":
                if self.tensors:
                    self._numpy(tp, value, found)
            elif head == "torch" and self.tensors:
                self._torch(tp, value, found)
        except Exception as err:
            found["not_described"] = type(err).__name__
            self._once(
                f"failed {head}",
                f"the description of some {module.partition('.')[0]} objects",
                f"{module.partition('.')[0]} raised {type(err).__name__} while "
                "Ormaos was reading one of them: such an object has its type "
                "only (`not_described`); the program was not affected",
            )

    # ---------------------------------------------------------------- pandas

    def _pandas(self, tp: type, value: Any, found: dict[str, Any]) -> None:
        names = _namespace("pandas")
        if names is None:
            return
        if tp is names.get("DataFrame"):
            self.n_frames += 1
            rows, cols = value.shape
            rows, cols = int(rows), int(cols)
            found["rows"], found["cols"] = rows, cols
            labels = value.columns[:MAX_COLUMNS].tolist()
            dtypes = value.dtypes.tolist()[:MAX_COLUMNS]
            nulls = None
            if rows * cols > self.max_cells:
                found["nulls_skipped"] = "size"
                self._once(
                    "cells",
                    "dataframes: nulls per column of the largest frames",
                    f"a frame had more than {self.max_cells} cells (rows x "
                    "columns): its nulls were not counted (set ORMAOS_MAX_CELLS "
                    "to change it)",
                )
            elif self._over_budget():
                found["nulls_skipped"] = "time"
            else:
                started = time.perf_counter_ns()
                nulls = value.isna().sum().tolist()
                self._spent += time.perf_counter_ns() - started
            columns = []
            for position, label in enumerate(labels):
                column: dict[str, Any] = {}
                if type(label) is str:
                    column["name"] = label[:MAX_NAME]
                else:
                    column["label_type"] = type(label).__name__
                column["dtype"] = str(dtypes[position])[:MAX_NAME]
                if nulls is not None:
                    column["nulls"] = int(nulls[position])
                columns.append(column)
            found["columns"] = columns
            if cols > MAX_COLUMNS:
                found["columns_not_shown"] = cols - MAX_COLUMNS
                self._once(
                    "columns",
                    f"dataframes: the columns after the first {MAX_COLUMNS}",
                    f"a frame had more than {MAX_COLUMNS} columns: the number of "
                    f"columns is exact, and the first {MAX_COLUMNS} are described",
                )
        elif tp is names.get("Series"):
            self.n_frames += 1
            rows = int(value.shape[0])
            found["rows"] = rows
            found["dtype"] = str(value.dtype)[:MAX_NAME]
            name = value.name
            if type(name) is str:
                found["name"] = name[:MAX_NAME]
            if rows > self.max_cells:
                found["nulls_skipped"] = "size"
                self._once(
                    "cells",
                    "dataframes: nulls per column of the largest frames",
                    f"a frame had more than {self.max_cells} cells (rows x "
                    "columns): its nulls were not counted (set ORMAOS_MAX_CELLS "
                    "to change it)",
                )
            elif self._over_budget():
                found["nulls_skipped"] = "time"
            else:
                started = time.perf_counter_ns()
                found["nulls"] = int(value.isna().sum())
                self._spent += time.perf_counter_ns() - started

    # --------------------------------------------------------------- tensors

    def _too_large(self, found: dict[str, Any]) -> None:
        found["health_skipped"] = "size"
        self._once(
            "elements",
            "tensors: numeric health of the largest arrays",
            f"an array or a tensor had more than {self.max_elements} elements: "
            "its NaN, inf, smallest and largest number were not computed (set "
            "ORMAOS_MAX_ELEMENTS to change it); shape, dtype and device are "
            "recorded",
        )

    def _health(self, found: dict[str, Any], nan: int, inf: int, kept: Any) -> None:
        health: dict[str, Any] = {"nan": nan, "inf": inf, "min": None, "max": None}
        if kept is not None:
            health["min"] = _number(kept.min().item())
            health["max"] = _number(kept.max().item())
        found["health"] = health
        if nan or inf:
            found["nonfinite"] = True
            self.n_nonfinite += 1

    def _numpy(self, tp: type, value: Any, found: dict[str, Any]) -> None:
        names = _namespace("numpy")
        if names is None or tp is not names.get("ndarray"):
            return
        self.n_tensors += 1
        found["shape"] = [int(n) for n in value.shape[:MAX_DIMS]]
        dtype = value.dtype
        found["dtype"] = str(dtype)[:MAX_NAME]
        kind = dtype.kind
        size = int(value.size)
        if kind not in "fiu" or not size:
            return
        if size > self.max_elements:
            self._too_large(found)
            return
        if self._over_budget():
            found["health_skipped"] = "time"
            return
        started = time.perf_counter_ns()
        nan = inf = 0
        kept = value
        # No warning of numpy is raised or printed inside this block.
        with names["errstate"](all="ignore"):
            if kind == "f":
                missing = names["isnan"](value)
                nan = int(names["count_nonzero"](missing))
                inf = int(names["count_nonzero"](names["isinf"](value)))
                if nan:
                    kept = value[~missing]
            self._health(found, nan, inf, kept if kept.size else None)
        self._spent += time.perf_counter_ns() - started

    def _torch(self, tp: type, value: Any, found: dict[str, Any]) -> None:
        names = _namespace("torch")
        if names is None:
            return
        if tp is not names.get("Tensor"):
            parameter = _namespace("torch.nn.parameter")
            if parameter is None or tp is not parameter.get("Parameter"):
                return
        self.n_tensors += 1
        found["shape"] = [int(n) for n in value.shape[:MAX_DIMS]]
        dtype = value.dtype
        found["dtype"] = str(dtype).removeprefix("torch.")[:MAX_NAME]
        device = value.device
        found["device"] = str(device)[:MAX_NAME]
        if dtype.is_complex or dtype is names.get("bool"):
            return
        if value.layout is not names.get("strided") or value.is_quantized:
            return
        size = int(value.numel())
        if not size:
            return
        if device.type != "cpu":
            found["health_skipped"] = "device"
            self._once(
                "device",
                "tensors: numeric health of tensors that are not on the CPU",
                "counting NaN and inf on another device would make that device "
                "do work the program did not ask for, and wait for it: such a "
                "tensor has its shape, dtype and device only",
            )
            return
        if size > self.max_elements:
            self._too_large(found)
            return
        tracing = getattr(names.get("_C"), "_get_tracing_state", None)
        if tracing is not None and tracing() is not None:
            found["health_skipped"] = "tracing"
            self._once(
                "tracing",
                "tensors: numeric health while torch.jit traces",
                "an operation made then would be written into the trace of the "
                "program: tensors seen during a trace have their shape, dtype "
                "and device only",
            )
            return
        if self._over_budget():
            found["health_skipped"] = "time"
            return
        started = time.perf_counter_ns()
        plain = value.detach()
        nan = inf = 0
        kept = plain
        if dtype.is_floating_point:
            missing = names["isnan"](plain)
            nan = int(missing.sum().item())
            inf = int(names["isinf"](plain).sum().item())
            if nan:
                kept = plain[~missing]
        self._health(found, nan, inf, kept if kept.numel() else None)
        self._spent += time.perf_counter_ns() - started
