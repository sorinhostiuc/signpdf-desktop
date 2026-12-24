"""
SignPDF — Application Configuration
Global settings, paths, and preset management.
"""
from __future__ import annotations
import json
import os
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import logging

from .stamp.model import (
    StampConfig, ContainerConfig, BorderConfig, BackgroundConfig, Padding,
    LogoConfig, TextBlockConfig, TextLineConfig,
    PlacementConfig, FixedPlacement, AutoDetectPlacement,
    DocumentConfig, DocumentStampEntry, SigningConfig,
)

log = logging.getLogger(__name__)


def _compatible_type(default: Any, val: Any) -> bool:
    """Return True if *val* may safely replace a field whose default is *default*.

    Guards ``AppSettings.from_dict`` against a corrupt or hostile config.json (or
    imported settings ZIP) setting a field to the wrong type — e.g. an int field
    to a dict — which would otherwise crash deep in the GUI. ``None`` defaults
    carry no type info, so anything is accepted; unknown/complex types are
    accepted best-effort.
    """
    if default is None:
        return True
    if isinstance(default, bool):
        return isinstance(val, bool)
    if isinstance(default, (int, float)):
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if isinstance(default, str):
        return isinstance(val, str)
    if isinstance(default, list):
        return isinstance(val, list)
    if isinstance(default, dict):
        return isinstance(val, dict)
    return True


# ── Watch folder configuration ────────────────────────────────────────────────

@dataclass
class WatchFolderConfig:
    """Configuration for a single watched folder."""
    folder_path: str = ""
    template_id: str = ""       # empty = use current UI template
    glob_pattern: str = "*.pdf"
    auto_sign: bool = False
    output_dir: str = ""        # empty = same folder as source
    recursive: bool = False     # scan subdirectories recursively

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Union[str, Dict[str, Any]]) -> "WatchFolderConfig":
        if isinstance(data, str):
            # Backward compat: old format was just a string path
            return cls(folder_path=data)
        return cls(
            folder_path=data.get("folder_path", ""),
            template_id=data.get("template_id", ""),
            glob_pattern=data.get("glob_pattern", "*.pdf"),
            auto_sign=data.get("auto_sign", False),
            output_dir=data.get("output_dir", ""),
            recursive=data.get("recursive", False),
        )


# ── Application directories ──────────────────────────────────────────────────

def get_app_dir() -> Path:
    """Get the application data directory (~/.signpdf/)."""
    return Path.home() / ".signpdf"

def get_stamps_dir() -> Path:
    """Get stamps directory."""
    d = get_app_dir() / "stamps"
    d.mkdir(parents=True, exist_ok=True)
    return d

def get_config_path() -> Path:
    return get_app_dir() / "config.json"

def get_assets_dir() -> str:
    """Get the bundled assets directory (inside the app package)."""
    if getattr(sys, 'frozen', False):
        # Running as PyInstaller bundle
        return os.path.join(sys._MEIPASS, "assets")
    else:
        return os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")


# ── Global settings ──────────────────────────────────────────────────────────

