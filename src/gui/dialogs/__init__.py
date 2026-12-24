"""
SignPDF — Dialog classes (extracted from main_window.py).
Re-exports all dialog classes for convenience.
"""
from .name_not_found import NameNotFoundDialog
from .pin_dialog import PinDialog
from .p12_password import P12PasswordDialog, _save_p12_passphrase, _load_p12_passphrase, _delete_p12_passphrase
from .settings_dialog import SettingsDialog
from .cert_generator import CertificateGeneratorDialog
from .cert_manager import CertificateManagerDialog
from .sig_verify import SignatureVerifyDialog
from .template_editor import TemplateEditorDialog
from .watch_folder_config import WatchFolderConfigDialog
from .batch_report_dialog import BatchReportDialog
from .cloud_sign_dialog import CloudSignDialog
from .pkcs11_cert_dialog import PKCS11CertificateSelectDialog
from .pkcs11_setup_dialog import PKCS11SetupDialog
from .sig_field_picker import SigFieldPickerDialog

__all__ = [
    "NameNotFoundDialog",
    "PinDialog",
    "P12PasswordDialog",
    "_save_p12_passphrase",
    "_load_p12_passphrase",
    "_delete_p12_passphrase",
    "SettingsDialog",
    "CertificateGeneratorDialog",
    "CertificateManagerDialog",
    "SignatureVerifyDialog",
    "TemplateEditorDialog",
    "WatchFolderConfigDialog",
    "BatchReportDialog",
    "CloudSignDialog",
    "PKCS11CertificateSelectDialog",
    "PKCS11SetupDialog",
    "SigFieldPickerDialog",
]
