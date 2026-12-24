"""Shared signing-plan resolver used by preview, dry-run and signing.

The resolver is intentionally side-effect free: it reads the PDF, evaluates
the stamp placement rules, and returns a deterministic plan.  Callers decide
whether to display it, report it, or apply it to the document.
"""
from __future__ import annotations

import logging
import math
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import fitz

from .i18n import tr
from .name_finder import (
    NameLocation,
    calculate_stamp_position,
    find_best_name_location_in_pdf,
    find_best_name_location_on_page,
    drop_contained_locations,
    find_multiline_text_locations_on_page,
    search_page_text,
    visual_rect,
    with_romanian_diacritic_alternates as _with_romanian_diacritic_alternates,
    score_location_composite,
)
from .stamp.model import (
    DocumentConfig,
    StampConfig,
    VALID_TEXT_MATCH_MODES,
    VALID_TEXT_OCCURRENCE_MODES,
)
from .stamp.renderer import StampRenderer
from .stamp.variables import VariableResolver

log = logging.getLogger(__name__)


@dataclass
class TextMatch:
    """Text match used to place and highlight a stamp."""

    page_index: int
    x0: float
    y0: float
    x1: float
    y1: float
    variant_found: str

    @classmethod
    def from_location(cls, loc: NameLocation) -> "TextMatch":
        return cls(
            page_index=loc.page_num,
            x0=loc.x0,
            y0=loc.y0,
            x1=loc.x1,
            y1=loc.y1,
            variant_found=loc.variant_found,
        )


@dataclass
class PlannedPlacement:
    """One resolved stamp placement on a PDF page."""

    stamp_name: str
    page_index: int
    x: float
    y: float
    stamp_width: float
    stamp_height: float
    visual_width: float
    visual_height: float
    source: str = "fixed"
    match: Optional[TextMatch] = None
    auto_detect_fallback: bool = False

    @property
    def page_1based(self) -> int:
        return self.page_index + 1


@dataclass
class StampSigningPlan:
    """Resolved plan for a single stamp."""

    stamp_name: str
    total_pages: int
    target_pages: List[int] = field(default_factory=list)
    placements: List[PlannedPlacement] = field(default_factory=list)
    matches: List[TextMatch] = field(default_factory=list)
    skipped_pages: List[int] = field(default_factory=list)
    skipped: bool = False
    skip_reason: Optional[str] = None
    warnings: List[str] = field(default_factory=list)

    @property
    def selected_pages_1based(self) -> List[int]:
        if self.target_pages:
            return [p + 1 for p in self.target_pages]
        return sorted({p.page_1based for p in self.placements})

    def placement_for_page(self, page_index: int) -> Optional[PlannedPlacement]:
        for placement in self.placements:
            if placement.page_index == page_index:
                return placement
        return None

    def matches_for_page(self, page_index: int) -> List[TextMatch]:
        return [m for m in self.matches if m.page_index == page_index]


@dataclass
class DocumentSigningPlan:
    """Resolved plan for a document with one or more stamps."""

    pdf_path: str
    filename: str
    total_pages: int
    stamp_plans: List[StampSigningPlan] = field(default_factory=list)
    skipped: bool = False
    skip_reason: Optional[str] = None
    error: Optional[str] = None

    @property
    def placements(self) -> List[PlannedPlacement]:
        out: List[PlannedPlacement] = []
        for stamp_plan in self.stamp_plans:
            out.extend(stamp_plan.placements)
        return out

    @property
    def auto_detect_fallback(self) -> bool:
        return any(p.auto_detect_fallback for p in self.placements)


def _auto_variants(stamp: StampConfig) -> List[str]:
    if (
        stamp.placement.mode == "auto_detect"
        and stamp.placement.auto_detect
        and stamp.placement.auto_detect.name_variants
    ):
        return [v for v in stamp.placement.auto_detect.name_variants if v.strip()]
    return []


def _text_match_mode(stamp: StampConfig) -> str:
    mode = getattr(stamp.placement, "text_match_mode", "any_full") or "any_full"
    return mode if mode in VALID_TEXT_MATCH_MODES else "any_full"


