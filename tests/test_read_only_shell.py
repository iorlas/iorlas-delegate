"""delegate-xzx: the read-only filter reads shell words: a quoted separator is part of the word, and for/while loops over reads pass."""

import unittest

import hermetic  # noqa: F401  (a home of its own for every test)
from any_shell_policy import has_write_syntax, parse, read_only_check

CASE_LOOP = """find src -type f | while IFS= read -r f; do
    case "$f" in *.js|*.ts) echo ts;; *.sh) echo sh;; esac
    awk '{print length($0)}' "$f"
done"""

PASS = (
    "sed -n '1466p;854p;12p' f",
    'grep -n "" f | grep -E "a|b"',
    'rg -n "a\\|b" src',
    "for f in a b; do cat $f; done",
    'for f in a.txt b.txt\ndo\n  wc -l "$f"\ndone',
    "while true; do head -1 f; done",
    "cd x; grep | head",
    "cd x && grep -n 'a;b' f | head -5",
    "echo 'a && b' | cut -d'|' -f1",
    "git log --format='%h|%s' -3",
)
BLOCK = (
    "sed -i 's/a;b/c/' f",
    "echo 'a;b' > f",
    "rm x",
    "echo 'a;b'; rm x",
    "grep 'a|b' f | tee out",
    "for f in a b; do rm $f; done",
    "for f in a b; do cat $f > $f.bak; done",
    "while true; do touch x; done",
    "grep 'x' f; sed -i s/a/b/ f",
    "echo 'unterminated",
)


class ReadOnlyShellTest(unittest.TestCase):
    def test_heredoc_python_body_is_data(self):
        command = """python3 -B - <<'PY'
length = 50
if length>=50: print("length > threshold")
PY"""
        self.assertFalse(has_write_syntax(command))
        check = read_only_check(command)
        self.assertEqual(check.kind, "unclassified")
        self.assertEqual(check.words, ("python3",))

    def test_heredoc_delimiters_and_following_commands(self):
        for header, terminator in (("<<EOF", "EOF"), ("<<'EOF'", "EOF"), ('<<"EOF"', "EOF"), ("<<-EOF", "\tEOF")):
            with self.subTest(header=header):
                command = f"cat {header}\n\trm x; > f; $(rm x)\n{terminator}\n"
                self.assertEqual(read_only_check(command).kind, "ok")
                self.assertEqual(read_only_check(command + "rm x").kind, "fatal")
                self.assertEqual(read_only_check(command.replace("cat ", "cat > f ", 1)).kind, "fatal")
        self.assertEqual(read_only_check("cat <<A <<B\n> f\nA\nrm x\nB\necho ok").kind, "ok")
        self.assertEqual(read_only_check("cat <<EOF\nEOFsuffix\n> f\nEOF").kind, "ok")
        self.assertEqual(read_only_check("cat <<'END DATA'\n> f\nEND DATA").kind, "ok")
        self.assertEqual(read_only_check("cat <<\\EOF\n> f\nEOF").kind, "ok")
        self.assertEqual(read_only_check("cat <<EOF\nEOF\necho x > f").kind, "fatal")
        self.assertEqual(read_only_check("cat <<< x\nrm x").kind, "fatal")

    def test_quoted_comparisons_are_data_but_substitutions_execute(self):
        for command, kind in (
            ('rg -n "a>=b" f', "ok"),
            ("awk '$1>3' f", "unclassified"),
            ('echo "a>b"', "ok"),
            ("echo '$(rm x) `rm x`'", "ok"),
            ('echo "$(rm x)"', "fatal"),
            ('echo "`rm x`"', "fatal"),
        ):
            with self.subTest(command=command):
                self.assertEqual(read_only_check(command).kind, kind)
        for command in ("echo x > f", "echo x >> f", "cmd 2> f", 'echo "a>b" > f', "tee f", "cat > f <<EOF\nx\nEOF"):
            self.assertEqual(read_only_check(command).kind, "fatal", command)

    def test_substitutions_use_the_same_classifier(self):
        for command, words in (
            ("echo $(date)", ("date",)),
            ("x=$(cat f)", ()),
            ("cat $(ls)", ()),
            ("for f in $(ls); do cat $f; done", ()),
            ('echo "$(python3 -V)"', ("python3",)),
            ("echo $(echo $(date))", ("date",)),
            ("echo `date`", ("date",)),
        ):
            with self.subTest(command=command):
                check = read_only_check(command)
                self.assertEqual(check.kind, "unclassified" if words else "ok")
                self.assertEqual(check.words, words)
        for command in ("echo $(rm x)", "echo $(cat f > out)", "echo $(echo $(rm x))", "x=$(tee f)", "echo $(git reset)"):
            self.assertEqual(read_only_check(command).kind, "fatal", command)
        for command in ("echo x >/dev/null", "echo x 2>&1", "echo $(cat f) >/dev/null"):
            self.assertEqual(read_only_check(command).kind, "ok", command)
        for command in ("cat <(rm x)", "cat >(tee f)"):
            self.assertEqual(read_only_check(command).kind, "fatal", command)

    def test_case_loop_reports_only_real_unclassified_commands(self):
        self.assertEqual(
            [list(command.words) for command in parse(CASE_LOOP) or []],
            [
                ["find", "src", "-type", "f"],
                ["read", "-r", "f"],
                ["echo", "ts"],
                ["echo", "sh"],
                ["awk", "{print length($0)}", "$f"],
            ],
        )
        self.assertEqual(read_only_check(CASE_LOOP).words, ("awk",))
        self.assertEqual(read_only_check(CASE_LOOP.replace("echo sh", "rm file")).kind, "fatal")

    def test_shell_grammar_never_becomes_an_unknown_command(self):
        for command in (
            "IFS=; NAME=value; NAME=value python3 -V",
            "if true; then python3 -V; elif false; then echo x; else echo y; fi",
            "until true; do python3 -V; done",
            "for f in a b; do python3 -V; done",
            "select f in a b; do python3 -V; done",
            "function inspect { python3 -V; }",
            "inspect() { python3 -V; }",
            "! time { python3 -V; }",
            "*.js; *.ts); python3 -V",
            "case x in plain|other) python3 -V;; esac",
        ):
            with self.subTest(command=command):
                self.assertEqual(read_only_check(command).words, ("python3",))
        self.assertEqual([list(command.words) for command in parse('echo ")"; python3 ")"') or []], [["echo", ")"], ["python3", ")"]])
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
