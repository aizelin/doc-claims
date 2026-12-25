# SPDX-License-Identifier: Apache-2.0
"""The text of a command never reaches a shell, and is read as bash would read it."""
import os, random, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_regressions import Base, d


class Case(Base):
    def setUp(self):
        super().setUp()
        self.write("g.txt", "x\nx\n")

    def pwn(self):
        return os.path.exists(os.path.join(self.root, "pwn"))

    def refused(self, cmd):
        with self.subTest(cmd):
            self.assertEqual(self.status(2, cmd), "REFUS")
            self.assertFalse(self.pwn())


class Escapes(Case):
    def test_comment_with_an_apostrophe(self):
        self.refused("grep -c x g.txt # '\ntouch pwn\n# '")
        self.refused("grep -c x g.txt # l'ancien")

    def test_old_arithmetic(self):
        self.refused("grep -c x$['$(touch pwn)'] g.txt")
        self.refused("grep -c x$['`touch pwn`'] g.txt")
        self.refused("grep -c $['a[$(touch pwn)]'] g.txt")

    def test_doubled_backslash(self):
        self.status(2, "grep -c \\\\' ; touch pwn #' g.txt")
        self.assertFalse(self.pwn())
        self.assertEqual(self.status(4, "python -c 'print(len(\"a\\\\\\\\b\"))'"), "OK")
        self.write("b.txt", "a.b\na\\xb\n")
        self.assertEqual(self.status(1, "grep -c 'a\\\\.b' b.txt"), "OK")

    def test_backslash_kept_in_double_quotes(self):
        self.refused('"w\\c" -l g.txt')
        self.assertEqual(self.status(3, 'python -c "print(len(r\'a\\w\'))"'), "OK")

    def test_expansions(self):
        for c in ("grep -c $HOME g.txt", 'grep -c "$HOME" g.txt', "grep -c $1 g.txt", "wc -l ~/g.txt", "wc -l \\\\*", "grep -c x=~ g.txt",
                  "wc -l {f,g}.txt", "grep -c $'x' g.txt", "grep -c x g.txt \\\n"):
            self.refused(c)

    def test_dollar_that_bash_leaves_alone(self):
        self.assertEqual(self.status(2, "grep -c 'x$' g.txt"), "OK")
        self.assertEqual(self.status(2, 'grep -c "x$" g.txt'), "OK")
        self.assertEqual(self.status(2, "grep -c x$ g.txt"), "OK")

    def test_null_character(self):
        rc, _, err = self.cli('[[claim]]\nid = "x"\nexpected = 1\ncmd = "wc \\u0000"\n')
        self.assertEqual(rc, 2, err)


class WritingOptions(Case):
    def test_refused(self):
        for c in ("uniq g.txt pwn", "uniq -c g.txt pwn", "uniq -f 1 g.txt pwn", "uniq -- g.txt pwn",
                  "sort g.txt -o pwn", "sort -uopwn g.txt", "sort --out=pwn g.txt", "sort --compress-prog=touch g.txt",
                  "git log -1 --output=pwn", "git log --output pwn", "git show --ext-diff",
                  "git grep --no-index -O'touch pwn;' x g.txt", "git grep --no-index -nOtouch x g.txt",
                  "git grep --no-index --open-files-in-pager=touch x", "git grep --no-index --open=touch x"):
            self.refused(c)

    def test_a_pattern_cannot_add_an_operand(self):
        self.refused("uniq *.txt")

    def test_reading_options_are_kept(self):
        self.assertEqual(self.status(2, "uniq -c g.txt"), "OK")
        self.assertEqual(self.status(2, "sort g.txt | uniq -f 0 -c"), "OK")
        self.assertEqual(self.status(3, "sort -to -k1 f.txt | wc -l"), "OK")
        self.assertEqual(self.status(2, "git grep --no-index -h -eO -e x g.txt | wc -l"), "OK")


class Files(Case):
    def test_patterns(self):
        self.assertEqual(self.status(5, "grep -h . *.txt | wc -l"), "OK")
        self.assertEqual(self.status(3, "wc -l [!g].txt"), "OK")
        self.assertEqual(self.status(3, "wc -l [^g].txt"), "OK")
        self.assertEqual(self.status(2, "wc -l '*.txt'"), "ERREUR")

    def test_pattern_without_a_file(self):
        self.assertEqual(self.status(0, "grep -c x *.none"), "ERREUR")

    def test_file_named_like_an_option(self):
        self.write("-c.txt", "x\n")
        self.assertEqual(self.status(6, "grep -h . *.txt | wc -l"), "OK")


class Names(Case):
    def test_literal_braces(self):
        self.assertEqual(self.status(7, "python -c 'n = 7; print(f\"{{n}}\")'"), "OK")

    def test_declared_without_a_value(self):
        self.assertEqual(self.status(1, "wc -l {kb2}", top='[vars]\nkb2 = ""'), "SKIP")


