"""delegate-xzx: the read-only filter reads shell words: a quoted separator is part of the word, and for/while loops over reads pass."""
import unittest

import hermetic  # noqa: F401  (a home of its own for every test)

from delegate.matchers import pieces
from delegate.shell import read_only_check

CASE_LOOP = '''find src -type f | while IFS= read -r f; do
    case "$f" in *.js|*.ts) echo ts;; *.sh) echo sh;; esac
    awk '{print length($0)}' "$f"
done'''

PASS = (
    "sed -n '1466p;854p;12p' f",
    'grep -n "" f | grep -E "a|b"',
    'rg -n "a\\|b" src',
    "for f in a b; do cat $f; done",
    "for f in a.txt b.txt\ndo\n  wc -l \"$f\"\ndone",
    "while true; do head -1 f; done",
    "cd x; grep | head",
    "cd x && grep -n 'a;b' f | head -5",
    "echo 'a && b' | cut -d'|' -f1",
    "git log --format='%h|%s' -3",
)
BLOCK = (
    "sed -i 's/a;b/c/' f",
    "echo 'a;b' > f",
    "cat $(ls)",
    "rm x",
    "echo 'a;b'; rm x",
    "grep 'a|b' f | tee out",
    "for f in a b; do rm $f; done",
    "for f in a b; do cat $f > $f.bak; done",
    "while true; do touch x; done",
    "for f in $(ls); do cat $f; done",
    "grep 'x' f; sed -i s/a/b/ f",
    "echo 'unterminated",
)


class ReadOnlyShellTest(unittest.TestCase):
    def test_case_loop_reports_only_real_unclassified_commands(self):
        self.assertEqual(pieces(CASE_LOOP), [
            ["find", "src", "-type", "f"], ["read", "-r", "f"], ["echo", "ts"], ["echo", "sh"],
            ["awk", "{print length($0)}", "$f"],
        ])
        self.assertEqual(read_only_check(CASE_LOOP).words, ("awk",))
        self.assertEqual(read_only_check(CASE_LOOP.replace("echo sh", "rm file")).kind, "fatal")

    def test_shell_grammar_never_becomes_an_unknown_command(self):
        for command in (
            "IFS=; NAME=value; NAME=value python3 -V", "if true; then python3 -V; elif false; then echo x; else echo y; fi",
            "until true; do python3 -V; done", "for f in a b; do python3 -V; done",
            "select f in a b; do python3 -V; done", "function inspect { python3 -V; }",
            "inspect() { python3 -V; }", "! time { python3 -V; }", "*.js; *.ts); python3 -V",
            "case x in plain|other) python3 -V;; esac",
        ):
            with self.subTest(command=command):
                self.assertEqual(read_only_check(command).words, ("python3",))
        self.assertEqual(pieces('echo ")"; python3 ")"'), [["echo", ")"], ["python3", ")"]])
        self.assertEqual(read_only_check("NAME=value rm file").kind, "fatal")

    def test_reads_with_quoted_separators_and_loops_pass(self):
        for c in PASS:
            self.assertEqual(read_only_check(c).kind, "ok", c)

    def test_writes_substitutions_and_non_reads_still_block(self):
        for c in BLOCK:
            self.assertEqual(read_only_check(c).kind, "fatal", c)

    def test_unclassified_words_are_distinct_and_later_writes_are_fatal(self):
        check = read_only_check("python3 -V; node -v; python3 -V")
        self.assertEqual(check.kind, "unclassified")
        self.assertEqual(check.words, ("python3", "node"))
        self.assertEqual(read_only_check("python3 -V; rm x").kind, "fatal")


if __name__ == "__main__":
    unittest.main()