def _text_occurrence_mode(stamp: StampConfig) -> str:
    mode = getattr(stamp.placement, "text_occurrence_mode", "best") or "best"
    return mode if mode in VALID_TEXT_OCCURRENCE_MODES else "best"


def _normalise_match_text(value: str) -> str:
    value = (value or "").replace("ş", "ș").replace("Ş", "Ș")
    value = value.replace("ţ", "ț").replace("Ţ", "Ț")
    value = unicodedata.normalize("NFD", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = re.sub(r"[^0-9A-Za-z]+", " ", value.lower())
    return re.sub(r"\s+", " ", value).strip()


_WEAK_PARTIAL_WORDS = {
    "prof", "univ", "doctor", "doct", "acad", "conf", "lect", "asist",
    "inginer", "data", "date", "semnatura", "semnat", "semnare",
    "director", "general", "inml", "bucuresti", "bucurestiul",
    "comisia", "comisiei", "medico", "legala", "legal", "superioara",
    "pagina", "document", "identificare",
}


def _strict_search_terms(variant: str) -> List[str]:
    """Build full-string search terms without partial-word fallback."""
    terms = set()
    base_values = _with_romanian_diacritic_alternates(variant.strip())
    for value in base_values:
        if not value:
            continue
        terms.add(value)
        terms.add(value.upper())
        terms.add(value.title())
        terms.add(value.lower())
        parts = value.split()
        if len(parts) >= 2:
            terms.add(f"{parts[0].title()} {' '.join(p.upper() for p in parts[1:])}")
            terms.add(f"{parts[0].upper()} {' '.join(p.title() for p in parts[1:])}")
    return [t for t in terms if t]


def _dedupe_locations(locations: List[NameLocation]) -> List[NameLocation]:
    out: List[NameLocation] = []
    seen = set()
    for loc in locations:
        key = (
            loc.page_num,
            round(loc.x0, 2), round(loc.y0, 2),
            round(loc.x1, 2), round(loc.y1, 2),
            _normalise_match_text(loc.variant_found),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(loc)
    return out


def _find_strict_text_locations_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
) -> List[NameLocation]:
    """Find full template strings on a page, never partial words."""
    found: List[NameLocation] = []
    seen = set()
    single_line_variants: List[str] = []

    for variant in variants:
        v = variant.strip()
        if not v:
            continue
        if "\n" in v or "\r" in v:
            found.extend(find_multiline_text_locations_on_page(page, page_num, v))
            continue
        single_line_variants.append(v)
        for term in _strict_search_terms(v):
            for rect in search_page_text(page, term):
                key = (
                    round(rect.x0, 2), round(rect.y0, 2),
                    round(rect.x1, 2), round(rect.y1, 2), term,
                )
                if key in seen:
                    continue
                seen.add(key)
                found.append(NameLocation(
                    page_num=page_num,
                    x0=rect.x0,
                    y0=rect.y0,
                    x1=rect.x1,
                    y1=rect.y1,
                    variant_found=term,
                ))

    if found:
        return found

    # Full-text fallback only confirms that the whole configured string is
    # present. It still rejects partial words such as "Bucuresti" from a
    # longer template string like "Director General Bucuresti".
    page_text = page.get_text("text")
    page_text_lower = page_text.lower()
    for variant in single_line_variants:
        for term in _strict_search_terms(variant):
            idx = page_text_lower.find(term.lower())
            if idx < 0:
                continue
            matched = page_text[idx:idx + len(term)]
            rects = search_page_text(page, matched)
            for rect in rects:
                found.append(NameLocation(
                    page_num=page_num,
                    x0=rect.x0,
                    y0=rect.y0,
                    x1=rect.x1,
                    y1=rect.y1,
                    variant_found=matched,
                ))
            if found:
                return found
    return found


def _partial_candidate_terms(variant: str) -> List[Tuple[str, str]]:
    """Return distinctive words that can safely confirm a partial OCR match."""
    candidates: List[Tuple[str, str]] = []
    seen = set()
    for raw in re.findall(r"[0-9A-Za-zÀ-ÖØ-öø-ÿĂăÂâÎîȘșŞşȚțŢţ]+", variant or ""):
        norm = _normalise_match_text(raw)
        if len(norm) < 5 or norm in _WEAK_PARTIAL_WORDS or norm in seen:
            continue
        seen.add(norm)
        candidates.append((raw, norm))
    return candidates


def _find_partial_text_locations_on_page(
    page: fitz.Page,
    page_num: int,
    variant: str,
) -> List[NameLocation]:
    """Find guarded partial matches for one configured template string.

    Partial mode is deliberately conservative: a multi-word configured string
    needs at least two distinctive words, or 60% of its distinctive words, so a
    generic single token such as "Bucuresti" cannot trigger signing.
    """
    candidates = _partial_candidate_terms(variant)
    if not candidates:
        return []

    required = 1 if len(candidates) == 1 else max(2, math.ceil(len(candidates) * 0.6))
    candidate_norms = {norm for _raw, norm in candidates}
    found_norms = set()
    locations: List[NameLocation] = []

    try:
        words = page.get_text("words")
    except Exception:
        words = []

    for word in words:
        if len(word) < 5:
            continue
        raw_word = str(word[4])
        norm = _normalise_match_text(raw_word)
        if norm not in candidate_norms:
            continue
        found_norms.add(norm)
        box = visual_rect(page, word[:4])
        locations.append(NameLocation(
            page_num=page_num,
            x0=box.x0,
            y0=box.y0,
            x1=box.x1,
            y1=box.y1,
            variant_found=raw_word,
        ))

    if len(found_norms) < required:
        return []
    return _join_words_on_same_line(_dedupe_locations(locations))


def _join_words_on_same_line(locations: List[NameLocation]) -> List[NameLocation]:
    """Neighbouring words of one configured string are a single occurrence."""
    out: List[NameLocation] = []
    for loc in sorted(locations, key=lambda item: (round(item.y0), item.x0)):
        last = out[-1] if out else None
        height = loc.y1 - loc.y0
        if (
            last is not None
            and abs(last.y0 - loc.y0) < 0.5 * height
            and -height < loc.x0 - last.x1 < 2.0 * height
        ):
            out[-1] = NameLocation(
                page_num=loc.page_num,
                x0=min(last.x0, loc.x0), y0=min(last.y0, loc.y0),
                x1=max(last.x1, loc.x1), y1=max(last.y1, loc.y1),
                variant_found=f"{last.variant_found} {loc.variant_found}",
            )
        else:
            out.append(loc)
    return out


def _collect_template_matches_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
    text_match_mode: str,
) -> Tuple[bool, List[Tuple[int, str, List[NameLocation]]], List[NameLocation], List[str]]:
    """Collect per-variant text matches for a page."""
    mode = text_match_mode if text_match_mode in VALID_TEXT_MATCH_MODES else "any_full"
    require_all = mode.startswith("all_")
    allow_partial = mode.endswith("_partial")

    per_variant_locations: List[Tuple[int, str, List[NameLocation]]] = []
    accepted: List[NameLocation] = []
    missing: List[str] = []
    for idx, variant in enumerate(variants):
        v = variant.strip()
        if not v:
            continue

        full_locs = _find_strict_text_locations_on_page(page, page_num, [v])
        if full_locs:
            full_locs = _dedupe_locations(full_locs)
            per_variant_locations.append((idx, v, full_locs))
            accepted.extend(full_locs)
            continue

        partial_locs: List[NameLocation] = []
        if allow_partial:
            partial_locs = _find_partial_text_locations_on_page(page, page_num, v)
        if partial_locs:
            partial_locs = _dedupe_locations(partial_locs)
            per_variant_locations.append((idx, v, partial_locs))
            accepted.extend(partial_locs)
        else:
            missing.append(v)

    return require_all, per_variant_locations, _dedupe_locations(accepted), missing


