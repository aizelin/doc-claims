#!/usr/bin/env python3
"""doc-claims: check that every figure quoted in documentation matches a command.

Each claim in a TOML file has an id, an expected value, a shell command and an
optional tolerance. The first number printed by the command is compared with the
expected value. Commands are restricted to an allowlist. Exit code 1 if any
claim fails, 0 otherwise (SKIP = a required resource is missing).
Requires Python >= 3.11."""
import argparse, json, os, re, shlex, shutil, subprocess, sys
try:
    import tomllib
except ImportError:
    sys.exit("python >= 3.11 required")

DEFAULT_ALLOW = ["grep", "wc", "git", "python", "python3", "tr", "sort", "uniq", "head", "tail", "cut"]
GIT_SUB = ("ls-files", "log", "rev-list", "grep", "show", "cat-file")
LABELS = {
    "fr": dict(head="attendu  obtenu  état", total="{n} affirmations, {bad} écart(s)",
               meta="métacaractère interdit", off="commande hors liste blanche : ",
               py="python : seulement -c", git="git : sous-commande interdite", none="(rien)"),
    "en": dict(head="expected  actual  state", total="{n} claims, {bad} mismatch(es)",
               meta="forbidden metacharacter", off="command not in allowlist: ",
               py="python: -c only", git="git: subcommand not allowed", none="(nothing)"),
}

def placeholders(cmd):
    return re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", cmd)

def check_cmd(cmd, allow, vars_=(), lab=LABELS["fr"]):
    QRE = r"""'[^']*'|"(?:\\.|[^"\\])*" """.strip()
    stripped = cmd
    for v in vars_:
        stripped = stripped.replace("{" + v + "}", "")
    nq = re.sub(QRE, "", stripped)
    if re.search(r"[;&><`]|\$\(", nq):
        return lab["meta"]
    lx = shlex.shlex(cmd, posix=True, punctuation_chars="|")
    lx.whitespace_split = True
    segs, cur = [], []
    for t in lx:
        if t == "|":
            segs.append(cur); cur = []
        else:
            cur.append(t)
    segs.append(cur)
    for w in segs:
        if not w or w[0] not in allow:
            return lab["off"] + (w[0] if w else "")
        if w[0] in ("python", "python3") and (len(w) < 3 or w[1] != "-c"):
            return lab["py"]
        if w[0] == "git" and (len(w) < 2 or w[1] not in GIT_SUB):
            return lab["git"]
    return None

def run(cmd, root, vals):
    for k, v in vals.items():
        cmd = cmd.replace("{" + k + "}", v.replace("\\", "/"))
    bash = shutil.which("bash")
    p = subprocess.run([bash, "-c", cmd], cwd=root, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout.strip(), p.stderr.strip()

def evaluate(claims, root, allow, vals, lab):
    res = []
    for c in claims:
        cid, exp, cmd = c["id"], c["expected"], c["cmd"]
        names = placeholders(cmd)
        if any(n not in vals or not os.path.exists(vals[n]) for n in names):
            res.append(dict(id=cid, expected=exp, got="-", status="SKIP")); continue
        err = check_cmd(cmd, allow, names, lab)
        if err:
            res.append(dict(id=cid, expected=exp, got=err, status="REFUS")); continue
        rc, out, _ = run(cmd, root, vals)
        m = re.search(r"-?\d+(?:\.\d+)?", out.replace(" ", ""))
        if not m:
            res.append(dict(id=cid, expected=exp, got=lab["none"], status="ERREUR")); continue
        got = float(m.group())
        ok = abs(got - exp) <= c.get("tol", 0)
        res.append(dict(id=cid, expected=exp, got=int(got) if got == int(got) else got,
                        status="OK" if ok else "ECART"))
    return res

def main(argv=None):
    ap = argparse.ArgumentParser(prog="doc-claims", description=__doc__.split("\n")[0])
    ap.add_argument("config", help="TOML file listing the claims")
    ap.add_argument("--root", help="directory where commands run (default: current directory)")
    ap.add_argument("--allow", action="append", default=[], metavar="CMD",
                    help="add a command to the allowlist (repeatable)")
    ap.add_argument("--only", action="append", default=[], metavar="NAME",
                    help="check only the claim with this id (repeatable)")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--lang", choices=["fr", "en"], default="fr", help="text labels (default fr)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    lab = LABELS[a.lang]
    with open(a.config, "rb") as f:
        cfg = tomllib.load(f)
    claims = cfg.get("claim", [])
    if a.only:
        unknown = set(a.only) - {c["id"] for c in claims}
        if unknown:
            sys.exit("unknown claim: " + ", ".join(sorted(unknown)))
        claims = [c for c in claims if c["id"] in a.only]
    allow = set(cfg.get("settings", {}).get("allow", DEFAULT_ALLOW)) | set(a.allow)
    vals = dict(cfg.get("vars", {}))
    for k in list(vals) + sorted({n for c in claims for n in placeholders(c["cmd"])}):
        env = os.environ.get("DOC_CLAIMS_" + k.upper()) or (os.environ.get("CLAIMS_KB") if k == "kb" else None)
        if env:
            vals[k] = os.path.expanduser(env)
        elif k in vals:
            vals[k] = os.path.expanduser(vals[k])
    root = os.path.abspath(a.root or os.getcwd())
    rows = evaluate(claims, root, allow, vals, lab)
    bad = sum(r["status"] not in ("OK", "SKIP") for r in rows)
    if a.json:
        print(json.dumps({"total": len(rows), "failures": bad, "claims": rows}, ensure_ascii=False, indent=2))
    elif rows:
        w = max(len(r["id"]) for r in rows)
        print(f"{'id':<{w}}  {lab['head']}")
        for r in rows:
            print(f"{r['id']:<{w}}  {str(r['expected']):>7}  {str(r['got']):>6}  {r['status']}")
        print(lab["total"].format(n=len(rows), bad=bad))
    else:
        print(lab["total"].format(n=0, bad=0))
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
