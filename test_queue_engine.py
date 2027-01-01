import json
import tempfile
import unittest
from pathlib import Path

import queue_engine


class QueueEngineTests(unittest.TestCase):
    def test_fifo_loads_legacy_and_versioned_queues(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            legacy = root / "legacy.json"
            legacy.write_text(
                json.dumps({"message": "Legacy", "attachments": []}),
                encoding="utf-8",
            )
            queue = queue_engine.load_queue(legacy)
            self.assertEqual(queue_engine.first_pending(queue)["message"], "Legacy")

            fifo = root / "fifo.json"
            fifo.write_text(
                json.dumps({
                    "version": 1,
                    "items": [
                        {"id": "first", "message": "First", "attachments": []},
                        {"id": "second", "message": "Second", "attachments": []},
                    ],
                }),
                encoding="utf-8",
            )
            queue = queue_engine.load_queue(fifo)
            self.assertEqual(queue_engine.first_pending(queue)["id"], "first")

    def test_sending_state_is_persisted_before_delivery(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "pending.json"
            path.write_text(
                json.dumps({"message": "Send me", "attachments": []}),
                encoding="utf-8",
            )
            queue = queue_engine.load_queue(path)
            item = queue_engine.first_pending(queue)
            attempt = queue_engine.mark_sending(queue, item)

            restored = queue_engine.load_queue(path)
            restored_item = restored["items"][0]
            self.assertEqual(restored_item["state"], "sending")
            self.assertEqual(restored_item["attempt_id"], attempt)

    def test_sent_items_are_archived_and_pending_items_remain(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "pending.json"
            path.write_text(
                json.dumps({
                    "version": 1,
                    "items": [
                        {"id": "first", "message": "First", "attachments": []},
                        {"id": "second", "message": "Second", "attachments": []},
                    ],
                }),
                encoding="utf-8",
            )
            queue = queue_engine.load_queue(path)
            first = queue_engine.first_pending(queue)
            queue_engine.mark_sending(queue, first)
            queue_engine.mark_sent(queue, first)
            queue_engine.archive_sent(queue)

            restored = queue_engine.load_queue(path)
            self.assertEqual([item["id"] for item in restored["items"]], ["second"])
            self.assertEqual(len(list((path.parent / "sent").glob("first-*.json"))), 1)

    def test_missing_ids_get_stable_unique_ids(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "pending.json"
            path.write_text(
                json.dumps({
                    "version": 1,
                    "items": [
                        {"message": "First", "attachments": []},
                        {"message": "Second", "attachments": []},
                    ],
                }),
                encoding="utf-8",
            )
            first = queue_engine.load_queue(path)
            second = queue_engine.load_queue(path)
            first_ids = [item["id"] for item in first["items"]]
            second_ids = [item["id"] for item in second["items"]]

            self.assertEqual(first_ids, second_ids)
            self.assertEqual(len(set(first_ids)), 2)

    def test_duplicate_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "pending.json"
            path.write_text(
                json.dumps({
                    "version": 1,
                    "items": [
                        {"id": "same", "message": "First", "attachments": []},
                        {"id": "same", "message": "Second", "attachments": []},
                    ],
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(RuntimeError, "unique"):
                queue_engine.load_queue(path)

    def test_recover_unresolved_resets_only_sending_and_failed(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "pending.json"
            path.write_text(
                json.dumps({
                    "version": 1,
                    "items": [
                        {"id": "sending", "message": "A", "attachments": [], "state": "sending"},
                        {"id": "failed", "message": "B", "attachments": [], "state": "failed"},
                        {"id": "pending", "message": "C", "attachments": [], "state": "pending"},
                    ],
                }),
                encoding="utf-8",
            )
            queue = queue_engine.load_queue(path)
            recovered = queue_engine.recover_unresolved(queue)
            restored = queue_engine.load_queue(path)

            self.assertEqual(recovered, 2)
            self.assertEqual(
                [item["state"] for item in restored["items"]],
                ["pending", "pending", "pending"],
            )

    def test_status_counts_queue_states(self):
        queue = {
            "items": [
                {"state": "pending"},
                {"state": "sending"},
                {"state": "sent"},
                {"state": "failed"},
            ],
        }
        self.assertEqual(
            queue_engine.status(queue),
            {"pending": 1, "sending": 1, "sent": 1, "failed": 1},
        )


if __name__ == "__main__":
    unittest.main()