def _find_template_text_locations_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
    text_match_mode: str,
) -> List[NameLocation]:
    """Find template text on a page according to the configured match mode."""
    require_all, per_variant_locations, accepted, missing = _collect_template_matches_on_page(
        page, page_num, variants, text_match_mode,
    )
    if require_all and missing:
        return []
    if require_all:
        return _select_coherent_template_group(page, page_num, per_variant_locations)
    if not require_all and not accepted:
        return []
    return drop_contained_locations(accepted)


def _loc_center(loc: NameLocation) -> Tuple[float, float]:
    return ((loc.x0 + loc.x1) / 2.0, (loc.y0 + loc.y1) / 2.0)


def _template_group_is_coherent(page: fitz.Page, locs: List[NameLocation]) -> bool:
    """Reject groups assembled from unrelated page/header/body matches."""
    if len(locs) <= 1:
        return True
    centers = [_loc_center(loc) for loc in locs]
    xs = [pt[0] for pt in centers]
    ys = [pt[1] for pt in centers]
    x_span = max(xs) - min(xs)
    y_span = max(ys) - min(ys)
    max_y_span = max(120.0, min(145.0, page.rect.height * 0.16))
    max_x_span = max(220.0, page.rect.width * 0.48)
    return y_span <= max_y_span and x_span <= max_x_span


