"""Physical offsets survive malformed records and incomplete final writes."""

import tempfile
import unittest
from pathlib import Path

import hermetic  # noqa: F401

from delegate.jsonl import complete_records


class CompleteRecords(unittest.TestCase):
    def test_offsets_and_torn_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "activity"
            path.write_bytes(b'{"k":"message"}\ninvalid\n[]\n\xff\n{"k":"command"}')
            self.assertEqual(complete_records(path), ([(0, {"k": "message"})], 4))
            with path.open("ab") as stream:
                stream.write(b"\n")
            self.assertEqual(complete_records(path, 4), ([(4, {"k": "command"})], 5))
            self.assertEqual(complete_records(path, 9), ([], 9))