class AppSettings:
    """Application-wide settings."""

    def __init__(self) -> None:
        self.pkcs11_lib: str = self._default_pkcs11_lib()
        self.pkcs11_provider_id: str = "auto"
        self.pkcs11_slot: int = 0
        self.pkcs11_token_label: str = ""
        self.pkcs11_cert_label: str = ""
        self.pkcs11_key_label: str = ""
        self.pkcs11_cert_id_hex: str = ""
        self.pkcs11_key_id_hex: str = ""
        self.pin_saved: bool = False
        self.tsa_url: str = "http://timestamp.digicert.com"
        self.tsa_urls: List[str] = [
            "http://timestamp.digicert.com",
            "http://timestamp.sectigo.com",
            "http://time.certum.pl",
            "http://timestamp.globalsign.com/tsa/r6advanced1",
        ]
        self.reason: str = ""
        self.location: str = ""
        self.input_dir: str = ""
        self.output_dir: str = ""
        self.theme: str = "system"   # system, light, dark
        self.language: str = "en"
        # Language of the texts in the built-in stamps ("en" or "ro"). Installs
        # that predate this setting keep the Romanian texts they already use.
        self.stamp_language: str = "en"
        self.last_stamp: str = ""    # last used stamp name
        self.last_template_id: str = ""  # last selected signing template
        self.last_rule_pattern: str = "" # last selected filename rule
        self.name_variants: List[str] = []
        # Signing mode: auto, pkcs11, p12, cloud, visual_only
        self.signing_mode: str = "auto"
        # In Auto mode, choose which certificate source wins when both are ready.
        # token_first preserves historical behavior; p12_first lets software
        # certificates override a connected hardware token.
        self.auto_signing_preference: str = "token_first"
        # P12/PFX certificate
        self.p12_path: str = ""
        self.p12_password_saved: bool = False
        # Trust store for certificate validation
        self.trust_store_paths: List[str] = []  # extra CA certs (.pem/.crt)
        # XFA/ForexeBug forms: preferred existing signature field
        # (substring match, e.g. "ordonator"); auto-picks the field
        # without asking when it matches exactly one empty field.
        self.xfa_preferred_field_pattern: str = ""
        # XFA/ForexeBug forms: fixed approval text printed next to the
        # signature block in the form. When found in the XFA template,
        # the adjacent signature field is signed automatically.
        self.xfa_anchor_text: str = "Aprob cele prevazute in prezentul document"
        # LibreOffice path (empty = auto-detect)
        self.soffice_path: str = ""
        # Preview page format: a4_portrait, a4_landscape, letter_portrait, letter_landscape, auto
        self.preview_page_format: str = "a4_portrait"
        # Watched folders (persisted between sessions)
        self.watch_folders: List[WatchFolderConfig] = []
        # LTV (Long Term Validation) — embed CRL/OCSP in signature
        self.enable_ltv: bool = False
        # Evidence policy for certificate signatures.
        # standard = best-effort TSA, timestamp_required = fail without TSA,
        # ltv_required = force LTV + TSA, qualified_strict = strict certificate flow.
        self.pades_profile: str = "standard"
        # Guard rails for certificate-only workflows intended for qualified
        # signatures. This does not certify QES status by itself; it blocks
        # unsafe fallbacks and can require timestamp/LTV evidence.
        self.qualified_signing_enabled: bool = False
        self.qualified_require_tsa: bool = True
        self.qualified_require_ltv: bool = False
        # Default signing approach: "manual" or "template"
        self.default_sign_approach: str = "manual"
        # Manual signing output naming:
        # overwrite = replace the source PDF safely after a successful sign.
        # copy = keep the original filename in the selected output directory;
        # if no separate output directory is selected, the source PDF is
        # replaced safely after a successful sign.
        self.manual_output_mode: str = "overwrite"
        # Soft-delete: hidden default assets (by name for stamps, by id for templates)
        self.hidden_default_stamps: List[str] = []
        self.hidden_default_templates: List[str] = []
        # Visibility toggles for default assets (when False, ALL defaults are hidden)
        self.show_default_stamps: bool = True
        self.show_default_templates: bool = True
        # Recent files
        self.recent_files: List[str] = []
        self.max_recent_files: int = 20
        # UI appearance customization. Color overrides are stored per theme
        # and keyed by design token name, e.g. {"dark": {"surface-primary": "#111827"}}.
        self.ui_color_overrides: Dict[str, Dict[str, str]] = {"light": {}, "dark": {}}
        self.ui_font_family: str = ""
        self.ui_font_size_delta: int = 0
        self.ui_spacing_scale: float = 1.0
        self.ui_radius_scale: float = 1.0
        self.app_icon_color: str = "blue"
        # Closing the main window quits the application. When True it only
        # hides to the system tray instead, which leaves an invisible process
        # running: opt-in, never the default, because a window that will not
        # close on demand looks exactly like a hung app.
        self.close_to_tray: bool = False

    @staticmethod
    def _default_pkcs11_lib() -> str:
        """Auto-detect PKCS#11 library path per platform."""
        import platform as _platform
        system = _platform.system()
        if system == "Darwin":
            candidates = [
                "/usr/local/lib/libeTPkcs11.dylib",
                "/Library/Frameworks/eToken.framework/Versions/Current/libeTPkcs11.dylib",
                "/usr/local/lib/libIDPrimePKCS11.dylib",
                "/Library/OpenSC/lib/opensc-pkcs11.so",
                "/opt/homebrew/lib/opensc-pkcs11.so",
                "/usr/local/lib/libykcs11.dylib",
                "/opt/homebrew/lib/libykcs11.dylib",
            ]
        elif system == "Linux":
            candidates = [
                "/usr/lib/libeTPkcs11.so",
                "/usr/lib/x86_64-linux-gnu/libeTPkcs11.so",
                "/usr/lib/libIDPrimePKCS11.so",
                "/usr/lib/x86_64-linux-gnu/libIDPrimePKCS11.so",
                "/usr/lib/opensc-pkcs11.so",
                "/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so",
                "/usr/lib64/opensc-pkcs11.so",
                "/usr/lib/libykcs11.so",
                "/usr/lib/x86_64-linux-gnu/libykcs11.so",
            ]
        elif system == "Windows":
            candidates = [
                r"C:\Windows\System32\eTPkcs11.dll",
                r"C:\Windows\System32\IDPrimePKCS11.dll",
                r"C:\Program Files\SafeNet\Authentication\SAC\x64\eTPkcs11.dll",
                r"C:\Program Files\SafeNet\Authentication\SAC\x64\IDPrimePKCS1164.dll",
                r"C:\Program Files\OpenSC Project\OpenSC\pkcs11\opensc-pkcs11.dll",
                r"C:\Program Files\Yubico\Yubico PIV Tool\bin\libykcs11.dll",
            ]
        else:
            candidates = []
        for path in candidates:
            if os.path.isfile(path):
                return path
        # None of the known libraries exist — return empty so the token stays
        # "not configured" rather than pointing at a bogus path that produces a
        # confusing load error later.
        return ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pkcs11_lib": self.pkcs11_lib,
            "pkcs11_provider_id": self.pkcs11_provider_id,
            "pkcs11_slot": self.pkcs11_slot,
            "pkcs11_token_label": self.pkcs11_token_label,
            "pkcs11_cert_label": self.pkcs11_cert_label,
            "pkcs11_key_label": self.pkcs11_key_label,
            "pkcs11_cert_id_hex": self.pkcs11_cert_id_hex,
            "pkcs11_key_id_hex": self.pkcs11_key_id_hex,
            "pin_saved": self.pin_saved,
            "tsa_url": self.tsa_url,
            "tsa_urls": self.tsa_urls,
            "reason": self.reason,
            "location": self.location,
            "input_dir": self.input_dir,
            "output_dir": self.output_dir,
            "theme": self.theme,
            "language": self.language,
            "stamp_language": self.stamp_language,
            "last_stamp": self.last_stamp,
            "last_template_id": self.last_template_id,
            "last_rule_pattern": self.last_rule_pattern,
            "name_variants": self.name_variants,
            "signing_mode": self.signing_mode,
            "auto_signing_preference": self.auto_signing_preference,
            "p12_path": self.p12_path,
            "p12_password_saved": self.p12_password_saved,
            "trust_store_paths": self.trust_store_paths,
            "xfa_preferred_field_pattern": self.xfa_preferred_field_pattern,
            "xfa_anchor_text": self.xfa_anchor_text,
            "soffice_path": self.soffice_path,
            "preview_page_format": self.preview_page_format,
            "watch_folders": [wf.to_dict() if isinstance(wf, WatchFolderConfig) else wf
                              for wf in self.watch_folders],
            "enable_ltv": self.enable_ltv,
            "pades_profile": self.pades_profile,
            "qualified_signing_enabled": self.qualified_signing_enabled,
            "qualified_require_tsa": self.qualified_require_tsa,
            "qualified_require_ltv": self.qualified_require_ltv,
            "default_sign_approach": self.default_sign_approach,
            "manual_output_mode": self.manual_output_mode,
            "hidden_default_stamps": self.hidden_default_stamps,
            "hidden_default_templates": self.hidden_default_templates,
            "show_default_stamps": self.show_default_stamps,
            "show_default_templates": self.show_default_templates,
            "recent_files": self.recent_files,
            "max_recent_files": self.max_recent_files,
            "ui_color_overrides": self.ui_color_overrides,
            "ui_font_family": self.ui_font_family,
            "ui_font_size_delta": self.ui_font_size_delta,
            "ui_spacing_scale": self.ui_spacing_scale,
            "ui_radius_scale": self.ui_radius_scale,
            "app_icon_color": self.app_icon_color,
            "close_to_tray": self.close_to_tray,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppSettings":
        s = cls()
        for key, val in data.items():
            if key == "watch_folders" and isinstance(val, list):
                s.watch_folders = [WatchFolderConfig.from_dict(item) for item in val]
            elif hasattr(s, key):
                if _compatible_type(getattr(s, key), val):
                    setattr(s, key, val)
                else:
                    log.warning(
                        "Ignoring config key %r: expected %s, got %s",
                        key, type(getattr(s, key)).__name__, type(val).__name__,
                    )
        return s

    def save(self) -> None:
        from .atomic_io import atomic_write_json
        path = get_config_path()
        atomic_write_json(path, self.to_dict())
        log.info(f"Settings saved to {path}")

    @classmethod
    def load(cls) -> "AppSettings":
        path = get_config_path()
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                    s = cls.from_dict(raw)
                    if "stamp_language" not in raw:
                        s.stamp_language = "ro"
                    # If lib was saved empty, re-apply platform default
                    if not s.pkcs11_lib:
                        s.pkcs11_lib = cls._default_pkcs11_lib()
                    return s
            except Exception as e:
                log.warning(f"Failed to load settings: {e}")
                # The defaults returned below will be saved over this file at
                # the next change, so keep what was there.
                _keep_unreadable_config(path)
        return cls()


