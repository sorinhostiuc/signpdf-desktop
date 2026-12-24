"""
SignPDF — Name Finder
Searches for name variants in PDF pages to determine stamp placement.
Supports case-insensitive search, placement on all four sides,
and OCR fallback for scanned (image-only) PDFs.
"""
from __future__ import annotations
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Optional, List, Tuple
import logging
import os
import re
import unicodedata

import fitz  # PyMuPDF

log = logging.getLogger(__name__)

# Minimum characters of embedded text for a page to be considered "has text".
# Pages with fewer characters are treated as scanned/image pages.
_MIN_TEXT_CHARS = 20


# ── Name Finder Cache ────────────────────────────────────────────────────────

def _file_version(pdf_path: str) -> tuple:
    """Changes when another file is saved at the same path."""
    try:
        st = os.stat(pdf_path)
        return (st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):
        return ()


class NameFinderCache:
    """Cache for name search results to avoid re-searching the same pages.

    Uses an OrderedDict to maintain insertion order for FIFO eviction
    when the cache reaches max_size.
    """

    def __init__(self, max_size: int = 500):
        self._cache: OrderedDict[tuple, Any] = OrderedDict()
        self._max_size = max_size
        self._hits = 0
        self._misses = 0

    def _make_key(self, pdf_path: str, page_num: int, name_variants) -> tuple:
        return (pdf_path, page_num, tuple(sorted(name_variants)), _file_version(pdf_path))

    def get(self, pdf_path: str, page_num: int, name_variants) -> Optional[tuple]:
        """Look up a cached result. Returns None on cache miss."""
        key = self._make_key(pdf_path, page_num, name_variants)
        result = self._cache.get(key)
        if result is not None:
            self._hits += 1
            log.debug("Name cache HIT for page %d of %s", page_num, pdf_path)
        else:
            self._misses += 1
        return result

    def put(self, pdf_path: str, page_num: int, name_variants, result):
        """Store a result in the cache, evicting the oldest entry if full."""
        key = self._make_key(pdf_path, page_num, name_variants)
        if len(self._cache) >= self._max_size:
            # Remove oldest entry (FIFO via OrderedDict)
            oldest_key, _ = self._cache.popitem(last=False)
            log.debug("Name cache evicted oldest entry: %s", oldest_key)
        self._cache[key] = result

    def clear(self):
        """Clear the entire cache."""
        count = len(self._cache)
        self._cache.clear()
        self._hits = 0
        self._misses = 0
        log.debug("Name cache cleared (%d entries removed)", count)

    def invalidate_pdf(self, pdf_path: str):
        """Remove all cached entries for a specific PDF."""
        keys_to_remove = [k for k in self._cache if k[0] == pdf_path]
        for k in keys_to_remove:
            del self._cache[k]
        if keys_to_remove:
            log.debug(
                "Name cache invalidated %d entries for %s",
                len(keys_to_remove), pdf_path,
            )

    @property
    def size(self) -> int:
        return len(self._cache)

    @property
    def stats(self) -> Dict[str, int]:
        return {
            "size": len(self._cache),
            "max_size": self._max_size,
            "hits": self._hits,
            "misses": self._misses,
        }


# Module-level cache instance
_name_cache = NameFinderCache()


def clear_name_cache() -> None:
    """Clear the module-level name finder cache."""
    _name_cache.clear()
    _clear_page_scoring_cache()


def invalidate_pdf_cache(pdf_path: str) -> None:
    """Remove all cached name-finder entries for a specific PDF file."""
    _name_cache.invalidate_pdf(pdf_path)
    # Also drop scoring data for this PDF (doc may have been reopened / edited)
    to_drop = [k for k in _PAGE_SCORING_CACHE if k[0] == pdf_path]
    for k in to_drop:
        _PAGE_SCORING_CACHE.pop(k, None)


def get_name_cache_stats() -> Dict[str, int]:
    """Return cache hit/miss statistics."""
    return _name_cache.stats


@dataclass
class NameLocation:
    """Result of a name search in PDF."""
    page_num: int
    x0: float          # left edge of found text
    y0: float          # top edge
    x1: float          # right edge
    y1: float          # bottom edge
    variant_found: str  # which variant matched


