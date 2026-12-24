"""Stamps and templates with similar names stay separate files."""
from src.core import config
from src.core.atomic_io import safe_file_stem
from src.core.stamp.model import StampConfig
from src.core.template import templates


def test_similar_names_do_not_overwrite_each_other(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "get_app_dir", lambda: tmp_path)
    monkeypatch.setattr(templates, "get_app_dir", lambda: tmp_path)
    for name in ("A/B", "A_B"):
        config.save_user_stamp(StampConfig(name=name))
        templates.save_user_template(templates.SigningTemplate(name=name))
    assert set(config.load_user_stamps()) == {"A/B", "A_B"}
    assert {t.name for t in templates.load_user_templates().values()} == {"A/B", "A_B"}
    assert config.delete_user_stamp("A_B")
    assert set(config.load_user_stamps()) == {"A/B"}


def test_windows_device_names():
    assert safe_file_stem("CON") == "CON_"
    assert safe_file_stem("raport ") == "raport"
