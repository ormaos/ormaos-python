"""Logging records: what the program logged through ``logging``, and what it
asked to log and the level dropped. Runs inside the observed process, as a
part of the recorder.

Nothing of ``logging`` is replaced, wrapped or configured. The recorder sees
the start and the end of the functions of ``logging/__init__.py`` through
which every record goes:

- ``Logger.debug``, ``info``, ``warning``, ``error``, ``critical`` and
  ``Logger.log`` (and ``LoggerAdapter.log``): the program asks for a record.
- ``Logger._log``: the record is made. It starts only when the level let the
  record through. A request whose ``_log`` never starts was dropped by the
  level.

For each request: the level, the name of the logger, the line of user code
that caused it, and the message template: the text of the message when it is
a string written in the code of the caller (``log.info("applied %s", x)``).
A message made at run time (an f-string, a concatenation) is a value: only
its shape is recorded. The arguments are never recorded, only how many.
"""

import _thread
import itertools
import os
import sys
import time
from types import CodeType, FrameType
from typing import Any

from ormaos._data import data
from ormaos._shape import shape

FILE = os.sep + os.path.join("logging", "__init__.py")
MAX_TEXT = 200
_FRAMES = 300
_LOCALS_ARE_A_COPY = sys.version_info < (3, 13)

_LEVELS = {"debug": 10, "info": 20, "warning": 30, "error": 40, "critical": 50}
_NAMES = {10: "DEBUG", 20: "INFO", 30: "WARNING", 40: "ERROR", 50: "CRITICAL"}
# The functions that ask for a record, by qualified name.
_ASKS = frozenset(
    {f"Logger.{name}" for name in (*_LEVELS, "log")} | {"LoggerAdapter.log"}
)
# The names of the functions that are watched (see `_recorder._WATCHED`).
WATCHED = (*_LEVELS, "log", "_log")

NOT_COLLECTED = [
    {
        "what": "logs: the arguments and the formatted message",
        "reason": "by design: of a logging record, the level, the logger, the "
        "line of your code and the message template are recorded, and how "
        "many arguments it had. A message that is not a string written in the "
        "code of the caller (an f-string, a text put together at run time) is "
        "a value: only its type and length are recorded",
    },
    {
        "what": "logs: what happened to a record after the logger let it through",
        "reason": "`dropped` means the level of the logger (or "
        "`logging.disable`) stopped the record before it was made. Whether a "
        "filter or the level of a handler stopped it later, and where it was "
        "written, is not recorded",
    },
    {
        "what": "logs: records that do not go through `logging`",
        "reason": "only the standard `logging` module is seen: not `print`, "
        "not `warnings`, not another logging library unless it hands its "
        "records to `logging`; a record with no line of your code waiting for "
        "it (a library thread) is counted, not recorded; what a library logs "
        "while it is being imported is not recorded",
    },
]
NOT_COLLECTED_OFF = [
    {
        "what": "logs",
        "reason": "left out when recording: `logs` was not among the "
        "capabilities asked for (--only)",
    },
]


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ[name]))
    except (KeyError, ValueError):
        return default


def _own(obj: object, name: str) -> object:
    """An attribute kept in the object's own dict: no property is run."""
    try:
        return object.__getattribute__(obj, "__dict__").get(name)
    except Exception:
        return None


class _Asked:
    """One request for a record, from the start of the function that asks
    until it ends."""

    __slots__ = ("frame", "made", "rec")

    def __init__(self, frame: int, rec: dict[str, Any] | None) -> None:
        self.frame = frame  # id() of the frame of the function that asks
        self.rec = rec  # None: no line of user code is waiting for it
        self.made = False  # did `Logger._log` start for it?