def find_name_in_pdf(
    pdf_path: str,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> Optional[NameLocation]:
    """
    Search for name variants in a PDF file (all pages).
    Returns the first match found (page order, then variant order).
    Falls back to OCR for scanned pages (if Tesseract is available).
    """
    doc = fitz.open(pdf_path)
    try:
        for page_num in range(len(doc)):
            loc = _search_page(doc[page_num], page_num, name_variants, search_uppercase)
            if loc is not None:
                return loc
    finally:
        doc.close()
    return None


def find_name_on_page(
    pdf_path: str,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> Optional[NameLocation]:
    """
    Search for name variants on a specific PDF page.
    Returns the first match found (variant order).
    Falls back to OCR for scanned pages.
    """
    doc = fitz.open(pdf_path)
    try:
        if page_num < 0 or page_num >= len(doc):
            return None
        return _search_page(doc[page_num], page_num, name_variants, search_uppercase)
    finally:
        doc.close()


def find_pages_with_name(
    pdf_path: str,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> List[int]:
    """
    Return 0-based page indices where any name variant is found.
    Opens the PDF once and checks all pages (efficient batch version).
    """
    doc = fitz.open(pdf_path)
    try:
        found: List[int] = []
        for page_num in range(len(doc)):
            loc = _search_page(doc[page_num], page_num, name_variants, search_uppercase)
            if loc is not None:
                found.append(page_num)
        return found
    finally:
        doc.close()


def with_romanian_diacritic_alternates(term: str) -> List[str]:
    """The same term with comma-below and with cedilla letters.

    Both encodings of s and t are common in Romanian PDF files and look alike.
    """
    comma = term.translate(str.maketrans("şŞţŢ", "șȘțȚ"))
    return list(dict.fromkeys([term, comma, comma.translate(str.maketrans("șȘțȚ", "şŞţŢ"))]))


def visual_rect(page: fitz.Page, rect) -> fitz.Rect:
    """Convert text coordinates to what is seen on screen.

    PyMuPDF reports text positions before /Rotate is applied, while stamps are
    placed in ``page.rect`` coordinates, after it.
    """
    out = fitz.Rect(rect)
    if page.rotation:
        out = out * page.rotation_matrix
        out.normalize()
    return out


def _page_chars(page: fitz.Page, textpage=None) -> List[Tuple[str, fitz.Rect]]:
    chars: List[Tuple[str, fitz.Rect]] = []
    kwargs = {"textpage": textpage} if textpage is not None else {}
    try:
        for block in page.get_text("rawdict", **kwargs)["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    for ch in span.get("chars", []):
                        chars.append((ch["c"], visual_rect(page, ch["bbox"])))
    except Exception as e:
        log.debug("Could not read page characters: %s", e)
    return chars


def _squash(value: str) -> str:
    return _normalise_search_text(value).replace(" ", "")


def _touches_same_kind(chars, rect: fitz.Rect, edge_char: str, *, after: bool) -> bool:
    """Whether a letter (or digit) continues the word before or after *rect*.

    Works along the direction in which the text is read on screen, which is
    not always left to right on rotated pages.
    """
    if edge_char.isalpha():
        same = str.isalpha
    elif edge_char.isdigit():
        same = str.isdigit
    else:
        return False

    def center(box):
        return (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2

    inside = [
        center(box) for _c, box in chars
        if rect.x0 <= center(box)[0] <= rect.x1 and rect.y0 <= center(box)[1] <= rect.y1
    ]
    dx = inside[-1][0] - inside[0][0] if inside else 0.0
    dy = inside[-1][1] - inside[0][1] if inside else 0.0
    vertical = abs(dy) > abs(dx)
    forward = (dy if vertical else dx) >= 0

    def span(box):  # start and end along the text, then across it
        if vertical:
            return box.y0, box.y1, box.x0, box.x1
        return box.x0, box.x1, box.y0, box.y1

    start, end, low, high = span(rect)
    size = high - low
    if size <= 0:
        return False
    middle = (low + high) / 2
    look_up = after == forward  # towards larger coordinates
    for c, box in chars:
        c_start, c_end, c_low, c_high = span(box)
        if not same(c) or not (c_low <= middle <= c_high):
            continue
        position = (c_start + c_end) / 2
        if look_up and position > end and c_start - end < 0.12 * size:
            return True
        if not look_up and position < start and start - c_end < 0.12 * size:
            return True
    return False


def search_page_text(
    page: fitz.Page, term: str, *, textpage=None, clip=None
) -> List[fitz.Rect]:
    """Find *term* as whole words; results are in visual page coordinates.

    ``search_for`` alone also accepts "Ana Pop" inside "Ana Popescu", and it
    returns two rectangles for one name that is split over two lines.
    """
    term = term.strip()
    if not term:
        return []
    kwargs: Dict[str, Any] = {"quads": False}
    if textpage is not None:
        kwargs["textpage"] = textpage
    if clip is not None:
        kwargs["clip"] = clip
    raw = page.search_for(term, **kwargs)
    if not raw:
        return []
    chars = _page_chars(page, textpage)
    rects = [visual_rect(page, r) for r in raw]
    if not chars:
        return rects

    def text_in(rect: fitz.Rect) -> str:
        return _squash("".join(
            c for c, box in chars
            if rect.x0 <= (box.x0 + box.x1) / 2 <= rect.x1
            and rect.y0 <= (box.y0 + box.y1) / 2 <= rect.y1
        ))

    wanted = _squash(term)
    out: List[fitz.Rect] = []
    i = 0
    while i < len(rects):
        pieces = [rects[i]]
        text = text_in(rects[i])
        if text and text != wanted and wanted.startswith(text):
            joined = text
            for following in rects[i + 1:]:
                joined += text_in(following)
                pieces.append(following)
                if joined == wanted or not wanted.startswith(joined):
                    break
            if joined != wanted:
                pieces = [rects[i]]
        i += len(pieces)
        if _touches_same_kind(chars, pieces[0], term[0], after=False):
            continue
        if _touches_same_kind(chars, pieces[-1], term[-1], after=True):
            continue
        if len(pieces) == 1:
            out.append(pieces[0])
            continue
        union = fitz.Rect(pieces[0])
        stacked = True
        for piece in pieces[1:]:
            stacked = stacked and piece.x0 < union.x1 and piece.x1 > union.x0
            union |= piece
        # A name that wraps from the end of a line to the start of the next one
        # would otherwise cover the whole paragraph width.
        out.append(union if stacked else max(pieces, key=lambda r: r.width))
    return out


def drop_contained_locations(locations: List["NameLocation"]) -> List["NameLocation"]:
    """Keep one hit where overlapping variants matched the same words."""
    def area(loc):
        return max(0.0, loc.x1 - loc.x0) * max(0.0, loc.y1 - loc.y0)

    kept: List[NameLocation] = []
    for loc in sorted(locations, key=area, reverse=True):
        inside = False
        for big in kept:
            if big.page_num != loc.page_num:
                continue
            w = min(big.x1, loc.x1) - max(big.x0, loc.x0)
            h = min(big.y1, loc.y1) - max(big.y0, loc.y0)
            if w > 0 and h > 0 and w * h >= 0.7 * area(loc):
                inside = True
                break
        if not inside:
            kept.append(loc)
    return [loc for loc in locations if any(loc is k for k in kept)]


def _build_search_terms(variant: str, search_uppercase: bool) -> set[str]:
    """Build a set of case-variant search terms for a name variant."""
    terms: set[str] = set()
    for value in with_romanian_diacritic_alternates(variant):
        terms |= _case_variants(value, search_uppercase)
    return terms


def _case_variants(variant: str, search_uppercase: bool) -> set[str]:
    terms = {variant}
    if search_uppercase:
        terms.add(variant.upper())
        terms.add(variant.title())
        terms.add(variant.lower())
        parts = variant.split()
        if len(parts) >= 2:
            terms.add(f"{parts[0].title()} {' '.join(p.upper() for p in parts[1:])}")
            terms.add(f"{parts[0].upper()} {' '.join(p.title() for p in parts[1:])}")
    return terms


def _has_line_break(value: str) -> bool:
    return "\n" in value or "\r" in value


def _normalise_search_text(value: str) -> str:
    value = (value or "").replace("ş", "ș").replace("Ş", "Ș")
    value = value.replace("ţ", "ț").replace("Ţ", "Ț")
    value = unicodedata.normalize("NFD", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = re.sub(r"[^0-9A-Za-z]+", " ", value.lower())
    return re.sub(r"\s+", " ", value).strip()


def _normalised_contains_phrase(haystack: str, needle: str) -> bool:
    if not haystack or not needle:
        return False
    pattern = rf"(?<![0-9a-z]){re.escape(needle)}(?![0-9a-z])"
    return re.search(pattern, haystack) is not None


def _variant_text_lines(variant: str) -> List[str]:
    return [
        line.strip()
        for line in re.split(r"\r\n|\r|\n", variant or "")
        if line.strip()
    ]


def _page_text_line_locations(page: fitz.Page, page_num: int) -> List[NameLocation]:
    entries: List[NameLocation] = []
    try:
        blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
    except Exception:
        return entries

    for block in blocks:
        if "lines" not in block:
            continue
        for line in block["lines"]:
            text = "".join(span.get("text", "") for span in line.get("spans", []))
            if not text.strip():
                continue
            bbox = line.get("bbox")
            if not bbox:
                continue
            bbox = visual_rect(page, bbox)
            entries.append(NameLocation(
                page_num=page_num,
                x0=float(bbox[0]),
                y0=float(bbox[1]),
                x1=float(bbox[2]),
                y1=float(bbox[3]),
                variant_found=text.strip(),
            ))
    entries.sort(key=lambda loc: (loc.y0, loc.x0))
    return entries


def _multiline_locations_are_coherent(
    page: fitz.Page,
    locations: List[NameLocation],
) -> bool:
    if len(locations) <= 1:
        return True

    centers = [_rect_center(loc) for loc in locations]
    xs = [x for x, _y in centers]
    ys = [y for _x, y in centers]
    x_span = max(xs) - min(xs)
    y_span = max(ys) - min(ys)
    max_x_span = max(240.0, page.rect.width * 0.55)
    max_y_span = max(180.0, page.rect.height * 0.24)
    if x_span > max_x_span or y_span > max_y_span:
        return False

    ordered = sorted(locations, key=lambda loc: (loc.y0, loc.x0))
    max_line_gap = max(70.0, page.rect.height * 0.085)
    for prev, current in zip(ordered, ordered[1:]):
        if current.y0 - prev.y1 > max_line_gap:
            return False
    return True


def _union_name_locations(
    page_num: int,
    locations: List[NameLocation],
    variant_found: str,
) -> NameLocation:
    return NameLocation(
        page_num=page_num,
        x0=min(loc.x0 for loc in locations),
        y0=min(loc.y0 for loc in locations),
        x1=max(loc.x1 for loc in locations),
        y1=max(loc.y1 for loc in locations),
        variant_found=variant_found,
    )


def _search_text_in_line(page, matched_text, line, textpage=None):
    """Locate *matched_text* restricted to the bbox of the line it was found in.

    A plain ``page.search_for(matched_text)[0]`` returns the FIRST occurrence
    anywhere on the page, which may be an unrelated repeat (e.g. the name in a
    header) rather than the line that actually matched — placing the stamp at
    the wrong spot. Clipping the search to the matched line's bbox fixes that.
    Falls back to a full-page search only if the clipped search finds nothing
    (e.g. the match straddles span boundaries).
    """
    try:
        bbox = line.get("bbox")
        if bbox:
            rects = search_page_text(
                page, matched_text, textpage=textpage, clip=fitz.Rect(bbox))
            if rects:
                return rects
    except Exception:
        pass
    return search_page_text(page, matched_text, textpage=textpage)


def find_multiline_text_locations_on_page(
    page: fitz.Page,
    page_num: int,
    variant: str,
) -> List[NameLocation]:
    """Find one configured variant whose text is split over multiple PDF lines."""
    parts = _variant_text_lines(variant)
    if len(parts) < 2:
        return []

    part_norms = [_normalise_search_text(part) for part in parts]
    if any(not part_norm for part_norm in part_norms):
        return []

    entries = _page_text_line_locations(page, page_num)
    entry_norms = [_normalise_search_text(loc.variant_found) for loc in entries]
    results: List[NameLocation] = []
    seen = set()

    for start_idx, start_loc in enumerate(entries):
        if not _normalised_contains_phrase(entry_norms[start_idx], part_norms[0]):
            continue

        group = [start_loc]
        cursor = start_idx + 1
        matched = True
        for part_norm in part_norms[1:]:
            next_idx = -1
            for idx in range(cursor, len(entries)):
                if not _normalised_contains_phrase(entry_norms[idx], part_norm):
                    continue
                trial_group = group + [entries[idx]]
                if not _multiline_locations_are_coherent(page, trial_group):
                    continue
                next_idx = idx
                break
            if next_idx < 0:
                matched = False
                break
            group.append(entries[next_idx])
            cursor = next_idx + 1

        if not matched or not _multiline_locations_are_coherent(page, group):
            continue

        variant_found = "\n".join(loc.variant_found for loc in group)
        union = _union_name_locations(page_num, group, variant_found)
        key = (
            round(union.x0, 2), round(union.y0, 2),
            round(union.x1, 2), round(union.y1, 2),
            _normalise_search_text(variant_found),
        )
        if key in seen:
            continue
        seen.add(key)
        results.append(union)

    return results


def _search_in_text_layer(
    page: fitz.Page,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool,
) -> Optional[NameLocation]:
    """Phase 1 & 2: search in the embedded text layer (non-OCR)."""
    # Phase 1: direct search_for() with case variants
    single_line_variants: List[str] = []
    for variant in name_variants:
        v = variant.strip()
        if not v:
            continue
        if _has_line_break(v):
            multiline_locs = find_multiline_text_locations_on_page(page, page_num, v)
            if multiline_locs:
                return multiline_locs[0]
            continue
        single_line_variants.append(v)

    for variant in single_line_variants:
        for term in _build_search_terms(variant, search_uppercase):
            instances = search_page_text(page, term)
            if instances:
                rect = instances[0]
                return NameLocation(
                    page_num=page_num,
                    x0=rect.x0, y0=rect.y0,
                    x1=rect.x1, y1=rect.y1,
                    variant_found=term,
                )

    # Phase 2: full-text case-insensitive fallback
    page_text = page.get_text("text")
    if not page_text:
        return None

    page_text_lower = page_text.lower()
    for variant in single_line_variants:
        v = variant.strip()
        if not v:
            continue
        if v.lower() in page_text_lower:
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
            for block in blocks:
                if "lines" not in block:
                    continue
                for line in block["lines"]:
                    line_text = "".join(span["text"] for span in line["spans"])
                    if v.lower() in line_text.lower():
                        idx = line_text.lower().find(v.lower())
                        matched_text = line_text[idx:idx + len(v)]
                        rects = _search_text_in_line(page, matched_text, line)
                        if rects:
                            rect = rects[0]
                            return NameLocation(
                                page_num=page_num,
                                x0=rect.x0, y0=rect.y0,
                                x1=rect.x1, y1=rect.y1,
                                variant_found=matched_text,
                            )
    return None


def _is_scanned_page(page: fitz.Page) -> bool:
    """Detect whether a page is likely a scanned image (no/minimal text layer)."""
    text = page.get_text("text").strip()
    if len(text) >= _MIN_TEXT_CHARS:
        return False
    image_list = page.get_images(full=False)
    return len(image_list) > 0


def _has_images(page: fitz.Page) -> bool:
    """Check if a page contains images (potential scan with poor text layer)."""
    return len(page.get_images(full=False)) > 0


def _search_with_ocr(
    page: fitz.Page,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool,
) -> Optional[NameLocation]:
    """OCR fallback for scanned/garbled pages using PyMuPDF's built-in Tesseract.

    Uses page.get_textpage_ocr() which requires Tesseract installed on the system.
    After OCR, search_for() works on the OCR text layer.

    Phases: 3a) exact variant match, 3b) substring match, 3c) partial word match
    (individual words >=4 chars from multi-word variants — handles OCR splitting
    names across lines).
    """
    try:
        tp = page.get_textpage_ocr(flags=0, dpi=300, full=True, language="ron+eng")
    except Exception as e:
        log.warning("OCR not available (Tesseract not installed?): %s", e)
        return None

    ocr_text = page.get_text("text", textpage=tp)
    if not ocr_text or not ocr_text.strip():
        log.debug("OCR returned no text for page %d", page_num)
        return None

    log.debug("OCR extracted %d chars on page %d", len(ocr_text), page_num)

    single_line_variants = [
        variant.strip()
        for variant in name_variants
        if variant.strip() and not _has_line_break(variant.strip())
    ]

    # Phase 3a: direct search on OCR textpage
    for variant in single_line_variants:
        for term in _build_search_terms(variant, search_uppercase):
            instances = search_page_text(page, term, textpage=tp)
            if instances:
                rect = instances[0]
                log.info("OCR match: '%s' on page %d", term, page_num + 1)
                return NameLocation(
                    page_num=page_num,
                    x0=rect.x0, y0=rect.y0,
                    x1=rect.x1, y1=rect.y1,
                    variant_found=term,
                )

    # Phase 3b: case-insensitive full-variant substring in OCR text
    ocr_text_lower = ocr_text.lower()
    for variant in single_line_variants:
        v = variant.strip()
        if not v:
            continue
        if v.lower() in ocr_text_lower:
            blocks = page.get_text("dict", textpage=tp, flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
            for block in blocks:
                if "lines" not in block:
                    continue
                for line in block["lines"]:
                    line_text = "".join(span["text"] for span in line["spans"])
                    if v.lower() in line_text.lower():
                        idx = line_text.lower().find(v.lower())
                        matched_text = line_text[idx:idx + len(v)]
                        rects = _search_text_in_line(page, matched_text, line, textpage=tp)
                        if rects:
                            rect = rects[0]
                            log.info("OCR match (substring): '%s' on page %d", matched_text, page_num + 1)
                            return NameLocation(
                                page_num=page_num,
                                x0=rect.x0, y0=rect.y0,
                                x1=rect.x1, y1=rect.y1,
                                variant_found=matched_text,
                            )

    # Phase 3c v2: partial word match — OCR often splits names across lines.
    log.info("OCR phase3c v2: variants=%s", [v[:15] for v in name_variants[:3]])
    # Collect unique words (>=5 chars), sorted longest-first to prefer
    # distinctive names ("Popescu") over common titles ("Prof").
    _skip = {"prof", "univ", "doctor", "doct", "acad", "conf", "lect",
             "asist", "inginer", "data", "semnatura", "director"}
    candidates: list = []
    seen: set = set()
    for variant in single_line_variants:
        for word in variant.strip().split():
            w = word.strip(".,;:()[]")
            if len(w) < 5 or w.lower() in seen or w.lower() in _skip:
                continue
            seen.add(w.lower())
            candidates.append(w)
    candidates.sort(key=len, reverse=True)  # longest first
    for w in candidates:
        for term in {w, w.upper(), w.title(), w.lower()}:
            rects = search_page_text(page, term, textpage=tp)
            if rects:
                rect = rects[0]
                log.info("OCR match (partial): '%s' on page %d", term, page_num + 1)
                return NameLocation(
                    page_num=page_num,
                    x0=rect.x0, y0=rect.y0,
                    x1=rect.x1, y1=rect.y1,
                    variant_found=term,
                )
    return None


def _search_page(
    page: fitz.Page,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> Optional[NameLocation]:
    """Search for name variants on a single page.

    Strategy:
    1. Search in the embedded text layer (fast, works for normal PDFs)
    2. If not found and page has images, try OCR (handles both pure scans
       and pages with a garbled text layer from previous OCR)
    """
    loc = _search_in_text_layer(page, page_num, name_variants, search_uppercase)
    if loc is not None:
        return loc

    # OCR fallback — try if page has images (pure scan or garbled text layer)
    if _has_images(page):
        log.info("Page %d: name not in text layer, trying OCR...", page_num + 1)
        return _search_with_ocr(page, page_num, name_variants, search_uppercase)

    return None


# ── Signing hint keywords for smart placement scoring ────────────────────────
# ~265 terms covering 50+ languages. Used to detect proximity to signature
# locations. Grouped by language family for maintainability.
# Includes: "signature", "sign here", "signed by", "date and signature",
# structural markers (underscores), and title/role indicators.

SIGNING_HINTS = [
    # ── Structural markers (language-independent) ──
    "___", "____", "_____", "______",
    "...", "…",

    # ── English ──
    "signature", "sign here", "signed", "signed by", "signing",
    "authorized signature", "date and signature", "place your signature",
    "signatory", "witness", "countersign",

    # ── Romanian ──
    "semnătură", "semnătura", "semnatura", "semnat", "semnat de",
    "semnare", "de semnat", "loc de semnătură", "data și semnătura",
    "semnatar", "contrasemnătură",

    # ── French ──
    "signé", "signé par", "signer ici", "lieu de signature",
    "date et signature", "signataire", "contreseing",

    # ── German ──
    "unterschrift", "unterzeichnet", "unterzeichnet von", "hier unterschreiben",
    "ort und datum", "datum und unterschrift", "unterzeichner",

    # ── Spanish ──
    "firma", "firmado", "firmado por", "firme aquí", "lugar de firma",
    "fecha y firma", "firmante", "rubrica",

    # ── Italian ──
    "firmato", "firmato da", "firma qui", "data e firma",
    "firmatario", "controfirma", "sottoscritto",

    # ── Portuguese ──
    "assinatura", "assinado", "assinado por", "assine aqui",
    "data e assinatura", "signatário",

    # ── Dutch ──
    "handtekening", "ondertekend", "ondertekend door", "hier tekenen",
    "datum en handtekening",

    # ── Polish ──
    "podpis", "podpisano", "podpisano przez", "podpisz tutaj",
    "data i podpis",

    # ── Czech ──
    "podepsáno", "podepište zde", "datum a podpis",

    # ── Slovak ──
    "podpísané", "podpíšte tu", "dátum a podpis",

    # ── Hungarian ──
    "aláírás", "aláírva", "írja alá itt", "dátum és aláírás",

    # ── Bulgarian ──
    "подпис", "подписано", "подпишете тук",

    # ── Russian ──
    "подпись", "подпись здесь", "дата и подпись",
    "подписант",

    # ── Ukrainian ──
    "підпис", "підписано", "підпишіть тут", "дата і підпис",

    # ── Serbian ──
    "потпис", "потписано", "потпишите овде",

    # ── Croatian / Bosnian ──
    "potpis", "potpisano", "potpišite ovdje", "datum i potpis",

    # ── Slovenian ──
    "podpišite tukaj",

    # ── Greek ──
    "υπογραφή", "υπογεγραμμένο", "υπογράψτε εδώ",
    "ημερομηνία και υπογραφή",

    # ── Turkish ──
    "imza", "imzalanmış", "imzalayan", "buraya imza atınız",
    "tarih ve imza",

    # ── Arabic ──
    "إمضاء", "توقيع", "التوقيع", "وقع هنا", "التاريخ والتوقيع",
    "الموقع",

    # ── Hebrew ──
    "חתימה", "חתום", "חתום כאן", "תאריך וחתימה",

    # ── Persian / Farsi ──
    "امضا", "امضاء", "اینجا امضا کنید", "تاریخ و امضا",

    # ── Hindi ──
    "हस्ताक्षर", "हस्ताक्षरित", "यहाँ हस्ताक्षर करें",

    # ── Bengali ──
    "স্বাক্ষর", "স্বাক্ষরিত",

    # ── Urdu ──
    "دستخط", "یہاں دستخط کریں",

    # ── Tamil ──
    "கையெழுத்து", "இங்கே கையெழுத்திடவும்",

    # ── Telugu ──
    "సంతకం", "ఇక్కడ సంతకం చేయండి",

    # ── Marathi ──
    "स्वाक्षरी", "स्वाक्षरी करा",

    # ── Gujarati ──
    "સહી", "અહીં સહી કરો",

    # ── Kannada ──
    "ಸಹಿ", "ಇಲ್ಲಿ ಸಹಿ ಮಾಡಿ",

    # ── Malayalam ──
    "കയ്യൊപ്പ്", "ഇവിടെ ഒപ്പിടുക",

    # ── Thai ──
    "ลายเซ็น", "เซ็นที่นี่", "ลงนาม",

    # ── Vietnamese ──
    "chữ ký", "ký tên", "ký ở đây", "ngày và chữ ký",

    # ── Indonesian / Malay ──
    "tanda tangan", "ditandatangani", "tandatangan di sini",
    "tanggal dan tanda tangan",

    # ── Filipino / Tagalog ──
    "pirma", "pumirma dito", "lagda",

    # ── Chinese (Simplified) ──
    "签名", "签署", "在此签名", "签字", "日期和签名",

    # ── Chinese (Traditional) ──
    "簽名", "簽署", "在此簽名", "簽字",

    # ── Japanese ──
    "サイン", "署名", "ここに署名", "日付と署名",

    # ── Korean ──
    "서명", "여기에 서명", "날짜와 서명", "서명인",

    # ── Swedish ──
    "signatur", "underskrift", "undertecknad", "skriv under här",
    "datum och underskrift",

    # ── Norwegian ──
    "undertegnet", "signer her",

    # ── Danish ──
    "underskrevet", "underskriv her",
    "dato og underskrift",

    # ── Finnish ──
    "allekirjoitus", "allekirjoitettu", "allekirjoita tähän",
    "päivämäärä ja allekirjoitus",

    # ── Estonian ──
    "allkiri", "allkirjastatud", "allkirjastage siin",

    # ── Latvian ──
    "paraksts", "parakstīts", "parakstiet šeit",

    # ── Lithuanian ──
    "parašas", "pasirašyta", "pasirašykite čia",

    # ── Georgian ──
    "ხელმოწერა", "ხელმოწერილი", "აქ მოაწერეთ ხელი",

    # ── Armenian ──
    "ստորագրություն", "ստորագրված", "ստորագրեք այստեղ",

    # ── Azerbaijani ──
    "burada imzalayın",

    # ── Kazakh ──
    "қол қою", "қол қойылған",

    # ── Uzbek ──
    "imzo", "imzolangan", "bu yerga imzo qo'ying",

    # ── Swahili ──
    "sahihi", "saini", "tia sahihi hapa",

    # ── Amharic ──
    "ፊርማ", "እዚህ ይፈርሙ",

    # ── Afrikaans ──
    "onderteken hier",

    # ── Catalan ──
    "signatura", "signat", "signeu aquí",

    # ── Basque ──
    "sinadura", "sinatuta", "sinatu hemen",

    # ── Galician ──
    "sinatura", "asinado", "asine aquí",

    # ── Welsh ──
    "llofnod", "wedi llofnodi", "llofnodwch yma",

    # ── Irish ──
    "síniú", "sínithe", "sínigh anseo",

    # ── Albanian ──
    "nënshkrim", "nënshkruar", "nënshkruani këtu",

    # ── Macedonian ──
    "потпишано", "потпишете тука",

    # ── Belarusian ──
    "подпіс", "падпісана",

    # ── Icelandic ──
    "undirskrift", "undirritað",

    # ── Maltese ──
    "iffirmat",

    # ── Luxembourgish ──
    "ënnerschrëft",

    # ── Mongolian ──
    "гарын үсэг", "энд гарын үсэг зурна уу",

    # ── Nepali ──
    "यहाँ हस्ताक्षर गर्नुहोस्",

    # ── Sinhala ──
    "අත්සන", "මෙහි අත්සන් කරන්න",

    # ── Khmer ──
    "ហត្ថលេខា", "ចុះហត្ថលេខានៅទីនេះ",

    # ── Lao ──
    "ລາຍເຊັນ", "ເຊັນຊື່ທີ່ນີ້",

    # ── Myanmar / Burmese ──
    "လက်မှတ်", "ဤနေရာတွင် လက်မှတ်ထိုးပါ",

    # ── Punjabi ──
    "ਦਸਤਖਤ", "ਇੱਥੇ ਦਸਤਖਤ ਕਰੋ",

    # ── Pashto ──
    "لاسلیک", "دلته لاسلیک کړئ",

    # ── Kurdish (Kurmanji) ──
    "destnîşan", "li vir îmze bikin",

    # ── Hausa ──
    "sa hannu", "sanya hannu a nan",

    # ── Yoruba ──
    "ibuwọlu", "fi ọwọ́ sí ibì yìí",

    # ── Somali ──
    "saxiix", "halkan saxiix",
]


def _find_all_in_text_layer(
    page: fitz.Page,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool,
) -> List[NameLocation]:
    """Collect ALL NameLocations from the text layer (not just the first)."""
    results: List[NameLocation] = []
    seen_rects: set = set()  # (round(x0), round(y0), round(x1), round(y1))

    def _add(rect, variant: str):
        key = (round(rect.x0), round(rect.y0), round(rect.x1), round(rect.y1))
        if key not in seen_rects:
            seen_rects.add(key)
            results.append(NameLocation(
                page_num=page_num,
                x0=rect.x0, y0=rect.y0,
                x1=rect.x1, y1=rect.y1,
                variant_found=variant,
            ))

    def _add_location(loc: NameLocation):
        key = (round(loc.x0), round(loc.y0), round(loc.x1), round(loc.y1))
        if key not in seen_rects:
            seen_rects.add(key)
            results.append(loc)

    single_line_variants: List[str] = []
    for variant in name_variants:
        v = variant.strip()
        if not v:
            continue
        if _has_line_break(v):
            for loc in find_multiline_text_locations_on_page(page, page_num, v):
                _add_location(loc)
            continue
        single_line_variants.append(v)

    # Phase 1: direct search_for() with case variants
    for variant in single_line_variants:
        for term in _build_search_terms(variant, search_uppercase):
            instances = search_page_text(page, term)
            for rect in instances:
                _add(rect, term)

    # Phase 2: full-text case-insensitive fallback
    page_text = page.get_text("text")
    if page_text:
        page_text_lower = page_text.lower()
        for variant in single_line_variants:
            v = variant.strip()
            if not v:
                continue
            if v.lower() in page_text_lower:
                blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
                for block in blocks:
                    if "lines" not in block:
                        continue
                    for line in block["lines"]:
                        line_text = "".join(span["text"] for span in line["spans"])
                        if v.lower() in line_text.lower():
                            idx = line_text.lower().find(v.lower())
                            matched_text = line_text[idx:idx + len(v)]
                            rects = _search_text_in_line(page, matched_text, line)
                            for rect in rects:
                                _add(rect, matched_text)
    return drop_contained_locations(results)


def find_all_name_locations_on_page(
    pdf_path: str,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> List[NameLocation]:
    """Return ALL NameLocations for name variants on a specific page.

    Unlike find_name_on_page() which returns only the first match,
    this collects every instance (deduplicating overlapping rects).
    """
    doc = fitz.open(pdf_path)
    try:
        if page_num < 0 or page_num >= len(doc):
            return []
        page = doc[page_num]
        results = _find_all_in_text_layer(page, page_num, name_variants, search_uppercase)
        if not results and _has_images(page):
            # OCR fallback — only returns first match (OCR is expensive)
            loc = _search_with_ocr(page, page_num, name_variants, search_uppercase)
            if loc:
                results.append(loc)
        return results
    finally:
        doc.close()


def _rect_center(loc: NameLocation) -> Tuple[float, float]:
    """Return center (cx, cy) of a NameLocation."""
    return ((loc.x0 + loc.x1) / 2, (loc.y0 + loc.y1) / 2)


def _distance(cx1: float, cy1: float, cx2: float, cy2: float) -> float:
    """Euclidean distance between two points."""
    return ((cx1 - cx2) ** 2 + (cy1 - cy2) ** 2) ** 0.5


# ── Page scoring data cache ──────────────────────────────────────────────────
# Extracting text/drawings from a page is expensive; scoring is called once
# per location per page, so cache per (pdf_path, page_num).
_PAGE_SCORING_CACHE: "OrderedDict[Tuple[str, int], Dict[str, Any]]" = OrderedDict()
_PAGE_SCORING_CACHE_MAX = 200

# Precomputed lowercase hint set (built once at module load).
_HINTS_LOWER: Tuple[str, ...] = tuple({h.lower() for h in SIGNING_HINTS})
_SIG_MARKERS_LOWER: Tuple[str, ...] = ("___", "____", "_____", "______", "...", "…", "- - -")
_DATE_KEYWORDS_LOWER: Tuple[str, ...] = (
    "date", "data", "datum", "fecha", "дата", "tarih",
    "تاريخ", "日期", "날짜", "日付", "päivämäärä",
)


def _clear_page_scoring_cache() -> None:
    _PAGE_SCORING_CACHE.clear()


def _get_page_scoring_data(page: fitz.Page) -> Dict[str, Any]:
    """Extract and cache lines+drawings needed for scoring.

    Returns a dict with:
        lines:  list of (text_lower, cx, cy, bbox) for every text line
        hlines: list of (cx, cy) for horizontal drawing lines
        page_height: float
    """
    try:
        key = (page.parent.name or "", page.number, _file_version(page.parent.name or ""))
    except Exception:
        key = (str(id(page)), 0, ())

    cached = _PAGE_SCORING_CACHE.get(key)
    if cached is not None:
        _PAGE_SCORING_CACHE.move_to_end(key)
        return cached

    lines: List[Tuple[str, float, float, Tuple[float, float, float, float]]] = []
    try:
        blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
        for block in blocks:
            if "lines" not in block:
                continue
            for line in block["lines"]:
                line_text = "".join(span["text"] for span in line["spans"])
                if not line_text.strip():
                    continue
                bbox = visual_rect(page, line["bbox"])
                cx = (bbox[0] + bbox[2]) / 2
                cy = (bbox[1] + bbox[3]) / 2
                lines.append((line_text.lower(), cx, cy,
                              (bbox[0], bbox[1], bbox[2], bbox[3])))
    except Exception as e:
        log.debug("Could not extract text lines for scoring: %s", e)

    hlines: List[Tuple[float, float]] = []
    try:
        drawings = page.get_drawings()
        for d in drawings:
            for item in d.get("items", []):
                if item[0] == "l":
                    p1, p2 = item[1], item[2]
                    if page.rotation:
                        p1, p2 = p1 * page.rotation_matrix, p2 * page.rotation_matrix
                    if abs(p1.y - p2.y) < 3 and abs(p1.x - p2.x) > 50:
                        hlines.append(((p1.x + p2.x) / 2, (p1.y + p2.y) / 2))
    except Exception as e:
        log.debug("Could not extract drawings for scoring: %s", e)

    data = {
        "lines": lines,
        "hlines": hlines,
        "page_height": page.rect.height,
    }

    if len(_PAGE_SCORING_CACHE) >= _PAGE_SCORING_CACHE_MAX:
        _PAGE_SCORING_CACHE.popitem(last=False)
    _PAGE_SCORING_CACHE[key] = data
    return data


def _get_line_text_length(page: fitz.Page, location: NameLocation) -> int:
    """Approximate text length of the line containing the name.

    Short line (< 80 chars) suggests isolated signature block vs. paragraph.
    Backwards-compat shim over cached page scoring data.
    """
    data = _get_page_scoring_data(page)
    loc_cy = (location.y0 + location.y1) / 2
    for line_text_lower, _cx, _cy, bbox in data["lines"]:
        if bbox[1] <= loc_cy <= bbox[3]:
            return len(line_text_lower.strip())
    return 0


def _has_signature_line_nearby(
    page: fitz.Page, location: NameLocation, radius: float = 100.0,
) -> bool:
    """Check for signature markers (underscores/dots) or horizontal rules within radius."""
    data = _get_page_scoring_data(page)
    loc_cx, loc_cy = _rect_center(location)
    for line_text_lower, cx, cy, _bbox in data["lines"]:
        if any(m in line_text_lower for m in _SIG_MARKERS_LOWER):
            if _distance(loc_cx, loc_cy, cx, cy) <= radius:
                return True
    for cx, cy in data["hlines"]:
        if _distance(loc_cx, loc_cy, cx, cy) <= radius:
            return True
    return False


def _has_date_nearby(
    page: fitz.Page, location: NameLocation, radius: float = 120.0,
) -> bool:
    """Check if a 'date' keyword (multilingual) appears near the location."""
    data = _get_page_scoring_data(page)
    loc_cx, loc_cy = _rect_center(location)
    for line_text_lower, cx, cy, _bbox in data["lines"]:
        if any(kw in line_text_lower for kw in _DATE_KEYWORDS_LOWER):
            if _distance(loc_cx, loc_cy, cx, cy) <= radius:
                return True
    return False


def score_location_composite(
    page: fitz.Page,
    location: NameLocation,
    page_num: int,
    total_pages: int,
) -> float:
    """Score a name location by composite factors for signature likelihood.

    Four factors (max 100 points total):
      Factor 1 — Keyword proximity (0-30): closeness to signing keywords
      Factor 2 — Vertical position  (0-25): bottom third preferred
      Factor 3 — Structural context (0-25): isolated line, signature line, date nearby
      Factor 4 — Page number        (0-20): last page preferred

    Returns a score from 0.0 to 100.0. Higher = more likely signature spot.

    Uses in-memory text/drawing scans over cached page data — avoids
    thousands of `page.search_for()` calls per invocation.
    """
    score = 0.0
    data = _get_page_scoring_data(page)
    page_height = data["page_height"]
    loc_cx, loc_cy = _rect_center(location)
    loc_cy_point = (location.y0 + location.y1) / 2

    # ── Factor 1: Keyword proximity (0-30) ──
    min_dist = float("inf")
    for line_text_lower, cx, cy, _bbox in data["lines"]:
        for h in _HINTS_LOWER:
            if h in line_text_lower:
                d = _distance(loc_cx, loc_cy, cx, cy)
                if d < min_dist:
                    min_dist = d
                break  # one hint per line is sufficient
    if min_dist < float("inf"):
        score += 30.0 / (1.0 + min_dist / 20.0)

    # ── Factor 2: Vertical position on page (0-25) ──
    relative_y = loc_cy / page_height if page_height > 0 else 0.5
    if relative_y >= 0.67:
        score += 25.0
    elif relative_y >= 0.5:
        score += 12.0
    elif relative_y <= 0.15:
        score += 8.0

    # ── Factor 3a: line length (short = isolated signature block) ──
    line_len = 0
    for line_text_lower, _cx, _cy, bbox in data["lines"]:
        if bbox[1] <= loc_cy_point <= bbox[3]:
            line_len = len(line_text_lower.strip())
            break
    if 0 < line_len < 80:
        score += 15.0

    # ── Factor 3b: signature line (underscores / horizontal rule) nearby ──
    has_sig_line = False
    for line_text_lower, cx, cy, _bbox in data["lines"]:
        if any(m in line_text_lower for m in _SIG_MARKERS_LOWER):
            if _distance(loc_cx, loc_cy, cx, cy) <= 100.0:
                has_sig_line = True
                break
    if not has_sig_line:
        for cx, cy in data["hlines"]:
            if _distance(loc_cx, loc_cy, cx, cy) <= 100.0:
                has_sig_line = True
                break
    if has_sig_line:
        score += 5.0

    # ── Factor 3c: "date" keyword nearby ──
    for line_text_lower, cx, cy, _bbox in data["lines"]:
        if any(kw in line_text_lower for kw in _DATE_KEYWORDS_LOWER):
            if _distance(loc_cx, loc_cy, cx, cy) <= 120.0:
                score += 5.0
                break

    # ── Factor 4: Page number (0-20) ──
    if total_pages > 0:
        if page_num == total_pages - 1:
            score += 20.0
        elif page_num == total_pages - 2 and total_pages >= 3:
            score += 10.0
        elif page_num == 0:
            score += 5.0

    return score


def score_location_by_hints(
    page: fitz.Page,
    location: NameLocation,
) -> float:
    """DEPRECATED: Use score_location_composite() instead.

    Kept for backward compatibility. Wraps composite scoring with
    single-page assumptions (page_num=0, total_pages=1).
    """
    return score_location_composite(page, location, page_num=0, total_pages=1)


def find_best_name_location_on_page(
    pdf_path: str,
    page_num: int,
    name_variants: List[str],
    search_uppercase: bool = True,
    use_cache: bool = True,
    total_pages: int = 0,
) -> Tuple[Optional[NameLocation], List[NameLocation], bool]:
    """Find the best name location on a page, scored by signing hints.

    When multiple instances of a name variant exist on a page, scores each
    by proximity to signing-related keywords ('semnătură', 'signature', etc.)
    and returns the one closest to such a hint.

    Results are cached by (pdf_path, page_num, name_variants) so that
    repeated lookups on the same page (e.g. during batch signing) are fast.
    Set use_cache=False to bypass caching.

    Returns:
        (best_location, all_locations, multiple_found)
        - best_location: highest-scored NameLocation (or first if no hints)
        - all_locations: every found NameLocation on the page
        - multiple_found: True if 2+ instances were found
    """
    # ── Check cache first ──
    if use_cache:
        cached = _name_cache.get(pdf_path, page_num, name_variants)
        if cached is not None:
            return cached

    doc = fitz.open(pdf_path)
    try:
        if total_pages <= 0:
            total_pages = len(doc)
        if page_num < 0 or page_num >= len(doc):
            result = (None, [], False)
            if use_cache:
                _name_cache.put(pdf_path, page_num, name_variants, result)
            return result
        page = doc[page_num]

        all_locs = _find_all_in_text_layer(page, page_num, name_variants, search_uppercase)
        if not all_locs and _has_images(page):
            loc = _search_with_ocr(page, page_num, name_variants, search_uppercase)
            if loc:
                all_locs.append(loc)

        if not all_locs:
            result = (None, [], False)
            if use_cache:
                _name_cache.put(pdf_path, page_num, name_variants, result)
            return result

        multiple = len(all_locs) >= 2

        if not multiple:
            result = (all_locs[0], all_locs, False)
            if use_cache:
                _name_cache.put(pdf_path, page_num, name_variants, result)
            return result

        # Score each location by composite factors
        scored = []
        for loc in all_locs:
            s = score_location_composite(page, loc, page_num=page_num, total_pages=total_pages)
            scored.append((s, loc))
            log.debug(
                "  composite score=%.4f for '%s' at (%.1f, %.1f)",
                s, loc.variant_found, loc.x0, loc.y0,
            )

        # Sort descending by score (highest = closest to hint)
        scored.sort(key=lambda t: t[0], reverse=True)
        best = scored[0][1]

        log.info(
            "Best of %d locations: '%s' at (%.1f, %.1f) score=%.4f",
            len(all_locs), best.variant_found, best.x0, best.y0, scored[0][0],
        )
        result = (best, all_locs, True)
        if use_cache:
            _name_cache.put(pdf_path, page_num, name_variants, result)
        return result
    finally:
        doc.close()


def find_best_name_location_in_pdf(
    pdf_path: str,
    name_variants: List[str],
    search_uppercase: bool = True,
) -> Tuple[Optional[NameLocation], List[NameLocation], bool]:
    """Find the best signature location across ALL pages of a PDF.

    Scans every page, collects all name instances, scores each with
    composite scoring (keyword proximity + vertical position +
    structural context + page number), and returns the highest-scored.

    Returns:
        (best_location, all_locations_across_all_pages, multiple_found)
    """
    doc = fitz.open(pdf_path)
    try:
        total_pages = len(doc)
        all_locs: List[NameLocation] = []

        for pn in range(total_pages):
            page = doc[pn]
            page_locs = _find_all_in_text_layer(
                page, pn, name_variants, search_uppercase,
            )
            if not page_locs and _has_images(page):
                loc = _search_with_ocr(page, pn, name_variants, search_uppercase)
                if loc:
                    page_locs.append(loc)
            all_locs.extend(page_locs)

        if not all_locs:
            return (None, [], False)

        multiple = len(all_locs) >= 2

        if not multiple:
            return (all_locs[0], all_locs, False)

        # Score all locations across all pages
        scored = []
        for loc in all_locs:
            page = doc[loc.page_num]
            s = score_location_composite(page, loc, loc.page_num, total_pages)
            scored.append((s, loc))

        scored.sort(key=lambda t: t[0], reverse=True)
        best = scored[0][1]

        log.info(
            "Best of %d locations across %d pages: '%s' at page %d "
            "(%.1f, %.1f) score=%.1f",
            len(all_locs), total_pages, best.variant_found,
            best.page_num + 1, best.x0, best.y0, scored[0][0],
        )
        return (best, all_locs, True)
    finally:
        doc.close()


def calculate_stamp_position(
    name_loc: NameLocation,
    side: str = "right",
    offset_x: float = 10.0,
    offset_y: float = 0.0,
    stamp_width: float = 0.0,
    stamp_height: float = 50.0,
    page_width: float = 0.0,
    page_height: float = 0.0,
) -> Tuple[int, float, float]:
    """
    Calculate stamp position relative to a found name.

    The stamp is placed on the chosen side of the text with:
    - offset_x: horizontal gap/shift (meaning depends on side)
    - offset_y: vertical gap/shift (meaning depends on side)

    For "right" / "left":
        offset_x = gap between text edge and stamp
        offset_y = vertical shift (0 = vertically centered on text)

    For "bottom" / "top":
        offset_y = gap between text edge and stamp
        offset_x = horizontal shift (0 = left-aligned with text)

    Returns: (page_num, x, y)
    """
    text_cy = (name_loc.y0 + name_loc.y1) / 2

    if side == "right":
        x = name_loc.x1 + offset_x
        y = text_cy - stamp_height / 2 + offset_y
    elif side == "left":
        x = name_loc.x0 - stamp_width - offset_x
        y = text_cy - stamp_height / 2 + offset_y
    elif side == "bottom":
        text_cx = (name_loc.x0 + name_loc.x1) / 2
        x = text_cx - stamp_width / 2 + offset_x
        y = name_loc.y1 + offset_y
    elif side == "top":
        text_cx = (name_loc.x0 + name_loc.x1) / 2
        x = text_cx - stamp_width / 2 + offset_x
        y = name_loc.y0 - stamp_height - offset_y
    else:
        x = name_loc.x1 + offset_x
        y = text_cy - stamp_height / 2 + offset_y

    x = max(0.0, float(x))
    y = max(0.0, float(y))
    # When page dimensions are supplied, also clamp the right/bottom edge so a
    # stamp placed near the page margin (or a wide stamp) isn't pushed off-page
    # and silently clipped. Defaults of 0 keep the old behaviour for callers
    # that don't pass page size.
    if page_width and stamp_width:
        x = min(x, max(0.0, page_width - stamp_width))
    if page_height and stamp_height:
        y = min(y, max(0.0, page_height - stamp_height))
    return name_loc.page_num, x, y
