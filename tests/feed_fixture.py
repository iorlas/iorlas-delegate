"""Shared pane projection fixture and row factory."""

import json
import unittest
from pathlib import Path
from typing import cast, override

from delegate.records import Record


class FeedFixture(unittest.TestCase):
    @override
    def setUp(self):
        self.fixture = json.loads((Path(__file__).parent / "fixtures/pane.json").read_text())
        self.now = self.fixture["now"]

    def row(self, **changes: object) -> Record:
        return cast(
            Record,
            {
                **self.fixture["rows"][0],
                "session_id": "sample",
                "title": str(changes.get("session_id", "task")),
                "state": "done",
                "failed": False,
                "stuck": False,
                "delivered": True,
                "verification_text": "",
                "created_at": self.now - 120,
                "started_at": self.now - 100,
                "ended_at": self.now - 60,
                "updated_at": self.now - 60,
                "last_activity_at": self.now - 1,
                "commands": None,
                **changes,
            },
        )
