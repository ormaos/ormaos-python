# Recording overhead

Written by `bench/run.py`. Each row is the whole command, from start to exit, in milliseconds of wall-clock time: for `ormaos run` that includes starting the CLI, running the program, and reading the recording to print the summary.

- N: 20 runs of each row, after 1 discarded; the rows take turns
- Machine: AMD Ryzen 7 7735HS with Radeon Graphics, 16 logical CPUs, x86_64
- OS: Linux-7.0.0-44-generic-x86_64-with-glibc2.43
- Python: CPython 3.13.17
- Ormaos: 0.0.1
- Commit of ormaos-python: 0881a3df9b5a1dfc16dbc220704274dcf04e8e66, no uncommitted changes
- Temporary directory: /tmp
- When: 2026-11-28 21:36 -03

## CPU-bound workload

`bench/workloads/cpu_bound.py`: 150,000 calls of small pure-Python functions, no I/O.

| Capability set | Command | Median (ms) | p25-p75 (ms) | Min-max (ms) | Added to the median | Recorded in one run |
|---|---|---:|---:|---:|---:|---|
| without Ormaos | `python` | 85.4 | 84.2-86.5 | 83.3-116.2 |  | nothing |
| context only | `ormaos run -- env -u ORMAOS_DIR python` | 143.4 | 142.5-144.6 | 140.9-157.0 | 58.0 (x1.68) | the context of the command |
| calls and exceptions | `ormaos run --no-io -- python` | 2573.7 | 2562.3-2591.7 | 2548.9-2648.2 | 2488.3 (x30.15) | 150,002 calls, 0 exceptions, 0 io events |
| calls, exceptions and path | `ormaos run --no-io --path cpu_bound.py:score -- python` | 2768.6 | 2747.1-2784.3 | 2733.5-2804.3 | 2683.2 (x32.44) | 150,002 calls, 0 exceptions, 150,000 lines, 0 io events |
| calls, exceptions and io (the default) | `ormaos run -- python` | 2711.0 | 2691.9-2723.9 | 2637.4-2774.3 | 2625.6 (x31.76) | 150,002 calls, 0 exceptions, 0 io events |

Listed as not collected in these recordings:
- context only: everything inside Python: no Python process reported: the command started no Python, or a Python without ormaos installed in its environment

## I/O workload

`bench/workloads/io_bound.py`: a SQLite file (2,000 inserts in 20 transactions, 200 queries) and 200 small files written and read back.

| Capability set | Command | Median (ms) | p25-p75 (ms) | Min-max (ms) | Added to the median | Recorded in one run |
|---|---|---:|---:|---:|---:|---|
| without Ormaos | `python` | 36.3 | 35.8-36.9 | 35.0-40.0 |  | nothing |
| context only | `ormaos run -- env -u ORMAOS_DIR python` | 95.2 | 94.2-95.9 | 93.0-99.4 | 58.8 (x2.62) | the context of the command |
| calls and exceptions | `ormaos run --no-io -- python` | 149.1 | 148.3-150.0 | 145.5-155.3 | 112.8 (x4.10) | 2,402 calls, 0 exceptions, 0 io events |
| calls, exceptions and path | `ormaos run --no-io --path io_bound.py:store -- python` | 152.2 | 151.6-153.0 | 148.9-155.6 | 115.8 (x4.19) | 2,402 calls, 0 exceptions, 2,000 lines, 0 io events |
| calls, exceptions and io (the default) | `ormaos run -- python` | 274.9 | 272.8-277.0 | 269.8-281.5 | 238.6 (x7.57) | 2,402 calls, 0 exceptions, 3,042 io events |

Listed as not collected in these recordings:
- context only: everything inside Python: no Python process reported: the command started no Python, or a Python without ormaos installed in its environment

## How to read it

- "Added to the median" is the median of the row minus the median of "without Ormaos", and their ratio.
- "context only" is `ormaos run` around a Python that starts without the recorder: the cost of the command itself, with nothing recorded inside Python.
- The other rows record inside Python. Their cost grows with the number of calls, lines and I/O events, shown in the last column, and with the time to read the recording back for the summary.
- These are two workloads on one machine. Another program has another number of calls per second, and another cost.
