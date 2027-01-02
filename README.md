# Claude Auto Continue

A local utility that monitors Claude Desktop for usage-limit notices. When a matching **Continue** button becomes enabled, it either clicks the button or automatically sends a queued follow-up message and attachments instead.

The scripts interact only with the desktop UI. They do not use the Claude API or bypass usage limits; Claude determines when usage becomes available again. A queued follow-up is sent automatically as a new message. An optional terminal confirmation can be enabled for users who want manual approval.

## Platform support

| Platform | Script | Accessibility method |
| --- | --- | --- |
| Windows | `AutoContinue.ps1` | Windows UI Automation |
| macOS | `auto_continue.py` | AppleScript / System Events |
| Linux | `auto_continue.py` | AT-SPI |

`auto_continue.py` does **not currently support Windows**. Queue submission is implemented for all platforms, but the Python macOS and Linux UI flows have not been verified end-to-end on those operating systems. The accessibility labels currently expect English UI text. Claude Desktop's accessibility elements may differ across app versions and desktop environments. If the notice or controls are not exposed through accessibility, the script cannot find them.

## Windows

1. Open Claude Desktop and leave the paused conversation open.
2. Open PowerShell in this project folder.
3. Run:

   ```powershell
   .\AutoContinue.ps1
   ```

If PowerShell's execution policy blocks the script, bypass it for this process only:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\AutoContinue.ps1
```

The script checks every 30 seconds. Stop it with `Ctrl+C`. Set a different interval, such as 60 seconds, with `-CheckIntervalSeconds 60`. Run a single check with `-Once`; use `-Once -WhatIf` to preview without clicking or sending.

Queued follow-ups are sent automatically by default; no `SEND` input is needed:

```powershell
.\AutoContinue.ps1
```

The script displays the queued message and attachment paths, but does not wait for terminal input. If you want manual approval, add `-RequireQueueConfirmation`. This restores the `SEND` prompt. Use `-Once` for one check, or combine `-WhatIf` with `-RequireQueueConfirmation` to preview without sending.
To explicitly recover unresolved `sending` or `failed` items after manually verifying that Claude did not receive them, run:

```powershell
.\AutoContinue.ps1 -RecoverQueue
```

Recovery is deliberately manual. It never guesses whether a partially completed delivery occurred.

### Queue a follow-up message or files

Create the queue folder and open a new manifest:

```powershell
New-Item -ItemType Directory -Force .\queue
notepad .\queue\pending.json
```

Use this JSON structure:

```json
{
  "message": "Please also review the attached document and update the summary.",
  "attachments": [
    "C:\\Users\\YourName\\Documents\\reference.pdf",
    "C:\\Users\\YourName\\Pictures\\diagram.png"
  ]
}
```

Both `message` and `attachments` are optional individually, but at least one must contain content. Attachment paths must point to existing files. When the usage limit has reset and the **Continue** button is enabled, the script displays the queued message and file paths in PowerShell. By default, the queue is approved automatically and no terminal input is needed. The script then attaches the files and submits the queued content as a **new user message**. Claude receives it as the latest instruction and starts responding to that message; the script does **not** click **Continue** to resume the interrupted answer.

When no queue manifest exists, the script retains its original behavior and clicks **Continue** when enabled. If a queue exists, it sends it automatically. With `-RequireQueueConfirmation`, declining the `SEND` prompt leaves the queue untouched and does not click **Continue**. It asks again only after the queue content or attachment files change, or after the usage-limit notice clears and a later pause occurs. After a successful send, the manifest is moved to `queue\sent\` as an archive; the referenced attachment files are not moved or deleted. The `/queue/` directory is excluded from Git so private prompts and file paths are not committed.

If the composer already contains an unsent draft, the script leaves it unchanged and stops rather than overwrite it. If an attachment or send control cannot be identified, the script reports an error and does not claim success. Review the composer before restarting if an error occurred partway through attaching files.

For a privacy-conscious, read-only view of Claude's accessible control metadata, run:

```powershell
.\AutoContinue.ps1 -Inspect
```

Inspect mode does not click or type. It prints only relevant controls and uses an allowlist for displayed names so conversation text is not included. This diagnostic is useful if Claude exposes different control labels on your installation.

## macOS

1. Open Claude Desktop and leave the paused conversation open.
2. Grant the terminal app you use (such as Terminal or iTerm) **Accessibility** and **Automation** permissions in **System Settings → Privacy & Security**. macOS may prompt you for permission on the first check.
3. From the project folder, run:

   ```sh
   python3 auto_continue.py
   ```

The script checks every 30 seconds. Stop it with `Ctrl+C`.

## Linux

The script uses AT-SPI. On Debian/Ubuntu, install the dependencies with:

```sh
sudo apt install python3-pyatspi gir1.2-atspi-2.0
```

Make sure Claude Desktop and the terminal are running in the same graphical desktop session, then run:

```sh
python3 auto_continue.py
```

The script checks every 30 seconds. Stop it with `Ctrl+C`. If your distribution does not provide these package names, install the Python AT-SPI bindings using your distribution's documentation. Support also depends on the desktop environment and graphical session.

## macOS and Linux options

```sh
python3 auto_continue.py --once
python3 auto_continue.py --dry-run
python3 auto_continue.py --interval 60
python3 auto_continue.py --require-queue-confirmation
python3 auto_continue.py --status
python3 auto_continue.py --inspect
python3 auto_continue.py --recover-queue
```

- `--once`: perform one check and exit.
- `--dry-run`: report a matching enabled button without clicking it or sending a queued message.
- `--interval 60`: check every 60 seconds (valid range: 1–3600).
- `--verbose`: show details about issues while reading the accessibility tree.
- `--queue-file PATH`: use a different JSON queue manifest (default: `queue/pending.json`).
- `--require-queue-confirmation`: require typing `SEND` before sending a queue; this is optional because automatic sending is the default.
- `--status`: print queue state counts and exit.
- `--inspect`: print only allowlisted accessibility control names and roles.
- `--recover-queue`: reset unresolved `sending` or `failed` items to `pending` after manual verification that they were not delivered.
- `--log-file PATH`: append timestamped, redacted log events.
- `--notify`: show a desktop notification after queue delivery or failure.

### Queue a follow-up message or files

From the project directory, create `queue/pending.json`:

```sh
mkdir -p queue
$EDITOR queue/pending.json
```

Use the same manifest format as the Windows instructions:

```json
{
  "message": "Please also review the attached document and update the summary.",
  "attachments": [
    "/home/yourname/Documents/reference.pdf",
    "/home/yourname/Pictures/diagram.png"
  ]
}
```

The message and attachments are individually optional, but the manifest must contain at least one. When Claude's usage limit has reset, the script displays the queued message and file paths in the terminal and submits the content as a **new user message**; it does not click **Continue**. Without a queue, the usual automatic **Continue** behavior remains. Add `--require-queue-confirmation` if you want to type `SEND` before sending. Declining that prompt leaves the queue in place and does not fall back to clicking **Continue**. After sending, the manifest is moved to `queue/sent/`; attachment files remain where they are. Keep the queue private: `/queue/` is excluded from Git.

The script stops rather than replacing an existing composer draft. If a UI control cannot be uniquely identified or a platform accessibility action fails, it reports an error instead of claiming the message was sent. Review Claude's composer before retrying if an error occurred partway through attaching files.

### FIFO queue

The queue file may contain a versioned list of items:

```json
{
  "version": 1,
  "items": [
    { "id": "first", "message": "First instruction", "attachments": [] },
    { "id": "second", "message": "Second instruction", "attachments": [] }
  ]
}
```

Items are processed in insertion order. The legacy `pending.json` object remains supported and is migrated automatically when the queue is saved. A crash-safe `sending` state is persisted before UI action; uncertain deliveries remain recoverable instead of being silently marked as sent.

### Installation and autostart

On macOS/Linux, run:

```sh
sh install.sh
sh install.sh --autostart
```

On Windows, run:

```powershell
.\install.ps1
.\install.ps1 -Autostart
```

Autostart requires an interactive graphical desktop session. Sleep, lock, and screen-off behavior may prevent Claude's UI from being accessed.

## Limitations and test status

- Claude Desktop must remain open. A locked session, sleeping computer, or UI changes may prevent the script from checking or clicking.
- The script only clicks a matching, enabled **Continue** button. If the button is disabled or multiple candidates are found, it will not click.
- **Try again** is detected as an allowlisted UI control name, but is intentionally not treated as a usage-limit Continue notice and is not clicked automatically.
- **Continue with Pro**, **Resume**, and similar labeled Continue variants are accepted only as queue resume candidates. They are not clicked as the normal no-queue Continue action.
- Multiple Claude Desktop windows are handled safely: Windows prefers a single focused Claude window, Linux/macOS stop on ambiguous ready windows, and Continue discovery requires a unique enabled match.
- On Windows, PowerShell syntax and UI inspection have been verified. Actual queued message/file submission has not been tested end-to-end.
- Python queue parsing and state behavior have unit tests. The macOS and Linux accessibility and message/file submission flows have not been tested on their native operating systems.

See [LICENSE](./LICENSE) for license terms.
