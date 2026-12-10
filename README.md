# doc-claims

Keep the numbers in your documentation honest. Each figure you quote ("150 modules", "24 rules", "3 functions") is linked to a command that recomputes it and to a tolerance. `doc-claims` runs the commands, compares, prints a table, and exits with code 1 if any figure has drifted.

Single file, Python 3.11+ standard library only (`tomllib`). Commands run through `bash`.

## Usage

```
python doc_claims.py CLAIMS.toml [--root DIR] [--only ID] [--allow CMD] [--json] [--lang fr|en]
```

- `--root DIR`: directory where commands run (default: current directory).
- `--only ID`: check only this claim (repeatable).
- `--allow CMD`: add a command to the allowlist (repeatable).
- `--json`: machine-readable output (`total`, `failures`, `claims[]` with `id`, `expected`, `got`, `status`).
- `--lang`: labels of the text output (`fr` is the default, `en` for English).

Exit code: 1 if at least one claim is `ECART` (mismatch), `ERREUR` (no number in the output) or `REFUS` (command refused); otherwise 0. `SKIP` (a required resource is missing) does not fail.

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

The first number printed by `cmd` is compared with `expected`; the claim passes if `|actual - expected| <= tol`.

`{name}` in a command is replaced by the path in `[vars]`, or by the environment variable `DOC_CLAIMS_NAME`. If the file does not exist, the claim is `SKIP`.

## Safety

Commands are checked before running: no `;`, `&`, `<`, `>`, backticks or `$(...)` outside quotes; every piped segment must start with an allowlisted command. Default allowlist: `grep wc git python python3 tr sort uniq head tail cut`. `git` is limited to `ls-files log rev-list grep show cat-file`; `python` to `python -c`. The check is a guard against accidents, not a sandbox: only run configurations you trust.

## Example

```
cd examples
python ../doc_claims.py claims.toml --lang en
```

```
id                expected  actual  state
functions               3       3  OK
data-lines              4       4  OK
wrong-on-purpose       10       3  ECART
3 claims, 1 mismatch(es)
```

The third claim is wrong on purpose, so the exit code is 1.

## Tests

```
python -m unittest discover -s tests
```

## License

Apache-2.0, see [LICENSE](LICENSE).
