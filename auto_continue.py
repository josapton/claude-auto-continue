#!/usr/bin/env python3
"""Auto-continue Claude Desktop on macOS and Linux using native accessibility APIs."""

import argparse
import importlib
import platform
import subprocess
import sys
import time
from pathlib import Path

import queue_engine


MACOS_SCRIPT = r'''
on run
    set output to ""
    tell application "System Events"
        if not (exists process "Claude") then return "NO_WINDOW"
        tell process "Claude"
            set foundNotice to false
            set readyWindows to 0
            repeat with currentWindow in windows
                set windowElements to entire contents of currentWindow
                set hasNotice to false
                set activeLimit to false
                set resumeReady to false
                set continueButtons to {}
                set retryButtons to {}
                set retryButtons to {}
                set retryButtons to {}
                repeat with currentElement in windowElements
                    set elementRole to ""
                    set elementName to ""
                    set elementValue to ""
                    try
                        set elementRole to role of currentElement as text
                    end try
                    try
                        set elementName to name of currentElement as text
                    end try
                    try
                        set elementValue to value of currentElement as text
                    end try

                    ignoring case
                        if (elementName contains "Paused" and elementName contains "usage") or ¬
                            (elementValue contains "Paused" and elementValue contains "usage") or ¬
                            (elementName contains "out of free messages") or ¬
                            (elementValue contains "out of free messages") or ¬
                            (elementName contains "you are out of messages") or ¬
                            (elementValue contains "you are out of messages") then
                            set hasNotice to true
                        end if
                        if (elementName contains "returns at" or elementValue contains "returns at") and ¬
                            (elementName contains "Paused" or elementValue contains "Paused") then
                            set activeLimit to true
                        end if
                        if ((elementName contains "ran out" or elementValue contains "ran out") and ¬
                            (elementName contains "free usage" or elementValue contains "free usage")) or ¬
                            ((elementName contains "pick up" or elementValue contains "pick up") and ¬
                            (elementName contains "Continue" or elementValue contains "Continue")) then
                            set resumeReady to true
                        end if
                    end ignoring
                    ignoring case
                        if (elementName contains "returns at" or elementValue contains "returns at") and ¬
                            (elementName contains "Paused" or elementValue contains "Paused") then
                            set activeLimit to true
                        end if
                        if (elementName contains "ran out" or elementValue contains "ran out") and ¬
                            (elementName contains "free usage" or elementValue contains "free usage") then
                            set resumeReady to true
                        end if
                    end ignoring

                    ignoring case
                        if elementRole is "AXButton" and ¬
                            (elementName is "Continue" or elementName starts with "Continue ") then
                            set end of continueButtons to currentElement
                        end if
                        if (elementName is "Try again" or elementName is "Coba lagi") then
                            set end of retryButtons to currentElement
                        end if
                    end ignoring
                end repeat

                if activeLimit then
                    set foundNotice to true
                else if hasNotice and resumeReady then
                    set foundNotice to true
                    if (count of continueButtons) is 1 then
                        set continueButton to item 1 of continueButtons
                        try
                            if enabled of continueButton then
                                set readyWindows to readyWindows + 1
                            end if
                        end try
                    end if
                else if (count of retryButtons) is 1 then
                    set retryControl to item 1 of retryButtons
                    try
                        if enabled of retryControl then
                            set readyWindows to readyWindows + 1
                        end if
                    end try
                end if
            end repeat

            if readyWindows > 1 then return "NOTICE"
            if readyWindows is 1 then return "READY"
            if foundNotice then return "NOTICE"
            return "NO_NOTICE"
        end tell
    end tell
end run
'''

MACOS_INSPECT_SCRIPT = r'''
on run
    tell application "System Events"
        if not (exists process "Claude") then return "NO_WINDOW"
        tell process "Claude"
            repeat with currentWindow in windows
                repeat with currentElement in entire contents of currentWindow
                    set elementRole to ""
                    set elementName to ""
                    try
                        set elementRole to role of currentElement as text
                        set elementName to name of currentElement as text
                    end try
                    if elementRole is "AXButton" or elementRole is "AXTextArea" or elementRole is "AXTextField" then
                        set safeNames to {"Continue", "Try again", "Send", "Send message", "Add files, connectors, and more", "Add files", "Upload file", "Upload files", "Attach files", "Write a message", "Open", "Cancel"}
                        if safeNames contains elementName then
                            set output to output & elementRole & "|" & elementName & linefeed
                        end if
                    end if
                end repeat
            end repeat
        end tell
    end tell
    return output
end run
'''

