#!/usr/bin/env python3
"""Auto-continue Claude Desktop on macOS and Linux using native accessibility APIs."""

import argparse
import platform
import subprocess
import sys
import time


MACOS_SCRIPT = r'''
on run argv
    set allowClick to (item 1 of argv is "true")
    set dryRun to (item 2 of argv is "true")
    tell application "System Events"
        if not (exists process "Claude") then return "NO_WINDOW"
        tell process "Claude"
            set foundNotice to false
            repeat with currentWindow in windows
                set windowElements to entire contents of currentWindow
                set hasNotice to false
                set continueButtons to {}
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
                            (elementValue contains "out of free messages") then
                            set hasNotice to true
                        end if
                    end ignoring

                    if elementRole is "AXButton" and elementName is "Continue" then
                        set end of continueButtons to currentElement
                    end if
                end repeat

                if hasNotice then
                    set foundNotice to true
                    if (count of continueButtons) is 1 then
                        set continueButton to item 1 of continueButtons
                        try
                            if enabled of continueButton then
                                if dryRun then return "READY"
                                if allowClick then
                                    click continueButton
                                    return "CLICKED"
                                end if
                            end if
                        end try
                    end if
                end if
            end repeat

            if foundNotice then return "NOTICE"
            return "NO_NOTICE"
        end tell
    end tell
end run
'''


def has_usage_limit_notice(text):
    value = text.casefold()
    return (
        ("paused" in value and "usage" in value)
        or "out of free messages" in value
    )


def scan_macos(allow_click, dry_run):
    try:
        result = subprocess.run(
            [
                "osascript",
                "-e",
                MACOS_SCRIPT,
                "--",
                str(allow_click).lower(),
                str(dry_run).lower(),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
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
        raise RuntimeError("Pemeriksaan antarmuka Claude di macOS melewati batas waktu.") from exc

    return result.stdout.strip()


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


def scan_linux(allow_click, dry_run, verbose=False):
    try:
        import pyatspi
    except ImportError as exc:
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
        return "NO_WINDOW"

    found_notice = False
    for application in applications:
        for window in children_of(application, verbose):
            elements = [window]
            index = 0
            while index < len(elements) and index < 10000:
                elements.extend(children_of(elements[index], verbose))
                index += 1

            notice_found = False
            continue_buttons = []
            for element in elements:
                try:
                    name = element.name or ""
                    role = element.getRoleName()
                    if has_usage_limit_notice(name):
                        notice_found = True
                    if role == "push button" and name == "Continue":
                        continue_buttons.append(element)
                except Exception as exc:
                    if verbose:
                        print(f"Verbose: tidak dapat membaca elemen Claude: {exc}", file=sys.stderr)

            if notice_found:
                found_notice = True
                if len(continue_buttons) == 1:
                    button = continue_buttons[0]
                    try:
                        enabled = button.getState().contains(pyatspi.STATE_ENABLED)
                        if enabled:
                            if dry_run:
                                return "READY"
                            if not allow_click:
                                continue
                            action = button.queryAction()
                            if action.nActions < 1:
                                if verbose:
                                    print("Verbose: tombol Continue tidak menyediakan aksi aksesibilitas.", file=sys.stderr)
                                continue
                            action.doAction(0)
                            return "CLICKED"
                    except Exception as exc:
                        if verbose:
                            print(f"Verbose: tidak dapat mengaktifkan tombol Continue: {exc}", file=sys.stderr)

    return "NOTICE" if found_notice else "NO_NOTICE"


def scan(allow_click, dry_run, verbose=False):
    system = platform.system()
    if system == "Darwin":
        return scan_macos(allow_click, dry_run)
    if system == "Linux":
        return scan_linux(allow_click, dry_run, verbose)
    if system == "Windows":
        raise RuntimeError("Di Windows, gunakan AutoContinue.ps1.")
    raise RuntimeError(f"Sistem operasi tidak didukung: {system}")


def report(result, waiting_for_notice_to_clear=False):
    timestamp = time.strftime("%H:%M:%S")
    if result == "NO_WINDOW":
        print("Jendela Claude tidak ditemukan. Buka Claude Desktop, lalu skrip akan mencoba lagi.")
    elif result == "CLICKED":
        print(f"Tombol Continue diklik pada {time.strftime('%Y-%m-%d %H:%M:%S')}.")
    elif result == "READY":
        print("Tombol Continue aktif dan cocok; mode pratinjau tidak melakukan klik.")
    elif result == "NOTICE" and waiting_for_notice_to_clear:
        print("Pemberitahuan yang sama masih terlihat; menunggu sebelum mengaktifkan klik lagi.")
    elif result == "NOTICE":
        print(f"Pemberitahuan batas ditemukan, tetapi tidak ada satu tombol Continue aktif yang cocok. ({timestamp})")
    else:
        print(f"Tidak ada pemberitahuan batas penggunaan. ({timestamp})")


def main():
    parser = argparse.ArgumentParser(
        description="Pantau Claude Desktop dan klik Continue ketika batas penggunaan berakhir."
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
        help="Laporkan tombol yang siap diklik tanpa mengekliknya.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Tampilkan detail masalah saat membaca pohon aksesibilitas.",
    )
    args = parser.parse_args()
    if not 1 <= args.interval <= 3600:
        parser.error("--interval harus antara 1 dan 3600 detik.")

    waiting_for_notice_to_clear = False
    try:
        while True:
            result = scan(
                allow_click=not waiting_for_notice_to_clear,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
            report(result, waiting_for_notice_to_clear)

            if args.once:
                return 0
            if result == "CLICKED":
                waiting_for_notice_to_clear = True
                print("Pemantauan berlanjut; klik ulang ditahan sampai pemberitahuan hilang.")
            elif waiting_for_notice_to_clear and result == "NO_NOTICE":
                waiting_for_notice_to_clear = False
                print("Pemberitahuan hilang. Skrip siap menangani jeda berikutnya.")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nPemantauan dihentikan.")
        return 0
    except RuntimeError as exc:
        print(f"Kesalahan: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
