"""
SignPDF -- Signer Profile (Single)
One profile with multi-value fields for titles, organizations, emails, etc.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Optional

log = logging.getLogger(__name__)


@dataclass
class SignerProfile:
    """The signer's identity and preferences.

    Multi-value fields (titles, organizations, emails, reasons, logos)
    support numbered variable tags in stamps:
        {title} = titles[0], {title2} = titles[1], {title3} = titles[2], ...
        {org}   = organizations[0], {org2} = organizations[1], ...

    Custom fields allow users to define arbitrary tags:
        custom_fields is a list of {"name": "tag_name", "value": "content"}
        These become {tag_name} in stamp text.
    """
    first_name: str = ""
    last_name: str = ""
    titles: List[str] = field(default_factory=list)
    organizations: List[str] = field(default_factory=list)
    emails: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    logos: List[str] = field(default_factory=list)
    # Custom user-defined fields: [{"name": "department", "value": "Cardiology"}, ...]
    custom_fields: List[dict] = field(default_factory=list)
    # Name variants for auto-detect
    name_variants: List[str] = field(default_factory=list)

    @property
    def display_name(self) -> str:
        """Full name computed from first + last name (backward compat)."""
        parts = [self.last_name, self.first_name]
        return " ".join(p for p in parts if p)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SignerProfile":
        valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        # Migrate old display_name → first_name/last_name
        if "display_name" in data and "first_name" not in data:
            dn = data["display_name"].strip()
            if dn:
                parts = dn.split(None, 1)
                filtered["last_name"] = parts[0]
                filtered["first_name"] = parts[1] if len(parts) > 1 else ""
            filtered.pop("display_name", None)
        # Migrate old location field → custom field
        if "location" in data and data["location"]:
            cfs = filtered.get("custom_fields", [])
            if not any(cf.get("name") == "location" for cf in cfs):
                cfs.append({"name": "location", "value": data["location"]})
                filtered["custom_fields"] = cfs
            filtered.pop("location", None)
        return cls(**{k: v for k, v in filtered.items() if k in valid_keys})

    # ── Convenience accessors (first element or empty) ──

    @property
    def title(self) -> str:
        return self.titles[0] if self.titles else ""

    @property
    def organization(self) -> str:
        return self.organizations[0] if self.organizations else ""

    @property
    def email(self) -> str:
        return self.emails[0] if self.emails else ""

    @property
    def reason(self) -> str:
        return self.reasons[0] if self.reasons else ""

    @property
    def logo_path(self) -> str:
        return self.logos[0] if self.logos else ""

    @property
    def location(self) -> str:
        """Location from custom fields (backward compat)."""
        for cf in self.custom_fields:
            if cf.get("name") == "location":
                return cf.get("value", "")
        return ""


def build_profile_variables(p: "SignerProfile") -> dict:
    """Build the extra-variables dict from a profile for stamp tag resolution.

    Used by main_window, stamp_designer, and anywhere variable tags like
    {first_name}, {title}, {org1}, or custom fields need to be resolved.
    """
    evars: dict = {}
    if not p:
        return evars
    evars["first_name"] = p.first_name or ""
    evars["last_name"] = p.last_name or ""
    evars["profile"] = p.display_name or ""
    # Numbered multi-value fields
    for i, v in enumerate(p.titles):
        evars[f"title{i+1}"] = v
        if i == 0:
            evars["title"] = v
    for i, v in enumerate(p.organizations):
        evars[f"organization{i+1}"] = v
        evars[f"org{i+1}"] = v
        if i == 0:
            evars["organization"] = v
            evars["org"] = v
    for i, v in enumerate(p.emails):
        evars[f"email{i+1}"] = v
        if i == 0:
            evars["email"] = v
    for i, v in enumerate(p.reasons):
        evars[f"reason{i+1}"] = v
        if i == 0:
            evars["reason"] = v
    for i, v in enumerate(p.logos):
        evars[f"logo{i+1}"] = v
        if i == 0:
            evars["logo"] = v
    # Custom fields → become {tag_name} variables
    for cf in p.custom_fields:
        fname = cf.get("name", "").strip()
        if fname:
            evars[fname] = cf.get("value", "")
    return evars


def _profile_path() -> Path:
    """Path to the single profile JSON file."""
    return Path.home() / ".signpdf" / "profile.json"


# Flag file that indicates v3 migration has already been performed.
# When this file exists, all legacy migration checks are skipped entirely
# to avoid unnecessary filesystem I/O on every startup.
_MIGRATION_DONE_FLAG = Path.home() / ".signpdf" / ".migration_v3_done"


def _old_profiles_path() -> Path:
    """Path to the old multi-profile JSON file (for migration).

    .. deprecated::
        Legacy migration helper from the old multi-profile format.
        Retained for one-time migration; will be skipped when the
        migration flag file exists.
    """
    return Path.home() / ".signpdf" / "profiles.json"


def _old_active_path() -> Path:
    """Path to old active_profile.txt.

    .. deprecated::
        Legacy migration helper from the old multi-profile format.
        Retained for one-time migration; will be skipped when the
        migration flag file exists.
    """
    return Path.home() / ".signpdf" / "active_profile.txt"


def _mark_migration_done():
    """Create the migration-done flag file so future loads skip migration checks."""
    try:
        _MIGRATION_DONE_FLAG.parent.mkdir(parents=True, exist_ok=True)
        _MIGRATION_DONE_FLAG.touch()
        log.debug("Migration v3 flag created: %s", _MIGRATION_DONE_FLAG)
    except Exception as e:
        log.warning(f"Could not create migration flag file: {e}")


def load_profile() -> SignerProfile:
    """Load the single signer profile from disk.

    On first run, migrates from old multi-profile format if present.
    After a successful migration the flag file ``~/.signpdf/.migration_v3_done``
    is created so that subsequent loads skip all legacy migration checks.
    """
    path = _profile_path()

    # If new format exists, load it
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            p = SignerProfile.from_dict(data)
            log.info("Loaded signer profile")
            return p
        except Exception as e:
            log.warning(f"Failed to load profile: {e}")
            return SignerProfile()

    # Fast path: if migration was already done, skip all legacy checks
    if _MIGRATION_DONE_FLAG.exists():
        log.debug("Migration v3 flag present — skipping legacy migration checks")
        return SignerProfile()

    # Try migration from old multi-profile system
    old_path = _old_profiles_path()
    if old_path.exists():
        p = _migrate_from_multi_profiles()
        if p:
            save_profile(p)
            _mark_migration_done()
            log.info("Migrated from multi-profile to single profile")
            return p

    # No old data either — create the flag so we never check again
    _mark_migration_done()
    return SignerProfile()


def save_profile(profile: SignerProfile):
    """Save the single profile to disk."""
    from .atomic_io import atomic_write_json
    path = _profile_path()
    atomic_write_json(path, profile.to_dict())
    log.info(f"Profile saved to {path}")


def _migrate_from_multi_profiles() -> Optional[SignerProfile]:
    """Migrate from old multi-profile format to single profile.

    Picks the active profile (or first available), converts single-value
    fields to lists, flattens the stamps directory.

    .. deprecated::
        Legacy one-time migration from the old multi-profile format (v1/v2).
        This function is skipped entirely once the ``_MIGRATION_DONE_FLAG``
        file exists.  It is kept for users upgrading from very old versions.
    """
    old_path = _old_profiles_path()
    if not old_path.exists():
        return None

    try:
        with open(old_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not data:
            return None

        # Find the active profile
        active_id = ""
        active_path = _old_active_path()
        if active_path.exists():
            active_id = active_path.read_text(encoding="utf-8").strip()

        old_profile = None
        if active_id and active_id in data:
            old_profile = data[active_id]
        else:
            # Take the first profile
            old_profile = next(iter(data.values()))

        # Convert single-value fields to lists
        def _to_list(val):
            if isinstance(val, list):
                return val
            return [val] if val else []

        # Migrate display_name → first_name / last_name
        dn = old_profile.get("display_name", "").strip()
        parts = dn.split(None, 1) if dn else []
        last_name = parts[0] if parts else ""
        first_name = parts[1] if len(parts) > 1 else ""

        # Migrate location into custom_fields
        custom_fields = []
        loc = old_profile.get("location", "")
        if loc:
            custom_fields.append({"name": "location", "value": loc})

        profile = SignerProfile(
            first_name=first_name,
            last_name=last_name,
            titles=_to_list(old_profile.get("title", "")),
            organizations=_to_list(old_profile.get("organization", "")),
            emails=_to_list(old_profile.get("email", "")),
            reasons=_to_list(old_profile.get("reason", "")),
            logos=_to_list(old_profile.get("logo_path", "")),
            custom_fields=custom_fields,
            name_variants=old_profile.get("name_variants", []),
        )

        # Flatten stamps directory
        _flatten_stamps_dir()

        # Backup old files
        try:
            shutil.move(str(old_path), str(old_path) + ".bak")
            if active_path.exists():
                shutil.move(str(active_path), str(active_path) + ".bak")
        except Exception as e:
            log.debug(f"Could not backup old profile files: {e}")

        return profile

    except Exception as e:
        log.warning(f"Failed to migrate profiles: {e}")
        return None


def _flatten_stamps_dir():
    """Move stamps from per-profile subdirs to flat stamps dir.

    .. deprecated::
        Legacy one-time migration helper.  Called by ``_migrate_from_multi_profiles``
        during the v1/v2 to v3 upgrade.  Skipped when the migration flag exists.
    """
    stamps_base = Path.home() / ".signpdf" / "stamps"
    if not stamps_base.exists():
        return

    try:
        # Find all profile subdirs that contain .json stamp files
        for subdir in stamps_base.iterdir():
            if subdir.is_dir():
                for stamp_file in subdir.glob("*.json"):
                    dest = stamps_base / stamp_file.name
                    # Handle name collisions
                    if dest.exists():
                        stem = stamp_file.stem
                        suffix = stamp_file.suffix
                        n = 2
                        while dest.exists():
                            dest = stamps_base / f"{stem}_{n}{suffix}"
                            n += 1
                    shutil.move(str(stamp_file), str(dest))
                    log.debug(f"Moved stamp {stamp_file.name} to {dest}")
                # Remove empty subdir
                try:
                    subdir.rmdir()
                except OSError:
                    pass  # Not empty, leave it
    except Exception as e:
        log.warning(f"Error flattening stamps dir: {e}")
