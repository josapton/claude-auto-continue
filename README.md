# Claude Auto Continue

A local utility that monitors Claude Desktop and attempts to click **Continue** when a usage-limit notice is visible and the button is enabled. Monitoring continues after a click, but repeat clicks are suppressed until the notice disappears.

The scripts interact only with the desktop UI: they do not use the Claude API, send new messages, or bypass usage limits. Claude still determines when usage becomes available again. After **Continue** is clicked, Claude may resume work in the conversation, so use this only for conversations you want to continue.

## Platform support

| Platform | Script | Accessibility method |
| --- | --- | --- |
| Windows | `AutoContinue.ps1` | Windows UI Automation |
| macOS | `auto_continue.py` | AppleScript / System Events |
| Linux | `auto_continue.py` | AT-SPI |

`auto_continue.py` does **not currently support Windows**. Claude Desktop's accessibility elements may differ across app versions and desktop environments. If the notice or button is not exposed through accessibility, the script cannot find the matching control.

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

The script checks every 30 seconds. Stop it with `Ctrl+C`. Set a different interval, such as 60 seconds, with `-CheckIntervalSeconds 60`. Run a single check with `-Once`; use `-Once -WhatIf` to check without clicking.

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
```

- `--once`: perform one check and exit.
- `--dry-run`: report a matching enabled button without clicking it.
- `--interval 60`: check every 60 seconds (valid range: 1–3600).
- `--verbose`: show details about issues while reading the accessibility tree.

## Limitations and test status

- Claude Desktop must remain open. A locked session, sleeping computer, or UI changes may prevent the script from checking or clicking.
- The script only clicks a matching, enabled **Continue** button. If the button is disabled or multiple candidates are found, it will not click.
- On Windows, PowerShell syntax and a safe check have been run; an actual click has not been verified.
- The Python syntax has been checked, and the Linux flow was tested with a simulated AT-SPI interface on Windows. The macOS and Linux backends have not been tested on their native operating systems.

See [LICENSE](./LICENSE) for license terms.
