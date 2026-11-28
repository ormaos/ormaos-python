# Security

## Reporting a vulnerability

Write to **hello@ormaos.com**. Please do not open a public issue for a vulnerability, and do not put its details in a pull request.

Say what you found, the version or commit of `ormaos`, the Python version, and the steps to see it. A small program that shows it helps most. If the report holds data of yours (a recording, a secret that leaked into one), replace the data before you send it.

We read every report. Ormaos is a small project built for a hackathon: there is no team on call and no bug bounty, so we do not promise a time for an answer or for a fix.

## What is in scope

This repository: the recorder (what runs inside your Python process under `ormaos run` or `with ormaos.record():`) and the command line that reads recordings. For example:

- a value that reaches `.ormaos/` when values were not asked for (an argument, an environment value, an exception message, a SQL literal, a secret on the command line);
- a secret that `--values` writes although its name or form is one the README says is masked;
- the recorder changing what the recorded program does, or running code of the program that it says it does not run;
- a recording, or a name inside one, that makes a reading command run code, write outside `.ormaos/`, or print text of the program as if Ormaos had said it;
- anything that sends data off the machine. Ormaos has no network code; a report that finds some is in scope.

## What is not in scope

- A recording made with `--values` holds values, cut and masked on a best effort. That it can hold a secret with a plain name and a plain form is said in the README, under "Values, only when you ask" and "Limitations".
- Names are recorded as they are: file paths, function names, table names, host names, URL paths. A secret that a program puts in a name is recorded with the name. This is said in the README.
- `.ormaos/` is a folder on your disk. Who can read your files can read your recordings.
- The websites (`ormaos.com`, `docs.ormaos.com`) and the examples are in other repositories; write to the same address.

## Supported versions

There is no release yet. Fixes go to `main`.