def _select_coherent_template_group(
    page: fitz.Page,
    page_num: int,
    per_variant_locations: List[Tuple[int, str, List[NameLocation]]],
) -> List[NameLocation]:
    groups = _select_coherent_template_groups(
        page, page_num, per_variant_locations, best_first=True,
    )
    return groups[0] if groups else []


def _select_coherent_template_groups(
    page: fitz.Page,
    page_num: int,
    per_variant_locations: List[Tuple[int, str, List[NameLocation]]],
    *,
    best_first: bool,
) -> List[List[NameLocation]]:
    """Pick one local group containing every configured template string.

    For all_* match modes, the strings are intended to identify one signing
    block. A page header plus body text should not count as a valid group.
    The last configured string is used as the placement anchor; the preceding
    strings validate that the anchor belongs to the correct local block.
    """
    required = [(idx, text, locs) for idx, text, locs in per_variant_locations if text and locs]
    if not required:
        return []
    if len(required) == 1:
        groups = [[loc] for loc in _dedupe_locations(required[0][2])]
        if best_first:
            groups.sort(
                key=lambda group: score_location_composite(page, group[0], page_num, 0),
                reverse=True,
            )
        else:
            groups.sort(key=lambda group: (group[0].y0, group[0].x0))
        return groups

    _anchor_idx, _anchor_text, anchor_locs = required[-1]
    other_sets = required[:-1]
    candidates: List[Tuple[float, List[NameLocation]]] = []
    seen_groups = set()

    for anchor in anchor_locs:
        ax, ay = _loc_center(anchor)
        group = [anchor]
        for _idx, _text, locs in other_sets:
            def _distance_to_anchor(loc: NameLocation) -> float:
                cx, cy = _loc_center(loc)
                # Vertical proximity matters most for signature blocks.
                return abs(cy - ay) * 3.0 + abs(cx - ax)

            group.append(min(locs, key=_distance_to_anchor))

        if not _template_group_is_coherent(page, group):
            continue

        group = _dedupe_locations(group)
        group_key = tuple(
            sorted(
                (
                    round(loc.x0, 2), round(loc.y0, 2),
                    round(loc.x1, 2), round(loc.y1, 2),
                    _normalise_match_text(loc.variant_found),
                )
                for loc in group
            )
        )
        if group_key in seen_groups:
            continue
        seen_groups.add(group_key)

        centers = [_loc_center(loc) for loc in group]
        x_span = max(x for x, _y in centers) - min(x for x, _y in centers)
        y_span = max(y for _x, y in centers) - min(y for _x, y in centers)
        score = score_location_composite(page, anchor, page_num, 0)
        score -= y_span * 0.05
        score -= x_span * 0.01
        candidates.append((score, group))

    if not candidates:
        return []

    if best_first:
        candidates.sort(key=lambda item: item[0], reverse=True)
    else:
        candidates.sort(key=lambda item: (item[1][0].y0, item[1][0].x0))
    # Keep the anchor first in each group; callers use group[0] as the
    # placement point for all_* template matching.
    return [group for _score, group in candidates]


