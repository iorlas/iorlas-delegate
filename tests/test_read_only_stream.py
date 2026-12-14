"""Real command corpus: after-execution text findings must never terminate a worker."""

import json
import unittest
from pathlib import Path

import hermetic
from any_agent.events import Cmd
from any_agent.policy_hook import hook_input
from harvest_read_only_corpus import SENSITIVE

from delegate import evidence, policy
from delegate.policy import SECRET_RE


class ReadOnlyStream(unittest.TestCase):
    def test_real_command_corpus_never_ends_a_run(self):
        path = Path(hermetic.__file__).parent / "fixtures/read_only_corpus.jsonl"
        commands = [json.loads(line)["command"] for line in path.read_text().splitlines()]
        self.assertTrue(commands)
        self.assertEqual(len(commands), len(set(commands)))
        self.assertLessEqual(len(commands), 300)
        guard = policy.Filter(read_only=True, after_fact=True)
        for index, command in enumerate(commands):
            with self.subTest(index=index):
                self.assertLessEqual(len(command), 600)
                self.assertIsNone(SECRET_RE.search(command))
                self.assertIsNone(SENSITIVE.search(command))
                self.assertIsNone(guard(Cmd(id=str(index), text=command)))
                self.assertIsNone(guard.hit)
        self.assertLessEqual(len(evidence.policy_problems(guard.findings)), 1)

    def test_preexecution_still_denies_known_writes_and_foreign_kills(self):
        for command in ("rm file", "echo x > file", "tee file", "git commit -m changed", "kill 123"):
            with self.subTest(command=command):
                self.assertIsNotNone(
                    policy.problem(
                        hook_input(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})),
                        True,
                        hook=True,
                    )
                )
                self.assertIsNotNone(policy.Filter(read_only=True)(Cmd(id="a", text=command)))

    def test_findings_are_deduplicated_bounded_and_summarized_once(self):
        guard = policy.Filter(read_only=True, after_fact=True)
        for index in range(200):
            for _ in range(2):
                self.assertIsNone(guard(Cmd(id="a", text=f"unknown{index}")))
        self.assertEqual(len(guard.findings), 100)
        self.assertTrue(all(len(detail) <= 160 and "\n" not in detail for detail in guard.findings))
        summary = evidence.policy_problems(guard.findings)
        self.assertEqual(len(summary), 1)
        self.assertTrue(summary[0].endswith(" +95 more"))

    def test_heredoc_process_words_are_data(self):
        guard = policy.Filter(read_only=True, after_fact=True)
        self.assertIsNone(guard(Cmd(id="a", text="python3 - <<'PY'\nkill 123\nif x>=50: print(x)\nPY")))
        self.assertTrue(guard.findings)
        self.assertIsNone(guard.hit)


if __name__ == "__main__":
    unittest.main()
