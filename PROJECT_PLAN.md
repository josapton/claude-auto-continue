# Claude Auto Continue - Project Plan

## Goal

Make Claude Auto Continue reliable for daily unattended use across Windows,
macOS, and Linux, with safe one-time queue delivery, clear diagnostics, and
repeatable automated validation.

## Current Baseline

- Windows uses `AutoContinue.ps1` with Windows UI Automation.
- macOS and Linux use `auto_continue.py` with AppleScript/System Events and
  AT-SPI.
- A queue manifest at `queue/pending.json` is delivered as a new user message.
- Queue delivery is automatic by default.
- `-RequireQueueConfirmation` / `--require-queue-confirmation` enables manual
  `SEND` confirmation.
- A successful delivery moves the manifest to `queue/sent/`.
- Existing Python unit tests cover queue parsing and state behavior.
- Native macOS/Linux UI delivery and Windows end-to-end queue delivery remain
  unverified.

## Priorities

1. Verify real UI delivery on every platform.
2. Prevent duplicate delivery after a crash or partial action.
3. Add multi-item FIFO queues.
4. Add queue status, local logs, and desktop notifications.
5. Improve UI control discovery when Claude Desktop changes.
6. Add CI and platform-specific test suites.
7. Add installation and autostart support.

## Implementation Status

- **Phase 1:** test matrix defined; native UI execution remains manual.
- **Phase 2:** crash-safe `sending` state is implemented in the Python queue
  engine and Windows queue flow. Explicit manual recovery commands are
  available for unresolved `sending` and `failed` items.
- **Phase 3:** versioned FIFO queue support is implemented in Python and
  Windows, with legacy `pending.json` compatibility.
- **Phase 4:** queue status, redacted logs, and optional desktop notifications
  are implemented.
- **Phase 5:** safe read-only inspection is implemented for macOS/Linux and
  Windows. UI discovery still needs native variation testing. `Try again` is
  recognized as a separate retry control and is not mistaken for a usage-limit
  Continue notice.
- **Phase 6:** unit tests, PowerShell tests, syntax checks, and GitHub Actions
  CI are added.
- **Phase 7:** Windows, macOS, and Linux installation/autostart entry points
  are added.

## Phase 1 - Native End-to-End Validation

### Tasks

- Create a platform test checklist for Claude Desktop.
- Test the default automatic queue flow.
- Test manual confirmation mode.
- Test message-only queues.
- Test attachment-only queues.
- Test message plus attachment queues.
- Test an existing composer draft.
- Test disabled or ambiguous Continue/send controls.
- Test a missing queue manifest.
- Test queue changes during confirmation.
- Test a queue that is changed or removed after delivery starts.
- Record Claude Desktop and operating-system versions used for each test.

### Acceptance Criteria

- A queue is delivered exactly once as a new user message.
- Continue is not clicked when a queue exists.
- Existing drafts remain unchanged.
- Failed UI discovery produces an explicit error.
- The test matrix is documented in the repository.

## Phase 2 - Crash-Safe Delivery

### Tasks

- Introduce queue states: `pending`, `sending`, `sent`, and `failed`.
- Persist a delivery attempt identifier before interacting with Claude.
- Reconcile a `sending` queue after restart:
  - detect whether the message was already sent;
  - resume only when the result is known;
  - never send the same queue twice.
- Move or copy the manifest only after the delivery result is confirmed.
- Keep the original manifest available when delivery is uncertain.
- Add retry limits and explicit failure reasons.

### Acceptance Criteria

- A crash before Send cannot produce duplicate delivery.
- A crash after Send does not resend the same queue.
- An uncertain result is reported as `failed` or `unknown`, not assumed sent.
- The original queue remains recoverable after failure.

## Phase 3 - FIFO Multi-Item Queue

### Tasks

- Define a versioned queue schema.
- Decide whether to use a queue directory or a JSON array.
- Add item identifiers, sequence numbers, and optional timestamps.
- Process one item at a time in FIFO order.
- Keep each item independent so one invalid item does not block all others.
- Add per-item status and error details.
- Preserve the current single `pending.json` behavior as a migration path.
- Archive or remove delivered items only after successful delivery.

### Suggested Schema

```json
{
  "version": 1,
  "items": [
    {
      "id": "unique-item-id",
      "message": "Follow-up instruction",
      "attachments": ["/absolute/path/file.pdf"]
    }
  ]
}
```

### Acceptance Criteria

- Items are delivered in insertion order.
- Invalid items are reported and skipped without corrupting the queue.
- Adding a new item while the watcher runs is safe.
- Existing `pending.json` users can migrate without manual data conversion.