def _keep_unreadable_config(path: Path) -> None:
    import shutil
    backup = path.with_name("config.unreadable.json")
    counter = 2
    while backup.exists():
        backup = path.with_name(f"config.unreadable-{counter}.json")
        counter += 1
        if counter > 20:
            return
    try:
        shutil.copy2(path, backup)
        log.warning(f"Unreadable settings kept as {backup}")
    except OSError as exc:
        log.warning(f"Could not back up unreadable settings: {exc}")


# ── Stamp presets ────────────────────────────────────────────────────────────

def _stamp_language() -> str:
    """Language of the built-in stamps, read straight from the settings file."""
    path = get_config_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            return "en" if json.load(f).get("stamp_language", "ro") == "en" else "ro"
    except Exception:
        return "en"


def official_stamp_name() -> str:
    """Name of the detailed built-in stamp; saved templates refer to it."""
    return "Official" if _stamp_language() == "en" else "Oficial"


def get_builtin_presets() -> Dict[str, StampConfig]:
    """Return built-in stamp presets."""
    presets = {}
    if _stamp_language() == "en":
        signed_by, signed_caps, signed = (
            "Electronically signed by", "ELECTRONICALLY SIGNED", "Electronically signed")
        date_time = "Date: {date}  Time: {time}"
    else:
        signed_by, signed_caps, signed = (
            "Semnat electronic de", "SEMNAT ELECTRONIC", "Semnat electronic")
        date_time = "Data: {date}  Ora: {time}"

    # ── Standard (bordered, with logo placeholder) ──
    standard = StampConfig(
        name="Standard",
        container=ContainerConfig(
            border=BorderConfig(enabled=True, color="#1A3380", width=1.0),
            background=BackgroundConfig(color="#FFFFFF", opacity=0.95),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content=signed_by, font_size=7, color="#666666"),
            TextLineConfig(content="{last_name} {first_name}", font_size=9,
                           color="#1A3380", font_weight="bold"),
            TextLineConfig(content=date_time, font_size=7, color="#666666"),
        ],
        placement=PlacementConfig(
            mode="fixed",
            fixed=FixedPlacement(anchor="top-left", margin_x=30, margin_y=12),
        ),
        scale=1.0,
    )
    presets["Standard"] = standard

    # ── Transparent (no border, auto-detect placement) ──
    transparent = StampConfig(
        name="Transparent",
        container=ContainerConfig(
            border=BorderConfig(enabled=False),
            background=BackgroundConfig(opacity=0.0),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content=signed_by, font_size=7, color="#888888"),
            TextLineConfig(content="{last_name} {first_name}", font_size=9,
                           color="#1A3380", font_weight="bold"),
            TextLineConfig(content="{date} {time}", font_size=7, color="#888888"),
        ],
        placement=PlacementConfig(
            mode="auto_detect",
            auto_detect=AutoDetectPlacement(
                side="right", offset_x=20, offset_y=0
            ),
        ),
        scale=1.0,
    )
    presets["Transparent"] = transparent

    # ── Oficial (bordered, detailed, with title/org placeholders) ──
    oficial = StampConfig(
        name=official_stamp_name(),
        container=ContainerConfig(
            border=BorderConfig(enabled=True, color="#1A3380", width=1.5),
            background=BackgroundConfig(color="#FFFFFF", opacity=0.95),
            padding=Padding(top=6, bottom=6, left=10, right=10),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content=signed_caps, font_size=7,
                           color="#1A3380", font_weight="bold"),
            TextLineConfig(content="{last_name} {first_name}", font_size=10,
                           color="#1A3380", font_weight="bold"),
            TextLineConfig(content="{title}", font_size=7, color="#444444"),
            TextLineConfig(content="{organization}", font_size=7, color="#444444"),
            TextLineConfig(content=date_time, font_size=6.5,
                           color="#666666"),
        ],
        placement=PlacementConfig(
            mode="auto_detect",
            auto_detect=AutoDetectPlacement(
                side="right", offset_x=15, offset_y=0
            ),
        ),
        scale=1.0,
    )
    presets[oficial.name] = oficial

    # ── Compact (small, single-line, for tight spaces) ──
    compact = StampConfig(
        name="Compact",
        container=ContainerConfig(
            border=BorderConfig(enabled=True, color="#2980B9", width=0.5),
            background=BackgroundConfig(color="#F8F9FA", opacity=0.9),
            padding=Padding(top=3, bottom=3, left=6, right=6),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content="{last_name} {first_name} — {date}", font_size=7,
                           color="#2C3E50", font_weight="bold"),
        ],
        placement=PlacementConfig(
            mode="fixed",
            fixed=FixedPlacement(anchor="bottom-right", margin_x=20, margin_y=15),
        ),
        scale=1.0,
    )
    presets["Compact"] = compact

    # ── Minimal ──
    minimal = StampConfig(
        name="Minimal",
        container=ContainerConfig(
            border=BorderConfig(enabled=False),
            background=BackgroundConfig(opacity=0.0),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content=signed + " — {last_name} {first_name}", font_size=8,
                           color="#333333"),
            TextLineConfig(content="{date}", font_size=7, color="#888888"),
        ],
        placement=PlacementConfig(
            mode="fixed",
            fixed=FixedPlacement(anchor="bottom-right", margin_x=30, margin_y=20),
        ),
        scale=1.0,
    )
    presets["Minimal"] = minimal

    # Also load any preset JSON files from assets
    presets_dir = os.path.join(get_assets_dir(), "presets")
    if os.path.isdir(presets_dir):
        for f in Path(presets_dir).glob("*.json"):
            try:
                stamp = StampConfig.from_file(f)
                presets[stamp.name] = stamp
            except Exception as e:
                log.warning(f"Failed to load preset {f}: {e}")

    return presets


