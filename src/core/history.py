"""
SignPDF — Signing History (SQLite)
Persistent log of all signing operations.
"""
from __future__ import annotations

import csv
import hashlib
import logging
import sqlite3
from datetime import datetime, timedelta
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Tuple

log = logging.getLogger(__name__)


def _csv_safe(value: Any) -> Any:
    """Neutralise CSV formula injection.

    Source/output file names and certificate CNs are attacker-influenceable
    (you sign whatever PDF a third party sends). A cell beginning with
    ``= + - @`` or a tab/CR is interpreted as a formula when the CSV is opened
    in Excel/LibreOffice (e.g. a file named ``=cmd|'/c calc'!A1.pdf``). Prefix
    such values with an apostrophe so the spreadsheet renders them as text.
    """
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    source_file TEXT,
    output_file TEXT,
    template_name TEXT,
    signer_cn TEXT,
    status TEXT,
    error_msg TEXT,
    sha256 TEXT,
    verify_ok INTEGER
)
"""

CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_history_timestamp ON history(timestamp DESC)
"""


@dataclass
class HistoryEntry:
    id: int = 0
    timestamp: str = ""
    source_file: str = ""
    output_file: str = ""
    template_name: str = ""
    signer_cn: str = ""
    status: str = ""        # 'success' | 'error' | 'skipped'
    error_msg: str = ""
    sha256: str = ""
    verify_ok: Optional[int] = None


class HistoryDB:
    """SQLite-backed signing history."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def open(self) -> None:
        """Open the database and create tables if needed."""
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self._db_path), timeout=5)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(CREATE_TABLE_SQL)
            self._conn.execute(CREATE_INDEX_SQL)
            self._conn.commit()
            log.info(f"History DB opened: {self._db_path}")
        except Exception as e:
            log.error(f"Failed to open history DB: {e}")

    def close(self) -> None:
        """Close the database."""
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def add_entry(self, entry: HistoryEntry) -> None:
        """Add a new history entry."""
        if not self._conn:
            return
        try:
            self._conn.execute(
                """INSERT INTO history
                   (timestamp, source_file, output_file, template_name,
                    signer_cn, status, error_msg, sha256, verify_ok)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry.timestamp or datetime.now().isoformat(),
                    entry.source_file,
                    entry.output_file,
                    entry.template_name,
                    entry.signer_cn,
                    entry.status,
                    entry.error_msg,
                    entry.sha256,
                    entry.verify_ok,
                ),
            )
            self._conn.commit()
        except Exception as e:
            log.warning(f"Failed to add history entry: {e}")

    def query(
        self,
        days: Optional[int] = None,
        search: str = "",
        limit: int = 200,
    ) -> List[HistoryEntry]:
        """Query history entries with optional filters."""
        if not self._conn:
            return []
        try:
            conditions = []
            params = []

            if days is not None:
                cutoff = (datetime.now() - timedelta(days=days)).isoformat()
                conditions.append("timestamp >= ?")
                params.append(cutoff)

            if search:
                conditions.append(
                    "(source_file LIKE ? OR output_file LIKE ? OR template_name LIKE ? OR signer_cn LIKE ?)"
                )
                like = f"%{search}%"
                params.extend([like, like, like, like])

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            sql = f"SELECT * FROM history {where} ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)

            cursor = self._conn.execute(sql, params)
            entries = []
            for row in cursor:
                entries.append(HistoryEntry(
                    id=row[0],
                    timestamp=row[1] or "",
                    source_file=row[2] or "",
                    output_file=row[3] or "",
                    template_name=row[4] or "",
                    signer_cn=row[5] or "",
                    status=row[6] or "",
                    error_msg=row[7] or "",
                    sha256=row[8] or "",
                    verify_ok=row[9],
                ))
            return entries
        except Exception as e:
            log.warning(f"Failed to query history: {e}")
            return []

    def export_csv(self, csv_path: str) -> bool:
        """Export all history to CSV. Returns True on success."""
        if not self._conn:
            return False
        try:
            cursor = self._conn.execute("SELECT * FROM history ORDER BY timestamp DESC")
            with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "ID", "Timestamp", "Source File", "Output File",
                    "Template", "Signer CN", "Status", "Error",
                    "SHA256", "Verify OK",
                ])
                for row in cursor:
                    writer.writerow([_csv_safe(c) for c in row])
            log.info(f"History exported to {csv_path}")
            return True
        except Exception as e:
            log.error(f"Failed to export history: {e}")
            return False


def compute_file_sha256(file_path: str) -> str:
    """Compute a short SHA-256 fingerprint of the whole file."""
    try:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block)
        return h.hexdigest()[:16]  # short hash for display
    except Exception:
        return ""
