"""Regression tests for tool output in ordinary and debug logs."""

import unittest
from unittest.mock import patch

from apc_updater import HIDDEN, APCUpdater


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.updater = APCUpdater("device.example", "test", "BEGIN", "", "")

    def test_block_marker_overlaps_password(self):
        block = "-----BEGIN TEST-----\n" + "x" * 44
        self.assertEqual(self.updater.last_line(block), HIDDEN)
        self.assertEqual(
            self.updater.shown("before " + block + "\n-----END TEST----- after"),
            f"before {HIDDEN} after",
        )

    def test_password_overlaps_a_long_run(self):
        self.assertEqual(self.updater.shown("a" * 40 + "BEGIN" + "b" * 40), HIDDEN)
        self.updater.password = "tail!"
        self.assertEqual(self.updater.shown("a" * 70 + "tail!"), HIDDEN)

    def test_repeated_overlapping_password_and_ordinary_lines(self):
        self.updater.password = "aba"
        self.assertEqual(self.updater.shown("ababa"), HIDDEN)
        self.assertEqual(self.updater.last_line("ababa\n timed out \n"), "timed out")
        self.updater.password = ""
        self.assertEqual(self.updater.shown("device offline"), "device offline")

    @patch("apc_updater.subprocess.run")
    def test_verification_after_install(self, run):
        result = run.return_value
        result.stdout = "install: apc p15 file installed"
        result.returncode = 1
        mismatch = "install: web ui leaf cert does not match new cert"
        dial = "install: failed to dial webui for verification"
        result.stderr = mismatch
        with self.assertLogs(self.updater.logger, "INFO") as logs:
            self.assertFalse(self.updater.install_cert(__file__, __file__))
        text = " ".join(logs.output)
        self.assertIn("Certificate verification failed (return code 1)", text)
        self.assertIn(mismatch, logs.output[-1])
        self.assertNotIn("installed successfully", text)

        result.stderr = dial + "\n" + mismatch + " " + self.updater.password
        with self.assertLogs(self.updater.logger, "INFO") as logs:
            self.assertFalse(self.updater.install_cert(__file__, __file__))
        self.assertIn(mismatch + " " + HIDDEN, logs.output[-1])
        self.assertNotIn(self.updater.password, " ".join(logs.output))

        result.stderr = dial + "\n"
        with self.assertLogs(self.updater.logger, "WARNING"):
            self.assertTrue(self.updater.install_cert(__file__, __file__))

        result.stdout = ""
        with self.assertLogs(self.updater.logger, "ERROR"):
            self.assertFalse(self.updater.install_cert(__file__, __file__))
