import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_continue


class FakeAccessible:
    def __init__(self, role, name):
        self.role = role
        self.name = name

    def getRoleName(self):
        return self.role


class QueueTests(unittest.TestCase):
    def test_linux_accessibility_import_is_optional(self):
        source = Path(auto_continue.__file__).read_text(encoding="utf-8")
        self.assertIn('importlib.import_module("pyatspi")', source)
        self.assertNotIn("import pyatspi", source)

    def test_try_again_is_not_a_usage_limit_notice(self):
        self.assertTrue(auto_continue.is_try_again_control("Try again"))
        self.assertTrue(auto_continue.is_try_again_control("Coba lagi"))
        self.assertFalse(auto_continue.has_usage_limit_notice("Try again"))
        self.assertFalse(auto_continue.has_usage_limit_notice("This response didn't load"))
        self.assertTrue(auto_continue.has_usage_limit_notice("You are out of messages"))
        self.assertTrue(auto_continue.has_usage_limit_notice(
            "Paused when your free usage ran out. Continue to pick up where Claude stopped."
        ))
        self.assertTrue(auto_continue.is_continue_control("Continue"))
        self.assertTrue(auto_continue.is_continue_control("Continue with Pro"))
        self.assertTrue(auto_continue.is_continue_control("Continue then"))
        self.assertFalse(auto_continue.is_continue_control("Try again"))
        self.assertTrue(auto_continue.is_active_usage_limit_notice(
            "Paused: Your free usage returns at 5:30 PM. Continue then."
        ))
        self.assertFalse(auto_continue.is_resume_usage_notice(
            "Paused: Your free usage returns at 5:30 PM. Continue then."
        ))
        self.assertTrue(auto_continue.is_resume_usage_notice(
            "Paused when your free usage ran out. Continue to pick up where Claude stopped."
        ))

    def test_macos_and_linux_scripts_include_retry_readiness(self):
        mac_script = auto_continue.MACOS_SCRIPT
        linux_source = __import__("inspect").getsource(auto_continue.find_linux_ready)
        action_script = auto_continue.MACOS_ACTION_SCRIPT
        self.assertIn("retryButtons", mac_script)
        self.assertIn("retryButtons", action_script)
        self.assertIn("retry_buttons", linux_source)

    def test_load_queue_resolves_attachment_and_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            attachment = root / "reference.txt"
            manifest = root / "pending.json"
            attachment.write_text("first", encoding="utf-8")
            manifest.write_text(
                json.dumps({"message": "Review this", "attachments": [str(attachment)]}),
                encoding="utf-8",
            )

            first = auto_continue.load_queue(manifest)
            attachment.write_text("changed size", encoding="utf-8")
            second = auto_continue.load_queue(manifest)

            self.assertEqual(first["attachments"], [attachment.resolve()])
            self.assertNotEqual(first["fingerprint"], second["fingerprint"])

    def test_load_queue_rejects_missing_attachment(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manifest = Path(temporary_directory) / "pending.json"
            manifest.write_text(
                json.dumps({"message": "", "attachments": ["missing.pdf"]}),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(RuntimeError, "does not exist"):
                auto_continue.load_queue(manifest)

    def test_load_queue_returns_none_when_manifest_is_missing(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            self.assertIsNone(auto_continue.load_queue(Path(temporary_directory) / "missing.json"))

    def test_archive_queue_preserves_a_manifest_changed_after_loading(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            manifest = Path(temporary_directory) / "pending.json"
            manifest.write_text(json.dumps({"message": "Original"}), encoding="utf-8")
            queue = auto_continue.load_queue(manifest)
            manifest.write_text(json.dumps({"message": "Updated"}), encoding="utf-8")

            with self.assertRaisesRegex(RuntimeError, "changed"):
                auto_continue.archive_queue(queue)

            self.assertTrue(manifest.exists())

    def test_confirmed_queue_sends_new_message_instead_of_continue(self):
        queue = {"message": "Do this next", "attachments": [], "fingerprint": "stable"}
        arguments = [
            "auto_continue.py",
            "--once",
            "--queue-file",
            "pending.json",
        ]
        with patch("sys.argv", arguments), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", return_value=queue), \
                patch.object(auto_continue, "confirm_queue", return_value=True), \
                patch.object(auto_continue, "perform", return_value="SENT") as perform, \
                patch.object(auto_continue, "archive_queue") as archive:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        perform.assert_called_once_with("send", queue, False)
        archive.assert_called_once_with(queue)

    def test_declined_queue_never_falls_back_to_continue(self):
        queue = {"message": "Do this next", "attachments": [], "fingerprint": "stable"}
        with patch("sys.argv", ["auto_continue.py", "--once", "--require-queue-confirmation"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", return_value=queue), \
                patch.object(auto_continue, "confirm_queue", return_value=False), \
                patch.object(auto_continue, "perform") as perform, \
                patch.object(auto_continue, "archive_queue") as archive:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        perform.assert_not_called()
        archive.assert_not_called()

    def test_queue_changed_during_confirmation_is_not_sent(self):
        queue = {"message": "Original", "attachments": [], "fingerprint": "first"}
        changed_queue = {"message": "Updated", "attachments": [], "fingerprint": "second"}
        with patch("sys.argv", ["auto_continue.py", "--once", "--require-queue-confirmation"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", side_effect=[queue, changed_queue]), \
                patch.object(auto_continue, "confirm_queue", return_value=True), \
                patch.object(auto_continue, "perform") as perform, \
                patch.object(auto_continue, "archive_queue") as archive:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        perform.assert_not_called()
        archive.assert_not_called()

    def test_default_queue_confirmation_does_not_prompt(self):
        queue = {"message": "Do this next", "attachments": [], "fingerprint": "stable"}
        with patch("sys.argv", ["auto_continue.py", "--once"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", return_value=queue), \
                patch.object(auto_continue, "confirm_queue", return_value=True) as confirm, \
                patch.object(auto_continue, "perform", return_value="SENT"), \
                patch.object(auto_continue, "archive_queue"):
            result = auto_continue.main()

        self.assertEqual(result, 0)
        confirm.assert_called_once_with(queue, False)

    def test_confirm_queue_auto_approves_without_input(self):
        queue = {"message": "Do this next", "attachments": [], "fingerprint": "stable"}
        with patch("builtins.input") as input_mock:
            approved = auto_continue.confirm_queue(queue, require_confirmation=False)

        self.assertTrue(approved)
        input_mock.assert_not_called()

    def test_confirm_queue_manual_mode_requires_send(self):
        queue = {"message": "Do this next", "attachments": [], "fingerprint": "stable"}
        with patch("builtins.input", return_value="SEND") as input_mock:
            approved = auto_continue.confirm_queue(queue, require_confirmation=True)

        self.assertTrue(approved)
        input_mock.assert_called_once()

    def test_missing_queue_keeps_automatic_continue_behavior(self):
        with patch("sys.argv", ["auto_continue.py", "--once"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", return_value=None), \
                patch.object(auto_continue, "perform", return_value="CLICKED") as perform, \
                patch.object(auto_continue, "archive_queue") as archive:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        perform.assert_called_once_with("continue", None, False)
        archive.assert_not_called()

    def test_sending_queue_never_falls_back_to_continue(self):
        queue = {"path": Path("pending.json"), "state": "sending", "item": {}, "queue": {}}
        with patch("sys.argv", ["auto_continue.py", "--once"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue", return_value=queue), \
                patch.object(auto_continue, "perform") as perform:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        perform.assert_not_called()

    def test_dry_run_never_loads_or_sends_queue(self):
        with patch("sys.argv", ["auto_continue.py", "--once", "--dry-run"]), \
                patch.object(auto_continue, "scan", return_value="READY"), \
                patch.object(auto_continue, "load_queue") as load_queue, \
                patch.object(auto_continue, "perform") as perform:
            result = auto_continue.main()

        self.assertEqual(result, 0)
        load_queue.assert_not_called()
        perform.assert_not_called()


class LinuxAccessibilityTests(unittest.TestCase):
    def test_composer_must_be_unique(self):
        composer = FakeAccessible("text", "Write a message…")
        self.assertIs(auto_continue.find_linux_composer([composer]), composer)

        with self.assertRaisesRegex(RuntimeError, "found 2"):
            auto_continue.find_linux_composer(
                [composer, FakeAccessible("entry", "message")]
            )


if __name__ == "__main__":
    unittest.main()
