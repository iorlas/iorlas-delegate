"""The size caps (88 section 4): a file has at most 400 lines of code (800 for a test file), a function at most 80. KNOWN_OVERSIZE names what is over
today and may only shrink: a file or function that is not in the table and is over fails, and an entry that is no longer over fails too."""

import ast
import json
import re
import tomllib
import unittest
from html.parser import HTMLParser
from pathlib import Path
from typing import override

import hermetic  # noqa: F401  (a home of its own for every test)

ROOT = Path(__file__).resolve().parent.parent
FILE_CAP, TEST_FILE_CAP, FUNCTION_CAP = 400, 800, 80
KNOWN_OVERSIZE: dict[str, int] = {}  # "path" or "path:function" -> the size it may not grow past; delete the line when it is fixed


def code_files():
    for base in ("src", "dev"):
        yield from sorted((ROOT / base).rglob("*.py"))
    yield from sorted((ROOT / "tests").rglob("*.py"))


def sloc(path: Path) -> int:
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.strip().startswith("#"))


def oversize():
    found = {}
    for p in code_files():
        rel = str(p.relative_to(ROOT))
        cap = TEST_FILE_CAP if rel.startswith("tests/") else FILE_CAP
        if sloc(p) > cap:
            found[rel] = sloc(p)
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if (
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.end_lineno is not None
                and n.end_lineno - n.lineno + 1 > FUNCTION_CAP
                and not rel.startswith("tests/")
            ):
                found[f"{rel}:{n.name}"] = n.end_lineno - n.lineno + 1
    return found


class Caps(unittest.TestCase):
    def test_nothing_is_over_a_cap_unless_it_is_known_and_has_not_grown(self):
        for key, size in oversize().items():
            self.assertIn(key, KNOWN_OVERSIZE, f"{key} is {size}: over its cap")
            self.assertLessEqual(size, KNOWN_OVERSIZE[key], f"{key} grew")

    def test_console_source_lines_fit_140_characters(self):
        for path in sorted((ROOT / "console" / "src").rglob("*")):
            if path.is_file():
                for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    self.assertLessEqual(len(line), 140, f"{path.relative_to(ROOT)}:{line_number} exceeds 140 characters")

    def test_the_table_only_shrinks(self):
        found = oversize()
        for key in KNOWN_OVERSIZE:
            self.assertIn(key, found, f"{key} is under its cap now: delete its line")


# Nothing sends a signal except stream_proc (stop_tree / run); a pid-liveness read is stream_proc.alive. Installing a handler (signal.signal) is not a send.
SENDS = (
    r"\bos\.kill(pg)?\(",
    r"\bsignal\.(raise_signal|pthread_kill|alarm|setitimer)\(",
    r"\.send_signal\(",
    r"\.terminate\(\)",
    r"\.kill\(\)",
    r"\bkillpg\(",
)
SIGNAL_EXCEPTIONS: dict[str, str] = {}  # "path" -> why it still sends a signal itself (shelf lacks: ...); may only shrink


def signal_sends():
    found = {}
    for base in ("src", "dev"):
        for p in sorted((ROOT / base).rglob("*.py")):
            rel = str(p.relative_to(ROOT))
            if any(
                re.search(pat, line)
                for line in p.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith("#")
                for pat in SENDS
            ):
                found[rel] = True
    return found


class Signals(unittest.TestCase):
    def test_no_signal_is_sent_outside_stream_proc(self):
        for rel in signal_sends():
            self.assertIn(rel, SIGNAL_EXCEPTIONS, f"{rel} sends a signal: go through stream_proc (stop_tree / run / alive)")

    def test_the_exception_table_only_shrinks(self):
        for rel in SIGNAL_EXCEPTIONS:
            self.assertIn(rel, signal_sends(), f"{rel} no longer sends a signal: delete its line")


RATCHET = ROOT / "tests" / "rules_ratchet.json"


def shrink_problems(actual: dict[str, int], known: dict[str, int], label: str) -> list[str]:
    """An entry in `actual` that is absent from `known` or bigger fails; a `known` entry no longer in `actual` must be deleted."""
    out = [f"{label}: {k} = {v} is not allowed (recorded {known.get(k)})" for k, v in sorted(actual.items()) if v > known.get(k, 0)]
    out += [f"{label}: {k} is fixed; delete it from tests/rules_ratchet.json" for k in sorted(set(known) - set(actual))]
    return out


