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
    script = f'display notification "{message}" with title "{title}"'
    subprocess.Popen(["osascript", "-e", script])


def _notify_windows(title: str, message: str, icon_path: str):
    try:
        from plyer import notification
        notification.notify(title=title, message=message, timeout=5)
    except ImportError:
        import subprocess
        ps = (
            f'[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, '
            f'ContentType = WindowsRuntime] | Out-Null; '
            f'$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent(0); '
            f'$text = $xml.GetElementsByTagName("text"); '
            f'$text[0].AppendChild($xml.CreateTextNode("{title}")); '
            f'$text[1].AppendChild($xml.CreateTextNode("{message}")); '
            f'$toast = [Windows.UI.Notifications.ToastNotification]::new($xml); '
            f'[Windows.UI.Notifications.ToastNotifier]::CreateToastNotifier("SignPDF").Show($toast)'
        )
        subprocess.Popen(["powershell", "-Command", ps],
                         creationflags=0x08000000)  # CREATE_NO_WINDOW


def _notify_linux(title: str, message: str, icon_path: str):
    import subprocess
    cmd = ["notify-send", title, message]
    if icon_path:
        cmd.extend(["-i", icon_path])
    subprocess.Popen(cmd)
