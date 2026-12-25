# SPDX-License-Identifier: Apache-2.0
"""One test per way a wrong figure could be reported as correct, or a command could escape the check."""
import contextlib, io, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import doc_claims as d


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.write("f.txt", "a\nb\nc\n")

    def write(self, name, text, encoding="utf-8"):
        with open(os.path.join(self.root, name), "w", encoding=encoding, newline="\n") as f:
            f.write(text)

    def cli(self, toml, *args, encoding="utf-8"):
        self.write("c.toml", toml, encoding)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = d.main([os.path.join(self.root, "c.toml"), "--root", self.root, *args])
            except SystemExit as e:
                rc = e.code if isinstance(e.code, int) else 1
        return rc, out.getvalue(), err.getvalue()

    def status(self, expected, cmd, extra="", top=""):
        rc, out, err = self.cli(f"{top}\n[[claim]]\nid = \"x\"\nexpected = {expected}\ncmd = {json.dumps(cmd)}\n{extra}",
                                "--json")
        self.assertTrue(out, err)
        c = json.loads(out)["claims"][0]
        self.assertEqual(rc, 0 if c["status"] in ("OK", "SKIP") else 1)
        return c["status"]

    def printed(self, expected, text, extra=""):
        self.write("out.txt", text)
        return self.status(expected, "head -n 9 out.txt", extra)


class FailingCommand(Base):
    def test_missing_file_behind_a_pipe(self):
        self.assertEqual(self.status(0, "grep x missing.txt | wc -l"), "ERREUR")

    def test_number_printed_before_the_failure(self):
        self.assertEqual(self.status(3, "python -c 'print(3); raise SystemExit(4)'"), "ERREUR")

    def test_partial_total(self):
        self.assertEqual(self.status(3, "wc -l f.txt missing.txt"), "ERREUR")

    def test_no_match_is_a_valid_zero(self):
        self.assertEqual(self.status(0, "grep -c zzz f.txt"), "OK")
        self.assertEqual(self.status(0, "grep zzz f.txt | wc -l"), "OK")

    def test_empty_output(self):
        self.assertEqual(self.status(0, "grep zzz f.txt"), "ERREUR")

    def test_early_exit_of_head_is_not_a_failure(self):
        self.write("big.txt", "7 seven\n" * 200000)
        self.assertEqual(self.status(7, "grep 7 big.txt | head -n 1"), "OK")

    def test_timeout_is_an_error(self):
        old, d.TIMEOUT = d.TIMEOUT, 1
        self.addCleanup(setattr, d, "TIMEOUT", old)
        self.assertEqual(self.status(1, "python -c 'import time; print(1, flush=True); time.sleep(6)'"), "ERREUR")

    def test_command_does_not_wait_for_the_terminal(self):
        self.assertEqual(self.status(0, "python -c 'import sys; print(len(sys.stdin.read()))'"), "OK")

    def test_syntax_error(self):
        self.assertIn(self.status(1, "grep 'x f.txt"), ("REFUS", "ERREUR"))