def typed_dict_fields(tree: ast.AST) -> dict[str, int]:
    """Count effective fields, including local inheritance and functional TypedDict declarations."""
    fields: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            bases = [base.id for base in node.bases if isinstance(base, ast.Name)]
            if not any(base == "TypedDict" or base in fields for base in bases):
                continue
            own = {item.target.id for item in node.body if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)}
            fields[node.name] = own.union(*(fields.get(base, set()) for base in bases))
        elif (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "TypedDict"
            and len(node.value.args) >= 2
            and isinstance(node.value.args[1], ast.Dict)
        ):
            keys = {key.value for key in node.value.args[1].keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}
            for target in node.targets:
                if isinstance(target, ast.Name):
                    fields[target.id] = keys
    return {name: len(keys) for name, keys in fields.items()}


class Gate(unittest.TestCase):
    """The ratchets behind `just check`: the pyrefly baseline and the ruff ignores may only shrink; src/ gets no new baseline entry."""

    @override
    def setUp(self):
        self.known = json.loads(RATCHET.read_text(encoding="utf-8"))

    def baseline(self):
        return json.loads((ROOT / "pyrefly-baseline.json").read_text(encoding="utf-8"))["errors"]

    def test_the_pyrefly_baseline_error_count_may_only_shrink(self):
        count, recorded = len(self.baseline()), self.known["pyrefly_baseline_errors"]
        self.assertLessEqual(count, recorded, "the baseline grew: fix the new errors instead")
        self.assertEqual(count, recorded, f"the baseline shrank: lower pyrefly_baseline_errors in tests/rules_ratchet.json to {count}")

    def test_no_file_under_src_joins_the_pyrefly_baseline(self):
        actual = {}
        for e in self.baseline():
            if e["path"].startswith("src/"):
                actual[e["path"]] = actual.get(e["path"], 0) + 1
        self.assertEqual(shrink_problems(actual, self.known["pyrefly_baseline_src"], "pyrefly baseline (src is strict)"), [])

    def test_the_ruff_ignores_may_only_shrink(self):
        table = tomllib.loads((ROOT / "ruff.toml").read_text(encoding="utf-8"))["lint"]["per-file-ignores"]
        actual = {f"{g}::{c}": 1 for g, codes in table.items() for c in codes}
        self.assertEqual(shrink_problems(actual, self.known["ruff_baseline"], "ruff baseline"), [])

    def test_typed_dict_field_counts_may_only_shrink(self):
        actual = {
            f"{path.relative_to(ROOT)}:{name}": count
            for path in code_files()
            for name, count in typed_dict_fields(ast.parse(path.read_text(encoding="utf-8"))).items()
        }
        known = self.known["typed_dict_fields"]
        self.assertEqual(shrink_problems(actual, known, "TypedDict fields"), [])
        self.assertEqual(actual, known, "fields shrank: lower typed_dict_fields in tests/rules_ratchet.json")

    def test_typed_dict_counts_include_functional_fields_and_inheritance(self):
        tree = ast.parse('Base = TypedDict("Base", {"a": int, "b": str})\nclass Child(Base):\n    a: int\n    c: bool\n')
        self.assertEqual(typed_dict_fields(tree), {"Base": 2, "Child": 3})


class ConsoleBundle(unittest.TestCase):
    def test_index_and_referenced_assets_exist(self):
        dist = ROOT / "console" / "dist"
        index = dist / "index.html"
        self.assertTrue(index.is_file(), "console bundle missing: run just console-check")

        class Assets(HTMLParser):
            paths: list[str]

            @override
            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                for key, value in attrs:
                    if key in {"src", "href"} and value and not value.startswith("#"):
                        self.paths.append(value)

        parser = Assets()
        parser.paths = []
        parser.feed(index.read_text(encoding="utf-8"))
        for asset in parser.paths:
            self.assertTrue((dist / asset.lstrip("/")).is_file(), f"missing console asset: {asset}")


if __name__ == "__main__":
    unittest.main()
