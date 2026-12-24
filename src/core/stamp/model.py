"""
SignPDF — Stamp Configuration Data Model
Defines all configurable properties for a signature stamp.
"""
from __future__ import annotations
import json
import copy
import logging
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Tuple, Literal
from pathlib import Path

logger = logging.getLogger(__name__)

VALID_TEXT_MATCH_MODES = ("any_full", "all_full", "any_partial", "all_partial")
VALID_TEXT_OCCURRENCE_MODES = ("best", "all_valid")


# ── Container ────────────────────────────────────────────────────────────────

@dataclass
class Padding:
    top: float = 6.0
    right: float = 10.0
    bottom: float = 6.0
    left: float = 6.0

@dataclass
class BackgroundConfig:
    color: str = "#FFFFFF"
    opacity: float = 0.0

@dataclass
class BorderConfig:
    enabled: bool = False
    color: str = "#1A3380"
    width: float = 1.5
    style: str = "solid"       # solid, dashed, dotted, double
    radius: float = 4.0
    opacity: float = 1.0

@dataclass
class ShadowConfig:
    enabled: bool = False
    color: str = "#00000033"
    offset_x: float = 2.0
    offset_y: float = 2.0
    blur: float = 4.0

@dataclass
class ContainerConfig:
    padding: Padding = field(default_factory=Padding)
    background: BackgroundConfig = field(default_factory=BackgroundConfig)
    border: BorderConfig = field(default_factory=BorderConfig)
    shadow: ShadowConfig = field(default_factory=ShadowConfig)


# ── Logo ─────────────────────────────────────────────────────────────────────

@dataclass
class LogoConfig:
    enabled: bool = True
    source: str = ""                 # relative or absolute path
    source_type: str = "png"         # png, pdf, svg
    position: str = "left"           # left, right, top, bottom
    size: float = 45.0               # in points
    opacity: float = 1.0
    margin: float = 8.0              # gap between logo and text


# ── Text Lines ───────────────────────────────────────────────────────────────

@dataclass
class TextLineConfig:
    content: str = ""
    font_family: str = "Helvetica"
    font_weight: str = "normal"      # normal, bold, italic, bolditalic
    font_size: float = 8.0
    color: str = "#1A3380"
    opacity: float = 1.0

@dataclass
class TextBlockConfig:
    line_spacing: float = 1.4
    alignment: str = "left"          # left, center, right


# ── Placement ────────────────────────────────────────────────────────────────

@dataclass
class FixedPlacement:
    anchor: str = "top-left"
    margin_x: float = 30.0
    margin_y: float = 12.0

@dataclass
class AutoDetectPlacement:
    name_variants: List[str] = field(default_factory=list)
    side: str = "right"              # right, left, top, bottom
    offset_x: float = 10.0
    offset_y: float = 0.0