class NumberFormats(Base):
    def test_columns_are_not_glued(self):
        self.assertEqual(self.printed(34, "3 4"), "ECART")
        self.assertEqual(self.printed(3, "3 4"), "OK")

    def test_file_name_is_not_glued(self):
        self.write("2data.txt", "a\nb\n")
        self.assertEqual(self.status(2, "wc -l 2data.txt"), "OK")

    def test_grouped_by_spaces(self):
        for sep in (" ", "\u00a0", "\u202f"):
            self.assertEqual(self.printed(12480, f"12{sep}480 cycles"), "OK")

    def test_one_comma_three_digits_is_ambiguous(self):
        self.assertEqual(self.printed(1, "1,234"), "ERREUR")
        self.assertEqual(self.printed(1234, "1,234", 'format = "en"'), "OK")
        self.assertEqual(self.printed(1.234, "1,234", 'format = "fr"'), "OK")

    def test_decimal_comma(self):
        self.assertEqual(self.printed(5, "5,83 mm"), "ECART")
        self.assertEqual(self.printed(5.83, "5,83 mm"), "OK")

    def test_mixed_separators(self):
        self.assertEqual(self.printed(1234.5, "1,234.5"), "OK")
        self.assertEqual(self.printed(1234.5, "1.234,5"), "OK")
        self.assertEqual(self.printed(1234567, "1,234,567"), "OK")
        self.assertEqual(self.printed(1000, "1_000"), "OK")
        self.assertEqual(self.printed(1234567, "1,234.567", 'format = "fr"'), "ERREUR")

    def test_exponent(self):
        self.assertEqual(self.printed(1, "1e-05"), "ECART")
        self.assertEqual(self.printed(0.00001, "1e-05"), "OK")

    def test_hexadecimal(self):
        self.assertEqual(self.printed(0, "0xff"), "ECART")
        self.assertEqual(self.printed(255, "0xff"), "OK")

    def test_leading_dot(self):
        self.assertEqual(self.printed(5, ".5"), "ECART")
        self.assertEqual(self.printed(0.5, ".5"), "OK")

    def test_version_is_not_a_number(self):
        self.assertEqual(self.printed(3.11, "3.11.9"), "ERREUR")

    def test_digits_of_a_name_are_not_a_number(self):
        self.assertEqual(self.printed(8, "T8 files: 5"), "ECART")
        self.assertEqual(self.printed(5, "T8 files: 5"), "OK")

    def test_minus(self):
        self.assertEqual(self.printed(-3, "-3"), "OK")
        self.assertEqual(self.printed(3, "\u22123"), "ECART")
        self.assertEqual(self.printed(3, "range-3"), "OK")

    def test_large_integers_are_exact(self):
        self.assertEqual(self.printed(9007199254740993, "9007199254740992"), "ECART")

    def test_tolerance_is_exact(self):
        self.assertEqual(self.printed(1.2, "1.3", "tol = 0.1"), "OK")
        self.assertEqual(self.printed(1.2, "1.31", "tol = 0.1"), "ECART")

    def test_unit(self):
        self.assertEqual(self.printed(12, "12 s", 'unit = "ms"'), "ERREUR")
        self.assertEqual(self.printed(12, "12 ms", 'unit = "ms"'), "OK")
        self.assertEqual(self.printed(12, "12ms", 'unit = "ms"'), "OK")
        self.assertEqual(self.printed(12, "12 msec", 'unit = "ms"'), "ERREUR")

    def test_several_lines_that_disagree(self):
        self.assertEqual(self.printed(3, "3 a\n9 b\n"), "ERREUR")
        self.assertEqual(self.printed(3, "3 a\n3 b\n"), "OK")

    def test_utf8_output(self):
        self.assertEqual(self.status(7, "python -c 'print(\"\u00e9tat \u2192 7\")'"), "OK")


class Escapes(Base):
    def refused(self, cmd):
        self.assertEqual(self.status(7, cmd), "REFUS", cmd)
        self.assertFalse(os.path.exists(os.path.join(self.root, "pwn")), cmd)

    def test_or(self):
        self.refused("grep x f.txt || touch pwn")

    def test_newline(self):
        self.refused("grep x f.txt\ntouch pwn")

    def test_substitution_in_double_quotes(self):
        self.refused('grep "$(touch pwn)" f.txt')
        self.refused('grep "`touch pwn`" f.txt')

    def test_escaped_quote(self):
        self.refused("grep \\' f.txt ; touch pwn \\'")

    def test_ansi_c_quote(self):
        self.refused("grep $'\\'' f.txt ; touch pwn '")

    def test_value_of_a_variable_is_one_word(self):
        self.write("a b; touch pwn", "x\n")
        self.assertEqual(self.status(1, "wc -l {v}", top='[vars]\nv = "a b; touch pwn"'), "OK")
        self.assertFalse(os.path.exists(os.path.join(self.root, "pwn")))

    def test_variable_inside_quotes(self):
        self.write("it's $HOME.txt", "x\n")
        top = '[vars]\nv = "it\'s $HOME.txt"'
        self.assertEqual(self.status(1, "wc -l '{v}'", top=top), "OK")
        self.assertEqual(self.status(1, 'wc -l "{v}"', top=top), "OK")

    def test_newline_and_metacharacters_inside_quotes(self):
        self.assertEqual(self.status(2, "python -c '\nx = 1; x += 1\nprint(x)'"), "OK")


