#!/usr/bin/env python3
# Copyright 2026 The Aizelin authors
# SPDX-License-Identifier: Apache-2.0
"""doc-claims: check that every figure quoted in documentation matches a command.

Each claim of a TOML file has an id, an expected value, a command and an optional
tolerance. The first number printed by the command is compared with the expected
value. Commands are pipelines of allowlisted programs, started without a shell. Exit
code: 0 no failure, 1 a claim fails, 2 unusable configuration.
Requires Python >= 3.11, and Git Bash on Windows."""
import argparse, glob, json, os, re, shutil, signal, subprocess, sys, tempfile, time
from decimal import Decimal, getcontext
try:
    import tomllib
except ImportError:
    sys.exit("python >= 3.11 required")

getcontext().prec = 400     # figures are compared exactly
TIMEOUT = 120               # seconds per command
MAX_OUTPUT = 500_000_000    # bytes written by one program

DEFAULT_ALLOW = ["grep", "wc", "git", "python", "python3", "tr", "sort", "uniq", "head", "tail", "cut"]
GIT_SUB = ("ls-files", "log", "rev-list", "grep", "show", "cat-file")
CLAIM_KEYS = {"id", "file", "quote", "expected", "tol", "cmd", "format", "unit"}
SETTINGS_KEYS = {"allow", "check_quotes"}
LABELS = {
    "fr": dict(head="attendu  obtenu  état", total="{n} affirmations, {bad} écart(s)", skip=", {n} non vérifiée(s)",
               meta="syntaxe refusée : ", off="commande hors liste blanche : ", quote="guillemet non fermé",
               py="python : seulement -c", git="git : sous-commande interdite", opt="option qui écrit ou lance un programme : ", none="aucun nombre",
               unclear="nombre ambigu : ", unit="unité absente : ", lines="plusieurs lignes, nombres différents",
               time="délai dépassé", big="sortie trop longue", glob="aucun fichier pour ", exit="code de sortie ", name="nom non déclaré : ", nofile="fichier absent : ",
               absent="citation absente de ", other="la citation donne un autre nombre"),
    "en": dict(head="expected  actual  state", total="{n} claims, {bad} mismatch(es)", skip=", {n} skipped",
               meta="syntax not accepted: ", off="command not in allowlist: ", quote="unclosed quote",
               py="python: -c only", git="git: subcommand not allowed", opt="option that writes or starts a program: ", none="no number",
               unclear="ambiguous number: ", unit="unit not found: ", lines="several lines with different numbers",
               time="timed out", big="output too long", glob="no file matches ", exit="exit code ", name="undeclared name: ", nofile="missing file: ",
               absent="quote not found in ", other="the quote gives another number"),
}


class ConfigError(Exception):
    pass


# ---- commands -----------------------------------------------------------------------

NAME = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
LITERAL = re.compile(r"\{(\{[A-Za-z_][A-Za-z0-9_]*\})\}")      # {{name}} is the text {name}


class NoFile(Exception):
    pass


def placeholders(cmd):
    return NAME.findall(LITERAL.sub("", cmd))


