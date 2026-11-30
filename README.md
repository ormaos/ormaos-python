# ormaos

Ormaos records and shows what happened inside your Python execution — the runtime context for your agent and for you.

A nightly inventory sync prints `sync finished: OK` while 6 of 36 orders were skipped by a caught exception.
Whoever maintains it, a person or a coding agent, has only the code.

[Docs](https://docs.ormaos.com) · [Demo](https://ormaos.com/demo/) · [Benchmarks](https://ormaos.com/benchmarks/) · [Examples](https://github.com/ormaos/ormaos-examples)

## Try it in a minute

[`order-sync`](https://github.com/ormaos/ormaos-examples/tree/main/order-sync) is that sync: a job that applies orders to an inventory. Python 3.12 or newer.

```bash
git clone https://github.com/ormaos/ormaos-examples && cd ormaos-examples/order-sync
python3 -m venv .venv && .venv/bin/pip install git+https://github.com/ormaos/ormaos-python
./reset.sh && .venv/bin/ormaos run -- .venv/bin/python job.py
```

If your `python3` is older than 3.12, use [uv](https://docs.astral.sh/uv/) for the second command; it downloads that Python: `uv venv -p 3.13 .venv && uv pip install --python .venv/bin/python git+https://github.com/ormaos/ormaos-python`

The first two commands print what `git` and `pip` print. The third prints this on Python 3.14 (`…` stands for the duration of the run):

```
inventory: 8 items loaded into data/inventory.db
reset: data/orders.csv restored
sync finished: OK
ormaos: r1 exit 0 in …s: 1 Python process, 322 calls, 7 exceptions (6 swallowed), 182 io
ormaos: swallowed 6x validate.SkuFormatError at job.py:57, raised at validate.py:24 [r1:e1]
ormaos: not collected: io: reads of the 1 file opened at fetch.py:26: opened for reading, and no `read` call by Python code was seen on a file of that name: if it was read, that was inside C code (a file that is iterated, `for line in f`, `csv.reader`)
ormaos: saved in .ormaos/r1, next: ormaos exceptions r1:e1 | ormaos tree r1:c1
```

Two lines from `reset.sh`, then the job's own output, unchanged, then at most 5 lines from Ormaos on stderr, each starting with `ormaos:`. On Python 3.13 the first of them says 321 calls, and on 3.12, 331; every other line is the same (see "The demo, continued").

## Measured

A Claude coding agent answered questions about what happened inside 9 Python executions, in 108 isolated runs: with an Ormaos recording, 202 of 213 right; with a raw trace, 186; with only the folder the execution left, 147. With a cheaper model, claude-sonnet-5-5, and an Ormaos recording, the agent answered 202 of 213 right, for $1.76 over 27 runs; claude-opus-5-5 with only the folder answered 147 of 213, for $2.59. The 95% intervals of their mean scores (0.90 to 0.99 and 0.54 to 0.82) do not overlap. The runs, the method and every other number: [ormaos.com/benchmarks](https://ormaos.com/benchmarks/).

## How it works

- **Calls and exceptions** come from `sys.monitoring` (PEP 669, Python 3.12): an event when a function of your code starts, returns or raises, and when an exception is handled.
- **I/O** comes from Python's audit hooks (files, subprocesses, `sqlite3.connect`, HTTP requests) and from `sys.monitoring` (`read`, `write`, the status of a response). Nothing of your program is wrapped or replaced.
- **Child processes** are in the same recording: a `.pth` file that comes with the package starts the recorder in every Python process that finds `ORMAOS_DIR` in its environment.
- **Fail-open**: every callback is guarded. On an internal error, recording stops, the reason is written to the recording, and your program runs on unchanged.
- **Nothing leaves the machine**: the recording is JSON lines in `.ormaos/`, with shapes and not values. No AI, no network, no telemetry; only the Python standard library.

```mermaid
flowchart LR
    run["ormaos run -- python job.py"] -->|"sets ORMAOS_DIR and starts the command"| prog["your program, unchanged"]
    pth["ormaos.pth"] -->|"starts the recorder in each Python process"| rec
    prog -->|"sys.monitoring: calls, exceptions"| rec["recorder, fail-open"]
    prog -->|"audit hooks and sys.monitoring: I/O"| rec
    prog -->|"starts"| child["child Python processes"]
    child --> rec
    rec -->|"JSON lines"| disk[".ormaos/r1/ on your disk, nowhere else"]
    disk --> cli["ormaos show, exceptions, tree, io, logs, diff"]
    cli --> reader["you and your coding agent"]
```

## What Ormaos is

You put `ormaos run --` in front of a command. The program runs unchanged, and a recording of what it did is saved next to it: the calls of your code, every exception (also the ones that were caught and never seen), the I/O, the logging records (also the ones the level dropped), what each DataFrame and tensor looked like, and what could not be recorded. A small command line reads the recording, one short answer at a time.

Ormaos shows what happened; you, or your coding agent, decide whether that is what should have happened. It describes and counts, and gives no verdict on your program.

It records shapes, never values: types, lengths and structure, not the content of an argument, an environment variable or an exception message. Values are recorded only in a run where you ask for them with `--values`, cut and masked (see "Values, only when you ask"). Nothing leaves your machine: no AI, no network, no telemetry. The package uses only the Python standard library.

## Install

Python 3.12 or newer. Ormaos must be installed in the environment of the Python that runs your program: the Python that runs it must be able to `import ormaos`.

```bash
pip install git+https://github.com/ormaos/ormaos-python
```

## The demo, continued

The examples in this README are the output on Python 3.14. On 3.12 and 3.13 the number of calls and the addresses are not the same: each version builds the demo's dataclass with its own number of calls (code that Python generates from a string, and on 3.14 an `__annotate__` function).

The last line gives the next commands. The first one:

```
$ .venv/bin/ormaos exceptions r1:e1
r1:e1 validate.SkuFormatError: swallowed
  raised at   validate.py:24 in check_sku  [r1:c168]
  left calls   check_sku [r1:c168], check_order [r1:c167]
  handled at  job.py:57 in sync_orders  [r1:c130]  and not raised again
  message     not recorded; args: tuple[1 str]
  logs        6 logging records in the call that handled it and below (6 dropped by the level)  [r1:l2]
  same type, same handler: 6 in all: r1:e1 r1:e2 r1:e3 r1:e4 r1:e5 ...
next: ormaos tree r1:c130 | ormaos logs r1:c130 | ormaos io r1:c130 | ormaos tree r1:c168 | ormaos exceptions r1:e2
```

From here on the README writes `ormaos` and `python` for `.venv/bin/ormaos` and `.venv/bin/python`. Activate the environment once, so that both are found:

```bash
source .venv/bin/activate
```

The handler logged each skipped order as a warning, and the level of the logger dropped all six:

```
$ ormaos logs r1:e1
r1:e1 sync_orders and the calls below it: 6 logging records (WARNING 6), 6 dropped by the level
  6x WARNING order_sync "order %s skipped: %s"  dropped by the level  at job.py:58 in sync_orders  [r1:l2]
next: ormaos logs r1:l2 | ormaos tree r1:c130 | ormaos logs r1:c16
```

## What is recorded

The recording is a folder, `.ormaos/r1/`, in the directory where you ran the command. It holds JSON lines (see "The files").

- **context**: the command line (names only, see below), the names of the environment variables, the exit code, duration, CPU and memory, and every Python process the command started. Python subprocesses and `multiprocessing` children are in the same recording, each linked to the process that started it.
- **calls**: the call tree of your code, with the shape of the arguments and of the result (`orders: list[36 parse.Order]`), the file and line, and how long each call took.
- **exceptions**: every exception that passes through your code, where it was raised and where it was handled. One that entered an `except` and was not raised again is marked `swallowed`.
- **io**: sqlite3 statements, files opened, read and written, subprocesses started and HTTP requests, each with the line of your code that caused it.
- **logs**: every record your code asks of `logging`: the level, the logger, the line of your code, the message template (`"order %s skipped: %s"`) and how many arguments it had. A record that the level of the logger dropped is recorded too, marked `dropped`.
- **dataframes**: when your program imported pandas, of each DataFrame or Series that a call of your code receives or returns: the rows, the columns, their dtypes and the nulls per column.
- **tensors**: when your program imported numpy or torch, of each array or tensor that a call of your code receives or returns: the shape, the dtype, the device, and its numeric health (how many NaN, how many inf, the smallest and the largest number).
- **path**: line by line, only inside a scope you ask for with `--path`.
- **not_collected**: what this run could not record, with the reason, said when it happens.

Every call, exception, I/O event and logging record says which process, which thread and, inside asyncio, which task it ran in. They are small numbers that belong to one recording (`process 2`, `thread 3`, `task 5`).

**The command line** is recorded by name: the executable, a Python interpreter further along the command, the script path or the module after `-m`, and the names of options. Every other word is a value and is kept as its shape, `<str[N]>` for a string of N characters. So is the program text after `-c`.

On another program, one that takes these options (the demo's `job.py` takes none):

```
$ ormaos run -- python send.py --token abc --mode=fast
$ ormaos show
...
command: python send.py --token <str[3]> --mode=<str[4]>
```

## What is not recorded

- **Values.** Arguments, results, exception messages, the values of environment variables, the values on the command line, SQL parameters and literals, file contents, request headers and bodies, URL query strings, the arguments and the formatted message of a logging record, the cells of a DataFrame, the numbers of an array or a tensor. Two things come close and are said where they appear: the smallest and the largest number of an array are numbers of your data, and the names of the columns of a DataFrame are recorded as names. With `--values`, and only then, arguments, results and exception messages are recorded (see "Values, only when you ask").
- **Calls inside the standard library and installed packages.** "Your code" is every file outside the standard library and outside `site-packages` (a path that contains `site-packages/` counts as a library). Set `ORMAOS_ONLY` to a list of paths, separated like `PATH`, to narrow it.
- **Code compiled from a string under a made-up name.** Code from `compile` or `exec` is yours when its file name is `<string>`, `<stdin>` or a notebook cell.
- **Code of your program that runs in the middle of the recorder.** A signal handler or a `__del__` that Python runs while Ormaos is noting an event is not recorded.
- **Exceptions that never pass through your code.**
- **Lines**, outside a `--path` scope.

`ormaos show --json` lists every kind of thing that is never recorded, with the reason, next to the notes of that run.

Names are recorded: file paths, the names of functions, classes and exception types, table names, host names, the names of programs, the names of loggers, the labels of DataFrame columns that are text. A message template is text written in your code, like a SQL statement, and is recorded. A name that your program builds from data (a class made with `type(name, ...)`, a file named after a customer) is recorded as it is.

## Reading a recording

Everything in a recording has a short address: `r1` is the recording, `r1:c7` a call, `r1:e1` an exception, `r1:i3` an I/O event, `r1:l2` a logging record. `last` is the newest recording, and `last:e1` works too. An address belongs to one recording. Every answer is short and ends with `next:`, the commands for the next question.

```bash
ormaos show [r1]            # the overview: counts, swallowed and uncaught exceptions, I/O repeated by line of code, logs by level, where NaN or inf was seen
ormaos show r1 --full       # the same, with the header, every process and every not_collected note in full
ormaos exceptions r1        # the exceptions of a recording or a call, swallowed first
ormaos exceptions r1:e1     # one exception: where it was raised, the calls it left, where it was handled
ormaos tree r1:c130         # the calls below a call, or the top of a recording; under each call, its DataFrames, arrays and tensors
ormaos tree r1 --function check_order   # every call of a function; --file 'app/*.py' for the calls of some files
ormaos io r1:c130           # the I/O of a call and of the calls below it, by line of code
ormaos logs r1:c130         # the logging records of a call and of the calls below it, also the dropped ones
ormaos path r1:e1           # the lines a call ran, in order (needs --path, see below)
ormaos diff r1 r3           # what r3 did differently from r1
ormaos list                 # the recordings, newest first, each with its state
ormaos status               # what works here, the limits, the space .ormaos/ uses
```

- `tree`, `exceptions`, `path`, `io` and `logs` take a recording, a call or an exception. An exception stands for the call that handled it. `io` and `logs` also take one of their own events (`r1:i3`, `r1:l2`). `show` takes a recording.
- Every answer is bounded. `--limit N` asks for more lines and `--offset N` skips entries you have seen, on `tree`, `exceptions`, `path`, `io`, `logs` and `list` (`diff` has `--limit`). `tree` also takes `--depth N`, `io` takes `--kind sqlite|file|subprocess|http`, `logs` takes `--level NAME` and `--dropped`.
- `--json` on every reading verb and on `guide` prints one JSON document on stdout, also for errors (`"kind": "error"`). Every document has `"kind"`, `"version"`, `"next"` (addresses) and `"next_commands"`. `ormaos run` has `--json-out FILE` instead, which writes the overview to a file: the JSON is never mixed with your program's output.
- An option is written in full: `--lim` is not `--limit`.
- `ormaos <verb> --help` ends with an example.
- On a terminal the first line is bold, the addresses are colored and the `next:` line is dim. There is no color when the output is not a terminal (a pipe, a file, an agent), when `NO_COLOR` is set, or when `TERM` is `dumb`. JSON never has color.

`ormaos show` also says which version of the code ran, `code: git commit 75c191a2f3 with uncommitted changes in 2 files`, and lists the I/O that was repeated, by the line of your code that caused it, the largest groups first (this line is from another program, not the demo):

```
io: 312x sqlite "SELECT id, state FROM task WHERE id = ?" from tasks.py:47  [r1:i9]
```

### Program text is data

A recording holds strings that the recorded program chose: the names of its files, functions and exception types, SQL text, the names of programs and hosts, the words of its command line. A function can be named like an order to the reader; it is still only a name. Ormaos marks every such string, so that a person or an agent can tell what the program wrote from what Ormaos says:

- **In text**, a string of the program is printed as it is when it is one plain word (a name: letters, digits and `_ . / - < > [ ] : + ~ @ = %`). Anything else, so anything with a space, is printed between double quotes on one line, with quotes, line breaks and every character that is not printable escaped: `sqlite "SELECT on_hand FROM stock WHERE sku = ?"`. Text of the program never starts a line of an answer. The lines of source that `ormaos path` shows come after a `|`.
- **In `--json`**, every document about a recording has `program_data`. Its `fields` names the fields of that document whose content is text of the program (every string inside them, at any depth, keys included): `fn`, `file`, `type`, `args`, `sql`, `target`, `command`, `logger`, `template`, `value` and so on. The names of DataFrame columns are inside `args` and `ret`. Its `quoting` names the fields where a sentence of Ormaos quotes such text (`reason`, `error`, `next_commands`, ...); there a string of the program is one plain word or is between double quotes, as in text.
- A command that Ormaos suggests (`next:`) has only plain words of the program in it; any other word is left for you to put back, like the values.

A test records a program whose folder, file, function, exception types, files, programs and comments are instructions to an agent, and reads every answer: the planted text is there, and only ever marked as data.

**The exit codes.** A reading verb (`show`, `tree`, `exceptions`, `path`, `io`, `logs`, `diff`, `list`, `status`, `guide`) exits with `0` when it answers and `1` when the question has no answer (no such recording or address, no lines recorded for that call, a recording that cannot be read); the reason is on stderr, or in the JSON document with `--json`. `2` means the command line was not understood. `141` means that whoever read its output closed the pipe before the output ended: it ends there and says nothing. With a reader that waits for input, like `head`, that happens only for an output larger than the pipe buffer; a short output piped into `head -3` exits `0`. See "Exit codes" for `ormaos run`.

**The status of an exception:** `swallowed` (it entered an `except` and was not raised again; "handled at" is the line of that `except`), `uncaught` (it ended the program), `replaced` (another one was raised from its handler), `exit` (a `SystemExit` that ended the program; one that your program catches is `swallowed` like any other), `ended at await` (see below), or `no handler seen`.

### The calls: `ormaos tree`

```
$ ormaos tree r1:c130 --depth 1 --limit 4
inside: r1:c1 <module> > r1:c16 main
r1:c130 sync_orders(conn: sqlite3.Connection, orders: list[36 parse.Order]) -> int  job.py:49  …ms  io 180  logs 6  [swallowed 6x validate.SkuFormatError: r1:e1]  calls below: 66
  r1:c131 check_order(order: parse.Order) -> NoneType  validate.py:47  …us  calls below: 3
  r1:c135 apply_order(conn: sqlite3.Connection, order: parse.Order) -> bool  inventory.py:78  …us  io 6  calls below: 1
  r1:c137 check_order(order: parse.Order) -> NoneType  validate.py:47  …us  calls below: 3
... 63 of the 66 calls directly below r1:c130 are not shown (34 check_order, 29 apply_order; 6 raised): --offset 3
next: ormaos exceptions r1:e1 | ormaos tree r1:c130 --offset 3 | ormaos tree r1:c131 | ormaos tree r1:c16 | ormaos exceptions r1:c130
```

`--function NAME` and `--file GLOB` turn the tree into a flat list: every call of that function, or of the files that match, below the address, in the order they ran, each with its shapes, how it ended and its address. The name is the qualified name (`Order.total`), its last part (`total`) or a glob (`check_*`); the glob is matched against the path as shown and against the file name. `--limit` and `--offset` page through the list.

When a list, tuple, set or dict has more than 50 items, its length is exact and the types are those of its first 50 items; the tree says `list[1000 int in the first 50]`, and `not_collected` says that a container was sampled.

### Line by line: `--path`

Lines are recorded only where you ask:

```bash
./reset.sh && ormaos run --path job.py:sync_orders -- python job.py   # also: --path job.py, --path sync_orders
ormaos path last    # the functions that have lines
ormaos path r2:e1   # the handler of r2:e1, around the moment it caught it
```

`./reset.sh` comes first, so that this run, `r2`, applies the same orders as `r1`. This is what it prints after the reset:

```
$ ormaos path r2:e1 --limit 12
r2:c130 sync_orders job.py:49: 261 steps, showing 42-53
  42        call apply_order [r2:c165] returned
  43    56 |                 applied += 1
  44    52 |     for order in orders:
  45    53 |         try:
  46    54 |             validate.check_order(order)
  47        call check_order [r2:c167] raised
  48        exception validate.SkuFormatError [r2:e1] enters a handler here (swallowed)
  49    57 |         except Exception as exc:
  50    58 |             log.warning("order %s skipped: %s", order.order_id, exc)
  51    59 |             continue
  52    52 |     for order in orders:
  53    53 |         try:
... 208 more steps: --offset 53
next: ormaos exceptions r2:e1 | ormaos path r2:c130 --offset 53 | ormaos tree r2:c167 | ormaos tree r2:c130
```

Without `./reset.sh`, the orders that `r1` applied are already in the database and are not applied again: the same commands then give `231 steps, showing 36-47`, with other addresses. The terminal of the [demo page](https://ormaos.com/demo/) shows that run.

The text of each line is read from your file when you ask; it is not in the recording. `path` has the lines of the functions inside the scope, not of the functions they call (those appear as calls).

### I/O: `ormaos io`

```
$ ormaos io r1:e1
r1:e1 sync_orders and the calls below it: 180 io events (sqlite 180)
  30x sqlite "SELECT on_hand, pack_size FROM stock WHERE sku = ?"  at inventory.py:87 in apply_order  [r1:i3]
  30x sqlite "SELECT ? FROM applied_orders WHERE order_id = ?"  at inventory.py:92 in apply_order  [r1:i4]
  30x sqlite BEGIN  at inventory.py:101 in apply_order  [r1:i5]
  30x sqlite "UPDATE stock SET on_hand = on_hand - ? WHERE sku = ?"  at inventory.py:101 in apply_order  [r1:i6]
  30x sqlite "INSERT INTO applied_orders (order_id, sku, quantity, applied_at) VALU..."  at inventory.py:105 in apply_order  [r1:i7]
  30x sqlite COMMIT  at inventory.py:100 in apply_order  [r1:i8]
calls directly below: 36 check_order (6 raised, no io), 30 apply_order (180 io)
next: ormaos io r1:i3 | ormaos io r1:i4 | ormaos tree r1:c130 | ormaos io r1:c16
```

The I/O is grouped by what was done and by the line of your code that caused it, with a count. `ormaos io r1:i7` shows one event. `ormaos run --no-io` records without I/O. A statement is text of your program, so it is between quotes (see "Program text is data"); one plain word such as `BEGIN` is not.

| Kind | Recorded | Never recorded |
|---|---|---|
| `sqlite` | the connection (the path of the database), each statement with every literal replaced by `?`, the table | parameters, literals, rows, the key of `PRAGMA key` and `rekey` (also written as a bare word) |
| `file` | `open` with the path and the mode; `read` and `write` when Python code calls them on the file | contents, sizes |
| `subprocess` | a program started with `subprocess` or `os.exec*`/`os.posix_spawn`: its name and how many arguments. `os.system` is recorded as `system shell` and `os.fork` as `fork`, without a program name | arguments, environment, output, the shell command |
| `http` | method, scheme, host, port, path, status and duration, for `http.client` (so also `urllib`, `requests`, `urllib3`) and for `httpx` | query string, user name and password of the URL, `;parameters`, fragment, headers, bodies |

How it is observed. Ormaos replaces and wraps nothing: `open` is still `open`, a connection is still a `sqlite3.Connection`.

- Files, subprocesses, `sqlite3.connect` and the request line of `http.client` are seen through Python's audit events (`sys.addaudithook`). An audit hook cannot be removed: Ormaos adds one per process, the first time it records there (however many `with ormaos.record():` blocks follow), and when recording stops it stays and does nothing.
- `read` and `write` on a file, and the status of an HTTP response, are seen through `sys.monitoring`. `requests` and `httpx` are never imported by Ormaos: their code is recognised when your program runs it.
- sqlite3 has no event for statements, so Ormaos sets the trace callback of each connection. See "Limitations".

### Logs: `ormaos logs`

```bash
ormaos logs r1              # every logging record of the recording, grouped by level, logger, template and line
ormaos logs r1:c130         # of one call and the calls below it (or r1:e1: the call that handled the exception)
ormaos logs r1 --dropped    # only the records the level of the logger dropped
ormaos logs r1 --level warning
ormaos logs r1:l2           # one record: where it was asked for, inside which calls, whether it was made
```

A record is seen where your code asks for it: `log.info(...)`, `logging.warning(...)`, `log.exception(...)`, `log.log(level, ...)`, a `LoggerAdapter`. `dropped by the level` means the level of the logger (or `logging.disable`) stopped the record before it was made, so no handler ever saw it. Records asked for in a row at the same line, with the same level and template, are one entry with a count.

| Recorded | Never recorded |
|---|---|
| the level, the name of the logger, the file, line and function of your code that asked, the call it was in, the thread | the arguments of the record, the formatted message |
| the message template, when it is a string written in the code of the caller (`"order %s skipped: %s"`) | a message made at run time (an f-string, a concatenation): it is a value, and only its type and length are kept (`str[31]`) |
| how many arguments it had, whether it carried an exception (`exc_info`), whether the level dropped it | what a filter or a handler did with it afterwards, where it was written |

Only the standard `logging` module is seen: not `print`, not `warnings`, not another logging library unless it hands its records to `logging`. A record asked for with no line of your code waiting for it (a library thread) is counted in `not_collected`, with the names of the first loggers. What a library logs while it is being imported is not recorded.

### DataFrames, arrays and tensors: `ormaos tree`

When your program imported pandas, numpy or torch, each call of your code that receives or returns a DataFrame, a Series, an array or a tensor has one more line per such value in `ormaos tree` (and `args`/`ret` hold the same in `--json`). These lines are from two other programs, not the demo:

```
r1:c2 clean(df: DataFrame[3x2], limit: int) -> DataFrame[1x2]  job.py:12  …ms
      df: 3 rows x 2 columns: sku str 1 null, qty float64 1 null
      returned: 1 row x 2 columns: sku str 0 null, qty float64 0 null
r1:c6 step(model: torch.nn.modules.linear.Linear, batch: Tensor[8x4 float32 cpu], ...) -> Tensor[scalar float32 cpu]  train.py:7  …us
      batch: shape 8x4, float32, cpu, nan 0, inf 0, min -2.11522, max 2.00498
      returned: shape scalar, float32, cpu, nan 0, inf 1, min inf, max inf
```

`ormaos show` counts them and names the first call where an array or a tensor had NaN or inf:

```
tensors: an array or a tensor was an argument or a result 36 times, 9 with NaN or inf: return of step at train.py:7  [r1:c6]
```

| Capability | Recorded | Never recorded |
|---|---|---|
| `dataframes` (pandas `DataFrame`, `Series`) | rows, columns, the name and dtype of each column (the first 50), nulls per column, the name of a Series | the cells, the index |
| `tensors` (`numpy.ndarray`, `torch.Tensor`, `torch.nn.Parameter`) | shape, dtype, device, how many NaN, how many inf, the smallest and the largest number | every other number |

- Ormaos never imports pandas, numpy or torch. It looks at a value only when your program has imported the library, and only at objects of exactly these types (not a subclass, not a frame inside a list or a dict, not a local variable).
- A column label that is text is recorded as a name. In a frame whose labels come from the data (a pivot), those labels are in the recording; a label that is not text is recorded by its type.
- The smallest and the largest number are numbers of your data. They are the only ones written.
- Counting has limits, and each one is said in `not_collected` when it is reached: nulls are not counted in a frame of more than 1,000,000 cells (`ORMAOS_MAX_CELLS`), health is not computed for an array of more than 1,000,000 elements (`ORMAOS_MAX_ELEMENTS`), for a tensor that is not on the CPU (it would be copied from the device), while `torch.jit` traces, or after the counting has taken 2 seconds in one process (`ORMAOS_MAX_HEALTH_MS`). The shape, the dtype and the device are always there. Health is computed for float and integer dtypes.
- Both need `calls`. `ormaos run --only context,exceptions,io` leaves them out, for a training loop with very many calls.

### Two recordings: `ormaos diff`

Here `r3` is a run after a change in `parse.py` that cleans the SKU when a row is read (`sku=row["sku"],` becomes `sku=row["sku"].strip().upper(),`), recorded with the same third command, `./reset.sh && .venv/bin/ormaos run -- .venv/bin/python job.py`. `r2` is the run with `--path` above.

```
$ ormaos diff r1 r3
r1 -> r3, matched by place in the code and order, not by address
  r1: exit 0, 322 calls, 7 exceptions, 182 io events, 8 logging records
  r3: exit 0, 346 calls, 1 exception, 218 io events, 2 logging records
code: the two code versions differ: the same git commit 07e437e05d, and the uncommitted changes are not the same (none in r1, 1 file changed in r3)
calls: 6 of 31 places differ
  check_order at validate.py:47: 36 calls in both; 6 raised in r1, none in r3; call 7 raised in r1 and returned in r3  [r1:c167 r3:c167]
  check_sku at validate.py:22: 36 calls in both; 6 raised in r1, none in r3; call 7 raised in r1 and returned in r3  [r1:c168 r3:c168]
  check_quantity at validate.py:27: 30 calls in r1, 36 in r3  [r1:c133 r3:c133]
  check_unit at validate.py:42: 30 calls in r1, 36 in r3  [r1:c134 r3:c134]
  apply_order at inventory.py:78: 30 calls in r1, 36 in r3  [r1:c135 r3:c135]
  to_units at inventory.py:71: 30 calls in r1, 36 in r3  [r1:c136 r3:c136]
exceptions: 1 of 2 groups differ
  swallowed validate.SkuFormatError, raised at validate.py:24, handled at job.py:57: 6 in r1, none in r3  [r1:e1]
io: 6 of 8 groups differ
  sqlite "SELECT on_hand, pack_size FROM stock WHERE sku = ?"  at inventory.py:87 in apply_order: 30 in r1, 36 in r3  [r1:i3 r3:i3]
  sqlite "SELECT ? FROM applied_orders WHERE order_id = ?"  at inventory.py:92 in apply_order: 30 in r1, 36 in r3  [r1:i4 r3:i4]
  sqlite BEGIN  at inventory.py:101 in apply_order: 30 in r1, 36 in r3  [r1:i5 r3:i5]
  sqlite "UPDATE stock SET on_hand = on_hand - ? WHERE sku = ?"  at inventory.py:101 in apply_order: 30 in r1, 36 in r3  [r1:i6 r3:i6]
  sqlite "INSERT INTO applied_orders (order_id, sku, quantity, applied_at) VALU..."  at inventory.py:105 in apply_order: 30 in r1, 36 in r3  [r1:i7 r3:i7]
  sqlite COMMIT  at inventory.py:100 in apply_order: 30 in r1, 36 in r3  [r1:i8 r3:i8]
logs: 1 of 3 groups differ
  WARNING order_sync "order %s skipped: %s"  dropped by the level  at job.py:58 in sync_orders: 6 in r1, none in r3  [r1:l2]
data: the same in both (0 places)
not compared: values, shapes of arguments and results, durations, cpu and memory, the lines of `path`, which process or thread an event was in
next: ormaos exceptions r1:e1 | ormaos tree r1:c167 | ormaos io r1:i3 | ormaos logs r1:l2 | ormaos tree r3:c167
```

The `code:` line says whether the two recordings ran the same version of the code, when git knows it. The demo runs inside the repository you cloned, so it is there: the commit is the one you cloned (`07e437e05d` when this was written), and the change in `parse.py` is the 1 file changed. Two recordings of the same commit with the same uncommitted changes give `code: the same code version in r1 and r3`. When no commit was read in either (a folder that is not a repository), there is no `code:` line, and the last line ends with `, the versions of the code`: they were not compared. If you record `r3` with `python job.py` instead of `.venv/bin/python job.py`, one more line says so: `command: .venv/bin/python job.py in r1, python job.py in r3`.

An address belongs to one recording, so `diff` never matches by address. It matches a call, an exception, an I/O event or a logging record by where it is in the code (file, function, line), and events at the same place by order. The answer says what each recording has, with the counts; it does not say which one is right. Two recordings of the same code and the same input give `the same in both` five times.

`data:` compares the DataFrames, arrays and tensors at the calls. For each place (a function and one of its arguments, or its result) it names the first call, in order, where what was recorded is not the same: `frame of clean at job.py:6, call 1: 4 rows x 3 columns: ... in r1; 3 rows x 3 columns: ... in r2`, or `nan 0` in one and `nan 1` in the other. The smallest and the largest number are not compared.

### The `StopIteration` of an `await`

When a coroutine awaits a future and the future finishes (`await asyncio.gather(...)`, `await future`), Python raises a `StopIteration` inside the coroutine to hand over the result, and takes it itself: no `except` ever sees it. Ormaos records each one, counts them apart and groups them by the line of the `await` (here on another program, not the demo):

```
$ ormaos exceptions r1
r1: 3 exceptions (0 swallowed, 0 uncaught, 3 StopIteration ended at await)
3x StopIteration ended at await, at aw.py:11 in main  [r1:e1]
```

An `await` of another coroutine, or of `asyncio.sleep`, produces none. With `--json`, `taken_by_interpreter` has the total, the counts and one group per origin with the address of every occurrence.

### What is there: `ormaos list` and `ormaos status`

```
$ ormaos list
1 recording in .ormaos, newest first
r1  2026-11-13 14:38:30  complete  exit 0  …ms  1 process, 322 calls, 7 exceptions (6 swallowed), 182 io  .venv/bin/python job.py
next: ormaos show r1
```

Each recording has a state: `complete`, `incomplete` (a process ended without writing everything, or the run has no end record: `ormaos show` says which) or `in progress` (no end record yet, and its process is alive).

`ormaos status` says the version, whether this Python can record, whether the command itself runs inside a recording, the limits of a recording (per process, with the variable that changes each), the space `.ormaos/` uses and its largest recording, how many recordings there are, the last one, the ones in progress and the ones left incomplete. Ormaos sets no limit on the size of `.ormaos/` and deletes nothing from it.

## Recording less: `--only`

```bash
ormaos run --only calls,io -- python job.py        # the capabilities to record, separated by commas
ormaos run --only context -- python train.py       # only the command, its processes, exit code, time and memory
```

The capabilities are `context`, `calls`, `exceptions`, `path`, `io`, `logs`, `dataframes` and `tensors`. `context` is always recorded. `path` also needs `calls` and a scope (`--path`); `dataframes` and `tensors` need `calls`. `values` is not a capability of `--only`: it has its own option. A name that is not a capability is rejected before anything runs, with exit code 2 and the list of names. The choice reaches every Python process of the recording (in `ORMAOS_CAPABILITIES`), and what was left out is in `not_collected`, with the reason.

With `--only context` nothing is watched inside the program. With any other choice, the calls and exceptions that were not asked for are still followed while the program runs (the I/O and the lines are attached to them) and are left out when the recording is written: the recording is smaller, the program is not much faster.

The I/O events are the same whatever else is recorded: a test records one program with eight capability sets and compares the I/O of each, by kind, by line and by count.

## Values, only when you ask: `--values`

```bash
ormaos run --values -- python job.py
```

Without this option no value is recorded, and nothing turns it on by itself: not an environment of the project, not `--only`. With it, this one recording also holds:

- the arguments and the results of the calls, and the messages of the exceptions,
- when they are `None`, `bool`, `int`, `float`, `str`, or a `list`, `tuple`, `set`, `frozenset` or `dict` of those (two levels, the first 10 items). An object of any other type keeps its shape only: writing it would run code of your program.
- each cut at 200 characters (`ORMAOS_MAX_VALUE`), with the full length said,
- with what is likely a secret written as `***`: a value whose name says so (an argument, a dict key or a function named like `token`, `key`, `password`, `secret`, `auth`, `cookie`, `session`, `credential`), the user and password of a URL, `name=value` pairs with such a name inside a text, `Bearer ...`, keys with a known prefix, and long random strings (hashes, UUIDs, JWTs).

From another program, not the demo:

```
r2:c3 norm(x: ndarray[3 float64], t: Tensor[2x3 float32 cpu], token: str[3]="***") -> tuple[2]  job.py:19  …us
  message     "bad order 17 for ana@example.com"  (recorded with --values: cut at a size limit, likely secrets written as ***)
```

The recording says that it holds values: in the header of every process file (`core.values`, and `values` among the capabilities), in `ormaos show` (`values: recorded in this recording ...`) and in `not_collected`. Masking goes by names and forms; it is a best effort, and a secret with a plain name and a plain form is written. Environment values, SQL parameters, file contents, request bodies and the arguments of logging records are not recorded with `--values` either. `ormaos diff` does not compare values.

## Which code ran

Before the command starts, `ormaos run` asks git for the commit and whether there are uncommitted changes, and keeps a hash, a flag, the number of changed files and a hash of the changes: no file name, no branch name, no content. `ormaos show` prints it and `ormaos diff` says when the two versions differ. Outside a repository, or without `git`, the recording says that the commit was not read, and why. A `with ormaos.record():` block starts no program inside yours: it reads the commit from the files of `.git` and says that uncommitted changes were not checked.

## In a script or a notebook: `with ormaos.record():`

```python
import ormaos

with ormaos.record():
    main()
```

The block is recorded into `.ormaos/` like a run, with the Python processes started inside it, and is read with the same commands. Only what runs inside the block is recorded.

- Options: `path="job.py:sync_orders"` (one scope, or a list), `io=False`, `only="calls,io"` (or a list; a name that is not a capability raises `ValueError` when `record` is called, before the block), `values=True` (the same as `--values`; the default is `False`), `summary=True` (the short summary on stderr when the block ends; nothing is printed without it), `root="some/folder"` (the recordings go to that folder instead of `./.ormaos`; the reading commands only read `./.ormaos`).
- The object it gives has `name` (`r3`), `directory` and `reason` (why nothing is recorded, when that is the case).
- If the recording cannot start, the block runs unrecorded and nothing is raised or printed. An exception of the block goes through unchanged.
- Under `ormaos run`, the block is part of that recording.
- In a Jupyter notebook the cells are your code. It runs in a real kernel in the compatibility matrix.

## For coding agents: `ormaos guide`

```bash
ormaos guide                               # the guide, as text (or --json)
ormaos guide --agents-md                   # one line to put in the AGENTS.md of your project
ormaos guide --agents-md --write           # shows the change as a diff, then adds the line to AGENTS.md
ormaos guide --agents-md --write FILE      # the same, for another file
```

The guide is written for a coding agent and is read in one call. It starts with what Ormaos answers (what ran, how often, what was raised and caught, what I/O happened, what was logged, what the data looked like, what was not recorded), then how to ask, then how to compare two executions (record, change, record again, `ormaos diff`), then one short part per kind of program (web backend, jobs, tests, data, ML, AI apps, code written by agents) with the questions about the execution that each one asks and the verb that answers each, and it ends with the capabilities that this Python can record. Without `--write`, no file is touched. [skills/ormaos/SKILL.md](skills/ormaos/SKILL.md) is the same guidance as a skill: copy the folder `skills/ormaos` into the skills folder of your agent.

## Exit codes

| Command | Code | When |
|---|---|---|
| `ormaos run -- <command>` | the command's own | always, whatever was or was not recorded |
| | 128 plus the signal number | the command was ended by a signal, as a shell reports it |
| | `127` | the command was not found |
| | `126` | the command could not be started |
| | `2` | the options of `ormaos run` were not understood; the command did not run |
| a reading verb, `guide` | `0` | it answered |
| | `1` | the question has no answer: no such recording or address, nothing recorded there, a recording that cannot be read, a file that cannot be written (`guide --write`) |
| | `2` | the command line was not understood |
| | `141` | the reader closed the pipe before the output ended: it ends quietly, with the code a shell reports for a closed pipe (128 plus `SIGPIPE`). With a reader that waits for input, like `head`, that happens only for an output larger than the pipe buffer; a short output piped into `head -3` exits `0` |

## A process that ends early

The recorder writes while the program runs: after every 256 records, when the oldest waiting record is 0.2 seconds old (checked when a record arrives), and when a call that has no call of your code above it starts or ends. Each write ends with a checkpoint: the calls that have not returned, the exceptions whose end is not known, and whether anything is still unwritten.

So a recording can be read while the program is still running, and after `kill -9`. `ormaos show` then marks it `(incomplete)`, the calls that had not returned are shown as `-> open`, and `not_collected` says which process may miss its last events.

A recording is incomplete when a process ended without writing all its events, whoever ended it. A pool worker that its pool ends while it waits for a task lost nothing, and the recording is complete; a worker ended in the middle of a task did. For every process that a signal ended, `ormaos show` says which signal and who sent it:

- `was ended by its pool with signal 15`
- `was ended by the program (process 1) with signal 15` (`terminate()` or `kill()` of `multiprocessing` or `subprocess`, or `os.kill`)
- `was ended by signal 9, which the program was not seen sending (from outside, or by a way that is not watched)`

followed by `nothing left to write` or `events not written`. When nothing saw the signal, it says that no signal was seen.

## The files

A recording is `.ormaos/r<N>/`, with `run.jsonl` (written by `ormaos run` or by the block) and one `p<pid>-<time>.jsonl` per Python process. `.ormaos/` has its own `.gitignore`. The format is provisional and will change: every file starts with a line that says `"format": "provisional-0"`.

- The first line of a process file has two parts. `core` is what a recorder of any language would write: the process (`pid`, `ppid`, `cwd`), the `capabilities` that were recorded (`context`, `calls`, `exceptions`, `path`, `io`, `logs`, `dataframes`, `tensors`, and `values` when the run asked for them), `values` (`false`, or what was recorded of them and how it was cut and masked), what is never recorded, and `anchor`. `python` is what only this recorder knows: the version, the executable, how Python was started, whether the process was forked, the path scope.
- The first line of `run.jsonl` has only `core`: the command (by name and shape), the working directory, the names of the environment variables, the platform, and `anchor`.
- `anchor` ties the times of the events to the wall clock: `{"t": 0, "unix": ..., "clock": "monotonic, nanoseconds"}`. Event times (`t`) are nanoseconds on a monotonic clock, and the anchor says which moment `t = 0` was.

## Compatibility

[docs/compatibility.md](docs/compatibility.md) has one small example per row, run in CI: pytest, Flask, FastAPI, Django, a Click command line, pandas, numpy, torch on the CPU, `with ormaos.record():` in a script, a Jupyter notebook, and coverage.py running at the same time. Each row says "works" or "works, with these limits".

## Limitations

What Ormaos does to your program:

- **It takes one `sys.monitoring` tool id.** Ormaos uses tool id 4, or 3 when 4 is taken. A program that asks for that same id gets `ValueError: tool 4 is already in use`, and a program that takes all six ids cannot run under Ormaos. The ids of debuggers, coverage tools and profilers (0, 1, 2, 5) are free, and `sys.settrace` and `sys.setprofile` work as always. If your program turns Ormaos's tool off, recording stops there and `not_collected` says so.
- **It sets the sqlite3 trace callback.** sqlite3 has no event for statements, so Ormaos sets the trace callback of each connection as soon as the connection is made: this is the one place where it sets something on an object of your program. If your program sets or clears the trace callback itself, your choice stays and works as always; the statements of that connection are not recorded after that, and `not_collected` names the connection and the line (when the call is made by Python code). If your program had already set a callback when Ormaos comes to set its own, yours is kept and called after Ormaos's, with the same statement; in that one case your callback has one more frame above it on the stack.
- **`with ormaos.record():` changes the environment during the block.** It sets `ORMAOS_DIR`, `ORMAOS_PATH` and `ORMAOS_IO` (and `ORMAOS_CAPABILITIES` when `only=` is given, `ORMAOS_VALUES` when `values=True`) in `os.environ` (that is how child processes find the recording), and when the block ends it puts each back to the value your program had, or removes it if it had none. Every recording of a block says so in `not_collected`.
- **Your program can see Ormaos.** `.ormaos/` is created in the current directory. Under `ormaos run`, `ORMAOS_DIR` is in the environment, and a few modules (`ormaos` and some of the standard library) are already imported when your program starts.
- **`ormaos run` runs `git` before your command.** Up to four read-only git commands in the working directory (`rev-parse` twice, `status`, and `diff` only when there are uncommitted changes; three in a clean repository), with `GIT_OPTIONAL_LOCKS=0` so that nothing is written to the repository, each given 5 seconds.
- **`ormaos run` waits a moment at the end.** After the command has ended, it waits up to one second for Python processes of the recording that are still alive, before it prints the summary.
- **A signal by exit code.** When the command is ended by a signal, `ormaos run` exits with 128 plus the signal number, as a shell reports it.

The cost:

- **Recording adds work to every call of your code.** A program that makes very many small calls runs many times slower while it is recorded, and its recording is large. A program that spends its time in I/O or inside libraries is affected much less. See "Overhead".
- **Limits per process.** At most 200,000 calls, 50,000 exceptions, 200,000 lines, 100,000 I/O events and 50,000 logging records are kept per process (`ORMAOS_MAX_CALLS`, `ORMAOS_MAX_EXCEPTIONS`, `ORMAOS_MAX_LINES`, `ORMAOS_MAX_IO`, `ORMAOS_MAX_LOGS`). What comes after is listed in `not_collected`. The work of noting an event is still done after a limit is reached.
- **Describing data takes time.** Counting the nulls of a frame and the NaN of an array reads the whole of it, at every call that receives or returns it. The limits above bound it (size, and 2 seconds per process); `--only` without `dataframes` and `tensors` does none of it.
- **Reading a large recording.** `show`, `list`, `status` and the summary read a recording line by line and keep no call in memory. `tree`, `exceptions`, `io`, `path` and `diff` load the whole recording.

What a recording can miss (each is said in `not_collected` when it happens, unless noted):

- A Python that the command starts without `ormaos` installed, without its site packages (`-S`), or without `ORMAOS_DIR` in its environment is not recorded. When the recorded program started it with `subprocess`, the recording says how many are missing; that count comes from the I/O events, so with `--no-io` it is not made, and `not_collected` says that it was not checked. When no Python at all was recorded, it says that.
- A process that is killed loses the events it had not written yet: at most 256 records, or what arrived in its last 0.2 seconds.
- A thread that was already running when a `with ormaos.record():` block started: only the calls it starts inside the block are recorded, with nothing above them. The function that contains the block is not a call of the recording.
- At the recursion limit, the recorder has no room to note an event: calls and exceptions around that point can be missing or lack their end. The recording says how often.
- A file that is iterated (`for line in f`, `csv.reader(f)`) or written by `print(..., file=f)` is read or written inside C code, so only its `open` is seen. A file that was opened and that no call was seen reading (or writing) is listed, with the line that opened it; this goes by file name, so a file read once through `read()` and once by iteration is not listed.
- Sockets, directory and file-system operations (`os.listdir`, `os.mkdir`, `os.remove`, ...) and `os.read`/`os.write` are not recorded; each line of your code that does one is listed, with a count.
- I/O that no line of your code is waiting for is not recorded; it is counted in one line.
- A logging record made without the functions of a logger (`Logger.handle`, `Logger.makeRecord` called directly, a record made in C) is not seen (not listed).
- A logger whose class replaces `debug`, `info` and the others with its own code is seen only when that code calls the standard ones.
- A path or a program name longer than 300 characters is cut.
- Other databases, and anything a C library does by itself, are never seen (not listed).

What a recording can say imprecisely:

- For `except*` the handler line is the first clause of the `try`; which clauses took a part of the group is not recorded.
- An exception that is kept and raised again later (`raise saved`) is reported at the line where it was first raised.
- Exceptions are told apart by their place in memory while they are in flight. Two exceptions of the same type, the second created exactly where the first one just left, can be read as one.
- Who sent a signal is known only for signals sent through `multiprocessing`, `subprocess` or `os.kill`, and the signal itself only for the command of `ormaos run` and for children that their parent waited for.
- In SQL, a double-quoted word after `ON`, `AS`, `FROM`, `JOIN` and similar, or next to a dot, is kept as a name. SQLite reads such a word as a string when no column has that name, so a string written that way is recorded.
- A secret that is part of a URL path (`/reset/<token>`) is recorded with the path.
- On the command line, every word that is not an option, a script or a module is hidden, also a harmless one such as a subcommand.
- The hash of the uncommitted changes covers the files git tracks. Two recordings whose only difference is in a file that git does not track have the same hash.
- `dropped by the level` is what the logger decided. A record that the logger let through and a handler or a filter then stopped is shown as made.
- A message template that your code keeps in a variable or a constant of another module is recorded as made at run time (its shape only): a template is recognised when it is a string written in the function that logs.
- With `--values`, masking is by name and form: it can leave a secret (a short password in an argument named `value`) and it can hide a harmless text (a long identifier with digits).
- In text, a name of your program that is one plain word is printed without quotes, whatever the word says. In `--json` it is in a field that `program_data` names.

Tested on Linux and macOS, in CI: Python 3.12, 3.13 and 3.14 on Linux, 3.12 and 3.14 on macOS.

## Overhead

Measured on one machine: AMD Ryzen 7 7735HS with Radeon Graphics, 16 logical CPUs, x86_64; Linux-7.0.0-44-generic-x86_64-with-glibc2.43; CPython 3.13.17; ormaos-python at commit [`0881a3d`](https://github.com/ormaos/ormaos-python/commit/0881a3df9b5a1dfc16dbc220704274dcf04e8e66), no uncommitted changes, as [bench/RESULTS.md](bench/RESULTS.md) records it; N = 20 runs of each row; 2026-11-28 21:36 -03. Each time is the whole command, in milliseconds of wall-clock time. With Ormaos, it includes starting the CLI and reading the recording back for the summary.

| Workload | Median without Ormaos (ms) | Median with the default, `ormaos run -- python` (ms) | Ratio | Source |
|---|---:|---:|---:|---|
| CPU: 150,000 calls of very small functions | 85.4 | 2711.0 | x31.76 | [bench/RESULTS.md](bench/RESULTS.md#cpu-bound-workload) |
| I/O: a SQLite file, and small files written and read back | 36.3 | 274.9 | x7.57 | [bench/RESULTS.md](bench/RESULTS.md#io-workload) |

The CPU workload is the worst case: the cost grows with the number of calls. [bench/RESULTS.md](bench/RESULTS.md) has the other capability sets (context only, without I/O, with `--path`), the spread of the runs, and what each recording held.

What was expected was written and pushed before this run, in [bench/EXPECTATIONS-2026-11-28.md](bench/EXPECTATIONS-2026-11-28.md): both ratios within 15% of the run of 2026-11-27 (x34.28 and x7.69). It held: x31.76 is 7.4% below x34.28, and x7.57 is 1.6% below x7.69.

## Not yet

- A package on PyPI. Install from GitHub.
- A stable file format. Today's is `provisional-0`.
- Windows: not tested.
- Reading commands for a folder other than `./.ormaos`.
- Line-by-line reading for `tree`, `exceptions`, `io`, `path` and `diff`.
- A way to know which signal ended a process that nothing waited for.
- Web servers that start worker processes (uvicorn, gunicorn) in the compatibility matrix.

## Development

```bash
uv sync
uv run ormaos --version
uv run ruff format . && uv run ruff check .
uv run mypy --strict src
uv run pytest
uv sync --group data && uv run --group data pytest                    # with pandas, numpy and torch (CPU): the tests of dataframes and tensors
uv sync --group compat && uv run --group compat pytest tests/compat   # the compatibility matrix
```

## License

Apache 2.0. See [LICENSE](LICENSE).

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).
