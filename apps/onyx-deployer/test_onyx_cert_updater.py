"""Exercise multiple CLI invocations against the same in-memory switch."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from unittest.mock import patch

import onyx_cert_updater as onyx

EXPIRY = "2030/01/01 00:00:00"
OLD_PIN = "01" * 32
NEW_PIN = "02" * 32
PUBLIC = 'crypto certificate name target public-cert pem "fixture"'
PRIVATE = 'crypto certificate name target private-key pem "fixture"'
ACTIVATE = "web https certificate name target"
SAVE = "write memory"
DELETE = "no crypto certificate name target"


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.active = "previous"
        self.saved = "previous"
        self.certs = {}
        self.reject = None
        self.commands = []
        self.initial_pin = OLD_PIN

    def command(self, updater, cmd, label=None):
        self.commands.append(cmd)
        if cmd == self.reject:
            return {"status": "ERROR"}
        data = []
        if cmd == "show web":
            data = [
                {"header": "Web User Interface", "HTTPS certificate name": self.active}
            ]
        elif cmd == "show crypto certificate":
            data = [
                {name: [{"Validity": [{"Expires": expires}]}]}
                for name, expires in self.certs.items()
            ]
        elif cmd == DELETE:
            del self.certs["target"]
        elif cmd == PUBLIC:
            self.certs["target"] = EXPIRY
        elif cmd == PRIVATE:
            self.assertEqual(label, "private key import")
        elif cmd == ACTIVATE:
            self.assertEqual(updater.fingerprints, {self.initial_pin})
            self.active = "target"
        elif cmd == SAVE:
            self.assertIn(NEW_PIN, updater.fingerprints)
            self.saved = self.active
        else:
            self.fail(f"Unexpected command {cmd}")
        return {"status": "OK", "data": data}

    def deploy(self, *options, status=0):
        self.commands.clear()
        self.initial_pin = NEW_PIN if self.active == "target" else OLD_PIN
        args = [
            "onyx",
            "--hostname",
            "device.example",
            "--username",
            "test",
            "--password",
            "test",
            "--cert-name",
            "target",
            "--cert-file",
            __file__,
            "--key-file",
            __file__,
            "--fingerprint",
            self.initial_pin,
            *options,
        ]
        output = io.StringIO()
        with (
            patch("sys.argv", args),
            patch.object(onyx, "parse_cert_expiry", return_value=datetime(2030, 1, 1)),
            patch.object(onyx, "read_pem_file", return_value="fixture"),
            patch.object(onyx, "pem_fingerprint", return_value=NEW_PIN),
            patch.object(onyx.OnyxCertUpdater, "login", return_value=True),
            patch.object(
                onyx.OnyxCertUpdater,
                "execute_command",
                autospec=True,
                side_effect=self.command,
            ),
            redirect_stdout(output),
            redirect_stderr(output),
            self.assertRaises(SystemExit) as result,
        ):
            onyx.main()
        self.assertEqual(result.exception.code, status, output.getvalue())
        if status:
            self.assertNotIn("updated successfully", output.getvalue())
        return output.getvalue()

    def test_retry_activation_reuses_import_and_rolls_over_pin(self):
        self.reject = ACTIVATE
        self.deploy(status=2)
        self.assertEqual(self.commands[2:], [PUBLIC, PRIVATE, ACTIVATE])
        self.reject = None
        self.deploy()
        self.assertEqual(self.commands[2:], [ACTIVATE, SAVE, "show web"])
        self.assertEqual(self.saved, "target")

    def test_retry_save_is_explicit_and_does_not_reactivate(self):
        self.reject = SAVE
        self.assertIn("--retry-save", self.deploy(status=2))
        self.assertEqual(self.saved, "previous")
        self.reject = None
        self.deploy()
        self.assertEqual(self.commands, ["show web", "show crypto certificate"])
        self.deploy("--retry-save")
        self.assertEqual(self.commands[2:], [SAVE, "show web"])
        self.assertEqual(self.saved, "target")

    def test_retry_save_requires_matching_active_object(self):
        for active, certs in (
            ("previous", {"target": EXPIRY}),
            ("target", {"target": "2029/01/01 00:00:00"}),
            ("target", {"target-backup": EXPIRY}),
            (None, {"target": EXPIRY}),
        ):
            with self.subTest(active=active, certs=certs):
                self.active, self.certs = active, certs
                self.deploy("--retry-save", status=2)
                self.assertEqual(self.commands, ["show web", "show crypto certificate"])

    def test_retry_save_rejects_conflicting_options(self):
        for flag in ("--no-save", "--force-update"):
            with self.subTest(flag=flag):
                self.deploy("--retry-save", flag, status=2)
                self.assertEqual(self.commands, [])

    def test_does_not_reuse_a_similarly_named_certificate(self):
        self.certs["target-backup"] = EXPIRY
        self.deploy()
        self.assertEqual(
            self.commands[2:], [PUBLIC, PRIVATE, ACTIVATE, SAVE, "show web"]
        )

    def test_reuse_requires_a_readable_active_name(self):
        self.certs["target"] = EXPIRY
        self.reject = "show web"
        self.deploy(status=2)
        self.assertEqual(self.commands, ["show web", "show crypto certificate"])

    def test_no_save_and_force_update(self):
        self.certs["target"] = EXPIRY
        self.deploy("--no-save")
        self.assertEqual(self.commands[2:], [ACTIVATE, "show web"])
        self.deploy("--force-update", "--no-save")
        self.assertEqual(
            self.commands[2:], [DELETE, PUBLIC, PRIVATE, ACTIVATE, "show web"]
        )
        self.assertEqual(self.saved, "previous")
