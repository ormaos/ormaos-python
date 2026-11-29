# Expectations for the overhead run of 2026-11-28

Written before the run, at commit d5060d3. Expect the CPU and I/O ratios within 15% of the 2026-11-27 run (x34.28 and x7.69), because today's changes do not touch the path of a call or an I/O event.

- The ratios are those of the default row (`ormaos run -- python`) of each workload in `bench/RESULTS.md`. Within 15% means x29.14 to x39.42 for the CPU workload and x6.54 to x8.84 for the I/O workload.
- One of today's changes is on the way of an I/O event without changing its work: the audit hook is now one function of the module that hands the event to the recorder, where it was a method of the recorder. The same checks run in the same order.
- The run: `uv run python bench/run.py --runs 20`, on the same machine and the same Python (CPython 3.13.17) as the run of 2026-11-27, at the commit that `bench/RESULTS.md` names.
- Whether this held is said in the Overhead section of the README, next to the new numbers.
