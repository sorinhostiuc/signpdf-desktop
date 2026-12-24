"""Cross-platform desktop notifications for SignPDF."""
import platform
import logging

log = logging.getLogger(__name__)


def notify(title: str, message: str, icon_path: str = ""):
    """Send a desktop notification. Best-effort, never raises."""
    try:
        system = platform.system()
        if system == "Darwin":
            _notify_macos(title, message)
        elif system == "Windows":
            _notify_windows(title, message, icon_path)
        else:
            _notify_linux(title, message, icon_path)
    except Exception as e:
        log.debug(f"Notification failed: {e}")


def _notify_macos(title: str, message: str):
    import subprocess
    subprocess.Popen([
        "osascript", "-e", "on run argv",
        "-e", "display notification (item 1 of argv) with title (item 2 of argv)",
        "-e", "end run", message, title])


def _notify_windows(title: str, message: str, icon_path: str):
    # Without an installed notification package the caller uses the tray icon.
    try:
        from plyer import notification
    except ImportError:
        return
    notification.notify(title=title, message=message, timeout=5)


def _notify_linux(title: str, message: str, icon_path: str):
    import subprocess
    cmd = ["notify-send", title, message]
    if icon_path:
        cmd.extend(["-i", icon_path])
    subprocess.Popen(cmd)