MACOS_ACTION_SCRIPT = r'''
on run argv
    set actionName to item 1 of argv
    set queuedMessage to item 2 of argv
    set attachmentCount to (item 3 of argv) as integer
    tell application "System Events"
        if not (exists process "Claude") then return "NO_WINDOW"
        tell process "Claude"
            repeat with currentWindow in windows
                set windowElements to entire contents of currentWindow
                set hasNotice to false
                set activeLimit to false
                set resumeReady to false
                set continueButtons to {}
                set retryButtons to {}
                repeat with currentElement in windowElements
                    set elementName to ""
                    set elementValue to ""
                    try
                        set elementName to name of currentElement as text
                    end try
                    try
                        set elementValue to value of currentElement as text
                    end try
                    ignoring case
                        if (elementName contains "Paused" and elementName contains "usage") or ¬
                            (elementValue contains "Paused" and elementValue contains "usage") or ¬
                            (elementName contains "out of free messages") or ¬
                            (elementValue contains "out of free messages") or ¬
                            (elementName contains "you are out of messages") or ¬
                            (elementValue contains "you are out of messages") then
                            set hasNotice to true
                        end if
                    end ignoring
                    try
                        set retryName to name of currentElement as text
                        ignoring case
                            if role of currentElement is "AXButton" and ¬
                                (retryName is "Continue" or retryName starts with "Continue ") then
                                set end of continueButtons to currentElement
                            end if
                            if (retryName is "Try again" or retryName is "Coba lagi") and ¬
                                (role of currentElement is "AXButton" or role of currentElement is "AXLink") then
                                set end of retryButtons to currentElement
                            else if (retryName is "Try again" or retryName is "Coba lagi") then
                                set end of retryButtons to currentElement
                            end if
                        end ignoring
                    end try
                end repeat

                set resumeControl to missing value
                set resumeEnabled to false
                if activeLimit then
                    return "NOT_READY"
                else if hasNotice and resumeReady and (count of continueButtons) is 1 then
                    set resumeControl to item 1 of continueButtons
                else if not hasNotice and (count of retryButtons) is 1 then
                    set resumeControl to item 1 of retryButtons
                end if

                if resumeControl is not missing value then
                    set continueEnabled to false
                    try
                        set continueEnabled to enabled of resumeControl
                    on error
                        error "Could not verify whether Claude's resume control is enabled."
                    end try
                    if continueEnabled then
                        if actionName is "continue" then
                            click resumeControl
                            return "CLICKED"
                        end if

                        if actionName is "send" then
                                set composerCandidates to {}
                                set attachmentButtons to {}
                                repeat with currentElement in windowElements
                                    set elementRole to ""
                                    set elementName to ""
                                    set elementDescription to ""
                                    try
                                        set elementRole to role of currentElement as text
                                    end try
                                    try
                                        set elementName to name of currentElement as text
                                    end try
                                    try
                                        set elementDescription to description of currentElement as text
                                    end try
                                    if elementRole is "AXButton" and elementName is "Add files, connectors, and more" then
                                        set end of attachmentButtons to currentElement
                                    end if
                                    ignoring case
                                        if (elementRole is "AXTextArea" or elementRole is "AXTextField") and ¬
                                            (elementName contains "message" or elementDescription contains "message") then
                                            set end of composerCandidates to currentElement
                                        end if
                                    end ignoring
                                end repeat

                                if (count of composerCandidates) is not 1 then
                                    error "Could not uniquely identify Claude's message composer."
                                end if
                                set composer to item 1 of composerCandidates
                                try
                                    set existingValue to value of composer as text
                                on error
                                    error "Could not verify that Claude's message composer is empty."
                                end try
                                if existingValue is not "" then
                                    error "Claude's message composer already contains a draft; it was left unchanged."
                                end if

                                repeat with attachmentIndex from 1 to attachmentCount
                                    if (count of attachmentButtons) is not 1 then
                                        error "Could not uniquely identify Claude's attachment button."
                                    end if
                                    click item 1 of attachmentButtons
                                    delay 0.3

                                    set menuItems to {}
                                    set windowElements to entire contents of currentWindow
                                    repeat with menuElement in windowElements
                                        set menuRole to ""
                                        set menuName to ""
                                        try
                                            set menuRole to role of menuElement as text
                                        end try
                                        try
                                            set menuName to name of menuElement as text
                                        end try
                                        if (menuRole is "AXButton" or menuRole is "AXMenuItem") and ¬
                                            (menuName is "Add files" or menuName is "Upload file" or ¬
                                                menuName is "Upload files" or menuName is "Attach files") then
                                            set end of menuItems to menuElement
                                        end if
                                    end repeat
                                    if (count of menuItems) is not 1 then
                                        error "Could not uniquely identify Claude's add-file menu item."
                                    end if
                                    click item 1 of menuItems

                                    set filePanel to missing value
                                    repeat with waitCount from 1 to 40
                                        try
                                            if (count of sheets of currentWindow) is 1 then
                                                set filePanel to sheet 1 of currentWindow
                                                exit repeat
                                            end if
                                        end try
                                        delay 0.25
                                    end repeat
                                    if filePanel is missing value then
                                        error "Could not identify the macOS file picker sheet."
                                    end if

                                    set fileNameFields to {}
                                    set openButtons to {}
                                    set panelElements to entire contents of filePanel
                                    repeat with panelElement in panelElements
                                        set panelRole to ""
                                        set panelName to ""
                                        try
                                            set panelRole to role of panelElement as text
                                        end try
                                        try
                                            set panelName to name of panelElement as text
                                        end try
                                        if panelRole is "AXTextField" and ¬
                                            (panelName is "Name:" or panelName is "File name:") then
                                            set end of fileNameFields to panelElement
                                        end if
                                        if panelRole is "AXButton" and panelName is "Open" then
                                            set end of openButtons to panelElement
                                        end if
                                    end repeat
                                    if (count of fileNameFields) is not 1 or (count of openButtons) is not 1 then
                                        error "Could not identify the macOS file picker controls."
                                    end if
                                    set value of item 1 of fileNameFields to (item (attachmentIndex + 3) of argv)
                                    click item 1 of openButtons
                                    repeat with closeWaitCount from 1 to 40
                                        try
                                            if (count of sheets of currentWindow) is 0 then exit repeat
                                        end try
                                        delay 0.25
                                    end repeat
                                    if (count of sheets of currentWindow) is not 0 then
                                        error "The macOS file picker did not close after selecting a file."
                                    end if
                                end repeat

                                set composerCandidates to {}
                                set windowElements to entire contents of currentWindow
                                repeat with currentElement in windowElements
                                set elementRole to ""
                                set elementName to ""
                                set elementDescription to ""
                                try
                                    set elementRole to role of currentElement as text
                                end try
                                try
                                    set elementName to name of currentElement as text
                                end try
                                try
                                    set elementDescription to description of currentElement as text
                                end try
                                ignoring case
                                    if (elementRole is "AXTextArea" or elementRole is "AXTextField") and ¬
                                        (elementName contains "message" or elementDescription contains "message") then
                                        set end of composerCandidates to currentElement
                                    end if
                                end ignoring
                                end repeat
                                if (count of composerCandidates) is not 1 then
                                error "Could not uniquely identify Claude's message composer after attaching files."
                                end if
                                set composer to item 1 of composerCandidates
                                try
                                set existingValue to value of composer as text
                                on error
                                error "Could not verify the composer after attaching files."
                                end try
                                if existingValue is not "" then
                                error "Claude's message composer changed during attachment; queued text was not inserted."
                                end if
                                set value of composer to queuedMessage
                                if (value of composer as text) is not queuedMessage then
                                error "Claude's composer did not retain the queued message."
                                end if
                                set windowElements to entire contents of currentWindow
                                set sendButtons to {}
                                repeat with sendElement in windowElements
                                    try
                                        if role of sendElement is "AXButton" and ¬
                                            (name of sendElement is "Send message" or name of sendElement is "Send") then
                                            set end of sendButtons to sendElement
                                        end if
                                    end try
                                end repeat
                                if (count of sendButtons) is not 1 then
                                    error "Could not uniquely identify Claude's send button."
                                end if
                                if not (enabled of item 1 of sendButtons) then
                                    error "Claude's send button is disabled; the queued message was not sent."
                                end if
                                click item 1 of sendButtons
                                return "SENT"
                        end if
                    end if
                end if
            end repeat
        end tell
    end tell
    return "NOT_READY"
end run
'''


