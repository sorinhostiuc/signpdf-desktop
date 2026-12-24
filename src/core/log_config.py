"""
SignPDF — Structured Logging Configuration
Configures console + optional file logging with Romanian-friendly format.
Call setup_logging() once at application startup.
"""
from __future__ import annotations
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional


# ── Constants ────────────────────────────────────────────────────────────────

LOG_DIR = Path.home() / ".signpdf" / "logs"
DEFAULT_LOG_FILE = "signpdf.log"
MAX_LOG_SIZE = 5 * 1024 * 1024   # 5 MB
BACKUP_COUNT = 3

# Format patterns
CONSOLE_FORMAT = "%(levelname)-7s | %(name)-28s | %(message)s"
CONSOLE_FORMAT_SIMPLE = "%(levelname)-7s | %(message)s"
FILE_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-28s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


# ── Custom formatter with level-based coloring (for terminals) ───────────────

class ColoredFormatter(logging.Formatter):
    """Console formatter with ANSI colors for log levels."""

    COLORS = {
        logging.DEBUG:    "\033[36m",    # cyan
        logging.INFO:     "\033[32m",    # green
        logging.WARNING:  "\033[33m",    # yellow
        logging.ERROR:    "\033[31m",    # red
        logging.CRITICAL: "\033[1;31m",  # bold red
    }
    RESET = "\033[0m"

    def __init__(self, fmt: str, datefmt: Optional[str] = None, use_colors: bool = True):
        super().__init__(fmt, datefmt)
        self.use_colors = use_colors and _supports_color()

    def format(self, record: logging.LogRecord) -> str:
        if self.use_colors:
            color = self.COLORS.get(record.levelno, "")
            record.levelname = f"{color}{record.levelname}{self.RESET}"
        return super().format(record)


def _supports_color() -> bool:
    """Check if the terminal supports ANSI colors."""
    if os.environ.get("NO_COLOR"):
        return False
    if sys.platform == "win32":
        return os.environ.get("TERM") == "xterm" or os.environ.get("WT_SESSION")
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


# ── Setup function ───────────────────────────────────────────────────────────

def setup_logging(
    console_level: str = "INFO",
    file_level: str = "DEBUG",
    log_to_file: bool = True,
    log_file: Optional[str] = None,
    simple_console: bool = False,
) -> logging.Logger:
    """
    Configure the SignPDF logging system.

    Args:
        console_level: Minimum level for console output (DEBUG/INFO/WARNING/ERROR).
        file_level: Minimum level for file output.
        log_to_file: Whether to write logs to a file.
        log_file: Custom log file path. If None, uses ~/.signpdf/logs/signpdf.log.
        simple_console: If True, use shorter console format (no module name).

    Returns:
        The root 'signpdf' logger.
    """
    # Get or create the signpdf root logger
    root_logger = logging.getLogger("signpdf")
    root_logger.setLevel(logging.DEBUG)  # capture all; handlers filter

    # Remove existing handlers to allow re-configuration
    root_logger.handlers.clear()

    # ── Console handler ──
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(getattr(logging, console_level.upper(), logging.INFO))
    fmt_str = CONSOLE_FORMAT_SIMPLE if simple_console else CONSOLE_FORMAT
    console.setFormatter(ColoredFormatter(fmt_str))
    root_logger.addHandler(console)

    # ── File handler ──
    if log_to_file:
        try:
            if log_file:
                log_path = Path(log_file)
            else:
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                log_path = LOG_DIR / DEFAULT_LOG_FILE

            # Use RotatingFileHandler for size management
            from logging.handlers import RotatingFileHandler
            file_handler = RotatingFileHandler(
                str(log_path),
                maxBytes=MAX_LOG_SIZE,
                backupCount=BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setLevel(getattr(logging, file_level.upper(), logging.DEBUG))
            file_handler.setFormatter(logging.Formatter(FILE_FORMAT, datefmt=DATE_FORMAT))
            root_logger.addHandler(file_handler)

            root_logger.debug(f"Log file: {log_path}")
        except Exception as e:
            root_logger.warning(f"Could not configure file logging: {e}")

    # ── Also capture warnings ──
    logging.captureWarnings(True)
    warnings_logger = logging.getLogger("py.warnings")
    warnings_logger.handlers = root_logger.handlers

    # ── Configure sub-loggers ──
    # Map src.core.* → signpdf.core.* for cleaner names
    _configure_module_loggers()

    root_logger.info("SignPDF logging initialized")
    return root_logger


def _configure_module_loggers():
    """Set up named loggers for each SignPDF module."""
    modules = [
        "src.core.config",
        "src.core.signer",
        "src.core.name_finder",
        "src.core.validation",
        "src.core.pkcs11_manager",
        "src.core.stamp.model",
        "src.core.stamp.renderer",
        "src.core.stamp.variables",
        "src.gui.main_window",
        "src.gui.designer.stamp_designer",
        "src.gui.designer.preview_canvas",
    ]

    # Bridge: make existing module loggers propagate to signpdf root
    signpdf_logger = logging.getLogger("signpdf")
    for mod in modules:
        mod_logger = logging.getLogger(mod)
        # Only set parent if not already configured
        if not mod_logger.handlers:
            mod_logger.parent = signpdf_logger
            mod_logger.propagate = True


# ── Get a module logger (convenience) ────────────────────────────────────────

def get_logger(name: str) -> logging.Logger:
    """
    Get a logger for a SignPDF module.

    Usage:
        from src.core.log_config import get_logger
        log = get_logger(__name__)
    """
    return logging.getLogger(name)


# ── Log session info ─────────────────────────────────────────────────────────

def log_session_info(logger: Optional[logging.Logger] = None):
    """Log system/environment info at session start."""
    import platform

    log = logger or logging.getLogger("signpdf")

    log.info("=" * 60)
    log.info(f"SignPDF session started: {datetime.now().isoformat()}")
    log.info(f"Platform: {platform.system()} {platform.release()} ({platform.machine()})")
    log.info(f"Python: {platform.python_version()}")

    try:
        import fitz
        log.info(f"PyMuPDF: {fitz.version[0]}")
    except ImportError:
        log.warning("PyMuPDF not available")

    try:
        import PySide6
        log.info(f"PySide6: {PySide6.__version__}")
    except ImportError:
        log.debug("PySide6 not available (headless mode)")

    try:
        from pyhanko.version import __version__ as pyhanko_ver
        log.info(f"pyHanko: {pyhanko_ver}")
    except Exception:
        try:
            import pyhanko.sign  # noqa: F401
            log.info("pyHanko: available (version unknown)")
        except ImportError:
            log.debug("pyHanko not available")

    log.info("=" * 60)
