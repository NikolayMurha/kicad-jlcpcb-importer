"""Progress must be visible during work without corrupting workflow outputs."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from threading import Event
import unittest
from unittest.mock import patch

from db_build.progress import stage


class ProgressTests(unittest.TestCase):
    @patch.dict(os.environ, CATALOG_PROGRESS="1")
    def test_live_reporting_and_failure(self):
        running = Event()

        class Log(StringIO):
            def write(self, message):
                if "Running | merge" in message:
                    running.set()
                return super().write(message)

        with redirect_stdout(StringIO()) as stdout, redirect_stderr(Log()) as log:
            with stage("merge", interval=0.01):
                self.assertTrue(running.wait(3))
            with self.assertRaises(ValueError), stage("invalid ZIP"):
                raise ValueError("bad archive")
        self.assertIn("Done | merge", log.getvalue())
        self.assertIn("Failed | invalid ZIP", log.getvalue())
        self.assertEqual(stdout.getvalue(), "")