def has_usage_limit_notice(text):
    value = text.casefold()
    return (
        ("paused" in value and "usage" in value)
        or "out of free messages" in value
        or "you are out of messages" in value
        or "you have reached" in value
        or ("paused" in value and "free usage" in value)
        or ("free usage" in value and "ran out" in value)
        or ("continue" in value and "pick up where" in value)
    )


def is_active_usage_limit_notice(text):
    value = text.casefold()
    return (
        ("returns at" in value and "paused" in value)
        or ("free usage" in value and "returns" in value)
        or ("free usage" in value and "until" in value)
        or ("usage limit" in value and "resets" in value)
    )


def is_resume_usage_notice(text):
    value = text.casefold()
    return (
        ("free usage" in value and "ran out" in value)
        or ("continue" in value and "pick up where" in value)
        or ("paused" in value and "pick up" in value)
    )


def is_try_again_control(text):
    return text.casefold().strip() in {"try again", "coba lagi"}


def is_continue_control(text):
    normalized = text.casefold().strip()
    return (
        normalized == "continue"
        or normalized.startswith("continue ")
        or normalized in {"resume", "continue then"}
    )


def load_queue(path):
    queue = queue_engine.load_queue(path)
    item = queue_engine.first_pending(queue)
    if item is None:
        unresolved = next(
            (candidate for candidate in queue["items"] if candidate["state"] in {"sending", "failed"}),
            None,
        )
        if unresolved is not None:
            return {
                "path": queue["path"],
                "state": unresolved["state"],
                "queue": queue,
                "item": unresolved,
            }
        return None
    return {
        "path": queue["path"],
        "message": item["message"],
        "attachments": item["attachments"],
        "fingerprint": item["fingerprint"],
        "queue": queue,
        "item": item,
    }


