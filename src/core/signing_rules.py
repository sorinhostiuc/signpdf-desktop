"""
SignPDF — Signing Rules Engine
Per-template rules: each template has its own filename patterns.
When a file arrives, all templates are checked and the one with the
highest-priority matching rule wins.
"""
from __future__ import annotations

import json
import fnmatch
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from .template.templates import SigningTemplate

log = logging.getLogger(__name__)


def normalise_filename(value: str) -> str:
    """Lower case, composed accents, comma-below instead of cedilla letters.

    macOS may store a file name with separate accents, so the same name typed
    in a rule would otherwise never match.
    """
    value = unicodedata.normalize("NFC", value or "")
    return value.translate(str.maketrans("şŞţŢ", "șȘțȚ")).lower()


def filename_matches(pattern: str, filename: str) -> bool:
    """The one matcher used by every filename rule.

    Plain text means "contains"; ``*`` and ``?`` are wildcards; a pattern that
    uses regular expression syntax is also tried as a regular expression.
    """
    name = normalise_filename(filename)
    wanted = normalise_filename(pattern).strip()
    if not wanted:
        return False
    if wanted in name:
        return True
    if ("*" in wanted or "?" in wanted) and fnmatch.fnmatchcase(name, f"*{wanted}*"):
        return True
    if re.search(r"[\\\[\](){}|^$+]|\.[*?]", pattern):
        try:
            return re.search(
                unicodedata.normalize("NFC", pattern), name, re.IGNORECASE) is not None
        except re.error:
            return False
    return False


@dataclass
class SigningRule:
    """A filename pattern that triggers a template."""
    id: str = ""
    pattern: str = ""           # e.g. "factura", "contract_*"
    priority: int = 0           # higher = checked first
    enabled: bool = True

    # Legacy fields (kept for backward compat with old JSON)
    template_id: str = ""
    match_mode: str = "substring"

    def __post_init__(self) -> None:
        if not self.id:
            self.id = str(uuid.uuid4())[:8]

    def matches(self, filename: str) -> bool:
        """Check if this rule matches the given filename.

        Smart matching (case-insensitive, "contains" semantics throughout):
        - If pattern contains * or ? → glob matching, but anchored as a
          *contains* test so it stays consistent with the substring branch:
          ``report*`` matches ``2024_report.pdf`` (just like the plain
          substring ``report`` does), not only names that start with "report".
          A user who wants whole-name anchoring can still write explicit
          wildcards (e.g. ``invoice_*.pdf``), which keep working.
        - Otherwise → substring matching.
        """
        if not self.enabled or not self.pattern:
            return False
        return filename_matches(self.pattern, filename)

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "pattern": self.pattern,
                "priority": self.priority, "enabled": self.enabled}

    @classmethod
    def from_dict(cls, data: dict) -> "SigningRule":
        return cls(
            id=data.get("id", ""),
            pattern=data.get("pattern", ""),
            priority=data.get("priority", 0),
            enabled=data.get("enabled", True),
            template_id=data.get("template_id", ""),
            match_mode=data.get("match_mode", "substring"),
        )


