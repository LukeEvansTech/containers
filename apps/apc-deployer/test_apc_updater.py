"""Regression tests for tool output in ordinary and debug logs."""

import unittest

from apc_updater import APCUpdater, HIDDEN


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
