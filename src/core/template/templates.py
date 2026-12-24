"""
SignPDF — Signing Templates
Predefined workflow configurations (stamp + signing mode + options)
that can be applied with one click.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional

from ..config import get_app_dir, official_stamp_name
from ..i18n import tr
from ..signing_rules import filename_matches

log = logging.getLogger(__name__)


@dataclass
class SigningTemplate:
    """A complete signing workflow preset."""
    id: str = ""
    name: str = ""
    description: str = ""
    builtin: bool = False  # True for system templates, False for user-created

    # Which stamp to use (by name)
    stamp_name: str = ""

    # Signing mode: auto, pkcs11, p12, visual_only
    signing_mode: str = "auto"

    # Page selection: first, last, all, custom, custom_selection, text_pages, best_match
    page_selection: str = "all"
    page_number: int = 0  # 1-based, used when page_selection == "custom"
    selected_pages: List[int] = field(default_factory=list)  # 1-based

    # Output options
    output_dir: str = ""  # empty = same location as input

    # Auto-detect name placement
    use_auto_detect: bool = False
    auto_detect_side: str = "right"  # right, left, top, bottom
    auto_detect_offset_x: float = 10.0
    auto_detect_offset_y: float = 0.0

    # Fixed placement (when use_auto_detect is False)
    fixed_anchor: str = "bottom-right"  # top-left, top-right, bottom-left, bottom-right, center
    fixed_margin_x: float = 40.0
    fixed_margin_y: float = 40.0

    # Name variants for auto-detect (search strings in PDF)
    name_variants: List[str] = field(default_factory=list)
    # Matching behavior for page_selection == "text_pages".
    text_match_mode: str = "any_full"
    # Occurrence behavior for page_selection == "text_pages": best or all_valid.
    text_occurrence_mode: str = "best"

    # Stamp scale (1.0 = 100%, range 0.1 - 3.0)
    scale: float = 1.0
    # Stamp rotation in degrees. None keeps the stamp's own saved rotation.
    rotation: Optional[int] = None

    # Per-template signing rules (filename patterns that trigger this template)
    # Each dict: {"pattern": "factura", "priority": 10, "enabled": True}
    rules: List[dict] = field(default_factory=list)

    # Conditional rules: per-filename placement/stamp overrides within this template.
    # Each dict: {"pattern": "aviz", "priority": 10, "action": "sign",
    #             "auto_detect_side": "bottom", ...}
    conditional_rules: List[dict] = field(default_factory=list)

    # Logo (for display and auto-suggest in stamp designer)
    logo_path: str = ""

    # Batch options
    show_preview: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SigningTemplate":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)

    def clone(self) -> "SigningTemplate":
        return SigningTemplate.from_dict(self.to_dict())


def _templates_dir() -> Path:
    d = get_app_dir() / "templates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _make_id(name: str) -> str:
    slug = name.strip().lower()
    for ch in " .,-":
        slug = slug.replace(ch, "_")
    slug = "".join(c for c in slug if c.isalnum() or c == "_")
    while "__" in slug:
        slug = slug.replace("__", "_")
    return slug.strip("_") or "template"


def unique_template_id(name: str) -> str:
    """An id that no existing template uses, so a new one never replaces it."""
    taken = {tid.lower() for tid in load_all_templates()}
    base = _make_id(name)
    tid, number = base, 2
    while tid.lower() in taken:
        tid = f"{base}_{number}"
        number += 1
    return tid


# ── Built-in templates ────────────────────────────────────────────────────────

def get_builtin_templates() -> Dict[str, SigningTemplate]:
    """Return the predefined built-in templates."""
    templates = {}

    # 1. Batch signing (all pages, auto-detect name placement)
    batch = SigningTemplate(
        id="semnare_lot",
        name=tr("template_builtin_ml"),
        description=tr("template_builtin_ml_desc"),
        builtin=True,
        stamp_name=official_stamp_name(),
        signing_mode="auto",
        page_selection="all",
        use_auto_detect=True,
        show_preview=False,
    )
    templates[batch.id] = batch

    # 2. First-page signing (fixed position)
    first_page = SigningTemplate(
        id="semnare_prima_pagina",
        name=tr("template_builtin_acte"),
        description=tr("template_builtin_acte_desc"),
        builtin=True,
        stamp_name="Standard",
        signing_mode="auto",
        page_selection="first",
        use_auto_detect=False,
        show_preview=True,
    )
    templates[first_page.id] = first_page

    # 3. Quick minimal signing (last page only)
    minimal = SigningTemplate(
        id="semnare_rapida",
        name=tr("template_builtin_minimal"),
        description=tr("template_builtin_minimal_desc"),
        builtin=True,
        stamp_name="Compact",
        signing_mode="auto",
        page_selection="last",
        use_auto_detect=False,
        show_preview=True,
    )
    templates[minimal.id] = minimal

    return templates


# ── User templates ────────────────────────────────────────────────────────────

def load_user_templates() -> Dict[str, SigningTemplate]:
    """Load user-created templates from disk."""
    templates = {}
    for f in _templates_dir().glob("*.json"):
        try:
            with open(f, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            t = SigningTemplate.from_dict(data)
            t.builtin = False
            if not t.id:
                t.id = f.stem
            templates[t.id] = t
        except Exception as e:
            log.warning(f"Failed to load template {f}: {e}")
    return templates


def save_user_template(template: SigningTemplate):
    """Save a user template to disk."""
    if not template.id:
        template.id = unique_template_id(template.name)
    template.builtin = False
    from ..atomic_io import atomic_write_json, json_path_for
    path = json_path_for(_templates_dir(), template.name, "id", template.id)
    # Remove old files with the same id but different filename (handles renames)
    for old_file in _templates_dir().glob("*.json"):
        if old_file == path:
            continue
        try:
            with open(old_file, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if data.get("id") == template.id:
                old_file.unlink()
                log.info(f"Removed old template file after rename: {old_file}")
        except Exception:
            pass
    atomic_write_json(path, template.to_dict())
    log.info(f"Template saved: {path}")


def delete_user_template(template_id: str) -> bool:
    """Delete a user template file."""
    for f in _templates_dir().glob("*.json"):
        try:
            with open(f, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            if data.get("id") == template_id:
                f.unlink()
                log.info(f"Template deleted: {f}")
                return True
        except Exception:
            pass
    return False


def load_all_templates() -> Dict[str, SigningTemplate]:
    """Load all templates (builtin + user)."""
    templates = get_builtin_templates()
    templates.update(load_user_templates())
    return templates


# ── Template matching by filename patterns ───────────────────────────────────

def match_template_for_file(
    filename: str,
    templates: dict | list,
) -> Optional[SigningTemplate]:
    """Find the best matching template for a filename based on rules.

    *templates* can be a ``dict[str, SigningTemplate]`` (as returned by
    ``load_all_templates()``) or a plain ``list[SigningTemplate]``.

    Each template's ``rules`` list is inspected.  A rule dict looks like::

        {"pattern": "factura", "priority": 10, "enabled": True}

    The function returns the template whose highest-priority enabled rule
    matches *filename* (see ``filename_matches``), or ``None``.
    """
    if isinstance(templates, dict):
        templates = list(templates.values())

    best: Optional[SigningTemplate] = None
    best_priority: int = -1

    for t in templates:
        rules = getattr(t, "rules", None) or []
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            if not rule.get("enabled", True):
                continue
            pattern = rule.get("pattern", "")
            if not pattern:
                continue
            try:
                if filename_matches(pattern, filename):
                    priority = int(rule.get("priority", 0))
                    if priority > best_priority:
                        best = t
                        best_priority = priority
            except (TypeError, ValueError):
                continue

    return best
