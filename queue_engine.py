"""Queue storage, FIFO processing, and crash-safe delivery state."""

import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path


VALID_STATES = {"pending", "sending", "sent", "failed"}


def _read_json(path):
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read queue file '{path}': {exc}") from exc


def _atomic_write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(f".{path.name}.lock")
    deadline = time.monotonic() + 10
    while True:
        try:
            lock_path.open("x", encoding="utf-8").close()
            break
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 30:
                    lock_path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Could not acquire queue lock '{lock_path}'.")
            time.sleep(0.05)

    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
        lock_path.unlink(missing_ok=True)


def _fingerprint(item):
    payload = [item.get("message", "")]
    for attachment in item.get("attachments", []):
        path = Path(attachment)
        try:
            stat = path.stat()
            payload.append(f"{path}|{stat.st_size}|{stat.st_mtime_ns}")
        except OSError:
            payload.append(str(path))
    return hashlib.sha256("\n".join(payload).encode("utf-8")).hexdigest()


def _normalize_item(raw, index):
    if not isinstance(raw, dict):
        raise RuntimeError(f"Queue item {index} must be a JSON object.")
    message = raw.get("message", "")
    attachments = raw.get("attachments", [])
    if not isinstance(message, str):
        raise RuntimeError(f"Queue item {index} has a non-string message.")
    if not isinstance(attachments, list) or not all(isinstance(path, str) for path in attachments):
        raise RuntimeError(f"Queue item {index} attachments must be an array of paths.")
    if not message.strip() and not attachments:
        raise RuntimeError(f"Queue item {index} has no message or attachment.")

    resolved = []
    for path_entry in attachments:
        path = Path(path_entry).expanduser()
        try:
            path = path.resolve(strict=True)
        except OSError as exc:
            raise RuntimeError(f"Queued attachment does not exist: '{path_entry}'.") from exc
        if not path.is_file():
            raise RuntimeError(f"Queued attachment is not a file: '{path_entry}'.")
        resolved.append(path)

    fingerprint = _fingerprint({"message": message, "attachments": resolved})
    generated_id = f"item-{fingerprint[:16]}-{index}"
    item = {
        "id": str(raw.get("id") or generated_id),
        "message": message,
        "attachments": resolved,
        "fingerprint": fingerprint,
        "state": raw.get("state", "pending"),
        "attempt_id": raw.get("attempt_id"),
        "error": raw.get("error"),
    }
    if item["state"] not in VALID_STATES:
        raise RuntimeError(f"Queue item {index} has invalid state '{item['state']}'.")
    return item


def load_queue(path):
    """Load legacy pending.json or a versioned FIFO queue."""
    queue_path = Path(path).expanduser()
    raw = _read_json(queue_path)
    if raw is None:
        return {"path": queue_path.resolve(), "version": 1, "items": []}
    if not isinstance(raw, dict):
        raise RuntimeError("The queue file must contain a JSON object.")

    if "items" in raw:
        if raw.get("version") != 1:
            raise RuntimeError("Only queue schema version 1 is supported.")
        raw_items = raw["items"]
        if not isinstance(raw_items, list):
            raise RuntimeError("The queue 'items' field must be an array.")
    else:
        raw_items = [raw]

    items = [_normalize_item(item, index) for index, item in enumerate(raw_items)]
    ids = [item["id"] for item in items]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Queue item IDs must be unique.")
    return {"path": queue_path.resolve(), "version": 1, "items": items}


def save_queue(queue):
    """Atomically save a queue with its current item states."""
    payload = {
        "version": 1,
        "items": [
            {
                "id": item["id"],
                "message": item["message"],
                "attachments": [str(path) for path in item["attachments"]],
                "state": item["state"],
                "attempt_id": item.get("attempt_id"),
                "error": item.get("error"),
            }
            for item in queue["items"]
        ],
    }
    _atomic_write_json(queue["path"], payload)


def first_pending(queue):
    return next((item for item in queue["items"] if item["state"] == "pending"), None)


def mark_sending(queue, item):
    current = load_queue(queue["path"])
    current_item = next(
        (candidate for candidate in current["items"]
         if candidate["fingerprint"] == item["fingerprint"]),
        None,
    )
    if current_item is None:
        raise RuntimeError("The queue manifest changed before sending.")
    current_item["state"] = "sending"
    current_item["attempt_id"] = uuid.uuid4().hex
    current_item["error"] = None
    save_queue(current)
    item["state"] = "sending"
    item["attempt_id"] = current_item["attempt_id"]
    item["error"] = None
    queue["items"] = current["items"]
    return current_item["attempt_id"]


def mark_sent(queue, item):
    current = load_queue(queue["path"])
    current_item = next(
        (candidate for candidate in current["items"]
         if candidate["fingerprint"] == item["fingerprint"]),
        None,
    )
    if current_item is None:
        raise RuntimeError("The queue manifest changed before it could be archived.")
    current_item["state"] = "sent"
    current_item["error"] = None
    save_queue(current)
    item["state"] = "sent"
    item["error"] = None
    queue["items"] = current["items"]


def mark_failed(queue, item, error):
    current = load_queue(queue["path"])
    current_item = next(
        (candidate for candidate in current["items"]
         if candidate["fingerprint"] == item["fingerprint"]),
        None,
    )
    if current_item is None:
        raise RuntimeError("The queue manifest changed before the failure could be recorded.")
    current_item["state"] = "failed"
    current_item["error"] = str(error)
    save_queue(current)
    item["state"] = "failed"
    item["error"] = str(error)
    queue["items"] = current["items"]


def archive_sent(queue, item=None):
    sent_directory = queue["path"].parent / "sent"
    sent_directory.mkdir(parents=True, exist_ok=True)
    target_fingerprint = item["fingerprint"] if item is not None else None
    remaining = []
    for candidate in queue["items"]:
        should_archive = (
            candidate["state"] == "sent"
            and (
                target_fingerprint is None
                or candidate["fingerprint"] == target_fingerprint
            )
        )
        if should_archive:
            archive = sent_directory / f"{candidate['id']}-{time.strftime('%Y%m%d-%H%M%S')}.json"
            _atomic_write_json(archive, {
                "version": 1,
                "item": {
                    "id": candidate["id"],
                    "message": candidate["message"],
                    "attachments": [str(path) for path in candidate["attachments"]],
                    "state": "sent",
                },
            })
        else:
            remaining.append(candidate)
    queue["items"] = remaining
    if remaining:
        save_queue(queue)
    else:
        queue["path"].unlink(missing_ok=True)


def status(queue):
    counts = {state: 0 for state in VALID_STATES}
    for item in queue["items"]:
        counts[item["state"]] += 1
    return counts


def recover_unresolved(queue):
    recovered = 0
    for item in queue["items"]:
        if item["state"] in {"sending", "failed"}:
            item["state"] = "pending"
            item["attempt_id"] = None
            item["error"] = None
            recovered += 1
    if recovered:
        save_queue(queue)
    return recovered
