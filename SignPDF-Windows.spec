# -*- mode: python ; coding: utf-8 -*-
"""
SignPDF — PyInstaller Spec File for Windows
Creates a standalone .exe with all dependencies bundled.
"""
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None

# ── Paths ──────────────────────────────────────────────────────────────────
PROJECT_ROOT = os.path.abspath(".")
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
ASSETS_DIR = os.path.join(SRC_DIR, "assets")
ICON_FILE = os.path.join(ASSETS_DIR, "icons", "SignPDF.ico")

# ── Output directory — Windows only, never dist/ ──────────────────────────
# dist/ belongs to the macOS build (dist/SignPDF.app + dist/SignPDF/ with
# .framework symlink trees). PyInstaller wipes the COLLECT target directory
# before writing, and Windows cannot delete those mac symlinks over SMB —
# it fails with WinError 5 / WinError 145 and the whole build dies after the
# .exe was already built. Windows writes to dist_win/ and leaves dist/ alone.
from PyInstaller.config import CONF
DIST_WIN = os.path.join(PROJECT_ROOT, "dist_win")
CONF["distpath"] = DIST_WIN

# ── Safe collect helpers (tolerate missing optional packages) ─────────────
def _safe_collect_all(pkg):
    """collect_all() that returns empty lists if the package is missing."""
    try:
        return collect_all(pkg)
    except Exception:
        print(f"  [WARN] Optional package '{pkg}' not found — skipping")
        return [], [], []

def _safe_collect_submodules(pkg):
    """collect_submodules() that returns empty list if the package is missing."""
    try:
        return collect_submodules(pkg)
    except Exception:
        return []

# ── Collect namespace packages (pyhanko is a namespace package) ────────────
pyhanko_datas, pyhanko_binaries, pyhanko_hiddenimports = _safe_collect_all("pyhanko")
pycv_datas, pycv_binaries, pycv_hiddenimports = _safe_collect_all("pyhanko_certvalidator")
asn1_datas, asn1_binaries, asn1_hiddenimports = _safe_collect_all("asn1crypto")
pkcs11_datas, pkcs11_binaries, pkcs11_hiddenimports = _safe_collect_all("pkcs11")

# ── Explicitly collect the pkcs11 native C extension (.pyd / .so) ────────
# collect_all() misses the Cython-compiled _pkcs11 binary; add it manually
import importlib.util as _ilu
_pkcs11_extra_bin = []
try:
    _pkcs11_spec = _ilu.find_spec("pkcs11._pkcs11")
    if _pkcs11_spec and _pkcs11_spec.origin:
        _pkcs11_extra_bin = [(_pkcs11_spec.origin, "pkcs11")]
except (ModuleNotFoundError, ValueError):
    pass

extra_hiddenimports = (
    pyhanko_hiddenimports + pycv_hiddenimports + asn1_hiddenimports
    + pkcs11_hiddenimports
    + _safe_collect_submodules("cryptography")
    + _safe_collect_submodules("keyring")
    + _safe_collect_submodules("reportlab")
)
extra_datas = pyhanko_datas + pycv_datas + asn1_datas + pkcs11_datas
extra_binaries = (pyhanko_binaries + pycv_binaries + asn1_binaries
                  + pkcs11_binaries + _pkcs11_extra_bin)