class Quote(Base):
    def q(self, quote, doc="It has **3** lines, see\nbelow: 3 lines.", expected=3, top="[settings]\ncheck_quotes = true"):
        self.write("doc.md", doc)
        return self.status(expected, "wc -l f.txt", f'file = "doc.md"\nquote = "{quote}"', top)

    def test_present(self):
        self.assertEqual(self.q("below: 3 lines"), "OK")

    def test_line_break_and_special_spaces(self):
        self.assertEqual(self.q("see below: 3 lines", "see\r\n  below:\u00a03\u202flines"), "OK")

    def test_absent_from_the_file(self):
        self.assertEqual(self.q("4 lines"), "PERIME")

    def test_missing_document(self):
        on = "[settings]\ncheck_quotes = true"
        self.assertEqual(self.status(3, "wc -l f.txt", 'file = "no.md"\nquote = "3"', on), "PERIME")
        self.assertEqual(self.status(3, "wc -l f.txt", 'file = "no.md"', on), "PERIME")

    def test_quote_gives_another_number(self):
        self.assertEqual(self.q("below: 4 lines", "below: 4 lines"), "PERIME")

    def test_quote_is_not_part_of_a_longer_number(self):
        self.assertEqual(self.q("3 lines", "It has 13 lines"), "PERIME")

    def test_quote_formats(self):
        for text, exp in (("5,83 mm", "5.83"), ("12 480 cycles", "12480"), ("1,234 files", "1234"), ("three lines", "3")):
            self.write("doc.md", text)
            self.write("out.txt", exp)
            self.assertEqual(self.status(exp, "head -n 1 out.txt", f'file = "doc.md"\nquote = "{text}"',
                                         "[settings]\ncheck_quotes = true"), "OK", text)

    def test_off_by_default(self):
        self.assertEqual(self.q("4 lines", top=""), "OK")


class Config(Base):
    OK = '[[claim]]\nid = "x"\nexpected = 3\ncmd = "wc -l f.txt"\n'

    def bad(self, toml, *args):
        rc, out, err = self.cli(toml, *args)
        self.assertEqual(rc, 2, out + err)
        self.assertTrue(err)

    def test_nothing_to_check(self):
        self.bad("")
        self.bad(self.OK.replace("[[claim]]", "[[claims]]"))

    def test_unknown_keys(self):
        self.bad(self.OK + "tolerance = 5\n")
        self.bad(self.OK + '[settings]\nallowed = ["ls"]\n')

    def test_duplicate_id(self):
        self.bad(self.OK * 2)

    def test_missing_key(self):
        self.bad('[[claim]]\nid = "x"\nexpected = 3\n')

    def test_values_that_always_pass(self):
        for tol in ("inf", "nan", "-1", "true", '"1"'):
            self.bad(self.OK + f"tol = {tol}\n")
        for exp in ("true", "nan", "inf", '"3"'):
            self.bad(self.OK.replace("expected = 3", f"expected = {exp}"))

    def test_quote_without_file(self):
        self.bad(self.OK + 'quote = "3 lines"\n')

    def test_missing_or_invalid_configuration(self):
        self.bad("[[claim")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(d.main([os.path.join(self.root, "none.toml")]), 2)

    def test_missing_root(self):
        self.bad(self.OK, "--root", os.path.join(self.root, "none"))

    def test_byte_order_mark(self):
        rc, _, err = self.cli(self.OK, encoding="utf-8-sig")
        self.assertEqual(rc, 0, err)


class Skip(Base):
    def test_undeclared_name_is_an_error(self):
        self.assertEqual(self.status(99, "python -c 'x=1; print(f\"{x}\")'"), "ERREUR")

    def test_variable_is_relative_to_the_root(self):
        self.assertEqual(self.status(9, "wc -l {v}", top='[vars]\nv = "f.txt"'), "ECART")

    def test_skips_are_counted_and_strict_refuses_them(self):
        toml = '[vars]\nv = "no.txt"\n[[claim]]\nid = "x"\nexpected = 3\ncmd = "wc -l {v}"\n'
        rc, out, _ = self.cli(toml, "--lang", "en")
        self.assertEqual(rc, 0)
        self.assertIn("1 skipped", out)
        self.assertEqual(self.cli(toml, "--strict")[0], 1)


class AfterReview(Base):
    def test_option_after_a_double_dash_that_is_a_value(self):
        for c in ("sort -T -- -o g.txt f.txt", "git grep --no-index -e -- -O'touch pwn;'"):
            with self.subTest(c):
                self.assertIsNotNone(d.check_cmd(c, {"sort", "git"}))
        for c in ("sort -T -- f.txt", "git grep --no-index -e -- f.txt"):
            with self.subTest(c):
                self.assertIsNone(d.check_cmd(c, {"sort", "git"}))

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_sort_is_not_the_one_of_windows(self):
        self.write("d.txt", "b\na\nb\n")
        git = os.path.dirname(os.path.dirname(d.find_bash()))
        old = os.environ["PATH"]
        self.addCleanup(os.environ.__setitem__, "PATH", old)
        os.environ["PATH"] = os.pathsep.join([os.path.join(os.environ["SystemRoot"], "System32"), os.path.join(git, "usr", "bin"),
                                              os.path.join(git, "bin"), old])
        rc, out, err = self.cli("[[claim]]\nid = \"x\"\nexpected = 2\ncmd = \"sort d.txt | uniq | wc -l\"\n")
        self.assertEqual(rc, 0, out + err)


if __name__ == "__main__":
    unittest.main()