def _find_template_text_location_groups_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
    text_match_mode: str,
) -> List[List[NameLocation]]:
    require_all, per_variant_locations, accepted, missing = _collect_template_matches_on_page(
        page, page_num, variants, text_match_mode,
    )
    if require_all and missing:
        return []
    if require_all:
        return _select_coherent_template_groups(
            page, page_num, per_variant_locations, best_first=False,
        )
    return [[loc] for loc in sorted(drop_contained_locations(accepted), key=lambda loc: (loc.y0, loc.x0))]


def _find_pages_with_template_text(
    pdf_path: str,
    variants: List[str],
    text_match_mode: str,
) -> List[int]:
    """Return pages matching the configured template text mode."""
    doc = fitz.open(pdf_path)
    try:
        pages: List[int] = []
        for page_num in range(len(doc)):
            if _find_template_text_locations_on_page(
                doc[page_num], page_num, variants, text_match_mode,
            ):
                pages.append(page_num)
        return pages
    finally:
        doc.close()


def find_template_text_location_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
    total_pages: int,
    text_match_mode: str = "any_full",
) -> Tuple[Optional[NameLocation], List[NameLocation]]:
    locations = _find_template_text_locations_on_page(
        page, page_num, variants, text_match_mode,
    )
    if not locations:
        return None, []
    mode = text_match_mode if text_match_mode in VALID_TEXT_MATCH_MODES else "any_full"
    if mode.startswith("all_"):
        return locations[0], locations
    if len(locations) == 1:
        return locations[0], locations

    scored = [
        (score_location_composite(page, loc, page_num, total_pages), loc)
        for loc in locations
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1], locations


def find_template_text_placement_locations_on_page(
    page: fitz.Page,
    page_num: int,
    variants: List[str],
    total_pages: int,
    text_match_mode: str = "any_full",
    text_occurrence_mode: str = "best",
) -> Tuple[List[NameLocation], List[NameLocation]]:
    """Return one or more placement anchors plus locations to highlight."""
    occurrence_mode = (
        text_occurrence_mode
        if text_occurrence_mode in VALID_TEXT_OCCURRENCE_MODES
        else "best"
    )
    if occurrence_mode != "all_valid":
        best, all_locs = find_template_text_location_on_page(
            page, page_num, variants, total_pages, text_match_mode,
        )
        return ([best] if best is not None else []), all_locs

    groups = _find_template_text_location_groups_on_page(
        page, page_num, variants, text_match_mode,
    )
    anchors = [group[0] for group in groups if group]
    all_locs = _dedupe_locations([loc for group in groups for loc in group])
    return anchors, all_locs


def _fixed_position(stamp: StampConfig, page: fitz.Page,
                    stamp_w: float, stamp_h: float) -> Tuple[float, float]:
    fp = stamp.placement.fixed
    pw = page.rect.width
    ph = page.rect.height

    if "left" in fp.anchor:
        x = fp.margin_x
    elif "right" in fp.anchor:
        x = pw - stamp_w - fp.margin_x
    else:
        x = (pw - stamp_w) / 2

    if "top" in fp.anchor:
        y = fp.margin_y
    elif "bottom" in fp.anchor:
        y = ph - stamp_h - fp.margin_y
    else:
        y = (ph - stamp_h) / 2

    # Keep the stamp on the page: clamp to [0, page - stamp] so a wide stamp or
    # a large margin can't push it off the right/bottom edge (where it would be
    # silently clipped). When the stamp is larger than the page, pin to 0.
    x = min(max(0.0, x), max(0.0, pw - stamp_w))
    y = min(max(0.0, y), max(0.0, ph - stamp_h))
    return x, y


