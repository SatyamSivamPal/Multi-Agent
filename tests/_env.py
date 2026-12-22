"""Shared test setup: each test gets a temp state dir via MA_STATE_DIR."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


class StateTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.state = Path(self._tmp.name)
        self._old = os.environ.get("MA_STATE_DIR")
        os.environ["MA_STATE_DIR"] = str(self.state)
        self.addCleanup(self._restore)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def _restore(self):
        if self._old is None:
            os.environ.pop("MA_STATE_DIR", None)
        else:
            os.environ["MA_STATE_DIR"] = self._old
        self._tmp.cleanup()