@dataclass
class ConditionalRule:
    """A per-filename condition inside a template that overrides placement/stamp.

    When a template has conditional_rules, the auto-sign queue evaluates each
    filename against them. The highest-priority match wins and its non-None
    fields override the base template settings.
    """
    id: str = ""
    pattern: str = ""               # filename pattern (glob or substring)
    priority: int = 0               # higher = checked first
    enabled: bool = True
    action: str = "sign"            # "sign" | "skip"
    negate_match: bool = False      # if True, condition triggers when pattern/variants do NOT match

    # Placement overrides (None = inherit from base template)
    use_auto_detect: Optional[bool] = None
    auto_detect_side: Optional[str] = None      # right, left, top, bottom
    auto_detect_offset_x: Optional[float] = None
    auto_detect_offset_y: Optional[float] = None
    fixed_anchor: Optional[str] = None
    fixed_margin_x: Optional[float] = None
    fixed_margin_y: Optional[float] = None

    stamp_name: Optional[str] = None            # override stamp per condition
    scale: Optional[float] = None
    page_selection: Optional[str] = None
    name_variants: Optional[List[str]] = None   # filename substrings to match
    string_variants: Optional[List[str]] = None # text to search inside PDF content

    def __post_init__(self) -> None:
        if not self.id:
            self.id = str(uuid.uuid4())[:8]

    def matches(self, filename: str, pdf_path: str = "") -> bool:
        """Check if this rule matches the given filename and/or PDF content.

        Fields used for matching:
        - name_variants: substrings searched in the FILENAME.
          If ANY variant is found in the filename → filename matches.
        - string_variants: text searched INSIDE the PDF content.
          If ANY variant is found on any page → PDF content matches.
        - pattern: human-readable label only; NOT used for matching.

        Combination logic:
        - If only name_variants is set → filename must match.
        - If only string_variants is set → PDF content must match.
        - If BOTH are set → BOTH must match (AND logic).
        - If NEITHER is set → rule does not match.
        - If negate_match is True, the result is inverted:
          the rule triggers when the condition is NOT met.
        """
        if not self.enabled:
            return False
        has_name_variants = bool(self.name_variants)
        has_string_variants = bool(self.string_variants)

        if not has_name_variants and not has_string_variants:
            return False

        positive_match = True
        _fail_reason = ""

        # Check name_variants against filename (ANY variant = match)
        if has_name_variants:
            name = normalise_filename(filename)
            if not any(
                v.strip() and normalise_filename(v) in name for v in self.name_variants
            ):
                positive_match = False
                _fail_reason = (f"no filename variant from {self.name_variants} "
                                f"found in '{filename}'")

        # Check string_variants inside PDF content (ANY variant = match)
        if positive_match and has_string_variants and pdf_path:
            try:
                from .name_finder import find_pages_with_name
                pages = find_pages_with_name(pdf_path, self.string_variants)
                if not pages:
                    positive_match = False
                    _fail_reason = f"string_variants {self.string_variants} not found in PDF"
            except Exception as e:
                # Unknown is not the same as "text is missing": a negated rule
                # must not fire on a document that could not be read.
                log.warning(f"string_variants search failed: {e}")
                return False
        elif has_string_variants and not pdf_path:
            # No pdf_path → can't verify string_variants.
            if not has_name_variants:
                positive_match = False
                _fail_reason = "no pdf_path to verify string_variants"

        result = (not positive_match) if self.negate_match else positive_match
        if not result and _fail_reason:
            log.debug(f"[MATCH] Rule '{self.pattern}' → no match: {_fail_reason}")
        return result

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "id": self.id, "pattern": self.pattern,
            "priority": self.priority, "enabled": self.enabled,
            "action": self.action,
            "negate_match": self.negate_match,
        }
        # Only include non-None overrides
        for attr in (
            "use_auto_detect", "auto_detect_side",
            "auto_detect_offset_x", "auto_detect_offset_y",
            "fixed_anchor", "fixed_margin_x", "fixed_margin_y",
            "stamp_name", "scale", "page_selection", "name_variants",
            "string_variants",
        ):
            val = getattr(self, attr)
            if val is not None:
                d[attr] = val
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "ConditionalRule":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)


def find_matching_conditional_rule(
    filename: str,
    conditional_rules: List[dict],
    pdf_path: str = "",
) -> Optional[ConditionalRule]:
    """Find the best matching conditional rule for a filename.

    Args:
        filename: The filename to match against.
        conditional_rules: List of conditional rule dicts from a template.
        pdf_path: Optional path to PDF file for string_variants content search.

    Returns:
        The highest-priority matching ConditionalRule, or None.
    """
    best: Optional[ConditionalRule] = None
    for rd in conditional_rules:
        rule = ConditionalRule.from_dict(rd) if isinstance(rd, dict) else rd
        matched = rule.matches(filename, pdf_path=pdf_path)
        if not matched:
            log.debug(
                f"[COND-MATCH] Rule '{rule.pattern}' (id={rule.id}) did NOT match "
                f"filename='{filename}' (enabled={rule.enabled}, "
                f"negate={rule.negate_match}, "
                f"name_variants={rule.name_variants}, "
                f"string_variants={rule.string_variants})"
            )
        else:
            log.info(
                f"[COND-MATCH] Rule '{rule.pattern}' (id={rule.id}) MATCHED "
                f"filename='{filename}' (side={rule.auto_detect_side}, "
                f"offset_x={rule.auto_detect_offset_x}, "
                f"page_sel={rule.page_selection}, scale={rule.scale})"
            )
            if best is None or rule.priority > best.priority:
                best = rule
    if best:
        log.info(
            f"Conditional rule matched: '{best.pattern}' (action={best.action}) "
            f"for '{filename}'"
        )
    else:
        log.info(f"[COND-MATCH] No conditional rule matched for '{filename}'")
    return best