def _stamp_bounds(
    stamp: StampConfig,
    filename: str,
    total_pages: int,
    timestamp: datetime,
    extra_vars: Optional[Dict[str, str]],
    assets_dir: str,
) -> Tuple[float, float, float, float]:
    resolver = VariableResolver(
        filename=filename,
        total_pages=total_pages,
        timestamp=timestamp,
        extra_vars=extra_vars or {},
    )
    renderer = StampRenderer(stamp, resolver, assets_dir)
    stamp_w, stamp_h = renderer._calculate_stamp_bounds()

    rotation = getattr(stamp, "rotation", 0) or 0
    if rotation and rotation % 360 != 0:
        rad = math.radians(rotation)
        cos_a, sin_a = abs(math.cos(rad)), abs(math.sin(rad))
        margin = 10
        tw, th = stamp_w + margin * 2, stamp_h + margin * 2
        visual_w = tw * cos_a + th * sin_a
        visual_h = tw * sin_a + th * cos_a
    else:
        visual_w, visual_h = stamp_w, stamp_h

    return stamp_w, stamp_h, visual_w, visual_h


def get_target_pages_for_stamp(
    stamp: StampConfig,
    total_pages: int,
    pdf_path: str = "",
) -> Tuple[List[int], Optional[str]]:
    """Return 0-based target pages and an optional strict skip reason."""
    page_mode = stamp.placement.page
    total_pages = max(0, total_pages)
    if total_pages <= 0:
        return [], tr("signer_no_pages") if tr("signer_no_pages") != "signer_no_pages" else "No pages"

    if page_mode == "first":
        return [0], None
    if page_mode == "last":
        return [total_pages - 1], None
    if page_mode == "all":
        return list(range(total_pages)), None
    if page_mode == "custom" and stamp.placement.page_number is not None:
        pn = stamp.placement.page_number - 1
        if 0 <= pn < total_pages:
            return [pn], None
        return [], tr("skip_reason_page_missing", page=pn + 1, total=total_pages)
    if page_mode == "custom_selection" and stamp.placement.selected_pages:
        pages = sorted(
            pg - 1
            for pg in stamp.placement.selected_pages
            if 1 <= pg <= total_pages
        )
        if not pages:
            wanted = ", ".join(str(pg) for pg in sorted(stamp.placement.selected_pages))
            return [], tr("skip_reason_page_missing", page=wanted, total=total_pages)
        return pages, None
    if page_mode == "text_pages":
        # The texts choose the pages even when the position on them is fixed.
        variants = [
            v for v in (stamp.placement.auto_detect.name_variants or []) if v.strip()
        ] if stamp.placement.auto_detect else []
        if not variants or not pdf_path:
            return [], tr("skip_reason_template_string_not_found")
        pages = _find_pages_with_template_text(pdf_path, variants, _text_match_mode(stamp))
        if pages:
            log.info("text_pages: found string on pages %s", [p + 1 for p in pages])
            return pages, None
        return [], tr("skip_reason_template_string_not_found")
    if page_mode == "best_match":
        if stamp.placement.mode == "auto_detect":
            variants = _auto_variants(stamp)
            if not variants or not pdf_path:
                return [], tr("skip_reason_name_not_found")
            try:
                best_loc, _all_locs, _multiple = find_best_name_location_in_pdf(
                    pdf_path, variants,
                )
            except Exception as exc:
                log.warning("best_match page lookup failed: %s", exc)
                return [], str(exc)
            if best_loc is not None:
                log.info("best_match: selected page %s", best_loc.page_num + 1)
                return [best_loc.page_num], None
            return [], tr("skip_reason_name_not_found")
        return [0], None

    return [0], None


def _best_for_selected_pages(
    pdf_path: str,
    target_pages: List[int],
    variants: List[str],
    total_pages: int,
) -> Optional[NameLocation]:
    best_score = -1.0
    best_loc = None
    doc = fitz.open(pdf_path)
    try:
        for pn in target_pages:
            loc, _all, _multiple = find_best_name_location_on_page(
                pdf_path, pn, variants, total_pages=total_pages,
            )
            if loc is None:
                continue
            score = score_location_composite(doc[pn], loc, pn, total_pages)
            if score > best_score:
                best_score = score
                best_loc = loc
    finally:
        doc.close()
    return best_loc