@dataclass
class PlacementConfig:
    mode: str = "fixed"              # fixed, auto_detect
    fixed: FixedPlacement = field(default_factory=FixedPlacement)
    auto_detect: AutoDetectPlacement = field(default_factory=AutoDetectPlacement)
    page: str = "first"              # first, last, all, custom, custom_selection, text_pages, best_match
    page_number: Optional[int] = None
    # For page == "text_pages": any/all configured strings, strict or guarded partial.
    text_match_mode: str = "any_full"
    # For page == "text_pages": best valid occurrence or every coherent occurrence.
    text_occurrence_mode: str = "best"
    # Pagini selectate explicit din preview (1-based).
    # Folosite când page == "custom_selection".
    selected_pages: List[int] = field(default_factory=list)

    # Override global (fallback pentru pagini fără override individual).
    # Setat din preview drag-and-drop când e o singură pagină selectată.
    override_x: Optional[float] = None
    override_y: Optional[float] = None

    # Override-uri per pagină (1-based page_num → [x, y]).
    # Permite poziționare diferită pe fiecare pagină a documentului.
    # Cheile sunt stringuri (JSON nu suportă chei int).
    # Ex: {"1": [100.0, 200.0], "3": [50.0, 400.0]}
    page_positions: Dict[str, List[float]] = field(default_factory=dict)

    def __post_init__(self):
        """Normalize page_positions keys to strings on construction."""
        self._normalize_page_positions()

    def _normalize_page_positions(self):
        """Convert any int keys in page_positions to str keys.

        This handles the case where page_positions may have been
        constructed programmatically with int keys instead of the
        required str keys (JSON does not support int keys).
        """
        if not self.page_positions:
            return
        normalized: Dict[str, List[float]] = {}
        for key, value in self.page_positions.items():
            str_key = str(key)
            normalized[str_key] = value
        self.page_positions = normalized

    # ── Helper methods ──

    def get_position_for_page(self, page_num: int) -> Optional[Tuple[float, float]]:
        """Returnează override-ul de poziție pentru o pagină specifică (1-based).

        Accepts both int and str keys robustly — tries str(page_num)
        first, then falls back to checking if the raw int exists as a key
        (defensive, in case dict was built programmatically).

        Ordinea de prioritate:
        1. page_positions[str(page_num)] — override individual per pagină
        2. page_positions[page_num] (int key fallback) — defensive lookup
        3. override_x/override_y — override global (fallback)
        4. None — fără override, se calculează din config
        """
        str_key = str(page_num)
        pos = None

        # Primary: string key lookup (canonical form)
        if str_key in self.page_positions:
            pos = self.page_positions[str_key]
        # Fallback: int key lookup (defensive — should not happen after normalization)
        elif page_num in self.page_positions:
            pos = self.page_positions[page_num]

        if pos is not None and isinstance(pos, (list, tuple)) and len(pos) >= 2:
            return (float(pos[0]), float(pos[1]))

        if self.override_x is not None and self.override_y is not None:
            return (self.override_x, self.override_y)

        return None

    def set_position_for_page(self, page_num: int, x: float, y: float):
        """Setează override-ul de poziție pentru o pagină specifică (1-based).

        Always normalizes the key to a string for JSON compatibility.
        Also removes any lingering int-typed key for the same page.
        """
        str_key = str(page_num)
        # Remove int key if it somehow exists (defensive cleanup)
        if page_num in self.page_positions and not isinstance(page_num, str):
            del self.page_positions[page_num]
        self.page_positions[str_key] = [x, y]

    def clear_position_for_page(self, page_num: int):
        """Șterge override-ul individual pentru o pagină (revine la global/calculat)."""
        self.page_positions.pop(str(page_num), None)
        # Also remove int key if present (defensive)
        self.page_positions.pop(page_num, None)

    def clear_all_positions(self):
        """Șterge toate override-urile de poziție (globale + per pagină)."""
        self.page_positions.clear()
        self.override_x = None
        self.override_y = None

    def has_per_page_positions(self) -> bool:
        """Verifică dacă există override-uri individuale per pagină."""
        return len(self.page_positions) > 0


# ── Handwritten Signature Image ──────────────────────────────────────────────

@dataclass
class HandwrittenConfig:
    """Scanned handwritten signature overlay."""
    enabled: bool = False
    image_path: str = ""            # Path to PNG/SVG with transparent background
    width: float = 80.0             # Width in points (height auto from aspect ratio)
    opacity: float = 0.85
    position: str = "above_text"    # above_text, below_text, left, right, overlay_center
    offset_x: float = 0.0
    offset_y: float = 0.0


# ── Full Stamp Config ────────────────────────────────────────────────────────

