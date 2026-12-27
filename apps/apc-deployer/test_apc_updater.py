"""Regression tests for tool output in ordinary and debug logs."""

import subprocess
import unittest
from unittest.mock import patch

from apc_updater import HIDDEN, APCUpdater


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.updater = APCUpdater("device.example", "test", "BEGIN", "", "")

    def test_block_marker_overlaps_password(self):
        block = "-----BEGIN TEST-----\n" + "x" * 44
        self.assertEqual(self.updater.shown(block), HIDDEN)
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
        self.assertEqual(self.updater.shown("ababa\nOK"), f"{HIDDEN}\nOK")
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
        self.assertEqual(text.count("return code"), 1)
        self.assertIn("return code: 1", text)
        self.assertIn("Certificate verification failed", text)
        self.assertNotIn(mismatch, text)
        self.assertNotIn("installed successfully", text)

        result.stderr = dial + "\n" + mismatch + " " + self.updater.password
        for debug in (False, True):
            with self.subTest(debug=debug):
                self.updater.debug = debug
                with self.assertLogs(self.updater.logger, "DEBUG") as logs:
                    self.assertFalse(self.updater.install_cert(__file__, __file__))
                text = " ".join(logs.output)
                self.assertIn("Certificate verification failed", text)
                self.assertEqual(mismatch in text, debug)
                self.assertEqual(mismatch + " " + HIDDEN in text, debug)
                self.assertNotIn(self.updater.password, text)

        self.updater.debug = False
        result.stderr = dial + "\n"
        with self.assertLogs(self.updater.logger, "WARNING") as logs:
            self.assertTrue(self.updater.install_cert(__file__, __file__))
        self.assertEqual(logs.records[0].levelname, "WARNING")

        result.stdout = ""
        with self.assertLogs(self.updater.logger, "ERROR"):
            self.assertFalse(self.updater.install_cert(__file__, __file__))

    @patch("os.path.isfile", return_value=True)
    @patch("subprocess.run")
    def test_install_summary(self, run, _isfile):
        installed = "apc p15 file installed"
        verification = "failed to dial webui for verification"
        for code, message, detail, ok in (
            (0, installed, "", True),
            (0, "", "", True),
            (1, installed, verification, True),
            (2, "", "", False),
        ):
            for debug in (False, True):
                with self.subTest(code=code, message=message, debug=debug):
                    self.updater.debug = debug
                    block = "-----BEGIN TEST-----\ncontents\n-----END TEST-----"
                    stdout = f"{message}\nWARNING detail-out\n{block}"
                    stderr = "detail-err BEGIN " + "x" * 70 + f"\n{detail}"
                    run.return_value = subprocess.CompletedProcess(
                        [], code, stdout, stderr
                    )
                    with self.assertLogs(self.updater.logger, "DEBUG") as logged:
                        self.assertIs(self.updater.install_cert("key", "cert"), ok)
                    text = "\n".join(logged.output)
                    self.assertEqual(text.count("return code"), 1)
                    self.assertIn(f"return code: {code}", text)
                    self.assertIn(
                        "installed successfully" if ok else "installation failed", text
                    )
                    self.assertEqual("Web UI verification failed" in text, bool(detail))
                    for marker in ("detail-out", "detail-err", HIDDEN):
                        self.assertEqual(marker in text, debug)
                    for marker in ("BEGIN", "contents", "x" * 64):
                        self.assertNotIn(marker, text)

    @patch("os.path.isfile", return_value=True)
    @patch("subprocess.run", side_effect=OSError("command detail BEGIN"))
    def test_execution_error(self, _run, _isfile):
        for debug in (False, True):
            self.updater.debug = debug
            with self.assertLogs(self.updater.logger, "DEBUG") as logged:
                self.assertFalse(self.updater.install_cert("key", "cert"))
            text = "\n".join(logged.output)
            self.assertIn("Failed to execute", text)
            self.assertNotIn("command detail", text)
            self.assertNotIn("BEGIN", text)
            self.assertEqual("OSError" in text, debug)