def resolve_stamp_plan(
    pdf_path: str,
    stamp: StampConfig,
    *,
    filename: str = "",
    total_pages: Optional[int] = None,
    timestamp: Optional[datetime] = None,
    extra_vars: Optional[Dict[str, str]] = None,
    assets_dir: str = "",
) -> StampSigningPlan:
    """Resolve pages, placements and text highlights for a stamp."""
    filename = filename or os.path.basename(pdf_path)
    timestamp = timestamp or datetime.now()

    doc = fitz.open(pdf_path)
    try:
        total = len(doc) if total_pages is None else total_pages
        plan = StampSigningPlan(stamp_name=stamp.name, total_pages=total)
        stamp_w, stamp_h, visual_w, visual_h = _stamp_bounds(
            stamp, filename, total, timestamp, extra_vars, assets_dir,
        )

        target_pages, skip_reason = get_target_pages_for_stamp(stamp, total, pdf_path)
        plan.target_pages = list(target_pages)
        if skip_reason and not target_pages:
            plan.skipped = True
            plan.skip_reason = skip_reason
            return plan

        variants = _auto_variants(stamp)
        global_best: Optional[NameLocation] = None

        if stamp.placement.mode == "auto_detect" and variants:
            try:
                if (
                    stamp.placement.page == "custom_selection"
                    and len(target_pages) > 1
                ):
                    global_best = _best_for_selected_pages(
                        pdf_path, target_pages, variants, total,
                    )
                    if global_best is not None:
                        plan.target_pages = [global_best.page_num]
                        target_pages = plan.target_pages
            except Exception as exc:
                plan.warnings.append(str(exc))
                log.warning("signing plan best-match lookup failed: %s", exc)

        all_target_pages = list(target_pages)
        for pn in all_target_pages:
            if pn < 0 or pn >= total:
                continue
            page = doc[pn]
            page_1based = pn + 1

            override = stamp.placement.get_position_for_page(page_1based)
            if override is not None:
                x, y = override
                plan.placements.append(PlannedPlacement(
                    stamp_name=stamp.name,
                    page_index=pn,
                    x=x,
                    y=y,
                    stamp_width=stamp_w,
                    stamp_height=stamp_h,
                    visual_width=visual_w,
                    visual_height=visual_h,
                    source="override",
                ))
                continue

            if stamp.placement.mode == "auto_detect":
                if not variants:
                    x, y = _fixed_position(stamp, page, visual_w, visual_h)
                    plan.placements.append(PlannedPlacement(
                        stamp_name=stamp.name,
                        page_index=pn,
                        x=x,
                        y=y,
                        stamp_width=stamp_w,
                        stamp_height=stamp_h,
                        visual_width=visual_w,
                        visual_height=visual_h,
                        source="fixed_fallback",
                        auto_detect_fallback=True,
                    ))
                    continue

                if stamp.placement.page == "text_pages":
                    placement_locs, all_locs = find_template_text_placement_locations_on_page(
                        page,
                        pn,
                        variants,
                        total,
                        _text_match_mode(stamp),
                        _text_occurrence_mode(stamp),
                    )
                elif global_best is not None and pn == global_best.page_num:
                    placement_locs = [global_best]
                    # Highlight all occurrences on this page (not just the chosen
                    # best) — the previous `global_matches` was never populated,
                    # so only one highlight ever showed.
                    try:
                        _b, all_locs, _m = find_best_name_location_on_page(
                            pdf_path, pn, variants, total_pages=total,
                        )
                        if not all_locs:
                            all_locs = [global_best]
                    except Exception:
                        all_locs = [global_best]
                else:
                    try:
                        best_loc, all_locs, _multiple = find_best_name_location_on_page(
                            pdf_path, pn, variants, total_pages=total,
                        )
                        placement_locs = [best_loc] if best_loc is not None else []
                    except Exception as exc:
                        plan.warnings.append(str(exc))
                        log.warning("signing plan lookup failed on page %s: %s", pn + 1, exc)
                        placement_locs, all_locs = [], []

                plan.matches.extend(TextMatch.from_location(loc) for loc in all_locs)

                if not placement_locs:
                    if len(all_target_pages) > 1:
                        plan.skipped_pages.append(page_1based)
                        continue
                    x, y = _fixed_position(stamp, page, visual_w, visual_h)
                    plan.placements.append(PlannedPlacement(
                        stamp_name=stamp.name,
                        page_index=pn,
                        x=x,
                        y=y,
                        stamp_width=stamp_w,
                        stamp_height=stamp_h,
                        visual_width=visual_w,
                        visual_height=visual_h,
                        source="fixed_fallback",
                        auto_detect_fallback=True,
                    ))
                    plan.warnings.append(tr("skip_reason_name_not_found"))
                    continue

                for best_loc in placement_locs:
                    _page, x, y = calculate_stamp_position(
                        best_loc,
                        side=stamp.placement.auto_detect.side,
                        offset_x=stamp.placement.auto_detect.offset_x,
                        offset_y=stamp.placement.auto_detect.offset_y,
                        stamp_width=visual_w,
                        stamp_height=visual_h,
                        page_width=page.rect.width,
                        page_height=page.rect.height,
                    )
                    plan.placements.append(PlannedPlacement(
                        stamp_name=stamp.name,
                        page_index=pn,
                        x=x,
                        y=y,
                        stamp_width=stamp_w,
                        stamp_height=stamp_h,
                        visual_width=visual_w,
                        visual_height=visual_h,
                        source="auto_detect",
                        match=TextMatch.from_location(best_loc),
                    ))
            else:
                x, y = _fixed_position(stamp, page, visual_w, visual_h)
                plan.placements.append(PlannedPlacement(
                    stamp_name=stamp.name,
                    page_index=pn,
                    x=x,
                    y=y,
                    stamp_width=stamp_w,
                    stamp_height=stamp_h,
                    visual_width=visual_w,
                    visual_height=visual_h,
                    source="fixed",
                ))

        if not plan.placements:
            plan.skipped = True
            plan.skip_reason = (
                tr("skip_reason_template_string_not_found")
                if stamp.placement.page == "text_pages"
                else tr("skip_reason_name_not_found")
            )
        return plan
    finally:
        doc.close()


