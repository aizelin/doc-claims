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

<p align="center">
  <img alt="How doc-claims works: for each claim it checks the files, the command allowlist, runs the command and compares the first number printed with the expected value; the sentence in the document is read only with check_quotes" src="docs/img/how-it-works.en.svg" width="640">
</p>

It is a single Python file that uses only the standard library.

## Quick start

You need Python 3.11 or later (for `tomllib`) and the programs your commands use. On Windows, `grep`, `wc` and the others come with [Git for Windows](https://git-scm.com/).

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
check_quotes = true        # default false: also look for `quote` in `file`

[vars]                     # optional: files used as {name} in commands
summary = "build/summary.txt"

[[claim]]
id = "modules"             # unique name, used by --only
file = "docs/overview.md"  # where the figure is quoted
quote = "150 modules"      # the quoted text
expected = 150
tol = 0                    # optional absolute tolerance, default 0
cmd = "grep -E '^built' {summary}"
format = "en"              # optional: how to read `1,234` in the output, "en" or "fr"
unit = "modules"           # optional: text that must follow the number in the output
```

Paths are relative to `--root`. An unknown key, a duplicate `id` or a file without any `[[claim]]` is an error.

The first number printed by `cmd` is compared with `expected`, exactly. The claim passes if `|actual - expected| <= tol`.
`12 480`, `1,234,567`, `1_000`, `5,83`, `1e-05` and `0xff` are read as numbers; the `8` of `T8` is not. `1,234` alone can be
read in two ways: it is an error unless `format` is given.

`{name}` in a command is replaced by the path in `[vars]`, or by the environment variable `DOC_CLAIMS_NAME`. If the file does not exist, the claim is `SKIP`. A name declared nowhere is an error; `name = ""` in `[vars]` declares it without a value, so that the claim is `SKIP` until the environment gives one. `{{name}}` is the literal text `{name}`.

## Usage

```text
python doc_claims.py CLAIMS.toml [--root DIR] [--only ID] [--allow CMD] [--strict] [--json] [--lang fr|en]
```

| Option | Meaning |
|---|---|
| `--root DIR` | directory where commands run (default: current directory) |
| `--only ID` | check only this claim (repeatable) |
| `--allow CMD` | add a command to the allowlist (repeatable) |
| `--strict` | a `SKIP` fails the run |
| `--json` | machine-readable output: `total`, `failures`, `skipped`, `claims[]` with `id`, `expected`, `got`, `status` |
| `--lang fr\|en` | language of the text output (default: `fr`) |

| State | Meaning | Fails the run |
|---|---|:-:|
| `OK` | the figure is still true, within the tolerance | no |
| `ECART` | mismatch | **yes** |
| `ERREUR` | the command failed or took more than 120 s, or its output has no number, an ambiguous one, or lines that disagree | **yes** |
| `PERIME` | with `check_quotes`: the quote is no longer in the document, or gives another number | **yes** |
| `REFUS` | command refused by the allowlist | **yes** |
| `SKIP` | a required file is missing | only with `--strict` |

The exit code is 1 if at least one claim fails, 2 if the configuration cannot be used, otherwise 0, so the command can be used as it is in a Git hook or a CI job.

## Safety

Commands are checked before running:

- no shell runs them: `doc_claims.py` splits the command into words itself and starts each program directly. It knows words, quotes, `\`, `|` and the file patterns `*`, `?`, `[...]`;
- anything else that a shell would interpret is refused: `;`, `&`, `||`, `<`, `>`, parentheses, braces, line breaks, comments, a `~` that stands for a folder, and outside single quotes backticks and `$` followed by a name or a bracket;
- every piped segment must start with an allowlisted command. Default: `grep wc git python python3 tr sort uniq head tail cut`;
- `git` is limited to `ls-files log rev-list grep show cat-file`, and `python` to `python -c`; `python` and `python3` are the interpreter that runs `doc_claims.py`;
- options by which `sort`, `uniq` and `git` write a file or start another program are refused (`sort -o`, `uniq IN OUT`, `git grep -O`, `git log --output`).

A command that fails is an `ERREUR` even if it printed a number, anywhere in the pipeline. `grep` without a match is not a failure. The programs run one after the other, each on the whole output of the previous one.

On Windows, the programs of Git Bash are used, not those of WSL. They are started by a constant `bash` script that receives the arguments in a file. `DOC_CLAIMS_BASH` names another `bash.exe`.

> [!WARNING]
> This check is a guard against accidents, not a sandbox. Only run configurations you trust.

What it does not stop:

- the configuration chooses its own allowlist, so running it is running code: do not run one from a pull request you have not read;
- `python -c` runs any code, and it is in the default allowlist. For a stricter check, set `allow` without `python` and `python3`;
- a program you add to the allowlist is trusted with all its options (`awk`, `find -exec`, `sed` can start programs or write files);
- the allowed programs can read any file you can read, and are looked up in your `PATH`;
- `git` follows your Git configuration (`textconv` filters, for instance).

## Limits

- Only numbers are compared, and only the first one printed by the command. `3 100` is read as 3100: select one column of `wc` with `cut` or an option.
- Without `check_quotes`, `file` and `quote` are informational: the tool does not check that the sentence is still in the document.
- Units are not converted.
- With `check_quotes`, a quote with several numbers passes if one of them is the expected one, and a quote without digits ("twenty rules") is only looked for.
- A command is stopped after 120 s, or if a program writes more than 500 MB.
- Without `--strict`, a `SKIP` does not fail the run. Read the table if a missing file matters to you.

## Contributing

Bug reports and patches are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The tests need nothing else than Python, `git` and `bash`:

```sh
python -m unittest discover -s tests
```

Please report security problems privately, as described in [SECURITY.md](SECURITY.md). To cite the tool, use [CITATION.cff](CITATION.cff).

## Related project

`doc-claims` comes from [Aizelin](https://github.com/aizelin/aizelin), a formally verified RISC-V computer.

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE).