@dataclass
class StampConfig:
    """Complete configuration for a single signature stamp."""
    name: str = "Unnamed Stamp"
    version: int = 4                 # bumped for page_positions support

    container: ContainerConfig = field(default_factory=ContainerConfig)
    logo: LogoConfig = field(default_factory=LogoConfig)
    extra_logos: List[LogoConfig] = field(default_factory=list)
    handwritten: HandwrittenConfig = field(default_factory=HandwrittenConfig)
    text_lines: List[TextLineConfig] = field(default_factory=lambda: [
        TextLineConfig(content="Digitally signed by", font_weight="italic", font_size=7),
        TextLineConfig(content="{last_name} {first_name}", font_weight="bold", font_size=8),
        TextLineConfig(content="Date: {date}", font_weight="normal", font_size=7),
    ])
    text_block: TextBlockConfig = field(default_factory=TextBlockConfig)
    placement: PlacementConfig = field(default_factory=PlacementConfig)
    scale: float = 1.0
    rotation: int = 0                # degrees, 0-359
    sign_digitally: bool = True

    # ── Valid value sets for validation ──

    VALID_PLACEMENT_MODES = ("fixed", "auto_detect")
    VALID_PAGE_VALUES = (
        "first", "last", "all", "custom", "custom_selection",
        "text_pages", "best_match",
    )
    VALID_BORDER_STYLES = ("solid", "dashed", "dotted", "double")
    VALID_LOGO_POSITIONS = ("left", "right", "top", "bottom")
    VALID_FONT_WEIGHTS = ("normal", "bold", "italic", "bolditalic")
    VALID_TEXT_ALIGNMENTS = ("left", "center", "right")
    VALID_HANDWRITTEN_POSITIONS = (
        "above_text", "below_text", "left", "right", "overlay_center",
    )

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    # ── Validation ──────────────────────────────────────────────────────────

    def validate(self) -> List[str]:
        """Return a list of validation errors/warnings for this StampConfig.

        Returns an empty list when the configuration is fully valid.
        Each entry is a human-readable string describing the issue.
        """
        issues: List[str] = []

        # --- top-level fields ---
        if not self.name or not isinstance(self.name, str):
            issues.append("'name' must be a non-empty string")
        if not isinstance(self.version, int):
            issues.append("'version' must be an integer")
        if not isinstance(self.scale, (int, float)):
            issues.append("'scale' must be numeric")
        if not isinstance(self.rotation, int):
            issues.append("'rotation' must be an integer")

        # --- placement ---
        pl = self.placement
        if pl.mode not in self.VALID_PLACEMENT_MODES:
            issues.append(
                f"placement.mode '{pl.mode}' is invalid; "
                f"expected one of {self.VALID_PLACEMENT_MODES}"
            )
        if pl.page not in self.VALID_PAGE_VALUES:
            issues.append(
                f"placement.page '{pl.page}' is invalid; "
                f"expected one of {self.VALID_PAGE_VALUES}"
            )

        # --- text_lines ---
        for idx, tl in enumerate(self.text_lines):
            if not hasattr(tl, "content"):
                issues.append(f"text_lines[{idx}] is missing required 'content' field")
            elif not isinstance(tl.content, str):
                issues.append(f"text_lines[{idx}].content must be a string")

        # --- container ---
        bg = self.container.background
        if not (0.0 <= bg.opacity <= 1.0):
            issues.append(
                f"container.background.opacity {bg.opacity} out of range [0, 1]"
            )
        bdr = self.container.border
        if not (0.0 <= bdr.opacity <= 1.0):
            issues.append(
                f"container.border.opacity {bdr.opacity} out of range [0, 1]"
            )
        if bdr.width < 0:
            issues.append(
                f"container.border.width {bdr.width} must be >= 0"
            )
        if bdr.radius < 0:
            issues.append(
                f"container.border.radius {bdr.radius} must be >= 0"
            )
        if bdr.style not in self.VALID_BORDER_STYLES:
            issues.append(
                f"container.border.style '{bdr.style}' is invalid; "
                f"expected one of {self.VALID_BORDER_STYLES}"
            )

        # --- logo ---
        logo = self.logo
        if not (0.0 <= logo.opacity <= 1.0):
            issues.append(f"logo.opacity {logo.opacity} out of range [0, 1]")
        if logo.size < 0:
            issues.append(f"logo.size {logo.size} must be >= 0")
        if logo.position not in self.VALID_LOGO_POSITIONS:
            issues.append(
                f"logo.position '{logo.position}' is invalid; "
                f"expected one of {self.VALID_LOGO_POSITIONS}"
            )

        return issues

    # ── Deserialization ─────────────────────────────────────────────────────

    @classmethod
    def _validate_raw_dict(cls, d: dict) -> List[str]:
        """Validate raw dict data *before* constructing nested objects.

        Returns a list of warnings.  For each invalid field the method
        also *mutates* ``d`` in-place to replace the bad value with its
        default so that construction can proceed (graceful degradation).
        """
        warnings: List[str] = []

        # -- required fields --
        if "name" not in d or not isinstance(d.get("name"), str) or not d["name"]:
            warnings.append("Missing or invalid 'name'; defaulting to 'Unnamed Stamp'")
            d["name"] = "Unnamed Stamp"
        if "version" not in d or not isinstance(d.get("version"), int):
            warnings.append("Missing or invalid 'version'; defaulting to 4")
            d["version"] = 4

        # -- scale --
        scale = d.get("scale")
        if scale is not None and not isinstance(scale, (int, float)):
            warnings.append(
                f"'scale' must be numeric, got {type(scale).__name__}; defaulting to 1.0"
            )
            d["scale"] = 1.0

        # -- rotation --
        rotation = d.get("rotation")
        if rotation is not None and not isinstance(rotation, int):
            # attempt coercion from float
            if isinstance(rotation, float) and rotation == int(rotation):
                d["rotation"] = int(rotation)
            else:
                warnings.append(
                    f"'rotation' must be int, got {type(rotation).__name__}; defaulting to 0"
                )
                d["rotation"] = 0

        # -- placement sub-dict --
        pl = d.get("placement")
        if isinstance(pl, dict):
            mode = pl.get("mode", "fixed")
            if mode not in cls.VALID_PLACEMENT_MODES:
                warnings.append(
                    f"placement.mode '{mode}' invalid; defaulting to 'fixed'"
                )
                pl["mode"] = "fixed"

            page = pl.get("page", "first")
            if page not in cls.VALID_PAGE_VALUES:
                warnings.append(
                    f"placement.page '{page}' invalid; defaulting to 'first'"
                )
                pl["page"] = "first"

        # -- text_lines --
        tl_list = d.get("text_lines")
        if isinstance(tl_list, list):
            cleaned: list = []
            for idx, entry in enumerate(tl_list):
                if not isinstance(entry, dict):
                    warnings.append(
                        f"text_lines[{idx}] is not a dict; skipping"
                    )
                    continue
                if "content" not in entry:
                    warnings.append(
                        f"text_lines[{idx}] missing required 'content'; defaulting to ''"
                    )
                    entry["content"] = ""
                cleaned.append(entry)
            d["text_lines"] = cleaned

        # -- container sub-dicts --
        container = d.get("container")
        if isinstance(container, dict):
            bg = container.get("background")
            if isinstance(bg, dict):
                opacity = bg.get("opacity")
                if opacity is not None and (not isinstance(opacity, (int, float))
                                            or not (0.0 <= opacity <= 1.0)):
                    warnings.append(
                        f"container.background.opacity {opacity} invalid; defaulting to 0.0"
                    )
                    bg["opacity"] = 0.0

            bdr = container.get("border")
            if isinstance(bdr, dict):
                opacity = bdr.get("opacity")
                if opacity is not None and (not isinstance(opacity, (int, float))
                                            or not (0.0 <= opacity <= 1.0)):
                    warnings.append(
                        f"container.border.opacity {opacity} invalid; defaulting to 1.0"
                    )
                    bdr["opacity"] = 1.0
                width = bdr.get("width")
                if width is not None and (not isinstance(width, (int, float)) or width < 0):
                    warnings.append(
                        f"container.border.width {width} invalid; defaulting to 1.5"
                    )
                    bdr["width"] = 1.5
                radius = bdr.get("radius")
                if radius is not None and (not isinstance(radius, (int, float)) or radius < 0):
                    warnings.append(
                        f"container.border.radius {radius} invalid; defaulting to 4.0"
                    )
                    bdr["radius"] = 4.0

        # -- logo --
        logo = d.get("logo")
        if isinstance(logo, dict):
            opacity = logo.get("opacity")
            if opacity is not None and (not isinstance(opacity, (int, float))
                                        or not (0.0 <= opacity <= 1.0)):
                warnings.append(
                    f"logo.opacity {opacity} invalid; defaulting to 1.0"
                )
                logo["opacity"] = 1.0
            size = logo.get("size")
            if size is not None and (not isinstance(size, (int, float)) or size < 0):
                warnings.append(
                    f"logo.size {size} invalid; defaulting to 45.0"
                )
                logo["size"] = 45.0

        return warnings

    @classmethod
    def from_dict(cls, data: dict) -> "StampConfig":
        d = copy.deepcopy(data)

        # ── Pre-construction validation (graceful degradation) ──
        validation_warnings = cls._validate_raw_dict(d)
        for w in validation_warnings:
            logger.warning("StampConfig.from_dict validation: %s", w)

        # ── Nested reconstruction ──
        c = d.get("container", {})
        d["container"] = ContainerConfig(
            padding=Padding(**c.get("padding", {})),
            background=BackgroundConfig(**c.get("background", {})),
            border=BorderConfig(**c.get("border", {})),
            shadow=ShadowConfig(**c.get("shadow", {})),
        )
        d["logo"] = LogoConfig(**d.get("logo", {}))
        d["extra_logos"] = [LogoConfig(**el) for el in d.get("extra_logos", [])]
        d["handwritten"] = HandwrittenConfig(**d.get("handwritten", {}))
        d["text_lines"] = [TextLineConfig(**tl) for tl in d.get("text_lines", [])]
        d["text_block"] = TextBlockConfig(**d.get("text_block", {}))

        pl = d.get("placement", {})
        d["placement"] = PlacementConfig(
            mode=pl.get("mode", "fixed"),
            fixed=FixedPlacement(**pl.get("fixed", {})),
            auto_detect=AutoDetectPlacement(**pl.get("auto_detect", {})),
            page=pl.get("page", "first"),
            page_number=pl.get("page_number"),
            text_match_mode=pl.get("text_match_mode", "any_full"),
            text_occurrence_mode=pl.get("text_occurrence_mode", "best"),
            selected_pages=pl.get("selected_pages", []),
            override_x=pl.get("override_x"),
            override_y=pl.get("override_y"),
            page_positions=pl.get("page_positions", {}),
        )

        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        d = {k: v for k, v in d.items() if k in valid_keys}
        return cls(**d)

    @classmethod
    def from_json(cls, json_str: str) -> "StampConfig":
        return cls.from_dict(json.loads(json_str))

    @classmethod
    def from_file(cls, path: str | Path) -> "StampConfig":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_json(f.read())

    def save(self, path: str | Path):
        from ..atomic_io import atomic_write_text
        atomic_write_text(path, self.to_json())

    def clone(self) -> "StampConfig":
        return StampConfig.from_dict(self.to_dict())


