"""Helpers for editing lists of text/name variants."""
from __future__ import annotations

from typing import Iterable, List
import re


def _read_quoted_fragment(value: str, quote: str) -> tuple[str, bool]:
    """Read text until an unescaped closing quote."""
    out: List[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt in (quote, "\\"):
                out.append(nxt)
            else:
                out.append(nxt)
            i += 2
            continue
        if ch == quote:
            return "".join(out), True
        out.append(ch)
        i += 1
    return "".join(out), False


def parse_text_variants(text: str) -> List[str]:
    """Parse a QTextEdit-style variant list.

    Unquoted text keeps the legacy behavior: one non-empty line is one
    variant. Quoted values may span multiple lines, so users can enter a
    multi-line PDF text block as one search string:

        "First line
        Second line"
    """
    if not text:
        return []

    variants: List[str] = []
    quote: str | None = None
    quoted_parts: List[str] = []

    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if quote is None:
            if not line:
                continue
            if line[0] in ("'", '"'):
                quote = line[0]
                fragment, closed = _read_quoted_fragment(line[1:], quote)
                if closed:
                    value = fragment.strip()
                    if value:
                        variants.append(value)
                    quote = None
                else:
                    quoted_parts = [fragment.rstrip()]
                continue
            variants.append(line)
            continue

        fragment, closed = _read_quoted_fragment(line, quote)
        quoted_parts.append(fragment.rstrip())
        if closed:
            value = "\n".join(part.strip() for part in quoted_parts).strip()
            if value:
                variants.append(value)
            quote = None
            quoted_parts = []

    if quote is not None:
        value = "\n".join(part.strip() for part in quoted_parts).strip()
        if value:
            variants.append(value)

    return variants


def format_text_variants(variants: Iterable[str]) -> str:
    """Format variants for a text editor, quoting multi-line entries."""
    lines: List[str] = []
    for variant in variants or []:
        value = str(variant or "").strip()
        if not value:
            continue
        if "\n" in value or "\r" in value:
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'"{escaped}"')
        else:
            lines.append(value)
    return "\n".join(lines)


def preview_text_variant(value: str, max_chars: int = 80) -> str:
    """Single-line display form for list summaries."""
    text = re.sub(r"\s+", " ", value or "").strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."
