"""
SignPDF — Single-source-of-truth repositories for stamps and templates.

Each repository:
  - Holds the canonical in-memory dict (builtin + user).
  - Persists every mutation to disk immediately.
  - Emits a Qt signal after every successful write/delete so that
    all subscribers (Main Page, Stamp Designer, Template Manager)
    can refresh from the *same* repository instance.
  - Is a QObject singleton — call StampRepository.instance() /
    TemplateRepository.instance().
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Set

from PySide6.QtCore import QObject, Signal

from .stamp.model import StampConfig
from .config import (
    get_builtin_presets,
    load_user_stamps,
    save_user_stamp,
    delete_user_stamp,
    reset_all_user_data,
    AppSettings,
)
from .template.templates import (
    SigningTemplate,
    get_builtin_templates,
    load_user_templates,
    save_user_template,
    delete_user_template,
)

log = logging.getLogger(__name__)


# ── Stamp Repository ────────────────────────────────────────────────────────

class StampRepository(QObject):
    """Single source of truth for all stamp configurations.

    Supports soft-delete for builtin stamps: deleting a builtin stamp
    adds its name to the hidden set in AppSettings instead of removing
    any file.  User-created stamps are hard-deleted from disk.
    """

    # Fired after any create / update / delete / visibility change.
    # Payload is the stamp name that changed (empty string on delete+reload).
    stamps_changed = Signal(str)

    _instance: Optional["StampRepository"] = None

    @classmethod
    def instance(cls) -> "StampRepository":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        # _all_stamps: complete set (builtin + user), ignoring visibility
        self._all_stamps: Dict[str, StampConfig] = {}
        self._saved: Dict[str, StampConfig] = {}
        self._builtin_names: Set[str] = set()
        self.reload()

    # ── Read ──

    def reload(self) -> None:
        """Reload from disk (builtin + user).  No signal emitted."""
        builtins = get_builtin_presets()
        self._builtin_names = set(builtins.keys())
        self._all_stamps = dict(builtins)
        self._all_stamps.update(load_user_stamps())
        self._apply_global_name_variants()
        self._saved = {n: s.clone() for n, s in self._all_stamps.items()}
        log.info(f"StampRepository: loaded {len(self._all_stamps)} stamps "
                 f"({len(self._builtin_names)} builtin)")

    def all(self) -> Dict[str, StampConfig]:
        """Return visible stamps (respects show_default_stamps + hidden set).

        Callers must NOT mutate the returned dict.
        """
        settings = AppSettings.load()
        if not settings.show_default_stamps:
            # Hide ALL builtins
            return {n: s for n, s in self._all_stamps.items()
                    if n not in self._builtin_names}
        hidden = set(settings.hidden_default_stamps)
        if not hidden:
            return self._all_stamps
        return {n: s for n, s in self._all_stamps.items() if n not in hidden}

    def fresh(self) -> Dict[str, StampConfig]:
        """Copies of the stamps as they were saved.

        The main window adjusts the shared objects while the user drags or
        applies a template; those changes must not reach the next template.
        """
        return {n: self._saved[n].clone() for n in self.all() if n in self._saved}

    def all_unfiltered(self) -> Dict[str, StampConfig]:
        """Return ALL stamps (builtin + user), ignoring visibility settings."""
        return self._all_stamps

    def get(self, name: str) -> Optional[StampConfig]:
        """Get a stamp by name (from the visible set)."""
        return self.all().get(name)

    def get_any(self, name: str) -> Optional[StampConfig]:
        """Get a stamp by name from the unfiltered set (even if hidden)."""
        return self._all_stamps.get(name)

    def names(self) -> List[str]:
        return sorted(self.all().keys())

    def is_builtin(self, name: str) -> bool:
        return name in self._builtin_names

    def is_hidden(self, name: str) -> bool:
        """Check if a builtin stamp is currently hidden."""
        settings = AppSettings.load()
        return name in settings.hidden_default_stamps

    # ── Write ──

    def save(self, stamp: StampConfig) -> None:
        """Persist *stamp* to disk, update cache, emit signal.

        If saving a stamp whose name matches a hidden builtin,
        un-hide it automatically.
        """
        save_user_stamp(stamp)
        self._all_stamps[stamp.name] = stamp.clone()
        self._apply_global_name_variants()
        self._saved[stamp.name] = self._all_stamps[stamp.name].clone()
        # Un-hide if the name was in the hidden set
        self._unhide_default(stamp.name)
        self.stamps_changed.emit(stamp.name)

    def delete(self, name: str) -> bool:
        """Smart delete: soft-delete builtins (hide), hard-delete user stamps.

        Returns True on success.
        """
        if self.is_builtin(name):
            return self._hide_default(name)
        # User-created → hard delete from disk
        ok = delete_user_stamp(name)
        self._all_stamps.pop(name, None)
        if ok:
            self.stamps_changed.emit("")
        return ok

    def rename(self, old_name: str, new_name: str, stamp: StampConfig) -> None:
        """Delete old file, save under new name, emit signal."""
        if not self.is_builtin(old_name):
            delete_user_stamp(old_name)
        self._all_stamps.pop(old_name, None)
        stamp.name = new_name
        self.save(stamp)  # emits signal

    # ── Soft-delete / visibility ──

    def _hide_default(self, name: str) -> bool:
        """Add *name* to the hidden-defaults set in settings."""
        settings = AppSettings.load()
        hidden = set(settings.hidden_default_stamps)
        if name in hidden:
            return True  # already hidden
        hidden.add(name)
        settings.hidden_default_stamps = sorted(hidden)
        settings.save()
        self.stamps_changed.emit("")
        log.info(f"StampRepository: hid builtin stamp '{name}'")
        return True

    def _unhide_default(self, name: str) -> None:
        """Remove *name* from the hidden-defaults set (if present)."""
        settings = AppSettings.load()
        hidden = set(settings.hidden_default_stamps)
        if name in hidden:
            hidden.discard(name)
            settings.hidden_default_stamps = sorted(hidden)
            settings.save()
            log.info(f"StampRepository: un-hid builtin stamp '{name}'")

    def restore_defaults(self) -> None:
        """Clear the hidden-defaults set → all builtin stamps become visible again."""
        settings = AppSettings.load()
        if settings.hidden_default_stamps:
            settings.hidden_default_stamps = []
            settings.save()
        self.reload()
        self.stamps_changed.emit("")
        log.info("StampRepository: restored all default stamps")

    def set_show_defaults(self, show: bool) -> None:
        """Set the global 'show default stamps' toggle."""
        settings = AppSettings.load()
        if settings.show_default_stamps != show:
            settings.show_default_stamps = show
            settings.save()
            self.stamps_changed.emit("")
            log.info(f"StampRepository: show_default_stamps = {show}")

    # ── Helpers ──

    def _apply_global_name_variants(self) -> None:
        try:
            settings = AppSettings.load()
            if settings.name_variants:
                for cfg in self._all_stamps.values():
                    if not cfg.placement.auto_detect.name_variants:
                        cfg.placement.auto_detect.name_variants = list(
                            settings.name_variants
                        )
        except Exception:
            pass


# ── Template Repository ─────────────────────────────────────────────────────

class TemplateRepository(QObject):
    """Single source of truth for all signing templates.

    Supports soft-delete for builtin templates: deleting a builtin template
    adds its id to the hidden set in AppSettings instead of removing
    any file.  User-created templates are hard-deleted from disk.
    """

    # Fired after any create / update / delete / visibility change.
    # Payload is the template id that changed (empty string on delete+reload).
    templates_changed = Signal(str)

    _instance: Optional["TemplateRepository"] = None

    @classmethod
    def instance(cls) -> "TemplateRepository":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._all_templates: Dict[str, SigningTemplate] = {}
        self._builtin_ids: Set[str] = set()
        self.reload()

    # ── Read ──

    def reload(self) -> None:
        """Reload from disk (builtin + user).  No signal emitted."""
        builtins = get_builtin_templates()
        self._builtin_ids = set(builtins.keys())
        self._all_templates = dict(builtins)
        self._all_templates.update(load_user_templates())
        log.info(f"TemplateRepository: loaded {len(self._all_templates)} templates "
                 f"({len(self._builtin_ids)} builtin)")

    def all(self) -> Dict[str, SigningTemplate]:
        """Return visible templates (respects show_default_templates + hidden set).

        Callers must NOT mutate the returned dict.
        """
        settings = AppSettings.load()
        if not settings.show_default_templates:
            # Hide ALL builtins
            return {tid: t for tid, t in self._all_templates.items()
                    if tid not in self._builtin_ids}
        hidden = set(settings.hidden_default_templates)
        if not hidden:
            return self._all_templates
        return {tid: t for tid, t in self._all_templates.items()
                if tid not in hidden}

    def all_unfiltered(self) -> Dict[str, SigningTemplate]:
        """Return ALL templates (builtin + user), ignoring visibility settings."""
        return self._all_templates

    def get(self, tid: str) -> Optional[SigningTemplate]:
        """Get a template by id (from the visible set)."""
        return self.all().get(tid)

    def get_any(self, tid: str) -> Optional[SigningTemplate]:
        """Get a template by id from the unfiltered set (even if hidden)."""
        return self._all_templates.get(tid)

    def is_builtin(self, tid: str) -> bool:
        return tid in self._builtin_ids

    def is_hidden(self, tid: str) -> bool:
        """Check if a builtin template is currently hidden."""
        settings = AppSettings.load()
        return tid in settings.hidden_default_templates

    # ── Write ──

    def save(self, template: SigningTemplate) -> None:
        """Persist *template* to disk, update cache, emit signal."""
        save_user_template(template)
        self._all_templates[template.id] = template.clone()
        # Un-hide if it was in the hidden set
        self._unhide_default(template.id)
        self.templates_changed.emit(template.id)

    def delete(self, tid: str) -> bool:
        """Smart delete: soft-delete builtins (hide), hard-delete user templates.

        Returns True on success.
        """
        if self.is_builtin(tid):
            return self._hide_default(tid)
        # User-created → hard delete from disk
        ok = delete_user_template(tid)
        self._all_templates.pop(tid, None)
        if ok:
            self.templates_changed.emit("")
        return ok

    # ── Soft-delete / visibility ──

    def _hide_default(self, tid: str) -> bool:
        """Add *tid* to the hidden-defaults set in settings."""
        settings = AppSettings.load()
        hidden = set(settings.hidden_default_templates)
        if tid in hidden:
            return True
        hidden.add(tid)
        settings.hidden_default_templates = sorted(hidden)
        settings.save()
        self.templates_changed.emit("")
        log.info(f"TemplateRepository: hid builtin template '{tid}'")
        return True

    def _unhide_default(self, tid: str) -> None:
        """Remove *tid* from the hidden-defaults set (if present)."""
        settings = AppSettings.load()
        hidden = set(settings.hidden_default_templates)
        if tid in hidden:
            hidden.discard(tid)
            settings.hidden_default_templates = sorted(hidden)
            settings.save()
            log.info(f"TemplateRepository: un-hid builtin template '{tid}'")

    def restore_defaults(self) -> None:
        """Clear the hidden-defaults set → all builtin templates become visible again."""
        settings = AppSettings.load()
        if settings.hidden_default_templates:
            settings.hidden_default_templates = []
            settings.save()
        self.reload()
        self.templates_changed.emit("")
        log.info("TemplateRepository: restored all default templates")

    def set_show_defaults(self, show: bool) -> None:
        """Set the global 'show default templates' toggle."""
        settings = AppSettings.load()
        if settings.show_default_templates != show:
            settings.show_default_templates = show
            settings.save()
            self.templates_changed.emit("")
            log.info(f"TemplateRepository: show_default_templates = {show}")
