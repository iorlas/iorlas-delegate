"""Generic modules hide harness and provider details. KNOWN_LEAKS counts the vendor literals left per file; it may only shrink."""

import ast
import re
import unittest
from pathlib import Path

import hermetic  # noqa: F401  (a home of its own for every test)

ROOT = Path(__file__).resolve().parent.parent
EXEMPT = {"harnesses.py"}  # the modules that legitimately know vendors
VENDOR = re.compile(r"\b(?:codex|claude|pi|opencode|deepseek|grok|zai)\b|\bgpt-|\bclaude-", re.IGNORECASE)
BRANCH = re.compile(r"\bharness\s*(?:==|!=|in\b|not in\b)")
KNOWN_LEAKS = {
    "console.py": 3,
    "launcher.py": 4,
    "policy.py": 8,
    "quota.py": 2,
    "registry.py": 3,
    "routing.py": 2,
    "upgrade.py": 1,
    "worker.py": 12,
}  # lower, never raise: vendor literals and harness branches left per module


def leaks() -> dict[str, int]:
    found = {}
    for path in sorted((ROOT / "src" / "delegate").glob("*.py")):
        if path.name in EXEMPT:
            continue
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        scopes = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, scopes) and n.body and isinstance(n.body[0], ast.Expr)}
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
        count = sum(len(VENDOR.findall(value)) for value in strings)
        count += sum(1 for line in text.splitlines() if not line.lstrip().startswith("#") and BRANCH.search(line))
        if count:
            found[path.name] = count
    return found


class Boundary(unittest.TestCase):
    def test_generic_modules_do_not_gain_vendor_literals(self):
        for name, count in leaks().items():
            self.assertLessEqual(count, KNOWN_LEAKS.get(name, 0), f"{name}: {count} vendor literals; move them to harnesses.py")

    def test_the_table_only_shrinks(self):
        found = leaks()
        for name, count in KNOWN_LEAKS.items():
            self.assertEqual(found.get(name, 0), count, f"{name} is now {found.get(name, 0)}: set it to that (delete at 0)")


if __name__ == "__main__":
    unittest.main()
