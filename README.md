<div align="center">

# doc-claims

[Français](README.fr.md) · **English**

**Keep the numbers in your documentation true.**<br/>
Every figure you quote is linked to the command that recomputes it.

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-283272)
![Dependencies: none](https://img.shields.io/badge/python%20dependencies-none-2e7d32)

[Why](#why) · [Quick start](#quick-start) · [Configuration](#configuration) · [Usage](#usage) · [Safety](#safety) · [Limits](#limits) · [Contributing](#contributing)

</div>

---

## Why

A README says "150 modules" or "24 rules". The code moves on, the sentence does not, and nobody notices. `doc-claims` turns each of these figures into a check: a command that recomputes the number, the value you announced, and a tolerance. It runs the commands, compares, prints a table, and exits with code 1 if any figure has drifted.

```mermaid
flowchart LR
  D["Documentation<br/>'150 modules'"] --> C["claims.toml<br/>expected = 150<br/>cmd = grep, wc, git..."]
  C --> R["doc-claims<br/>runs each command"]
  R --> O["OK<br/>exit code 0"]
  R --> K["ECART<br/>exit code 1"]
```

It is a single Python file that uses only the standard library.

## Quick start

You need Python 3.11 or later (for `tomllib`) and `bash`, which runs the commands.

```sh
git clone https://github.com/aizelin/doc-claims.git
cd doc-claims/examples
python ../doc_claims.py claims.toml --lang en
```

```text
id                expected  actual  state
functions               3       3  OK
data-lines              4       4  OK
wrong-on-purpose       10       3  ECART
3 claims, 1 mismatch(es)
```

The third claim is wrong on purpose, so the exit code is 1. `ECART` is French for "mismatch".

To use it in your own project, copy `doc_claims.py` into the repository and write a `claims.toml` next to your documentation.

## Configuration

```toml
[settings]                 # optional
allow = ["grep", "wc"]     # replaces the default allowlist

[vars]                     # optional: files used as {name} in commands
summary = "build/summary.txt"

[[claim]]
id = "modules"             # unique name, used by --only
file = "docs/overview.md"  # where the figure is quoted (informational)
quote = "150 modules"      # the quoted text (informational)
expected = 150
tol = 0                    # optional absolute tolerance, default 0
cmd = "grep -E '^built' {summary}"
```

The first number printed by `cmd` is compared with `expected`. The claim passes if `|actual - expected| <= tol`.

`{name}` in a command is replaced by the path in `[vars]`, or by the environment variable `DOC_CLAIMS_NAME`. If the file does not exist, the claim is `SKIP`.

## Usage

```text
python doc_claims.py CLAIMS.toml [--root DIR] [--only ID] [--allow CMD] [--json] [--lang fr|en]
```

| Option | Meaning |
|---|---|
| `--root DIR` | directory where commands run (default: current directory) |
| `--only ID` | check only this claim (repeatable) |
| `--allow CMD` | add a command to the allowlist (repeatable) |
| `--json` | machine-readable output: `total`, `failures`, `claims[]` with `id`, `expected`, `got`, `status` |
| `--lang fr\|en` | language of the text output (default: `fr`) |

| State | Meaning | Fails the run |
|---|---|:-:|
| `OK` | the figure is still true, within the tolerance | no |
| `ECART` | mismatch | **yes** |
| `ERREUR` | the command printed no number | **yes** |
| `REFUS` | command refused by the allowlist | **yes** |
| `SKIP` | a required file is missing | no |

The exit code is 1 if at least one claim fails, otherwise 0, so the command can be used as it is in a Git hook or a CI job.

## Safety

Commands are checked before running:

- no `;`, `&`, `<`, `>`, backticks or `$(...)` outside quotes;
- every piped segment must start with an allowlisted command. Default: `grep wc git python python3 tr sort uniq head tail cut`;
- `git` is limited to `ls-files log rev-list grep show cat-file`, and `python` to `python -c`.

> [!WARNING]
> This check is a guard against accidents, not a sandbox. Only run configurations you trust.

## Limits

- Only numbers are compared, and only the first one printed by the command.
- `file` and `quote` are informational: the tool does not check that the sentence is still in the document.
- A `SKIP` does not fail the run. Read the table if a missing file matters to you.

## Contributing

Bug reports and patches are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The tests need nothing else than Python and `bash`:

```sh
python -m unittest discover -s tests
```

Please report security problems privately, as described in [SECURITY.md](SECURITY.md). To cite the tool, use [CITATION.cff](CITATION.cff).

## Related projects

`doc-claims` comes from [Aizelin](https://github.com/aizelin/aizelin), a formally verified RISC-V computer. See also [claude-guardrails](https://github.com/aizelin/claude-guardrails), which enforces written working rules in Claude Code.

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE).