def parse_cmd(cmd, vals, lab):
    """Split `cmd` into words, as bash does. Return (error, segments of the pipeline).

    Only words, quotes, `|` and the patterns * ? [...] are known; anything else that bash would
    interpret is refused. A word is a pair (text, pattern), pattern being None without * ? [."""
    segs, word, pattern, magic, state, i = [[]], None, "", False, "", 0

    def refuse(what):
        return lab["meta"] + repr(what), None

    def add(text, special=False):
        nonlocal word, pattern, magic
        word = (word or "") + text
        pattern += text if special else glob.escape(text)
        magic = magic or special

    def end():
        nonlocal word, pattern, magic
        if word is not None:
            segs[-1].append((word, pattern if magic else None))
        word, pattern, magic = None, "", False

    while i < len(cmd):
        c, nxt = cmd[i], cmd[i + 1:i + 2]
        lit, name = LITERAL.match(cmd, i), NAME.match(cmd, i)
        if lit or name and name[1] in vals:
            add(lit[1] if lit else vals[name[1]])
            i = (lit or name).end()
            continue
        i += 1
        if state == "'":
            if c == "'":
                state = ""
            else:
                add(c)
        elif c == "`" or c == "$" and re.match(r"[\w({\[@*#?$!-]", nxt) or c == "$" and not state and nxt in ("'", '"'):
            return refuse(c + nxt)
        elif state:
            if c == '"':
                state = ""
            elif c == "\\" and nxt == "\n":
                return refuse(c + nxt)
            elif c == "\\" and nxt and nxt in '\\"$`':
                add(nxt)
                i += 1
            else:
                add(c)
        elif c in ";&<>(){}\n\r" or c == "#" and word is None or c == "~" and (word or "=")[-1] in "=:" or c == "|" and nxt == "|":
            return refuse(name[0] if name else c)
        elif c == "|":
            end()
            segs.append([])
        elif c in " \t":
            end()
        elif c in "'\"":
            state = c
            add("")
        elif c == "\\":
            if not nxt or nxt in "\r\n":
                return refuse(c + nxt)
            add(nxt)
            i += 1
        elif c in "*?[":
            add(c, True)
            if c == "[" and nxt == "^":         # bash reads [^a] as [!a]
                word, pattern, i = word + "^", pattern + "!", i + 1
        else:
            add(c)
    if state:
        return lab["quote"], None
    end()
    for text, pat in sum(segs, []):
        if pat is not None and "\\" in text:      # a separator for Windows, a character elsewhere
            return refuse(text)
    return None, segs


def expand(seg, root):
    """Arguments of a segment, each pattern replaced by the files it matches."""
    argv = []
    for text, pattern in seg:
        if pattern is None:
            argv.append(text)
            continue
        found = sorted(glob.glob(pattern, root_dir=root))
        if not found:
            raise NoFile(text)
        argv += ["./" + f if f.startswith("-") else f for f in (x.replace(os.sep, "/") for x in found)]
    return argv


def unsafe_option(w):
    """First argument by which an allowlisted program writes a file or starts another program."""
    refused = {"sort": r"-[^-ktST]*o|--(o|co)", "git": r"--outp(u|ut)?(=|$)|--ext"}.get(w[0])
    if w[:2] == ["git", "grep"]:
        refused = r"-[^-efABCm]*O|--op"
    for x in w[1:]:                             # past "--" too: it may be the value of an option (sort -T -- -o f)
        if refused and re.match(refused, x):
            return x
    if w[0] == "uniq":                          # uniq INPUT OUTPUT
        files, rest = [], w[1:]
        while rest:
            x = rest.pop(0)
            if x == "--":
                files, rest = files + rest, []
            elif re.fullmatch(r"-[^-fsw]*[fsw]|--(skip|check)-[a-z]+", x):
                rest = rest[1:]                 # the value of the option
            elif x[:1] != "-" or x == "-":
                files.append(x)
        return files[1] if len(files) > 1 else None
    return None


def check_argv(w, allow, lab):
    if not w or w[0] not in allow:
        return lab["off"] + (w[0] if w else "")
    if w[0] in ("python", "python3") and (len(w) < 3 or w[1] != "-c"):
        return lab["py"]
    if w[0] == "git" and (len(w) < 2 or w[1] not in GIT_SUB):
        return lab["git"]
    bad = unsafe_option(w)
    return lab["opt"] + bad if bad is not None else None


def check_cmd(cmd, allow, vals=None, lab=LABELS["fr"]):
    """Return why the command is refused, or None. Patterns are not expanded."""
    err, segs = parse_cmd(cmd, vals or {}, lab)
    return err or next((e for e in (check_argv([t for t, _ in s], allow, lab) for s in segs) if e), None)