def find_matching_template(filename: str, templates: dict, pdf_path: str = "") -> Optional[str]:
    """Find best matching template for a filename based on per-template rules.

    Checks both legacy ``rules`` and ``conditional_rules`` for backward
    compatibility (patterns were merged from rules into conditional_rules).

    Args:
        filename: The filename to match against.
        templates: Dict[str, SigningTemplate] — all loaded templates.
        pdf_path: Optional full path to the PDF for string_variants content search.

    Returns:
        Template ID of the best match, or None.
    """
    best_rule = None
    best_template_id = None
    for tid, tmpl in templates.items():
        # Legacy rules
        for rule_dict in getattr(tmpl, 'rules', []) or []:
            rule = SigningRule.from_dict(rule_dict) if isinstance(rule_dict, dict) else rule_dict
            if rule.matches(filename):
                if best_rule is None or rule.priority > best_rule.priority:
                    best_rule = rule
                    best_template_id = tid
        # Conditional rules also act as template-selectors
        for cr_dict in getattr(tmpl, 'conditional_rules', []) or []:
            cr = ConditionalRule.from_dict(cr_dict) if isinstance(cr_dict, dict) else cr_dict
            if cr.matches(filename, pdf_path=pdf_path):
                as_rule = SigningRule(
                    id=cr.id, pattern=cr.pattern,
                    priority=cr.priority, enabled=cr.enabled,
                )
                if best_rule is None or as_rule.priority > best_rule.priority:
                    best_rule = as_rule
                    best_template_id = tid
    if best_rule:
        log.info(f"Rule matched: '{best_rule.pattern}' -> template '{best_template_id}' for '{filename}'")
    return best_template_id


# ── Legacy support (for migrating old global rules) ─────────────────────────

def load_signing_rules(app_dir: Path) -> List[SigningRule]:
    """Load legacy global signing rules from ~/.signpdf/signing_rules.json."""
    rules_path = app_dir / "signing_rules.json"
    if not rules_path.exists():
        return []
    try:
        with open(rules_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        rules = [SigningRule.from_dict(item) for item in data]
        log.info(f"Loaded {len(rules)} legacy signing rule(s) from {rules_path}")
        return rules
    except Exception as e:
        log.warning(f"Failed to load signing rules: {e}")
        return []


def save_signing_rules(app_dir: Path, rules: List[SigningRule]) -> None:
    """Save signing rules to ~/.signpdf/signing_rules.json (legacy)."""
    rules_path = app_dir / "signing_rules.json"
    try:
        from .atomic_io import atomic_write_json
        data = [asdict(r) for r in rules]
        atomic_write_json(rules_path, data)
        log.info(f"Saved {len(rules)} signing rule(s) to {rules_path}")
    except Exception as e:
        log.error(f"Failed to save signing rules: {e}")


def migrate_global_rules_to_templates(app_dir: Path, templates: Dict[str, Any]) -> bool:
    """Migrate old global signing_rules.json into per-template rules.

    For each old rule, find the referenced template and add the pattern
    to that template's rules list. Returns True if migration happened.
    """
    old_rules = load_signing_rules(app_dir)
    if not old_rules:
        return False

    migrated = 0
    for old_rule in old_rules:
        tid = old_rule.template_id
        if tid and tid in templates:
            tmpl = templates[tid]
            existing_patterns = {r.get("pattern", "") for r in (tmpl.rules or [])}
            if old_rule.pattern not in existing_patterns:
                tmpl.rules.append(old_rule.to_dict())
                migrated += 1

    if migrated > 0:
        log.info(f"Migrated {migrated} global rule(s) into templates")
        # Rename old file to signal migration done
        rules_path = app_dir / "signing_rules.json"
        backup_path = app_dir / "signing_rules.json.migrated"
        try:
            rules_path.rename(backup_path)
        except Exception:
            pass

    return migrated > 0