def confirm_queue(queue, require_confirmation=False):
    print("\nA queued follow-up will be sent as a new Claude message (Continue will not be clicked):")
    if queue["message"]:
        print("--- Queued message ---")
        print(queue["message"])
        print("----------------------")
    for attachment in queue["attachments"]:
        print(f"Attachment: {attachment}")
    if not require_confirmation:
        print("Queue approved automatically; sending without a terminal prompt.")
        return True
    try:
        confirmation = input("Type SEND to confirm; anything else leaves the queue untouched: ")
    except EOFError:
        return False
    return confirmation == "SEND"


def archive_queue(queue):
    current = queue_engine.load_queue(queue["path"])
    current_item = next(
        (item for item in current["items"] if item["id"] == queue["item"]["id"]),
        None,
    )
    if current_item is None or current_item["fingerprint"] != queue["fingerprint"]:
        raise RuntimeError(
            "The queued message was sent, but the queue manifest changed and was left in place."
        )
    queue_engine.mark_sent(current, current_item)
    queue_engine.archive_sent(current, current_item)
    print("Queued input archived to 'queue/sent/'.")


def run_osascript(script, arguments, timeout=60):
    try:
        result = subprocess.run(
            ["osascript", "-e", script, "--", *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("osascript tidak ditemukan; skrip ini memerlukan macOS.") from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip() or str(exc)
        raise RuntimeError(
            "AppleScript gagal mengakses Claude. Periksa izin Accessibility "
            f"dan Automation untuk aplikasi terminal. Detail: {detail}"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Pemeriksaan atau tindakan antarmuka Claude di macOS melewati batas waktu.") from exc
    return result.stdout.strip()


def scan_macos():
    return run_osascript(MACOS_SCRIPT, [])


def inspect_macos():
    return run_osascript(MACOS_INSPECT_SCRIPT, [])


def perform_macos(action, queue=None):
    message = queue["message"] if queue else ""
    attachments = [str(path) for path in queue["attachments"]] if queue else []
    result = run_osascript(
        MACOS_ACTION_SCRIPT,
        [action, message, str(len(attachments)), *attachments],
        timeout=60 + 15 * len(attachments),
    )
    expected = {"continue": "CLICKED", "send": "SENT"}[action]
    if result != expected:
        if result == "NO_WINDOW":
            raise RuntimeError("Jendela Claude tidak ditemukan saat tindakan akan dilakukan.")
        raise RuntimeError("Claude tidak lagi siap menerima tindakan; tidak ada aksi yang dijalankan.")
    return result


def children_of(accessible, verbose=False):
    try:
        child_count = accessible.childCount
    except Exception as exc:
        if verbose:
            print(f"Verbose: tidak dapat membaca jumlah elemen aksesibilitas: {exc}", file=sys.stderr)
        return

    for index in range(child_count):
        try:
            child = accessible.getChildAtIndex(index)
        except Exception as exc:
            if verbose:
                print(f"Verbose: elemen aksesibilitas berubah saat dipindai: {exc}", file=sys.stderr)
            continue
        if child is not None:
            yield child


def walk_accessible(root, verbose=False, limit=10000):
    pending = [root]
    visited = 0
    while pending and visited < limit:
        element = pending.pop()
        visited += 1
        yield element
        pending.extend(children_of(element, verbose))


def get_linux_accessibility(verbose=False):
    try:
        pyatspi = importlib.import_module("pyatspi")
    except (ImportError, ModuleNotFoundError) as exc:
        raise RuntimeError(
            "Modul pyatspi belum tersedia. Debian/Ubuntu: "
            "sudo apt install python3-pyatspi gir1.2-atspi-2.0"
        ) from exc

    desktop = pyatspi.Registry.getDesktop(0)
    applications = []
    for item in children_of(desktop, verbose):
        try:
            if "claude" in (item.name or "").casefold():
                applications.append(item)
        except Exception as exc:
            if verbose:
                print(f"Verbose: tidak dapat membaca aplikasi desktop: {exc}", file=sys.stderr)

    if not applications:
        return pyatspi, desktop, []

    return pyatspi, desktop, applications


def find_linux_ready(verbose=False):
    pyatspi, desktop, applications = get_linux_accessibility(verbose)
    if not applications:
        return "NO_WINDOW", pyatspi, desktop, None, None, None

    found_notice = False
    ready_candidates = []
    for application in applications:
        for window in children_of(application, verbose):
            elements = list(walk_accessible(window, verbose))

            notice_found = False
            active_limit_found = False
            resume_notice_found = False
            continue_buttons = []
            retry_buttons = []
            for element in elements:
                try:
                    name = element.name or ""
                    role = element.getRoleName()
                    if has_usage_limit_notice(name):
                        notice_found = True
                    if is_active_usage_limit_notice(name):
                        active_limit_found = True
                    if is_resume_usage_notice(name):
                        resume_notice_found = True
                    if role == "push button" and is_continue_control(name):
                        continue_buttons.append(element)
                    if is_try_again_control(name):
                        retry_buttons.append(element)
                except Exception as exc:
                    if verbose:
                        print(f"Verbose: tidak dapat membaca elemen Claude: {exc}", file=sys.stderr)

            if notice_found:
                found_notice = True
                if active_limit_found:
                    continue
                if resume_notice_found and len(continue_buttons) == 1:
                    button = continue_buttons[0]
                    try:
                        enabled = button.getState().contains(pyatspi.STATE_ENABLED)
                        if enabled:
                            ready_candidates.append((window, elements, button))
                    except Exception as exc:
                        if verbose:
                            print(f"Verbose: tidak dapat memeriksa tombol Continue: {exc}", file=sys.stderr)
            elif len(retry_buttons) == 1:
                button = retry_buttons[0]
                try:
                    enabled = button.getState().contains(pyatspi.STATE_ENABLED)
                    if enabled:
                        ready_candidates.append((window, elements, button))
                except Exception as exc:
                    if verbose:
                        print(f"Verbose: tidak dapat memeriksa kontrol Try again: {exc}", file=sys.stderr)

    if len(ready_candidates) == 1:
        window, elements, button = ready_candidates[0]
        return "READY", pyatspi, desktop, window, elements, button
    if len(ready_candidates) > 1:
        print("Ambiguous: multiple Claude Desktop windows have an enabled Continue button.")
        return "NOTICE", pyatspi, desktop, None, None, None

    status = "NOTICE" if found_notice else "NO_NOTICE"
    return status, pyatspi, desktop, None, None, None


def scan_linux(verbose=False):
    status, _, _, _, _, _ = find_linux_ready(verbose)
    return status


def inspect_linux(verbose=False):
    _, _, applications = get_linux_accessibility(verbose)
    allowed = {
        "continue", "send", "send message", "add files, connectors, and more",
        "add files", "upload file", "upload files", "attach files",
        "write a message", "open", "cancel",
    }
    output = []
    for application in applications:
        for window in children_of(application, verbose):
            for element in walk_accessible(window, verbose):
                try:
                    role = element.getRoleName()
                    name = (element.name or "").strip()
                    if name.casefold() in allowed:
                        output.append(f"{role}|{name}")
                except Exception:
                    continue
    return "\n".join(output)


def accessible_action(element, description):
    try:
        action = element.queryAction()
    except Exception as exc:
        raise RuntimeError(f"{description} does not expose an accessibility action: {exc}") from exc
    if action.nActions < 1:
        raise RuntimeError(f"{description} does not expose an accessibility action.")
    if not action.doAction(0):
        raise RuntimeError(f"Could not activate {description}.")


def named_accessible(elements, roles, names, description):
    matches = []
    expected_names = {name.casefold() for name in names}
    for element in elements:
        try:
            if (
                element.getRoleName().casefold() in roles
                and (element.name or "").strip().casefold() in expected_names
            ):
                matches.append(element)
        except Exception:
            continue
    if len(matches) != 1:
        raise RuntimeError(f"Could not uniquely identify {description} (found {len(matches)}).")
    return matches[0]


def editable_text(element, description):
    try:
        return element.queryEditableText()
    except Exception as exc:
        raise RuntimeError(f"{description} is not exposed as editable text: {exc}") from exc


def read_accessible_text(element, description):
    try:
        return element.queryText().getText(0, -1)
    except Exception as exc:
        raise RuntimeError(f"Could not verify the contents of {description}: {exc}") from exc


def find_linux_composer(elements):
    matches = []
    for element in elements:
        try:
            role = element.getRoleName().casefold()
            name = (element.name or "").casefold().replace("…", "").strip(" .")
            if role in {"text", "entry", "text entry"} and (
                name in {"write a message", "message"}
            ):
                matches.append(element)
        except Exception:
            continue
    if len(matches) != 1:
        raise RuntimeError(f"Could not uniquely identify Claude's message composer (found {len(matches)}).")
    return matches[0]


def find_linux_file_dialog(desktop, verbose=False):
    file_choosers = []
    dialogs = []
    for element in walk_accessible(desktop, verbose):
        try:
            role = element.getRoleName().casefold()
            name = (element.name or "").casefold()
            if "open" in name or "file" in name or "select" in name:
                if role == "file chooser":
                    file_choosers.append(element)
                elif role == "dialog":
                    dialogs.append(element)
        except Exception:
            continue
    if len(file_choosers) == 1:
        return file_choosers[0]
    if file_choosers:
        raise RuntimeError(f"Could not uniquely identify the Linux file picker (found {len(file_choosers)}).")
    if len(dialogs) == 1:
        return dialogs[0]
    if dialogs:
        raise RuntimeError(f"Could not uniquely identify the Linux file picker (found {len(dialogs)}).")
    return None


def add_linux_attachment(window, desktop, file_path, verbose=False):
    elements = list(walk_accessible(window, verbose))
    add_button = named_accessible(
        elements,
        {"push button"},
        {"Add files, connectors, and more"},
        "Claude's attachment button",
    )
    accessible_action(add_button, "Claude's attachment button")
    time.sleep(0.3)

    elements = list(walk_accessible(window, verbose))
    menu_item = named_accessible(
        elements,
        {"push button", "menu item"},
        {"Add files", "Upload file", "Upload files", "Attach files"},
        "Claude's add-file menu item",
    )
    accessible_action(menu_item, "Claude's add-file menu item")

    deadline = time.monotonic() + 10
    file_dialog = None
    while time.monotonic() < deadline:
        file_dialog = find_linux_file_dialog(desktop, verbose)
        if file_dialog is not None:
            break
        time.sleep(0.25)
    if file_dialog is None:
        raise RuntimeError("The Linux file picker did not appear.")

    dialog_elements = list(walk_accessible(file_dialog, verbose))
    file_fields = []
    for element in dialog_elements:
        try:
            role = element.getRoleName().casefold()
            name = (element.name or "").casefold().strip(" :")
            if role in {"text", "entry", "text entry"} and name in {
                "name",
                "file name",
                "filename",
                "location",
            }:
                file_fields.append(element)
        except Exception:
            continue
    if len(file_fields) != 1:
        raise RuntimeError(f"Could not uniquely identify the Linux file-name field (found {len(file_fields)}).")

    file_field = editable_text(file_fields[0], "Linux file-name field")
    if not file_field.setTextContents(str(file_path)):
        raise RuntimeError("Could not enter the attachment path in the Linux file picker.")
    open_button = named_accessible(
        dialog_elements,
        {"push button"},
        {"Open", "Select"},
        "Linux file-picker confirmation button",
    )
    accessible_action(open_button, "Linux file-picker confirmation button")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if find_linux_file_dialog(desktop, verbose) is None:
            return
        time.sleep(0.25)
    raise RuntimeError("The Linux file picker did not close after selecting a file.")


def send_linux_queue(window, desktop, elements, pyatspi, queue, verbose=False):
    composer = find_linux_composer(elements)
    composer_text = read_accessible_text(composer, "Claude composer")
    if composer_text.strip():
        raise RuntimeError("Claude's composer already contains a draft; it was left unchanged.")

    for attachment in queue["attachments"]:
        add_linux_attachment(window, desktop, attachment, verbose)

    refreshed_elements = list(walk_accessible(window, verbose))
    composer = find_linux_composer(refreshed_elements)
    if read_accessible_text(composer, "Claude composer").strip():
        raise RuntimeError("Claude's composer changed during attachment; queued text was not inserted.")
    if queue["message"]:
        text_interface = editable_text(composer, "Claude composer")
        if not text_interface.setTextContents(queue["message"]):
            raise RuntimeError("Could not enter the queued message into Claude's composer.")
        if read_accessible_text(composer, "Claude composer") != queue["message"]:
            raise RuntimeError("Claude's composer did not retain the queued message.")

    refreshed_elements = list(walk_accessible(window, verbose))
    send_button = named_accessible(
        refreshed_elements,
        {"push button"},
        {"Send message", "Send"},
        "Claude's send button",
    )
    if not send_button.getState().contains(pyatspi.STATE_ENABLED):
        raise RuntimeError("Claude's send button is disabled; the queue was not sent.")
    accessible_action(send_button, "Claude's send button")


def perform_linux(action, queue=None, verbose=False):
    status, pyatspi, desktop, window, elements, continue_button = find_linux_ready(verbose)
    if status != "READY":
        if status == "NO_WINDOW":
            raise RuntimeError("Jendela Claude tidak ditemukan saat tindakan akan dilakukan.")
        raise RuntimeError("Claude tidak lagi siap menerima tindakan; tidak ada aksi yang dijalankan.")

    if action == "continue":
        accessible_action(continue_button, "Claude's Continue button")
        return "CLICKED"
    if action == "send":
        send_linux_queue(window, desktop, elements, pyatspi, queue, verbose)
        return "SENT"
    raise RuntimeError(f"Unknown Linux action: {action}")


def scan(verbose=False):
    system = platform.system()
    if system == "Darwin":
        return scan_macos()
    if system == "Linux":
        return scan_linux(verbose)
    if system == "Windows":
        raise RuntimeError("Di Windows, gunakan AutoContinue.ps1.")
    raise RuntimeError(f"Sistem operasi tidak didukung: {system}")


def perform(action, queue=None, verbose=False):
    system = platform.system()
    if system == "Darwin":
        return perform_macos(action, queue)
    if system == "Linux":
        return perform_linux(action, queue, verbose)
    raise RuntimeError(f"Tindakan ini tidak didukung di {system}.")


def report(result, waiting_for_notice_to_clear=False, dry_run=False):
    timestamp = time.strftime("%H:%M:%S")
    if result == "NO_WINDOW":
        print("Jendela Claude tidak ditemukan. Buka Claude Desktop, lalu skrip akan mencoba lagi.")
    elif result == "CLICKED":
        print(f"Tombol Continue diklik pada {time.strftime('%Y-%m-%d %H:%M:%S')}.")
    elif result == "READY":
        if dry_run:
            print("Tombol Continue aktif; mode pratinjau tidak melakukan tindakan.")
        elif waiting_for_notice_to_clear:
            print("Tindakan sebelumnya sudah diproses; menunggu pemberitahuan batas hilang.")
        else:
            print("Tombol Continue aktif. Memeriksa antrean pesan/file.")
    elif result == "NOTICE" and waiting_for_notice_to_clear:
        print("Pemberitahuan yang sama masih terlihat; menunggu sebelum mengaktifkan klik lagi.")
    elif result == "NOTICE":
        print(f"Pemberitahuan batas ditemukan, tetapi tidak ada satu tombol Continue aktif yang cocok. ({timestamp})")
    else:
        print(f"Tidak ada pemberitahuan batas penggunaan. ({timestamp})")


def write_log(path, message):
    if path is None:
        return
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")


def notify(message):
    system = platform.system()
    try:
        if system == "Darwin":
            subprocess.run(
                ["osascript", "-e", f'display notification "{message}" with title "Claude Auto Continue"'],
                check=False,
                timeout=5,
            )
        elif system == "Linux":
            subprocess.run(["notify-send", "Claude Auto Continue", message], check=False, timeout=5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass


def main():
    parser = argparse.ArgumentParser(
        description="Pantau Claude Desktop dan Continue otomatis atau kirim pesan antrean setelah batas direset."
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=30,
        help="Jarak pemeriksaan dalam detik (default: 30).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Lakukan satu pemeriksaan lalu keluar.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Laporkan tombol aktif tanpa mengeklik atau mengirim pesan antrean.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Tampilkan detail masalah saat membaca pohon aksesibilitas.",
    )
    parser.add_argument(
        "--queue-file",
        type=Path,
        default=Path(__file__).resolve().parent / "queue" / "pending.json",
        help="Path manifest JSON antrean (default: queue/pending.json).",
    )
    parser.add_argument(
        "--require-queue-confirmation",
        action="store_true",
        help="Minta mengetik SEND sebelum mengirim antrean.",
    )
    parser.add_argument("--status", action="store_true", help="Tampilkan status antrean lalu keluar.")
    parser.add_argument(
        "--recover-queue",
        action="store_true",
        help="Pindahkan item sending/failed kembali ke pending setelah memastikan tidak ada duplikasi.",
    )
    parser.add_argument("--log-file", type=Path, help="Tulis log lokal ke path ini.")
    parser.add_argument("--notify", action="store_true", help="Tampilkan notifikasi desktop saat antrean dikirim/gagal.")
    parser.add_argument("--inspect", action="store_true", help="Tampilkan metadata kontrol aman tanpa mengirim.")
    args = parser.parse_args()
    if not 1 <= args.interval <= 3600:
        parser.error("--interval harus antara 1 dan 3600 detik.")

    waiting_for_notice_to_clear = False
    declined_queue_fingerprint = None
    if args.inspect:
        system = platform.system()
        if system == "Darwin":
            print(inspect_macos())
        elif system == "Linux":
            print(inspect_linux(args.verbose))
        else:
            parser.error("--inspect tidak didukung di Windows.")
        return 0
    if args.status:
        queue = queue_engine.load_queue(args.queue_file)
        print(queue_engine.status(queue))
        return 0
    if args.recover_queue:
        queue = queue_engine.load_queue(args.queue_file)
        recovered = queue_engine.recover_unresolved(queue)
        print(
            f"Pemulihan antrean: {recovered} item dipindahkan ke pending. "
            "Lanjutkan hanya setelah memastikan pesan belum dikirim."
        )
        return 0
    try:
        while True:
            result = scan(verbose=args.verbose)
            report(result, waiting_for_notice_to_clear, args.dry_run)

            if result == "NO_NOTICE":
                if waiting_for_notice_to_clear:
                    print("Pemberitahuan hilang. Skrip siap menangani jeda berikutnya.")
                waiting_for_notice_to_clear = False
                declined_queue_fingerprint = None
            elif result == "READY" and not args.dry_run and not waiting_for_notice_to_clear:
                queue = load_queue(args.queue_file)
                if queue is None:
                    action = "continue"
                    action_queue = None
                elif queue.get("state") in {"sending", "failed"}:
                    print(
                        f"Antrean berstatus {queue['state']} dan tidak akan dikirim ulang "
                        "hingga status diperiksa atau dipulihkan."
                    )
                    action = None
                    action_queue = None
                elif queue["fingerprint"] == declined_queue_fingerprint:
                    print("Antrean yang sama belum dikonfirmasi; menunggu perubahan antrean atau pemberitahuan hilang.")
                    action = None
                    action_queue = None
                elif confirm_queue(queue, args.require_queue_confirmation):
                    current_queue = load_queue(args.queue_file)
                    if current_queue is None or current_queue["fingerprint"] != queue["fingerprint"]:
                        print("Antrean berubah selama konfirmasi; tidak ada yang dikirim. Skrip akan memeriksanya lagi.")
                        action = None
                        action_queue = None
                    else:
                        action = "send"
                        action_queue = current_queue
                else:
                    declined_queue_fingerprint = queue["fingerprint"]
                    print("Antrean dibiarkan tanpa perubahan; Continue tidak diklik.")
                    action = None
                    action_queue = None

                if action:
                    if action == "send" and action_queue.get("queue") is not None:
                        queue_engine.mark_sending(
                            action_queue["queue"],
                            action_queue["item"],
                        )
                    try:
                        result = perform(action, action_queue, args.verbose)
                    except RuntimeError as exc:
                        if action == "send" and action_queue.get("queue") is not None:
                            queue_engine.mark_failed(
                                action_queue["queue"],
                                action_queue["item"],
                                exc,
                            )
                        raise
                    if action == "continue":
                        print(f"Tombol Continue diklik pada {time.strftime('%Y-%m-%d %H:%M:%S')}.")
                    else:
                        archive_queue(action_queue)
                        print("Pesan antrean dikirim sebagai pesan baru; Continue tidak diklik.")
                        write_log(args.log_file, "QUEUE_SENT")
                        if args.notify:
                            notify("Queued follow-up sent")
                    waiting_for_notice_to_clear = True
                    declined_queue_fingerprint = None
            elif result == "READY" and waiting_for_notice_to_clear:
                print("Menahan tindakan berulang sampai pemberitahuan batas hilang.")

            if args.once:
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nPemantauan dihentikan.")
        return 0
    except RuntimeError as exc:
        print(f"Kesalahan: {exc}", file=sys.stderr)
        write_log(args.log_file, f"ERROR {exc}")
        if args.notify:
            notify("Queue delivery failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