# ── Hidden Imports ─────────────────────────────────────────────────────────
hidden_imports = [
    # pyhanko – namespace package
    "pyhanko",
    "pyhanko.sign",
    "pyhanko.sign.signers",
    "pyhanko.sign.signers.pdf_signer",
    "pyhanko.sign.fields",
    "pyhanko.sign.timestamps",
    "pyhanko.sign.validation",
    "pyhanko.sign.validation.pdf_embedded",
    "pyhanko.pdf_utils",
    "pyhanko.pdf_utils.reader",
    "pyhanko.pdf_utils.incremental_writer",
    "pyhanko_certvalidator",
    # cryptography backends
    "cryptography",
    "cryptography.hazmat.primitives",
    "cryptography.hazmat.primitives.asymmetric",
    "cryptography.hazmat.primitives.asymmetric.rsa",
    "cryptography.hazmat.primitives.asymmetric.ec",
    "cryptography.hazmat.primitives.serialization",
    "cryptography.hazmat.primitives.serialization.pkcs12",
    "cryptography.hazmat.primitives.hashes",
    "cryptography.hazmat.backends",
    "cryptography.x509",
    "cryptography.x509.oid",
    # asn1crypto
    "asn1crypto",
    "asn1crypto.core",
    "asn1crypto.x509",
    "asn1crypto.cms",
    "asn1crypto.algos",
    "asn1crypto.keys",
    "asn1crypto.ocsp",
    "asn1crypto.tsp",
    "asn1crypto.crl",
    "asn1crypto.pem",
    # pkcs11 (token-based signing)
    "pkcs11",
    "pkcs11._pkcs11",
    "pkcs11.mechanisms",
    "pkcs11.defaults",
    "pkcs11.types",
    "pkcs11.constants",
    "pkcs11.attributes",
    "pkcs11.exceptions",
    "pkcs11.util",
    "pkcs11.util.rsa",
    "pkcs11.util.ec",
    "pkcs11.util.dsa",
    "pkcs11.util.dh",
    "pkcs11.util.x509",
    # reportlab
    "reportlab.lib",
    "reportlab.lib.enums",
    "reportlab.lib.pagesizes",
    "reportlab.lib.styles",
    "reportlab.lib.units",
    "reportlab.lib.colors",
    "reportlab.pdfbase",
    "reportlab.pdfbase.ttfonts",
    "reportlab.pdfbase.pdfmetrics",
    "reportlab.platypus",
    # keyring backends — Windows
    "keyring",
    "keyring.backends",
    "keyring.backends.Windows",
    # PySide6 extras
    "PySide6.QtSvg",
    "PySide6.QtPrintSupport",
    # Pillow
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    # Document processing
    "docx",
    "openpyxl",
    # fitz (PyMuPDF)
    "fitz",
    # lxml (XFA / ForexeBug template parsing in core/xfa_fields.py)
    "lxml",
    "lxml.etree",
    "lxml._elementpath",
    # Other stdlib
    "xml.etree.ElementTree",
    "email",
    "http.client",
    "urllib.request",
    "ssl",
    "certifi",
]

# ── Data Files ─────────────────────────────────────────────────────────────
README_PATH = os.path.join(PROJECT_ROOT, "README.md")
datas = [
    (ASSETS_DIR, "assets"),
]
if os.path.isfile(README_PATH):
    datas.append((README_PATH, "."))
datas += extra_datas

# Add certifi CA bundle
try:
    import certifi
    datas.append((certifi.where(), "certifi"))
except ImportError:
    pass

# ── Analysis ───────────────────────────────────────────────────────────────
a = Analysis(
    [os.path.join(PROJECT_ROOT, "run.py")],
    pathex=[PROJECT_ROOT, SRC_DIR],
    binaries=extra_binaries,
    datas=datas,
    hiddenimports=hidden_imports + extra_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Exclude unnecessary PySide6 modules
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DExtras",
        "PySide6.Qt3DAnimation",
        "PySide6.QtBluetooth",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtNfc",
        "PySide6.QtPositioning",
        "PySide6.QtQuick",
        "PySide6.QtQuick3D",
        "PySide6.QtQuickWidgets",
        "PySide6.QtRemoteObjects",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtSerialBus",
        "PySide6.QtTextToSpeech",
        "PySide6.QtWebChannel",
        "PySide6.QtWebEngine",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebSockets",
        # Exclude test/dev tools
        "pytest",
        "unittest",
        "_pytest",
        "IPython",
        "jupyter",
        "notebook",
        # ── Scientific / ML stack — never used by SignPDF ────────────────
        # These are dragged in when the build runs against a general-purpose
        # interpreter: pymupdf.table and openpyxl.utils.dataframe both import
        # pandas, which pulls numpy/scipy and from there the whole ML stack.
        # Building in the dedicated venv already keeps them out; these
        # excludes make it impossible for them to come back and bloat the
        # bundle from ~300 MB to ~8.6 GB (torch alone was 8.1 GB).
        "pandas",
        "numpy",
        "scipy",
        "torch",
        "torchvision",
        "torchaudio",
        "transformers",
        "accelerate",
        "safetensors",
        "tokenizers",
        "huggingface_hub",
        "sklearn",
        "cv2",
        "pyarrow",
        "av",
        "matplotlib",
        "sympy",
        "networkx",
        "numba",
        "llvmlite",
        "tensorboard",
        "onnx",
        "onnxruntime",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# ── PYZ Archive ────────────────────────────────────────────────────────────
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ── EXE ────────────────────────────────────────────────────────────────────
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SignPDF",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,                  # GUI app — no console window
    disable_windowed_traceback=False,
    argv_emulation=False,           # Not needed on Windows
    target_arch=None,
    icon=ICON_FILE,                 # Windows .ico icon
    version=os.path.join(PROJECT_ROOT, "version_info.txt"),  # Windows version info
)

# ── COLLECT ────────────────────────────────────────────────────────────────
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SignPDF",
)

# NOTE: No BUNDLE on Windows — COLLECT creates the dist_win/SignPDF/ folder
# with SignPDF.exe and all dependencies alongside it.