class LogRecorder:
    def __init__(self, recorder: Any) -> None:
        self._rec = recorder
        self._ids = itertools.count(1)
        self._count = 0
        self._max = _int_env("ORMAOS_MAX_LOGS", 50_000)
        self._capped = False
        # Per thread: the requests that have not ended, the outermost first.
        self._asked: dict[int, list[_Asked]] = {}
        # Per thread: the last record, kept so that a repeat only adds to `n`.
        self._held: dict[int, tuple[Any, dict[str, Any]]] = {}
        self._orphans = 0
        self._orphan_loggers: list[str] = []
        self.open = False  # is any request waiting for its end?

    def reset(self) -> None:
        """In a forked child: forget what the parent was in the middle of."""
        self._asked = {}
        self._held = {}
        self._count = 0
        self._orphans = 0
        self.open = False

    def count(self) -> int:
        return self._count

    def release(self) -> None:
        """Write the record this thread is still counting repeats of."""
        held = self._held.pop(_thread.get_ident(), None)
        if held is not None:
            self._rec._emit(held[1])

    def finish(self) -> None:
        for _sig, rec in list(self._held.values()):
            self._rec._emit(rec)
        self._held = {}
        if self._orphans:
            names = ", ".join(data(name) for name in self._orphan_loggers)
            self._rec._note(
                "logs with no line of user code",
                f"{self._orphans} logging records were asked for with no frame "
                "of user code waiting (library threads, the end of the "
                "interpreter): they are counted here and not recorded"
                + (f"; the first loggers: {names}" if names else ""),
            )

    # --------------------------------------------------------------- events

    def started(self, code: CodeType, frame: FrameType) -> bool:
        """A watched function of ``logging`` starts. False: this code object
        is not one of ours, its events can be turned off."""
        qualname = code.co_qualname
        ident = _thread.get_ident()
        waiting = self._asked.get(ident)
        top = waiting[-1] if waiting else None
        if qualname == "Logger._log":
            if top is not None and not top.made:
                top.made = True
                if top.rec is not None:
                    top.rec["dropped"] = False
            else:
                # Made without one of the functions that ask (a library that
                # calls `_log` itself): a record of its own, written now.
                rec = self._describe(code, frame, None)
                if rec is not None:
                    rec["dropped"] = False
                    self._write(ident, rec)
            return True
        if qualname not in _ASKS:
            return False
        if top is not None and not top.made:
            return True  # the same request, handed on (an adapter to its logger)
        level = _LEVELS.get(code.co_name)
        asked = _Asked(id(frame), self._describe(code, frame, level))
        if waiting is None:
            waiting = self._asked[ident] = []
        waiting.append(asked)
        self.open = True
        return True

    def ended(self, frame_id: int) -> None:
        """A frame returns or is left by an exception: if it is the one that
        asked for the innermost request, the record is written."""
        ident = _thread.get_ident()
        waiting = self._asked.get(ident)
        if not waiting or waiting[-1].frame != frame_id:
            return
        asked = waiting.pop()
        if not waiting:
            del self._asked[ident]
            self.open = bool(self._asked)
        if asked.rec is not None:
            self._write(ident, asked.rec)

    # -------------------------------------------------------------- records

    def _describe(
        self, code: CodeType, frame: FrameType, level: int | None
    ) -> dict[str, Any] | None:
        local = frame.f_locals
        logger = local.get("self")
        message = local.get("msg")
        args = local.get("args")
        if level is None:
            level = local.get("level")
        exc_info = None
        extra = local.get("kwargs")
        if type(extra) is dict:
            exc_info = dict.get(extra, "exc_info")
        elif code.co_name == "_log":
            exc_info = local.get("exc_info")
        if _LOCALS_ARE_A_COPY:
            local.clear()  # see `Recorder._args`
        # The caller: the first frame above that is not of `logging`.
        caller = frame.f_back
        for _ in range(8):
            if caller is None or not caller.f_code.co_filename.endswith(FILE):
                break
            caller = caller.f_back
        site = caller
        user_at = self._rec._user_at
        imported = False
        for _ in range(_FRAMES):
            if site is None:
                break
            filename = site.f_code.co_filename
            if filename.startswith("<frozen importlib"):
                # A library that logs while it is imported: like the I/O of
                # the import system, never counted.
                imported = True
                site = None
                break
            if user_at(filename, site):
                break
            site = site.f_back
        else:
            site = None
        name = _own(logger, "name")
        if type(name) is not str:
            # A LoggerAdapter: the name is the one of its logger.
            name = _own(_own(logger, "logger"), "name")
        if site is None:
            if self._rec._ncalls and not imported:
                self._orphans += 1
                known = self._orphan_loggers
                if type(name) is str and len(known) < 5 and name[:80] not in known:
                    known.append(name[:80])
            return None
        recorder = self._rec
        state = recorder._thread_state()
        where = site.f_code
        rec: dict[str, Any] = {
            "k": "log",
            "id": 0,
            "level": level if type(level) is int else None,
            "levelname": self._level_name(level),
            "logger": name[:MAX_TEXT] if type(name) is str else None,
        }
        literal = False
        if type(message) is str and caller is not None:
            # A string written in the code of the caller is one of the
            # constants of that code: the same object.
            for const in caller.f_code.co_consts:
                if const is message:
                    literal = True
                    break
        if literal:
            rec["template"] = message[:MAX_TEXT]  # type: ignore[index]
        else:
            rec["message"] = shape(message)
        rec["argc"] = len(args) if type(args) is tuple else 0
        if exc_info is not None and exc_info is not False:
            rec["exc_info"] = True
        rec["dropped"] = True
        rec["file"] = where.co_filename
        rec["line"] = site.f_lineno
        rec["fn"] = where.co_qualname
        rec["call"] = recorder._top(state.stack)
        rec["thread"] = state.index
        rec["t"] = time.perf_counter_ns() - recorder._t0
        task = recorder._task()
        if task is not None:
            rec["task"] = task
        return rec

    @staticmethod
    def _level_name(level: object) -> str:
        if type(level) is not int:
            return "?"
        known = _NAMES.get(level)
        if known is not None:
            return known
        # A level the program named (`logging.addLevelName`).
        module = sys.modules.get("logging")
        table = module.__dict__.get("_levelToName") if module is not None else None
        named = dict.get(table, level) if type(table) is dict else None
        return named[:40] if type(named) is str else f"Level {level}"

    def _write(self, ident: int, rec: dict[str, Any]) -> None:
        recorder = self._rec
        sig = (
            rec["level"],
            rec["logger"],
            rec.get("template"),
            rec["dropped"],
            rec["file"],
            rec["line"],
            rec["call"],
            rec["argc"],
            "template" in rec,
        )
        held = self._held.get(ident)
        if held is not None:
            if held[0] == sig:
                held[1]["n"] += 1
                return
            del self._held[ident]
            recorder._emit(held[1])
        if self._count >= self._max:
            if not self._capped:
                self._capped = True
                recorder._note(
                    "logs after this point",
                    f"limit of {self._max} logging records per process reached "
                    "(set ORMAOS_MAX_LOGS to change it)",
                )
            return
        self._count += 1
        rec["id"] = next(self._ids)
        rec["n"] = 1
        if rec["call"] is None:
            recorder._emit(rec, True)
        else:
            self._held[ident] = (sig, rec)
