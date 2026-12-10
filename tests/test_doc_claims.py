import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import doc_claims as d

ALLOW = set(d.DEFAULT_ALLOW)

def run_cli(args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        try:
            rc = d.main(args)
        except SystemExit as e:
            rc = e.code
    return rc, buf.getvalue()

class CheckCmd(unittest.TestCase):
    def test_ok(self):
        self.assertIsNone(d.check_cmd("grep -c x f | wc -l", ALLOW))
    def test_metachar(self):
        self.assertIsNotNone(d.check_cmd("grep x f > out", ALLOW))
        self.assertIsNotNone(d.check_cmd("grep x f; wc f", ALLOW))
        self.assertIsNotNone(d.check_cmd("grep $(id) f", ALLOW))
    def test_quoted_metachar_allowed(self):
        self.assertIsNone(d.check_cmd("grep -E 'a;b' f", ALLOW))
    def test_not_allowlisted(self):
        self.assertIn("allowlist" if False else "liste blanche", d.check_cmd("rm -rf x", ALLOW))
    def test_python_only_c(self):
        self.assertIsNotNone(d.check_cmd("python script.py", ALLOW))
        self.assertIsNone(d.check_cmd("python -c 'print(1)'", ALLOW))
    def test_git_subcommands(self):
        self.assertIsNone(d.check_cmd("git ls-files", ALLOW))
        self.assertIsNotNone(d.check_cmd("git push", ALLOW))
    def test_custom_allow(self):
        self.assertIsNotNone(d.check_cmd("ls", ALLOW))
        self.assertIsNone(d.check_cmd("ls", ALLOW | {"ls"}))

class Cli(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        r = self.dir.name
        with open(os.path.join(r, "f.txt"), "w") as f:
            f.write("a\nb\nc\n")
        self.cfg = os.path.join(r, "c.toml")
        with open(self.cfg, "w") as f:
            f.write('''
[vars]
res = "missing.bin"
[[claim]]
id = "good"
expected = 3
cmd = "wc -l f.txt"
[[claim]]
id = "tolerant"
expected = 4
tol = 1
cmd = "wc -l f.txt"
[[claim]]
id = "skipped"
expected = 1
cmd = "grep x {res}"
''')
    def tearDown(self):
        self.dir.cleanup()
    def test_pass_and_skip(self):
        rc, out = run_cli([self.cfg, "--root", self.dir.name])
        self.assertEqual(rc, 0)
        self.assertIn("3 affirmations, 0 écart(s)", out)
        self.assertIn("SKIP", out)
    def test_failure_exit_code(self):
        with open(self.cfg, "a") as f:
            f.write('[[claim]]\nid="bad"\nexpected=9\ncmd="wc -l f.txt"\n')
        rc, out = run_cli([self.cfg, "--root", self.dir.name, "--json"])
        self.assertEqual(rc, 1)
        j = json.loads(out)
        self.assertEqual(j["failures"], 1)
        self.assertEqual([c["status"] for c in j["claims"]], ["OK", "OK", "SKIP", "ECART"])
    def test_only(self):
        rc, out = run_cli([self.cfg, "--root", self.dir.name, "--only", "good", "--json"])
        self.assertEqual(json.loads(out)["total"], 1)
        rc, _ = run_cli([self.cfg, "--only", "nope"])
        self.assertNotEqual(rc, 0)
    def test_refused_command(self):
        with open(self.cfg, "a") as f:
            f.write('[[claim]]\nid="evil"\nexpected=1\ncmd="rm f.txt"\n')
        rc, out = run_cli([self.cfg, "--root", self.dir.name, "--only", "evil", "--lang", "en"])
        self.assertEqual(rc, 1)
        self.assertIn("REFUS", out)
        self.assertTrue(os.path.exists(os.path.join(self.dir.name, "f.txt")))
    def test_allow_option(self):
        with open(self.cfg, "a") as f:
            f.write('[[claim]]\nid="cust"\nexpected=1\ncmd="ls f.txt | wc -l"\n')
        rc, _ = run_cli([self.cfg, "--root", self.dir.name, "--only", "cust"])
        self.assertEqual(rc, 1)
        rc, _ = run_cli([self.cfg, "--root", self.dir.name, "--only", "cust", "--allow", "ls"])
        self.assertEqual(rc, 0)

class Example(unittest.TestCase):
    def test_example_has_one_failure(self):
        ex = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")
        rc, out = run_cli([os.path.join(ex, "claims.toml"), "--root", ex, "--json"])
        j = json.loads(out)
        self.assertEqual(rc, 1)
        self.assertEqual([c["status"] for c in j["claims"]], ["OK", "OK", "ECART"])

if __name__ == "__main__":
    unittest.main()
