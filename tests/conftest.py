import pytest

from src.core.stamp.model import (
    StampConfig,
    ContainerConfig,
    BorderConfig,
    BackgroundConfig,
    Padding,
    LogoConfig,
    TextLineConfig,
    PlacementConfig,
    FixedPlacement,
    DocumentConfig,
    DocumentStampEntry,
    SigningConfig,
)


@pytest.fixture
def tmp_dir(tmp_path):
    return tmp_path


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def default_stamp():
    return StampConfig()


@pytest.fixture
def full_stamp():
    return StampConfig(
        name="Full Stamp",
        scale=1.2,
        container=ContainerConfig(
            padding=Padding(top=8, right=10, bottom=8, left=10),
            border=BorderConfig(enabled=True, color="#1A3380", width=1.0),
            background=BackgroundConfig(color="#FFFFFF", opacity=0.95),
        ),
        logo=LogoConfig(enabled=False),
        text_lines=[
            TextLineConfig(content="Semnat electronic de", font_size=7, color="#666666"),
            TextLineConfig(content="{last_name} {first_name}", font_size=9, color="#1A3380"),
        ],
        placement=PlacementConfig(
            mode="fixed",
            fixed=FixedPlacement(anchor="bottom-right"),
        ),
    )


@pytest.fixture
def doc_config(default_stamp):
    return DocumentConfig(
        stamps=[
            DocumentStampEntry(
                order=0,
                enabled=True,
                stamp_config=default_stamp,
            )
        ],
        signing=SigningConfig(mode="visual_only"),
    )


@pytest.fixture
def stamp_json(default_stamp):
    return default_stamp.to_json()


@pytest.fixture
def sample_png(tmp_path):
    path = tmp_path / "signature.png"
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01"
        b"\xe2!\xbc3"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return str(path)
