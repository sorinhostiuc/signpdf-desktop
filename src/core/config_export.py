"""Export/Import all SignPDF configuration as a single ZIP archive."""
import zipfile, json, os, logging
from pathlib import Path
from .config import AppSettings, get_config_path, get_stamps_dir, get_app_dir

log = logging.getLogger(__name__)


def _safe_target(base_dir: Path, relative: str):
    """Resolve *relative* under *base_dir*, rejecting path traversal (zip-slip).

    A malicious ZIP entry such as ``stamps/../../../etc/cron.d/evil`` (or with
    Windows ``..\\`` separators / drive letters) would otherwise let an import
    write arbitrary files outside the target directory. Returns the resolved
    target ``Path`` only if it stays strictly within *base_dir*, otherwise
    ``None`` (the caller skips the entry).
    """
    # Normalise separators; drop any leading slash so the join can't anchor to
    # the filesystem root.
    rel = relative.replace("\\", "/").lstrip("/")
    if not rel:
        return None
    base = base_dir.resolve()
    target = (base / rel).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        log.warning("Skipping unsafe archive entry (path traversal): %r", relative)
        return None
    return target


def export_config(output_path: str) -> str:
    """Export settings + stamps + templates to a ZIP file."""
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        # 1. Settings JSON
        settings = AppSettings.load()
        zf.writestr("settings.json", json.dumps(settings.to_dict(), indent=2, ensure_ascii=False))

        # 2. All stamp files
        stamps_dir = get_stamps_dir()
        if stamps_dir.exists():
            # Only the stamp JSON configs (the documented content of this dir) —
            # consistent with the templates export and narrows the import write
            # surface.
            for f in stamps_dir.rglob("*.json"):
                if f.is_file():
                    arcname = f"stamps/{f.relative_to(stamps_dir)}"
                    zf.write(str(f), arcname)

        # 3. All template files
        templates_dir = get_app_dir() / "templates"
        if templates_dir.exists():
            for f in templates_dir.rglob("*.json"):
                arcname = f"templates/{f.name}"
                zf.write(str(f), arcname)

    return output_path


def import_config(zip_path: str, merge: bool = False) -> dict:
    """Import configuration from ZIP. Returns summary dict."""
    summary = {"settings": False, "stamps": 0, "templates": 0}
    with zipfile.ZipFile(zip_path, 'r') as zf:
        # 1. Settings
        if "settings.json" in zf.namelist():
            data = json.loads(zf.read("settings.json"))
            if merge:
                # Overlay the imported values onto the current settings, keeping
                # keys absent from the import. Rebuilding via from_dict preserves
                # falsy values (False / 0 / "" / []) — the old truthiness filter
                # silently dropped them — and reuses its type validation and
                # watch_folders handling.
                merged = {**AppSettings.load().to_dict(), **data}
                AppSettings.from_dict(merged).save()
            else:
                s = AppSettings.from_dict(data)
                s.save()
            summary["settings"] = True

        # 2. Stamps
        stamps_dir = get_stamps_dir()
        for name in zf.namelist():
            if name.startswith("stamps/") and not name.endswith("/"):
                target = _safe_target(stamps_dir, name[7:])  # strip "stamps/"
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, open(target, 'wb') as dst:
                    dst.write(src.read())
                summary["stamps"] += 1

        # 3. Templates
        templates_dir = get_app_dir() / "templates"
        templates_dir.mkdir(parents=True, exist_ok=True)
        for name in zf.namelist():
            if name.startswith("templates/") and name.endswith(".json"):
                target = _safe_target(templates_dir, name[10:])  # strip "templates/"
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, open(target, 'wb') as dst:
                    dst.write(src.read())
                summary["templates"] += 1

    return summary