# ── Document-level multi-stamp config ────────────────────────────────────────

@dataclass
class DocumentStampEntry:
    order: int = 0
    enabled: bool = True
    stamp_config: StampConfig = field(default_factory=StampConfig)

@dataclass
class SigningConfig:
    reason: str = ""
    location: str = ""
    mode: str = "auto"
    p12_path: str = ""
    p12_password_saved: bool = False
    multi_sign: bool = False  # True = o semnătură digitală per ștampilă; False = una singură
    enable_ltv: bool = False  # LTV (Long Term Validation) — embed CRL/OCSP in signature
    require_tsa: bool = False  # Fail instead of signing without timestamp if every TSA fails
    pades_profile: str = "standard"  # UI evidence policy used to derive TSA/LTV requirements
    invisible_signature: bool = False  # True = digital signature without a visible widget/stamp
    existing_field_name: str = ""  # sign this pre-existing empty AcroForm sig field (XFA/ForexeBug)
    extra_variables: Dict[str, str] = field(default_factory=dict)  # {title}, {org}, etc.

@dataclass
class DocumentConfig:
    stamps: List[DocumentStampEntry] = field(default_factory=list)
    signing: SigningConfig = field(default_factory=SigningConfig)

    def get_primary_stamp_index(self) -> Optional[int]:
        for i, entry in enumerate(self.stamps):
            if entry.enabled and entry.stamp_config.sign_digitally:
                return i
        return None