def find_bash():
    """DOC_CLAIMS_BASH, or the first bash. On Windows the bash.exe of WSL sees other paths: Git Bash is used."""
    own = os.environ.get("DOC_CLAIMS_BASH")
    if own or os.name != "nt":
        return shutil.which(own or "bash")
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d.strip('"'), "bash.exe")
        if d and not re.search(r"\\(system32|sysnative|windowsapps)\\?$", d.replace("/", "\\"), re.I) and os.path.isfile(p):
            return p
    git = shutil.which("git")
    while git and os.path.dirname(git) != git:
        git = os.path.dirname(git)
        p = os.path.join(git, "bin", "bash.exe")
        if os.path.isfile(p):
            return p
    return None


# Windows: grep and the others come with Git Bash and do not read a Windows command line as Python writes it.
# This constant script takes the arguments from a file; the text of a claim is never on its command line.
# /usr/bin comes first: sort.exe of Windows is another program.
LAUNCHER = 'PATH="/usr/bin:$PATH"; mapfile -d "" -t a < "$DOC_CLAIMS_ARGV" && exec "${a[@]}"'


def stop(p):
    """Stop a program and those it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], stdin=subprocess.DEVNULL, capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.kill()
    p.wait()


def start(argv, root, bash, tmp, **files):
    env = dict(os.environ, PYTHONUTF8="1", MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*")
    if argv[0] in ("python", "python3"):        # the two names do not exist everywhere
        argv = [sys.executable] + argv[1:]
    elif os.name == "nt":
        env["DOC_CLAIMS_ARGV"] = os.path.join(tmp, "argv").replace(os.sep, "/")
        env.pop("BASH_ENV", None)
        with open(env["DOC_CLAIMS_ARGV"], "wb") as f:
            f.write(b"".join(a.encode() + b"\0" for a in argv))
        argv = [bash, "-c", LAUNCHER]
    return subprocess.Popen(argv, cwd=root, env=env, start_new_session=os.name != "nt", **files)


def run(cmds, root, bash=None):
    """Run the programs one after the other, each reading the whole output of the previous one.

    Return (exit codes, output, errors); the codes are "time" or "big" if a program was stopped."""
    limit, codes = time.monotonic() + TIMEOUT, []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, tempfile.TemporaryFile() as err:
        data = open(os.devnull, "rb")
        try:
            for argv in cmds:
                out = tempfile.TemporaryFile()
                try:
                    p = start(argv, root, bash, tmp, stdin=data, stdout=out, stderr=err)
                except (OSError, ValueError) as e:
                    out.close()
                    return codes + [127], "", str(e)
                data.close()
                data = out
                while True:
                    try:
                        codes.append(p.wait(timeout=0.2))
                        break
                    except subprocess.TimeoutExpired:
                        why = "time" if time.monotonic() > limit else "big" if os.fstat(out.fileno()).st_size > MAX_OUTPUT else ""
                        if why:
                            stop(p)
                            return why, "", ""
                    except BaseException:
                        stop(p)
                        raise
                out.seek(0)
            err.seek(0)
            return codes, data.read().decode("utf-8", "replace"), err.read().decode("utf-8", "replace").strip()
        finally:
            data.close()


def failed(codes, cmds):
    """First exit code that is a failure, or 0. `grep` without a match is not one."""
    for rc, w in zip(codes, cmds):
        if rc and not (rc == 1 and (w[0] == "grep" or w[:2] == ["git", "grep"])):
            return rc
    return 0


# ---- numbers ------------------------------------------------------------------------

SPACES = " \u00a0\u202f"
NUMBER = re.compile(rf"""(?<![\w])(?<!\d[.,])
    (?: (?P<hex>0[xX][0-9a-fA-F]+)
      | (?P<int>\d{{1,3}}(?:[{SPACES}]\d{{3}})+(?!\d)|\d+)?
        (?P<tail>(?:[.,_'\u2019]\d+)*)
        (?P<exp>[eE][+-]?\d{{1,3}}(?!\w))? )""", re.X)
SIGN = re.compile(r"(?<![\w)\]])[-\u2212]$")


def value(m, fmt):
    """Value of a NUMBER match, or None if it can be read in several ways."""
    if m["hex"]:
        return Decimal(int(m["hex"], 16))
    first = re.sub(rf"[{SPACES}]", "", m["int"] or "")
    parts = re.findall(r"([.,_'\u2019])(\d+)", m["tail"])
    seps, groups = [s for s, _ in parts], [g for _, g in parts]
    thousands = lambda n: 1 <= len(first) <= 3 and all(len(g) == 3 for g in groups[:n])
    whole, frac = first + "".join(groups), ""
    if not first and seps != ["."]:
        return None
    if parts:
        last, decimal = seps[-1], False
        if len(set(seps)) == 2 and seps.count(last) == 1 and last in ".,":
            if fmt != "auto" and last != {"en": ".", "fr": ","}[fmt]:           # 1,234.5  1.234,5
                return None
            decimal = True
        elif len(set(seps)) > 1:
            return None
        elif len(seps) == 1 and last in ".,":
            if last == {"en": ".", "fr": ","}.get(fmt):
                decimal = True
            elif fmt == "auto" and (last == "." or not thousands(1) or first == "0"):
                decimal = True
            elif fmt == "auto" or fmt == "fr":                                  # 1,234 or 1.234
                if fmt == "auto" or thousands(1):
                    return None
                decimal = True
        elif fmt == "en" and last == "." or fmt == "fr" and last == ",":
            return None
        if not thousands(len(groups) - decimal) and len(groups) > decimal:
            return None
        if decimal:
            whole, frac = first + "".join(groups[:-1]), groups[-1]
    return Decimal((whole or "0") + "." + (frac or "0") + (m["exp"] or ""))


def numbers(text, fmt="auto"):
    """Yield (value or None if ambiguous, written form, following text) for each number of the text."""
    for m in NUMBER.finditer(text):
        if not m["hex"] and not m["int"] and not m["tail"]:
            continue
        v = value(m, fmt)
        if v is not None and SIGN.search(text[:m.start()]):
            v = -v
        yield v, m.group(), text[m.end():]


def read_output(out, claim, lab):
    """Return (value, None) or (None, message)."""
    found = [n for n in (next(numbers(l, claim.get("format", "auto")), None) for l in out.splitlines()) if n]
    if not found:
        return None, lab["none"]
    for v, text, rest in found:
        if v is None:
            return None, lab["unclear"] + text
        if "unit" in claim and not re.match(re.escape(claim["unit"]) + r"(?!\w)", rest.lstrip()):
            return None, lab["unit"] + claim["unit"]
    if len({v for v, _, _ in found}) > 1:
        return None, lab["lines"]
    return found[0][0], None


# A number as it stands in a text, with its sign, its separators and the letters stuck to it.
WRITTEN = re.compile(r"""(?:(?<![\w)\]])[-\u2212])?
    (?: (?<![^\W_])(?<!\d[.,_'\u2019])\d{1,3}(?:[ ]\d{3})+(?!\d) | (?<![^\W_])[^\W_]*\d[^\W_]* )
    (?:[.,_'\u2019]\d[^\W_]*)*""", re.X)


def quoted(quote, doc):
    """`150 modules` is not a quote of `1 150 modules`: a quote does not cut a number."""
    spans, at = [m.span() for m in WRITTEN.finditer(doc)], doc.find(quote)
    while at >= 0:
        if not any(a < edge < b for a, b in spans for edge in (at, at + len(quote))):
            return True
        at = doc.find(quote, at + 1)
    return False


def check_quote(claim, root, lab):
    """The document must contain the quote, and a quote with figures must give the expected one."""
    if "file" not in claim:
        return None
    path = os.path.join(root, claim["file"])
    if not os.path.isfile(path):
        return lab["nofile"] + claim["file"]
    if "quote" not in claim:
        return None
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        doc = " ".join(f.read().split())
    quote = " ".join(claim["quote"].split())
    if not quoted(quote, doc):
        return lab["absent"] + claim["file"]
    values = {v for fmt in ("auto", "en", "fr") for v, _, _ in numbers(quote, fmt) if v is not None}
    if values and all(abs(v - claim["expected"]) > claim.get("tol", 0) for v in values):
        return lab["other"]
    return None


# ---- claims -------------------------------------------------------------------------

def evaluate(claims, root, allow, vals, lab, bash, quotes=False):
    res = []
    for c in claims:
        def add(status, got):
            res.append(dict(id=c["id"], expected=c["expected"], got=got, status=status))
        names = placeholders(c["cmd"])
        unknown = [n for n in names if n not in vals]
        if unknown:
            add("ERREUR", lab["name"] + unknown[0])
            continue
        err = check_cmd(c["cmd"], allow, vals, lab)
        if err:
            add("REFUS", err)
            continue
        stale = check_quote(c, root, lab) if quotes else None
        if stale:
            add("PERIME", stale)
            continue
        if any(not vals[n] or not os.path.exists(vals[n]) for n in names):
            add("SKIP", "-")
            continue
        try:
            cmds = [expand(seg, root) for seg in parse_cmd(c["cmd"], vals, lab)[1]]
        except NoFile as e:
            add("ERREUR", lab["glob"] + str(e))
            continue
        err = next((e for e in (check_argv(w, allow, lab) for w in cmds) if e), None)     # the files are now known
        if err:
            add("REFUS", err)
            continue
        codes, out, stderr = run(cmds, root, bash)
        if isinstance(codes, str):
            add("ERREUR", lab[codes])
            continue
        rc = failed(codes, cmds)
        if rc:
            add("ERREUR", lab["exit"] + str(rc) + (": " + stderr.splitlines()[0] if stderr else ""))
            continue
        got, msg = read_output(out, c, lab)
        if msg:
            add("ERREUR", msg)
        else:
            add("OK" if abs(got - c["expected"]) <= c.get("tol", 0) else "ECART", got)
    return res


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            cfg = tomllib.loads(f.read(), parse_float=Decimal)
    except (OSError, ValueError) as e:
        raise ConfigError(f"{path}: {e}")

    def need(ok, msg):
        if not ok:
            raise ConfigError(f"{path}: {msg}")

    def keys(table, known, where):
        need(isinstance(table, dict), f"{where}: not a table")
        need(not set(table) - known, f"{where}: unknown key " + ", ".join(sorted(set(table) - known)))

    def number(x):
        return isinstance(x, (int, Decimal)) and not isinstance(x, bool) and Decimal(x).is_finite()

    keys(cfg, {"settings", "vars", "claim"}, "top level")
    settings, vars_, claims = cfg.get("settings", {}), cfg.get("vars", {}), cfg.get("claim", [])
    keys(settings, SETTINGS_KEYS, "[settings]")
    allow = settings.get("allow", DEFAULT_ALLOW)
    need(isinstance(allow, list) and all(isinstance(x, str) for x in allow), "allow: list of strings expected")
    need(isinstance(settings.get("check_quotes", False), bool), "check_quotes: true or false expected")
    need(isinstance(vars_, dict) and all(isinstance(v, str) and "\0" not in v for v in vars_.values()), "[vars]: strings expected")
    need(isinstance(claims, list) and claims, "no [[claim]]")
    seen = set()
    for n, c in enumerate(claims, 1):
        where = f"claim {c.get('id', n) if isinstance(c, dict) else n}"
        keys(c, CLAIM_KEYS, where)
        for k in ("id", "expected", "cmd"):
            need(k in c, f"{where}: missing key {k}")
        for k in ("id", "cmd", "file", "quote", "unit", "format"):
            need(k not in c or isinstance(c[k], str) and c[k].strip() and "\0" not in c[k],
                 f"{where}: {k}: non-empty string expected")
        need(c["id"] not in seen, f"{where}: duplicate id")
        seen.add(c["id"])
        need(number(c["expected"]), f"{where}: expected: finite number expected")
        need(number(c.get("tol", 0)) and c.get("tol", 0) >= 0, f"{where}: tol: finite number >= 0 expected")
        need(c.get("format", "auto") in ("auto", "en", "fr"), f"{where}: format: auto, en or fr expected")
        need("file" in c or "quote" not in c, f"{where}: quote without file")
    return settings, vars_, claims


def to_json(x):
    if isinstance(x, Decimal):
        return int(x) if x == x.to_integral_value() else float(x)
    raise TypeError(type(x))


def text(x):
    return str(to_json(x)) if isinstance(x, Decimal) else str(x)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="doc-claims", description=__doc__.split("\n")[0])
    ap.add_argument("config", help="TOML file listing the claims")
    ap.add_argument("--root", help="directory where commands run (default: current directory)")
    ap.add_argument("--allow", action="append", default=[], metavar="CMD",
                    help="add a command to the allowlist (repeatable)")
    ap.add_argument("--only", action="append", default=[], metavar="ID",
                    help="check only the claim with this id (repeatable)")
    ap.add_argument("--strict", action="store_true", help="a skipped claim is a failure")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--lang", choices=["fr", "en"], default="fr", help="text labels (default fr)")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    lab = LABELS[a.lang]
    try:
        settings, vars_, claims = load(a.config)
        unknown = set(a.only) - {c["id"] for c in claims}
        if unknown:
            raise ConfigError("unknown claim: " + ", ".join(sorted(unknown)))
        root = os.path.abspath(a.root or os.getcwd())
        if not os.path.isdir(root):
            raise ConfigError("missing directory: " + root)
        bash = find_bash() if os.name == "nt" else None
        if os.name == "nt" and not bash:
            raise ConfigError("Git Bash not found (set DOC_CLAIMS_BASH)")
    except ConfigError as e:
        print("doc-claims: " + str(e), file=sys.stderr)
        return 2
    if a.only:
        claims = [c for c in claims if c["id"] in a.only]
    allow = set(settings.get("allow", DEFAULT_ALLOW)) | set(a.allow)
    vals = {}
    for k in {*vars_, *(n for c in claims for n in placeholders(c["cmd"]))}:
        # CLAIMS_KB: older name of DOC_CLAIMS_KB
        v = os.environ.get("DOC_CLAIMS_" + k.upper()) or (k == "kb" and os.environ.get("CLAIMS_KB")) or vars_.get(k)
        if v == "":                 # declared, no value: SKIP unless the environment gives one
            vals[k] = ""
        elif v:
            vals[k] = os.path.join(root, os.path.expanduser(v)).replace(os.sep, "/")
    rows = evaluate(claims, root, allow, vals, lab, bash, settings.get("check_quotes", False))
    skipped = sum(r["status"] == "SKIP" for r in rows)
    bad = sum(r["status"] not in ("OK", "SKIP") for r in rows) + (skipped if a.strict else 0)
    if a.json:
        print(json.dumps({"total": len(rows), "failures": bad, "skipped": skipped, "claims": rows},
                         ensure_ascii=False, indent=2, default=to_json))
    else:
        w = max(len(r["id"]) for r in rows)
        print(f"{'id':<{w}}  {lab['head']}")
        for r in rows:
            print(f"{r['id']:<{w}}  {text(r['expected']):>7}  {text(r['got']):>6}  {r['status']}")
        print(lab["total"].format(n=len(rows), bad=bad) + (lab["skip"].format(n=skipped) if skipped else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