def load_user_stamps() -> Dict[str, StampConfig]:
    """Load all user-saved stamp configurations."""
    stamps = {}
    stamps_dir = get_stamps_dir()
    for f in stamps_dir.glob("*.json"):
        try:
            stamp = StampConfig.from_file(f)
            stamps[stamp.name] = stamp
        except Exception as e:
            log.warning(f"Failed to load stamp {f}: {e}")
    return stamps


def save_user_stamp(stamp: StampConfig) -> None:
    """Save a stamp configuration."""
    from .atomic_io import json_path_for
    path = json_path_for(get_stamps_dir(), stamp.name, "name", stamp.name)

    try:
        stamp.save(path)
        if path.exists():
            size = path.stat().st_size
            log.info(f"Stamp saved: {path} ({size} bytes)")
        else:
            log.error(f"Stamp file not created: {path}")
            raise FileNotFoundError(f"Stamp file not created: {path}")
    except Exception as e:
        log.error(f"Failed to save stamp '{stamp.name}': {e}", exc_info=True)
        raise


def reset_all_user_data() -> None:
    """Delete ALL user data: stamps, templates, config, profile.
    After calling this the app should restart or reload to a clean state.
    """
    import shutil
    app_dir = get_app_dir()
    for sub in ("stamps", "templates"):
        sub_dir = app_dir / sub
        if sub_dir.is_dir():
            shutil.rmtree(sub_dir, ignore_errors=True)
            log.info(f"Deleted user data directory: {sub_dir}")
    for fname in ("config.json", "profile.json"):
        fpath = app_dir / fname
        if fpath.exists():
            try:
                fpath.unlink()
                log.info(f"Deleted user data file: {fpath}")
            except Exception as e:
                log.warning(f"Failed to delete {fpath}: {e}")


def delete_user_stamp(name: str) -> bool:
    """Delete a user stamp file from disk. Returns True if a file was removed."""
    from .atomic_io import json_path_for
    json_path = json_path_for(get_stamps_dir(), name, "name", name)
    if json_path.exists():
        try:
            json_path.unlink()
            log.info(f"Stamp deleted: {json_path}")
            return True
        except Exception as e:
            log.error(f"Failed to delete stamp '{name}': {e}", exc_info=True)
    return False