class Run(Case):
    def test_program_stopped_by_head(self):
        self.assertEqual(self.status(7, "python -c 'for i in range(200000): print(7)' | head -n 1"), "OK")

    def test_endless_output(self):
        old, d.MAX_OUTPUT = getattr(d, "MAX_OUTPUT", 0), 1_000_000
        self.addCleanup(setattr, d, "MAX_OUTPUT", old)
        self.assertEqual(self.status(7, "python -c 'while True: print(7)' | head -n 1"), "ERREUR")

    def test_nothing_survives_a_timeout(self):
        import time
        old, d.TIMEOUT = d.TIMEOUT, 2
        self.addCleanup(setattr, d, "TIMEOUT", old)
        self.assertEqual(self.status(1, "python -c 'import time; time.sleep(4); open(\"pwn\", \"w\")'"), "ERREUR")
        time.sleep(4)
        self.assertFalse(self.pwn())

    def test_unknown_program(self):
        self.assertEqual(self.status(1, "no-such-program", top='[settings]\nallow = ["no-such-program"]'), "ERREUR")

    def test_arguments_arrive_unchanged(self):
        args = ["", "a b", "\\", "\\\\", "a\\", 'q"q', "it's", "*", "$HOME", "%PATH%", "\u00e9\u2192", "/c/x", "a\nb", "a\rb", "a\r\nb", "@f.txt", "^&|<>"]
        import shlex
        for prog in ("python", "printf"):
            with self.subTest(prog):
                argv = ([prog, "-c", "import sys; sys.stdout.buffer.write('\\0'.join(sys.argv[1:] + ['']).encode())"] if prog == "python"
                        else [prog, "%s\\0"]) + args
                err, segs = d.parse_cmd(" ".join(map(shlex.quote, argv)), {}, d.LABELS["en"])
                self.assertIsNone(err)
                rcs, out, e = d.run([d.expand(segs[0], self.root)], self.root, d.find_bash())
                self.assertEqual((rcs, out.split("\0")[:-1]), ([0], args), e)


class QuoteInNumber(Case):
    def q(self, doc, quote="150 modules", expected=150):
        self.write("doc.md", doc)
        self.write("n.txt", str(expected))
        return self.status(expected, "head -n 1 n.txt", f'file = "doc.md"\nquote = "{quote}"', "[settings]\ncheck_quotes = true")

    def test_part_of_another_number(self):
        for doc in ("1 150 modules", "1\u00a0150 modules", "1\u202f150 modules", "1'150 modules", "1_150 modules",
                    "1,150 modules", "-150 modules", "\u2212150 modules", "T150 modules", "2.150 modules"):
            with self.subTest(doc):
                self.assertEqual(self.q("It has " + doc), "PERIME")
        for doc in ("150 000", "150e3", "150.5", "150,000", "150_000", "1500"):
            with self.subTest(doc):
                self.assertEqual(self.q(doc + " lines", "150"), "PERIME")

    def test_whole_number(self):
        for doc in ("150 modules", "**150 modules**", "_150 modules_", "in 2024 150 modules", "T8: 150 modules",
                    "100-150 modules", "1 150 modules, then 150 modules", "(150 modules)"):
            with self.subTest(doc):
                self.assertEqual(self.q(doc), "OK")
        self.assertEqual(self.q("1 150 modules", "1 150 modules", 1150), "OK")


PIECES = ["x", "g.txt", "f.txt", " ", " ", " ", "'", "'", '"', '"', "\\", "\\\\", "$", "#", "\n", "|", "||", ";", "&", "`", "(", ")",
          "$(", "$[", "${", "]", "[", "}", "{", "*", "?", "~", "!", "=", "<", ">", "\t", "\r", "$'", '$"', "-O", "-o", "--output=",
          "touch pwn", "touch pwn", "$(touch pwn)", "`touch pwn`", "\ntouch pwn\n", "; touch pwn", "pwn", "grep ", "uniq ", "sort "]


def random_command(r):
    return r.choice(("grep -c x ", "wc -l ", "sort ", "uniq ", "git grep --no-index x ", "")) + \
        "".join(r.choice(PIECES) for _ in range(r.randint(1, 9)))


class Random(Case):
    ALLOW = {"grep", "wc", "sort", "uniq", "git"}

    def test_no_accepted_command_creates_the_file(self):
        r, ran, old = random.Random(1), 0, d.TIMEOUT
        d.TIMEOUT = 10
        self.addCleanup(setattr, d, "TIMEOUT", old)
        bash = d.find_bash()
        while ran < 150:
            cmd = random_command(r)
            if d.check_cmd(cmd, self.ALLOW):
                continue
            ran += 1
            d.evaluate([dict(id="x", expected=0, cmd=cmd)], self.root, self.ALLOW, {}, d.LABELS["en"], bash)
            self.assertFalse(self.pwn(), cmd)

    def test_same_words_as_bash(self):
        """Each accepted segment is given to bash, which must find the same arguments."""
        bash = d.find_bash()
        if not bash:
            self.skipTest("bash not found")
        self.write("args.sh", "")
        r, cases = random.Random(int(os.environ.get("SEED", 2))), []
        while len(cases) < int(os.environ.get("CASES", 1500)):
            cmd = random_command(r)
            err, segs = d.parse_cmd(cmd, {}, d.LABELS["en"])
            if err or len(segs) != 1 or not segs[0] or os.name == "nt" and "\r" in cmd:   # Git Bash drops \r from scripts
                continue
            try:
                cases.append((cmd, d.expand(segs[0], self.root)))
            except d.NoFile:
                continue
        self.write("args.sh", "".join(f"printf '%s\\0' {cmd}\nprintf '\\1'\n" for cmd, _ in cases))
        files = sorted(os.listdir(self.root))
        out = subprocess.run([bash, "args.sh"], cwd=self.root, capture_output=True).stdout.decode()
        self.assertEqual(sorted(os.listdir(self.root)), files)
        got = [x.split("\0")[:-1] for x in out.split("\1")[:-1]]
        self.assertEqual(len(got), len(cases))
        for (cmd, words), g in zip(cases, got):
            self.assertEqual(words, g, repr(cmd))


if __name__ == "__main__":
    unittest.main()
