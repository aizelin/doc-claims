#!/usr/bin/env python3
# Copyright 2026 The Aizelin authors
# SPDX-License-Identifier: Apache-2.0
"""doc-claims: check that every figure quoted in documentation matches a command.

Each claim of a TOML file has an id, an expected value, a command and an optional
tolerance. The first number printed by the command is compared with the expected
value. Commands are pipelines of allowlisted programs. Exit code: 0 no failure, 1 a claim fails, 2 unusable
configuration. Requires Python >= 3.11 and bash."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, uuid
from decimal import Decimal, getcontext
try:
    import tomllib
except ImportError:
    sys.exit("python >= 3.11 required")

getcontext().prec = 400     # figures are compared exactly
TIMEOUT = 120               # seconds per command

DEFAULT_ALLOW = ["grep", "wc", "git", "python", "python3", "tr", "sort", "uniq", "head", "tail", "cut"]
GIT_SUB = ("ls-files", "log", "rev-list", "grep", "show", "cat-file")
CLAIM_KEYS = {"id", "file", "quote", "expected", "tol", "cmd", "format", "unit"}
SETTINGS_KEYS = {"allow", "check_quotes"}
LABELS = {
    "fr": dict(head="attendu  obtenu  état", total="{n} affirmations, {bad} écart(s)", skip=", {n} non vérifiée(s)",
               meta="métacaractère interdit", off="commande hors liste blanche : ", quote="guillemet non fermé",
               py="python : seulement -c", git="git : sous-commande interdite", none="aucun nombre",
               unclear="nombre ambigu : ", unit="unité absente : ", lines="plusieurs lignes, nombres différents",
               time="délai dépassé", exit="code de sortie ", name="nom non déclaré : ", nofile="fichier absent : ",
               absent="citation absente de ", other="la citation donne un autre nombre"),
    "en": dict(head="expected  actual  state", total="{n} claims, {bad} mismatch(es)", skip=", {n} skipped",
               meta="forbidden metacharacter", off="command not in allowlist: ", quote="unclosed quote",
               py="python: -c only", git="git: subcommand not allowed", none="no number",
               unclear="ambiguous number: ", unit="unit not found: ", lines="several lines with different numbers",
               time="timed out", exit="exit code ", name="undeclared name: ", nofile="missing file: ",
               absent="quote not found in ", other="the quote gives another number"),
}


class ConfigError(Exception):
    pass


# ---- commands -----------------------------------------------------------------------

NAME = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def placeholders(cmd):
    return NAME.findall(cmd)


def parse_cmd(cmd, vals, lab):
    """Read `cmd` as bash does. Return (error, script, words of each piped segment).

    Only words, quotes and `|` are accepted. The value of a {name} is escaped for the
    place where it stands, so that it can never be more than a part of one word."""
    script, segs, word, state, i = [], [[]], None, "", 0

    def end():
        nonlocal word
        if word is not None:
            segs[-1].append(word)
        word = None

    while i < len(cmd):
        c, nxt = cmd[i], cmd[i + 1:i + 2]
        m = NAME.match(cmd, i)
        if m and m.group(1) in vals:
            v = vals[m.group(1)]
            script.append({"": "'" + v.replace("'", "'\\''") + "'", "'": v.replace("'", "'\\''"),
                           '"': re.sub(r'([\\"$`])', r"\\\1", v)}[state])
            word, i = (word or "") + v, m.end()
            continue
        if state != "'" and (c == "`" or c == "$" and nxt and nxt in "({"):
            return lab["meta"], None, None
        if state:
            if c == state:
                state = ""
            elif c == "\\" and state == '"' and nxt:
                word += nxt
                script.append(c)
                c, i = nxt, i + 1
            else:
                word += c
        elif c in ";&<>()\n\r" or c == "$" and nxt and nxt in "'\"" or c == "|" and nxt == "|":
            return lab["meta"], None, None
        elif c == "|":
            end()
            segs.append([])
        elif c in " \t":
            end()
        elif c in "'\"":
            state, word = c, word or ""
        elif c == "\\" and nxt:
            if nxt in "\r\n":
                return lab["meta"], None, None
            word = (word or "") + nxt
            script.append(c)
            c, i = nxt, i + 1
        else:
            word = (word or "") + c
        script.append(c)
        i += 1
    if state:
        return lab["quote"], None, None
    end()
    return None, "".join(script), segs


def check_segments(segs, allow, lab):
    for w in segs:
        if not w or w[0] not in allow:
            return lab["off"] + (w[0] if w else "")
        if w[0] in ("python", "python3") and (len(w) < 3 or w[1] != "-c"):
            return lab["py"]
        if w[0] == "git" and (len(w) < 2 or w[1] not in GIT_SUB):
            return lab["git"]
    return None


def check_cmd(cmd, allow, vals=None, lab=LABELS["fr"]):
    """Return why the command is refused, or None."""
    err, _, segs = parse_cmd(cmd, vals or {}, lab)
    return err or check_segments(segs, allow, lab)


def find_bash():
    """DOC_CLAIMS_BASH, or bash. On Windows the bash.exe of WSL sees other paths: Git Bash is used."""
    own = os.environ.get("DOC_CLAIMS_BASH")
    if own:
        return shutil.which(own)
    if os.name != "nt":
        return shutil.which("bash")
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


def run(script, root, bash):
    """Run a checked pipeline. Return (exit codes of its segments, stdout, stderr); codes is None on timeout."""
    mark = "doc-claims-" + uuid.uuid4().hex
    # python and python3 are the interpreter running this file: the two names do not exist everywhere.
    full = ('python() { "$DOC_CLAIMS_PYTHON" "$@"; }\npython3() { "$DOC_CLAIMS_PYTHON" "$@"; }\n'
            f'{script}\nprintf "\\n{mark} %s" "${{PIPESTATUS[*]}}" >&2\n')
    env = dict(os.environ, DOC_CLAIMS_PYTHON=sys.executable, PYTHONUTF8="1",
               MSYS_NO_PATHCONV="1", MSYS2_ARG_CONV_EXCL="*")   # Git Bash must not rewrite arguments
    # Files, not pipes: after a timeout, a surviving child would keep a pipe open.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen([bash, "-c", full], cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
        try:
            rc = p.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            return None, "", ""
        texts = []
        for f in (out, err):
            f.seek(0)
            texts.append(f.read().decode("utf-8", "replace"))
    e, found, codes = texts[1].rpartition("\n" + mark)
    return ([int(x) for x in codes.split()] if found else [rc or 1]), texts[0], (e if found else texts[1]).strip()


def failed(codes, segs):
    """First exit code that is a failure, or 0."""
    for i, rc in enumerate(codes):
        w = segs[i] if i < len(segs) else [""]
        no_match = rc == 1 and (w[0] == "grep" or w[:2] == ["git", "grep"])
        closed_early = rc == 141 and i < len(codes) - 1     # SIGPIPE: `head` has read enough
        if rc and not no_match and not closed_early:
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
    # `3 lines` is not a quote of `13 lines`
    left = r"(?<!\d)(?<!\d[.,])" if quote[:1].isdigit() else ""
    right = r"(?!\d|[.,]\d)" if quote[-1:].isdigit() else ""
    if not quote or not re.search(left + re.escape(quote) + right, doc):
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
        err, script, segs = parse_cmd(c["cmd"], vals, lab)
        err = err or check_segments(segs, allow, lab)
        if err:
            add("REFUS", err)
            continue
        if unknown:
            add("ERREUR", lab["name"] + unknown[0])
            continue
        stale = check_quote(c, root, lab) if quotes else None
        if stale:
            add("PERIME", stale)
            continue
        if any(not os.path.exists(vals[n]) for n in names):
            add("SKIP", "-")
            continue
        codes, out, stderr = run(script, root, bash)
        if codes is None:
            add("ERREUR", lab["time"])
            continue
        rc = failed(codes, segs)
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
    need(isinstance(vars_, dict) and all(isinstance(v, str) for v in vars_.values()), "[vars]: strings expected")
    need(isinstance(claims, list) and claims, "no [[claim]]")
    seen = set()
    for n, c in enumerate(claims, 1):
        where = f"claim {c.get('id', n) if isinstance(c, dict) else n}"
        keys(c, CLAIM_KEYS, where)
        for k in ("id", "expected", "cmd"):
            need(k in c, f"{where}: missing key {k}")
        for k in ("id", "cmd", "file", "quote", "unit", "format"):
            need(k not in c or isinstance(c[k], str) and c[k].strip(), f"{where}: {k}: non-empty string expected")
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
        bash = find_bash()
        if not bash:
            raise ConfigError("bash not found (set DOC_CLAIMS_BASH)")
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
        if v:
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