def resolve_document_plan(
    pdf_path: str,
    doc_config: DocumentConfig,
    *,
    timestamp: Optional[datetime] = None,
    assets_dir: str = "",
) -> DocumentSigningPlan:
    """Resolve a full document signing plan without modifying the file."""
    filename = os.path.basename(pdf_path)
    try:
        doc = fitz.open(pdf_path)
        total_pages = len(doc)
        doc.close()
    except Exception as exc:
        return DocumentSigningPlan(
            pdf_path=pdf_path,
            filename=filename,
            total_pages=0,
            skipped=False,
            error=str(exc),
        )

    active_entries = [entry for entry in doc_config.stamps if entry.enabled]
    plan = DocumentSigningPlan(
        pdf_path=pdf_path,
        filename=filename,
        total_pages=total_pages,
    )
    if not active_entries:
        plan.skipped = True
        plan.skip_reason = tr("signer_no_active_stamp")
        return plan

    timestamp = timestamp or datetime.now()
    extra_vars = getattr(doc_config.signing, "extra_variables", None) or {}
    for entry in active_entries:
        stamp_plan = resolve_stamp_plan(
            pdf_path,
            entry.stamp_config,
            filename=filename,
            total_pages=total_pages,
            timestamp=timestamp,
            extra_vars=extra_vars,
            assets_dir=assets_dir,
        )
        plan.stamp_plans.append(stamp_plan)

    if not plan.placements:
        plan.skipped = True
        reasons = [sp.skip_reason for sp in plan.stamp_plans if sp.skip_reason]
        plan.skip_reason = reasons[0] if reasons else tr("skip_reason_name_not_found")
    return plan