## Phase 4 - Status, Logs, and Notifications

### Tasks

- Add `--status` / `-QueueStatus` to show queue and watcher state.
- Add concise local logs with timestamps and error codes.
- Avoid logging full private prompts or attachment contents.
- Add optional desktop notifications for:
  - queue delivered;
  - queue failed;
  - usage-limit notice cleared;
  - Claude window unavailable.
- Add `--log-file` / `-LogFile` with a safe default location.
- Add a verbose diagnostic mode that excludes conversation text.

### Acceptance Criteria

- Users can determine queue status without opening the JSON file.
- Logs identify failures without exposing private message contents.
- Notification settings are optional and disabled by default.

## Phase 5 - More Resilient UI Discovery

### Tasks

- Prefer stable UI attributes such as AutomationId before localized names.
- Add fallbacks for role, description, and nearby control relationships.
- Detect ambiguous controls and stop instead of guessing.
- Support multiple Claude windows with an explicit window-selection rule.
- Add a read-only UI inspection command for macOS/Linux.
- Document known Claude Desktop UI variations.

### Acceptance Criteria

- A control change does not silently cause a wrong action.
- Ambiguous controls produce actionable diagnostics.
- The script can identify the intended Claude window consistently.
- Read-only inspection does not print conversation text.

## Phase 6 - CI and Automated Tests

### Tasks

- Add Python unit tests for queue state transitions and file integrity.
- Add Pester tests for PowerShell queue parsing and confirmation behavior.
- Add static syntax checks:
  - `python -m py_compile`;
  - PowerShell parser;
  - AppleScript block structure.
- Run `git diff --check`.
- Add GitHub Actions workflows for Windows, macOS, and Linux.
- Keep native UI tests separate from unit tests because they require a desktop.
- Add a test matrix and evidence format for native UI validation.

### Acceptance Criteria

- Every pull request runs syntax checks and unit tests.
- CI does not require private prompts or real attachment files.
- Native UI tests are clearly marked as manual or self-hosted.
- A failing test identifies the exact behavior that regressed.

## Phase 7 - Installation and Autostart

### Tasks

- Add a Windows installer or release package.
- Add `install.sh` for macOS/Linux dependency checks.
- Add Windows Task Scheduler setup instructions or script.
- Add macOS Launch Agent setup instructions or script.
- Add Linux systemd user-service setup instructions or script.
- Document that a graphical desktop session must remain available.
- Document lock, sleep, screen-off, and session behavior.

### Acceptance Criteria

- Installation checks required dependencies and permissions.
- Autostart does not require a terminal to remain open.
- The service can be stopped and removed cleanly.
- The user understands that sleep or a locked session may prevent UI access.

## Test Matrix

| Scenario | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Automatic queue send | Required | Required | Required |
| Manual `SEND` confirmation | Required | Required | Required |
| Message-only queue | Required | Required | Required |
| Attachment-only queue | Required | Required | Required |
| Message plus attachment | Required | Required | Required |
| Existing composer draft | Required | Required | Required |
| Missing queue | Required | Required | Required |
| Queue changed during confirmation | Required | Required | Required |
| Crash-safe resend protection | Required | Required | Required |
| Multiple Claude windows | Required | Required | Required |
| Disabled/ambiguous controls | Required | Required | Required |

## Risks and Mitigations

- **Claude Desktop UI changes:** stop on ambiguity and use read-only inspection.
- **Duplicate delivery after crash:** persist attempt state before UI action.
- **Private prompt leakage:** redact logs and never print conversation text.
- **Screen lock or sleep:** document limitations and surface unavailable UI.
- **File picker differences:** test per OS and desktop environment.
- **Concurrent queue edits:** fingerprint the manifest and re-read before send.
- **Multiple application windows:** select one exact target window or fail safely.

## Suggested Delivery Order

1. Complete native end-to-end validation.
2. Implement crash-safe delivery state.
3. Add status/logging and basic diagnostics.
4. Add FIFO multi-item queues.
5. Improve UI discovery and localization fallback.
6. Add CI and platform test automation.
7. Add installation and autostart support.

## Definition of Done

The project is ready for a stable release when:

- Queue delivery is verified on Windows, macOS, and Linux.
- Duplicate delivery is prevented across crashes and restarts.
- Existing drafts and ambiguous controls are handled safely.
- Queue status and failures are visible without exposing private prompts.
- Unit tests and syntax checks run automatically.
- README and platform setup instructions match the actual behavior.
- Installation and autostart limitations are documented.
