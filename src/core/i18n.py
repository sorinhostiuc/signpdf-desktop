"""
SignPDF -- Internationalization (i18n)
Simple translation system for RO/EN with fallback.
Uses a static dictionary -- no external .ts/.qm files needed.

Usage:
    from src.core.i18n import tr, set_language, get_language

    set_language("ro")
    print(tr("sign_button"))  # "SEMNEAZA"
    set_language("en")
    print(tr("sign_button"))  # "SIGN"
"""
from __future__ import annotations

import logging
from typing import Dict

log = logging.getLogger(__name__)

# Current language (default: English)
_current_lang: str = "en"

# ── Translation dictionary ───────────────────────────────────────────────────
# Key -> { "ro": "...", "en": "..." }
# Romanian is the primary language; English is the translation.

_TRANSLATIONS: Dict[str, Dict[str, str]] = {
    # ── Main Window ──
    "app_title": {
        "ro": "SignPDF - Semnare documente PDF",
        "en": "SignPDF - PDF Document Signing",
    },

    # File panel
    "file_group": {"ro": "Fișiere PDF", "en": "PDF Files"},
    "btn_add_files": {"ro": "Adaugă fișiere", "en": "Add files"},
    "btn_add_folder": {"ro": "Adaugă folder", "en": "Add folder"},
    "btn_clear_files": {"ro": "Golește lista", "en": "Clear list"},
    "btn_dry_run": {"ro": "Verifică fără semnare", "en": "Validate only"},
    "drop_hint": {
        "ro": "Trageti fișiere PDF aici sau folositi butoanele de mai sus",
        "en": "Drag PDF files here or use the buttons above",
    },

    # Default signing approach
    "default_signing_hint": {"ro": "Bifează pentru a seta ca mod implicit de semnare", "en": "Check to set as default signing approach"},

    # Stamp panel
    "stamp_group": {"ro": "Ștampilă", "en": "Stamp"},
    "stamp_label": {"ro": "Ștampilă:", "en": "Stamp:"},
    "btn_edit_stamp": {"ro": "Editare", "en": "Edit"},
    "btn_reset_position": {"ro": "Reset poziție", "en": "Reset position"},
    "stamp_info_none": {"ro": "Nicio ștampilă selectată", "en": "No stamp selected"},
    "stamp_info_digital": {"ro": "digital", "en": "digital"},
    "stamp_info_visual": {"ro": "vizual", "en": "visual"},
    "stamp_info_mode": {"ro": "Mod", "en": "Mode"},
    "stamp_info_lines": {"ro": "linii", "en": "lines"},
    "stamp_info_with_logo": {"ro": "cu logo", "en": "with logo"},
    "stamp_info_no_logo": {"ro": "fără logo", "en": "no logo"},
    "stamp_info_positions": {"ro": "poz. diferite", "en": "diff. positions"},

    # Output
    "output_group": {"ro": "Director ieșire", "en": "Output directory"},
    "output_placeholder": {
        "ro": "Gol = locația fișierului",
        "en": "Empty = file location",
    },

    # Signing mode
    "sign_method": {"ro": "Metoda:", "en": "Method:"},
    "mode_auto": {
        "ro": "Auto",
        "en": "Auto",
    },
    "mode_pkcs11": {"ro": "Token", "en": "Token"},
    "mode_p12": {"ro": "Digital", "en": "Digital"},
    "mode_visual": {"ro": "Doar ștampilă vizuală", "en": "Visual stamp only"},

    # Token
    "token_disconnected": {"ro": "Neconectat", "en": "Disconnected"},
    "btn_connect": {"ro": "Conectare", "en": "Connect"},
    "btn_disconnect": {"ro": "Deconectare", "en": "Disconnect"},

    # P12 / Certificate
    "p12_placeholder": {
        "ro": "Selectați fișier .p12 / .pfx",
        "en": "Select .p12 / .pfx file",
    },
    "btn_gen_cert": {"ro": "Generează", "en": "Generate"},
    "btn_manage_certs": {"ro": "Certificate", "en": "Certificates"},
    "cert_none": {
        "ro": "Niciun certificat selectat - generați sau selectați unul",
        "en": "No certificate selected - generate or select one",
    },
    "cert_active": {"ro": "Certificat:", "en": "Certificate:"},

    # Sign button
    "btn_sign": {"ro": "Semnează PDF", "en": "Sign PDF"},
    "btn_sign_digital": {"ro": "Semnează cu certificat", "en": "Sign with certificate"},
    "btn_sign_visual": {"ro": "Aplică doar ștampilă vizuală", "en": "Apply visual stamp only"},
    "btn_cancel": {"ro": "Anulează", "en": "Cancel"},
    "n_signatures_placed": {
        "ro": "{count} semnături plasate",
        "en": "{count} signatures placed",
    },

    # Status messages
    "status_crypto_token": {
        "ro": "Semnătură criptografică (token)",
        "en": "Cryptographic signature (token)",
    },
    "status_crypto_p12": {
        "ro": "Semnătură criptografică (digital)",
        "en": "Cryptographic signature (digital)",
    },
    "status_visual_only": {
        "ro": "Doar ștampilă vizuală (fara criptografie)",
        "en": "Visual stamp only (no cryptography)",
    },
    "status_token_missing": {
        "ro": "Token neconectat - se va aplica doar ștampilă vizuală",
        "en": "Token not connected - visual stamp only will be applied",
    },
    "status_p12_missing": {
        "ro": "Certificat digital lipsă - se va aplica doar ștampilă vizuală",
        "en": "Digital certificate missing - visual stamp only will be applied",
    },
    "status_no_cert": {
        "ro": "Niciun certificat activ - semnare doar vizuală",
        "en": "No active certificate - visual signing only",
    },

    # Signing progress
    "signing_start": {"ro": "Începe semnarea", "en": "Starting signing"},
    "signing_stamp": {"ro": "Ștampilă", "en": "Stamp"},
    "signing_mode_label": {"ro": "Mod semnare", "en": "Signing mode"},
    "signing_output": {"ro": "Director ieșire", "en": "Output directory"},
    "signing_done": {"ro": "Terminat", "en": "Finished"},
    "signing_signed": {"ro": "semnate", "en": "signed"},
    "signing_skipped": {"ro": "omise", "en": "skipped"},
    "signing_errors": {"ro": "erori", "en": "errors"},
    "signing_cancelled": {"ro": "Semnare anulata de utilizator.", "en": "Signing cancelled by user."},

    # Menu
    "menu_file": {"ro": "Fișier", "en": "File"},
    "menu_settings": {"ro": "Setări", "en": "Settings"},
    "menu_help": {"ro": "Ajutor", "en": "Help"},
    "menu_open_stamps": {"ro": "Deschide folderul cu ștampile", "en": "Open stamps folder"},
    "menu_open_logs": {"ro": "Deschide folderul cu loguri", "en": "Open logs folder"},
    "menu_configure": {"ro": "Configurare...", "en": "Configuration..."},
    "menu_check_token": {"ro": "Verifică token", "en": "Check token"},
    "menu_about": {"ro": "Despre SignPDF", "en": "About SignPDF"},
    "menu_profiles": {"ro": "Profiluri semnatari", "en": "Signer profiles"},
    "menu_verify_sigs": {"ro": "Verifică semnături...", "en": "Verify signatures..."},
    "menu_language": {"ro": "Limba", "en": "Language"},

    # Profiles
    "profile_group": {"ro": "Profil semnătar", "en": "Signer profile"},
    "profile_first_name": {"ro": "Prenume:", "en": "First name:"},
    "profile_last_name": {"ro": "Nume:", "en": "Last name:"},
    "profile_title_field": {"ro": "Titlu/Funcție:", "en": "Title/Position:"},
    "profile_org": {"ro": "Organizație:", "en": "Organization:"},
    "profile_email": {"ro": "Email:", "en": "Email:"},
    "profile_reason": {"ro": "Motiv semnare:", "en": "Signing reason:"},
    "profile_variants": {"ro": "Variante de nume (una per linie):", "en": "Name variants (one per line):"},
    "profile_logo": {"ro": "Logo", "en": "Logo"},
    "profile_logo_browse": {"ro": "Selectează logo", "en": "Select logo"},
    "logo_suggest_replace": {"ro": 'Logo-ul din \u201e{source}\u201d difer\u0103 de cel curent ({current}). \u00cenlocui\u0163i?', "en": 'Logo from "{source}" differs from current ({current}). Replace?'},
    "logo_applied": {"ro": 'Logo aplicat din \u201e{name}\u201d pe \u0219tampila \u201e{stamp}\u201d', "en": 'Logo applied from "{name}" to stamp "{stamp}"'},

    # Signature verification
    "verify_title": {"ro": "Verificare semnături digitale", "en": "Digital signature verification"},
    "verify_no_sigs": {"ro": "Nu s-au găsit semnături digitale in acest PDF.", "en": "No digital signatures found in this PDF."},
    "verify_sig_corrupt": {
        "ro": "Datele semnăturii sunt corupte sau incomplete — fișierul a fost deteriorat, trunchiat sau modificat după semnare.",
        "en": "Signature data is corrupt or incomplete — the file was damaged, truncated, or modified after signing.",
    },
    "verify_found": {"ro": "semnături găsite", "en": "signatures found"},
    "verify_sig_name": {"ro": "Nume camp:", "en": "Field name:"},
    "verify_signer": {"ro": "Semnatar:", "en": "Signer:"},
    "verify_date": {"ro": "Data semnării:", "en": "Signing date:"},
    "verify_reason": {"ro": "Motiv:", "en": "Reason:"},
    "verify_location": {"ro": "Locație:", "en": "Location:"},
    "verify_valid": {"ro": "Semnătură validă", "en": "Valid signature"},
    "verify_valid_untrusted": {
        "ro": "Validă, dar certificat neîncrederat",
        "en": "Valid, but untrusted certificate",
    },
    "verify_invalid": {"ro": "Semnătură invalidă", "en": "Invalid signature"},
    "verify_unknown": {"ro": "Stare necunoscuta", "en": "Unknown status"},
    "verify_intact": {"ro": "Documentul nu a fost modificat dupa semnare", "en": "Document not modified after signing"},
    "verify_modified": {"ro": "Documentul a fost modificat dupa semnare!", "en": "Document was modified after signing!"},
    "verify_self_signed": {"ro": "Certificat self-signed (nevalidat de CA)", "en": "Self-signed certificate (not validated by a CA)"},
    "verify_trusted": {"ro": "Certificat de incredere", "en": "Trusted certificate"},
    "verify_issuer": {"ro": "Emitent:", "en": "Issuer:"},
    "verify_serial": {"ro": "Serial:", "en": "Serial:"},
    "verify_valid_from": {"ro": "Valabil de la:", "en": "Valid from:"},
    "verify_valid_until": {"ro": "Valabil pana la:", "en": "Valid until:"},
    "verify_select_pdf": {"ro": "Selectați un fișier PDF pentru verificare", "en": "Select a PDF file for verification"},
    "btn_verify": {"ro": "Verifică semnături", "en": "Verify signatures"},
    "btn_select_pdf": {"ro": "Selectează PDF", "en": "Select PDF"},

    # Certificate generator
    "cert_gen_header": {
        "ro": "Generati un certificat digital self-signed pentru semnarea PDF-urilor.\n"
              "Certificatul va fi salvat in formatul .p12 (PKCS#12).",
        "en": "Generate a self-signed digital certificate for PDF signing.\n"
              "The certificate will be saved in .p12 (PKCS#12) format.",
    },
    "cert_gen_warning": {
        "ro": "Nota: Certificatele self-signed nu sunt recunoscute automat ca trusted "
              "de cititoarele PDF. Pentru uz intern institutional "
              "sunt perfect valide.",
        "en": "Note: Self-signed certificates are not automatically recognized as trusted "
              "by PDF readers. For internal institutional use they are perfectly valid.",
    },
    "cert_gen_years": {"ro": " ani", "en": " years"},
    "cert_gen_key_standard": {"ro": "2048 biti (standard)", "en": "2048 bits (standard)"},
    "cert_gen_key_strong": {"ro": "4096 biti (mai sigur, mai lent)", "en": "4096 bits (stronger, slower)"},
    "cert_gen_generațing": {"ro": "Se generează...", "en": "Generating..."},
    "cert_gen_success": {"ro": "Certificat generat cu succes!", "en": "Certificate generated successfully!"},
    "cert_gen_ask_use": {
        "ro": "Doriți sa-l setați ca certificat activ pentru semnare?",
        "en": "Do you want to set it as the active signing certificate?",
    },

    # PAdES
    "pades_multi_sig": {
        "ro": "Semnare PAdES multiplă: {n} semnături aplicate",
        "en": "Multiple PAdES signing: {n} signatures applied",
    },

    # Settings dialog
    "settings_pkcs11_lib": {"ro": "Biblioteca PKCS#11:", "en": "PKCS#11 Library:"},
    "settings_slot": {"ro": "Slot token:", "en": "Token slot:"},
    "settings_tsa": {"ro": "TSA URL:", "en": "TSA URL:"},
    "settings_reason": {"ro": "Motiv semnare:", "en": "Signing reason:"},
    "settings_location": {"ro": "Locație:", "en": "Location:"},
    "settings_theme": {"ro": "Tema:", "en": "Theme:"},
    "settings_theme_system": {"ro": "Sistem", "en": "System"},
    "settings_theme_light": {"ro": "Luminos", "en": "Light"},
    "settings_theme_dark": {"ro": "Intunecat", "en": "Dark"},

    # Common
    "btn_save": {"ro": "Salvează", "en": "Save"},
    "btn_ok": {"ro": "OK", "en": "OK"},
    "btn_cancel_generic": {"ro": "Anulează", "en": "Cancel"},
    "btn_browse": {"ro": "Selectează...", "en": "Browse..."},
    "confirm_delete": {"ro": "Confirmare ștergere", "en": "Confirm deletion"},
    "error": {"ro": "Eroare", "en": "Error"},
    "warning": {"ro": "Avertizare", "en": "Warning"},
    "info": {"ro": "Informație", "en": "Information"},
    "yes": {"ro": "Da", "en": "Yes"},
    "no": {"ro": "Nu", "en": "No"},

    # Preview widget
    "prev_page": {"ro": "Pagina anterioara", "en": "Previous page"},
    "next_page": {"ro": "Pagina urmatoare", "en": "Next page"},
    "btn_all": {"ro": "Toate", "en": "All"},
    "btn_none": {"ro": "Niciuna", "en": "None"},
    "btn_first": {"ro": "Prima", "en": "First"},
    "btn_last": {"ro": "Ultima", "en": "Last"},
    "stamp_on_page": {"ro": "Semnează pe această pagină", "en": "Sign on this page"},
    "stamp_on_page_short": {"ro": "Această pagină", "en": "This page"},
    "select_pdf_hint": {"ro": "Selectați un fișier PDF din lista.", "en": "Select a PDF file from the list."},
    "drag_stamp_hint": {"ro": "Trage ștampilă pentru repozitionare", "en": "Drag stamp to reposition"},
    "pdf_xfa_preview_hint": {
        "ro": "PDF XFA/LiveCycle: preview-ul afișează fallback-ul Adobe; semnarea cu token/P12 se face invizibil, păstrând formularul",
        "en": "XFA/LiveCycle PDF: preview shows Adobe fallback; token/P12 signing is invisible and preserves the form",
    },
    "preview_template_valid": {
        "ro": "string găsit: {count} apariție/apariții pe pag. {pages}",
        "en": "string found: {count} occurrence(s) on p. {pages}",
    },
    "preview_template_invalid": {
        "ro": "nu se va semna: {reason}",
        "en": "will not sign: {reason}",
    },
    "preview_template_warning": {
        "ro": "atenție: {reason}",
        "en": "warning: {reason}",
    },
    "no_pages_selected": {"ro": "Nicio pagină selectată", "en": "No pages selected"},
    "all_pages_selected": {"ro": "Toate {n} paginile selectate", "en": "All {n} pages selected"},
    "no_occurrences": {"ro": "Nicio apariție găsită!", "en": "No occurrences found!"},
    "occurrences_found": {"ro": "Apariții găsite: {n}", "en": "Occurrences found: {n}"},
    "variants_searched": {"ro": "Variante căutate: {v}", "en": "Variants searched: {v}"},
    "btn_prev_occ": {"ro": "< Anterior", "en": "< Previous"},
    "btn_next_occ": {"ro": "Următor >", "en": "Next >"},
    "btn_select_all": {"ro": "Selectează toate", "en": "Select all"},
    "btn_deselect_all": {"ro": "Deselectează toate", "en": "Deselect all"},
    "lbl_preview": {"ro": "Preview", "en": "Preview"},
    "ready": {"ro": "Gata.", "en": "Ready."},
    "files_in_list": {"ro": "{n} fișier(e) in lista.", "en": "{n} file(s) in list."},
    "btn_remove": {"ro": "Șterge", "en": "Remove"},

    # Designer
    "designer_title": {"ro": "Designer ștampilă", "en": "Stamp designer"},
    "no_stamp_selected": {"ro": "Nicio ștampilă selectată", "en": "No stamp selected"},
    "no_pdf_loaded": {"ro": "Niciun PDF încărcat", "en": "No PDF loaded"},
    "load_pdf_hint": {"ro": "Încărcați un PDF pentru preview", "en": "Load a PDF for preview"},
    "load_pdf_btn": {"ro": "Încarcă PDF", "en": "Load PDF"},
    "select_pdf_preview": {"ro": "Selectați PDF pentru preview", "en": "Select PDF for preview"},
    "stamp_dimensions": {"ro": "Dimensiuni", "en": "Dimensions"},

    # Signing results
    "result_summary": {"ro": "Rezultat:", "en": "Result:"},
    "signing_file": {"ro": "Semnez:", "en": "Signing:"},
    "stopping": {"ro": "Se opreste semnarea...", "en": "Stopping signing..."},
    "cert_gen_pwd_prompt": {"ro": "Introduceti parola pentru certificatul:", "en": "Enter the password for certificate:"},
    "no_stamp_warning": {"ro": "Nu este selectată nicio ștampilă.", "en": "No stamp selected."},
    "no_template_warning": {"ro": "Selectați un șablon de semnare înainte de a semna.", "en": "Please select a signing template before signing."},
    "manual_no_placements_warning": {
        "ro": "În modul Manual, plasați cel puțin o semnătură pe preview înainte de semnare.",
        "en": "In Manual mode, place at least one signature on the preview before signing.",
    },
    "pdf_xfa_title": {
        "ro": "PDF XFA/LiveCycle",
        "en": "XFA/LiveCycle PDF",
    },
    "pdf_xfa_selected_message": {
        "ro": "Fișierul selectat este un formular XFA/Adobe LiveCycle:\n\n{files}\n\nPreview-ul intern poate afișa doar pagina fallback „Please wait”, nu conținutul real. Cu token/P12, SignPDF va semna în câmpul de semnătură al formularului (de ex. ordonator de credite) sau, dacă nu există, invizibil în container — păstrând formularul XFA valid (compatibil ForexeBug). Ștampila vizuală/manuală nu este disponibilă pentru acest tip de PDF.",
        "en": "The selected file is an XFA/Adobe LiveCycle form:\n\n{files}\n\nThe internal preview can only show the “Please wait” fallback page, not the real document content. With token/P12, SignPDF will sign into the form's signature field (e.g. authorizing officer) or, if none exists, invisibly in the container — keeping the XFA form valid (ForexeBug compatible). Visual/manual stamps are not available for this PDF type.",
    },
    "pdf_xfa_signing_blocked": {
        "ro": "Semnarea a fost oprită pentru că aceste PDF-uri sunt formulare XFA/Adobe LiveCycle și nu este disponibil un token/P12 activ:\n\n{files}\n\nPentru XFA, SignPDF poate semna doar digital invizibil în container. Semnarea vizuală ar atinge pagina fallback, nu formularul real.",
        "en": "Signing was stopped because these PDFs are XFA/Adobe LiveCycle forms and no active token/P12 is available:\n\n{files}\n\nFor XFA, SignPDF can only add an invisible digital signature in the container. Visual signing would target the fallback page, not the real form.",
    },
    "pdf_xfa_log": {
        "ro": "PDF XFA detectat: {file}. Preview-ul poate afișa doar fallback-ul; semnarea cu token/P12 va fi invizibilă.",
        "en": "XFA PDF detected: {file}. Preview can only show the fallback; token/P12 signing will be invisible.",
    },
    "pdf_xfa_block_log": {
        "ro": "Semnare blocată: PDF XFA/LiveCycle detectat: {files}",
        "en": "Signing blocked: XFA/LiveCycle PDF detected: {files}",
    },
    "pdf_xfa_container_log": {
        "ro": "PDF XFA/LiveCycle detectat: se semnează invizibil în container, fără ștampilă vizuală: {files}",
        "en": "XFA/LiveCycle PDF detected: signing invisibly in the container, without a visual stamp: {files}",
    },
    "signer_xfa_container_only": {
        "ro": "PDF XFA/LiveCycle: păstrez formularul și adaug doar semnătură digitală invizibilă.",
        "en": "XFA/LiveCycle PDF: preserving the form and adding only an invisible digital signature.",
    },
    "signer_xfa_requires_digital_signature": {
        "ro": "PDF XFA/LiveCycle poate fi semnat doar cu token/P12 activ, invizibil în container. Semnarea vizuală/manuală nu este suportată pentru acest tip de formular.",
        "en": "XFA/LiveCycle PDF can only be signed with an active token/P12, invisibly in the container. Visual/manual signing is not supported for this form type.",
    },
    "signer_existing_field_target": {
        "ro": "Semnez în câmpul de semnătură existent al formularului: „{field}”.",
        "en": "Signing into the form's existing signature field: “{field}”.",
    },
    "signer_existing_field_missing": {
        "ro": "Câmpul de semnătură „{field}” nu există sau este deja semnat — folosesc semnătura standard.",
        "en": "Signature field “{field}” does not exist or is already signed — falling back to the standard signature.",
    },
    "sig_field_picker_title": {
        "ro": "Alege câmpul de semnătură",
        "en": "Choose signature field",
    },
    "sig_field_picker_message": {
        "ro": "Formularul {file} conține câmpuri de semnătură predefinite.\nAlege câmpul în care se aplică semnătura (de ex. ordonator de credite):",
        "en": "The form {file} contains predefined signature fields.\nChoose the field to sign (e.g. authorizing officer):",
    },
    "sig_field_picker_page": {
        "ro": "pagina {page}",
        "en": "page {page}",
    },
    "sig_field_picker_remember": {
        "ro": "Reține alegerea pentru formulare similare (potrivire după nume)",
        "en": "Remember this choice for similar forms (match by name)",
    },
    "sig_field_picker_invisible": {
        "ro": "Fără câmp — semnătură invizibilă în container",
        "en": "No field — invisible signature in the container",
    },
    "xfa_anchor_matched": {
        "ro": "Text-ancoră „{text}” găsit în formular → semnez câmpul: {field}",
        "en": "Anchor text “{text}” found in the form → signing field: {field}",
    },
    "settings_xfa_anchor_label": {
        "ro": "Text lângă care se semnează (XFA/ForexeBug):",
        "en": "Text next to the signature (XFA/ForexeBug):",
    },
    "settings_xfa_anchor_hint": {
        "ro": "Textul fix de aprobare tipărit lângă blocul de semnătură (ex. „Aprob cele prevazute in prezentul document”). Câmpul de semnătură de lângă el este ales automat.",
        "en": "The fixed approval text printed next to the signature block (e.g. “Aprob cele prevazute in prezentul document”). The adjacent signature field is picked automatically.",
    },
    "visual_fallback_confirm": {
        "ro": "Nu este disponibil niciun certificat/token pentru modul selectat ({original}). Aplicația poate continua doar cu ștampilă vizuală, fără semnătură criptografică.\n\nContinuați?",
        "en": "No certificate/token is available for the selected mode ({original}). The app can continue with a visual stamp only, without a cryptographic signature.\n\nContinue?",
    },
    "self_signed_p12_confirm": {
        "ro": "Certificatul P12 selectat pare generat local de SignPDF și este self-signed:\n\n{path}\n\nSemnăturile vor apărea ca self-signed, nu ca DigiSign/certSIGN/STS. Continuați?",
        "en": "The selected P12 certificate appears to be generated locally by SignPDF and is self-signed:\n\n{path}\n\nSignatures will appear as self-signed, not DigiSign/certSIGN/STS. Continue?",
    },
    "cert_selected": {"ro": "Certificat selectat:", "en": "Certificate selected:"},
    "cert_generated_set": {"ro": "Certificat generat si setat:", "en": "Certificate generated and set:"},
    "sel_pages": {"ro": "Pag. {p} ({n}/{t})", "en": "Pg. {p} ({n}/{t})"},
    "select_files_title": {"ro": "Selectați fișiere", "en": "Select files"},
    "select_cert_title": {"ro": "Selectați certificatul digital", "en": "Select digital certificate"},
    "converting_files": {"ro": "Se convertesc {n} fișier(e) in PDF...", "en": "Converting {n} file(s) to PDF..."},
    "conversion_done": {"ro": "Conversie finalizata.", "en": "Conversion done."},
    "signing_mode_label_log": {"ro": "Mod semnare:", "en": "Signing mode:"},
    "output_dir_log": {"ro": "Director ieșire:", "en": "Output directory:"},
    "output_dir_per_file": {
        "ro": "(același folder ca fișierul sursă)",
        "en": "(same folder as source file)",
    },
}


# ── Public API ───────────────────────────────────────────────────────────────

def set_language(lang: str):
    """Set the current language ('ro' or 'en')."""
    global _current_lang
    if lang not in ("ro", "en"):
        log.warning(f"Unsupported language '{lang}', falling back to 'en'")
        lang = "en"
    _current_lang = lang
    log.info(f"Language set to: {lang}")


def get_language() -> str:
    """Get the current language code."""
    return _current_lang


def tr(key: str, **kwargs) -> str:
    """
    Translate a key to the current language.

    Supports format substitution:
        tr("pades_multi_sig", n=3) -> "Semnare PAdES multiplă: 3 semnaturi aplicate"
    """
    entry = _TRANSLATIONS.get(key)
    if entry is None:
        log.debug(f"Missing translation key: '{key}'")
        return key

    text = entry.get(_current_lang) or entry.get("en") or entry.get("ro", key)

    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError):
            pass

    return text


def get_available_languages() -> list[tuple[str, str]]:
    """Return list of (code, label) for available languages."""
    return [("en", "English")]

# ── Designer keys (added for complete i18n) ──────────────────────────────────
_TRANSLATIONS.update({
    # Designer window
    "designer_window_title": {"ro": "SignPDF — Designer Ștampilă", "en": "SignPDF — Stamp Designer"},
    "designer_window_title_named": {"ro": "SignPDF — Designer Ștampilă — {name}{mod}", "en": "SignPDF — Stamp Designer — {name}{mod}"},
    "lbl_stamp": {"ro": "Ștampilă:", "en": "Stamp:"},
    "lbl_name": {"ro": "Nume:", "en": "Name:"},
    "btn_save_stamp": {"ro": "Salvează", "en": "Save"},
    "btn_save_as_stamp": {"ro": "Salvează ca...", "en": "Save as..."},
    "btn_new_stamp": {"ro": "Nou", "en": "New"},
    "btn_delete_stamp": {"ro": "Șterge", "en": "Delete"},
    "btn_delete_stamp_tip": {"ro": "Șterge definitiv modelul de ștampilă curent", "en": "Permanently delete the current stamp template"},
    "btn_debug": {"ro": "Debug", "en": "Debug"},
    "btn_debug_tip": {"ro": "Afișează informații de debugging", "en": "Show debugging information"},
    "btn_refresh": {"ro": "Refresh", "en": "Refresh"},
    "btn_refresh_tip": {"ro": "Forțează actualizare preview", "en": "Force preview refresh"},

    # Text panel
    "grp_lines": {"ro": "Linii text", "en": "Text lines"},
    "grp_editor": {"ro": "Editare linie selectată", "en": "Edit selected line"},
    "txt_placeholder": {"ro": "Text... ({date}, {time}, {first_name})", "en": "Text... ({date}, {time}, {first_name})"},
    "txt_variables_hint": {"ro": "Variabile: {date} {time} {datetime} {first_name} {last_name} {filename}", "en": "Variables: {date} {time} {datetime} {first_name} {last_name} {filename}"},
    "btn_add_line_tip": {"ro": "Adaugă linie", "en": "Add line"},
    "btn_remove_line_tip": {"ro": "Șterge linia", "en": "Remove line"},
    "btn_move_up_tip": {"ro": "Mută sus", "en": "Move up"},
    "btn_move_down_tip": {"ro": "Mută jos", "en": "Move down"},
    "btn_duplicate_tip": {"ro": "Duplică linia", "en": "Duplicate line"},
    "grp_text_block": {"ro": "Bloc text", "en": "Text block"},
    "grp_scale": {"ro": "Scală", "en": "Scale"},

    # Container panel
    "grp_border": {"ro": "Bordură", "en": "Border"},
    "chk_border_enabled": {"ro": "Activată", "en": "Enabled"},
    "grp_background": {"ro": "Fundal", "en": "Background"},
    "grp_padding": {"ro": "Padding (spațiere internă)", "en": "Padding (internal spacing)"},

    # Logo panel
    "grp_logo": {"ro": "Logo", "en": "Logo"},
    "chk_logo_enabled": {"ro": "Activat", "en": "Enabled"},
    "logo_placeholder": {"ro": "Cale imagine logo...", "en": "Logo image path..."},

    # Placement panel
    "grp_placement": {"ro": "Mod plasare", "en": "Placement mode"},
    "grp_position": {"ro": "Poziție și dimensiune", "en": "Position and size"},
    "lbl_position": {"ro": "Poziție:", "en": "Position:"},
    "pos_above": {"ro": "Deasupra textului", "en": "Above text"},
    "pos_below": {"ro": "Sub text", "en": "Below text"},
    "pos_left": {"ro": "Stânga", "en": "Left"},
    "pos_right": {"ro": "Dreapta", "en": "Right"},
    "pos_overlay": {"ro": "Centrat (suprapus)", "en": "Centered (overlay)"},
    "lbl_name_variants": {"ro": "Variante nume (una pe linie):", "en": "Name variants (one per line):"},

    # Handwritten panel
    "grp_handwritten": {"ro": "Imagine semnătură", "en": "Signature image"},
    "chk_handwritten": {"ro": "Activează semnătura olografă", "en": "Enable handwritten signature"},
    "hw_placeholder": {"ro": "Selectați imaginea semnăturii...", "en": "Select signature image..."},
    "hw_no_image": {"ro": "Nicio imagine selectată", "en": "No image selected"},

    # Preview canvas (designer)
    "occ_sign_here": {"ro": "Semnează aici", "en": "Sign here"},
    "occ_selected": {"ro": "Selectate: {s}/{t}", "en": "Selected: {s}/{t}"},
    "dims_label": {"ro": "Dimensiuni: --", "en": "Dimensions: --"},
    "dims_format": {"ro": "Dimensiuni: {w} × {h} pt ({wmm} × {hmm} mm)", "en": "Dimensions: {w} × {h} pt ({wmm} × {hmm} mm)"},
    "preview_error": {"ro": "Eroare preview:", "en": "Preview error:"},
})

# ── Additional form labels ───────────────────────────────────────────────────
_TRANSLATIONS.update({
    "lbl_mode": {"ro": "Mod:", "en": "Mode:"},
    "lbl_anchor": {"ro": "Ancoră:", "en": "Anchor:"},
    "lbl_margin_x": {"ro": "Margine X:", "en": "Margin X:"},
    "lbl_margin_y": {"ro": "Margine Y:", "en": "Margin Y:"},
    "lbl_stamp_position": {"ro": "Poziție ștampilă:", "en": "Stamp position:"},
    "lbl_scale_factor": {"ro": "Factor scală:", "en": "Scale factor:"},
    "lbl_text": {"ro": "Text:", "en": "Text:"},
    "lbl_font_family": {"ro": "Font:", "en": "Font:"},
    "lbl_style": {"ro": "Stil:", "en": "Style:"},
    "lbl_size": {"ro": "Dimensiune:", "en": "Size:"},
    "lbl_color": {"ro": "Culoare:", "en": "Color:"},
    "lbl_opacity": {"ro": "Opacitate:", "en": "Opacity:"},
    "lbl_align": {"ro": "Aliniere:", "en": "Alignment:"},
    "lbl_line_spacing": {"ro": "Spațiere linii:", "en": "Line spacing:"},
    "new_line": {"ro": "Linie nouă", "en": "New line"},
})

_TRANSLATIONS.update({
    "lbl_border_color": {"ro": "Culoare:", "en": "Color:"},
    "lbl_border_width": {"ro": "Grosime:", "en": "Width:"},
    "lbl_border_style": {"ro": "Stil:", "en": "Style:"},
    "lbl_border_radius": {"ro": "Rază colțuri:", "en": "Corner radius:"},
    "lbl_border_opacity": {"ro": "Opacitate:", "en": "Opacity:"},
    "lbl_bg_color": {"ro": "Culoare:", "en": "Color:"},
    "lbl_bg_opacity": {"ro": "Opacitate:", "en": "Opacity:"},
    "lbl_pad_top": {"ro": "Sus:", "en": "Top:"},
    "lbl_pad_right": {"ro": "Dreapta:", "en": "Right:"},
    "lbl_pad_bottom": {"ro": "Jos:", "en": "Bottom:"},
    "lbl_pad_left": {"ro": "Stânga:", "en": "Left:"},
    "lbl_source": {"ro": "Sursă:", "en": "Source:"},
    "hw_grp_position": {"ro": "Poziție și dimensiune", "en": "Position and size"},
    "hw_lbl_position": {"ro": "Poziție:", "en": "Position:"},
    "hw_above": {"ro": "Deasupra textului", "en": "Above text"},
    "hw_below": {"ro": "Sub text", "en": "Below text"},
    "hw_left": {"ro": "Stânga", "en": "Left"},
    "hw_right": {"ro": "Dreapta", "en": "Right"},
    "hw_overlay": {"ro": "Centrat (suprapus)", "en": "Centered (overlay)"},
})

# ── Dialogs keys ─────────────────────────────────────────────────────────────
_TRANSLATIONS.update({
    # Name not found dialog
    "name_not_found_title": {"ro": "Nume negăsit în document", "en": "Name not found in document"},
    "batch_cancel_tip": {"ro": "Anulează complet batch-ul de semnare", "en": "Cancel entire signing batch"},
    "converted_from": {"ro": "Convertit din: {path}\nPDF: {pdf}", "en": "Converted from: {path}\nPDF: {pdf}"},

    # PIN dialog
    "pin_prompt": {"ro": "Introduceți PIN-ul token-ului USB:", "en": "Enter the USB token PIN:"},

    # Settings dialog
    "settings_title": {"ro": "Setări SignPDF", "en": "SignPDF Settings"},
    "settings_output_default": {"ro": "Director ieșire implicit:", "en": "Default output directory:"},

    # Certificate generator dialog
    "cert_gen_title": {"ro": "Generare certificat digital", "en": "Generate digital certificate"},
    "cert_gen_cn": {"ro": "Nume (CN)*:", "en": "Name (CN)*:"},
    "cert_gen_org": {"ro": "Organizație (O):", "en": "Organization (O):"},
    "cert_gen_ou": {"ro": "Departament (OU):", "en": "Department (OU):"},
    "cert_gen_locality": {"ro": "Localitate (L):", "en": "Locality (L):"},
    "cert_gen_state": {"ro": "Județ/Sector (ST):", "en": "State/Province (ST):"},
    "cert_gen_country": {"ro": "Țară (C):", "en": "Country (C):"},
    "cert_gen_email": {"ro": "Email:", "en": "Email:"},
    "cert_gen_validity": {"ro": "Valabilitate:", "en": "Validity:"},
    "cert_gen_key": {"ro": "Cheie RSA:", "en": "RSA Key:"},
    "cert_gen_pwd_group": {"ro": "Parolă certificat", "en": "Certificate password"},
    "cert_gen_pwd": {"ro": "Parolă*:", "en": "Password*:"},
    "cert_gen_pwd_confirm": {"ro": "Confirmare*:", "en": "Confirm*:"},
    "cert_gen_pwd_min": {"ro": "Minim 4 caractere", "en": "Minimum 4 characters"},
    "cert_gen_pwd_confirm_ph": {"ro": "Confirmare parolă", "en": "Confirm password"},
    "cert_gen_btn": {"ro": "Generează certificat", "en": "Generate certificate"},
    "cert_gen_generating": {"ro": "Se generează...", "en": "Generating..."},
    "cert_gen_in_progress": {"ro": "Generare în curs...", "en": "Generation in progress..."},

    # Generated certificates dialog
    "cert_list_title": {"ro": "Certificate P12/PFX", "en": "P12/PFX certificates"},
    "cert_list_select": {"ro": "Selectați un certificat pentru detalii.", "en": "Select a certificate for details."},
    "cert_list_use": {"ro": "Folosește certificatul", "en": "Use certificate"},
    "cert_list_delete": {"ro": "Șterge", "en": "Delete"},
    "cert_list_import": {"ro": "Importă P12/PFX", "en": "Import P12/PFX"},
    "cert_list_import_title": {"ro": "Importă certificat P12/PFX", "en": "Import P12/PFX certificate"},
    "cert_list_import_error": {"ro": "Importul a eșuat: {error}", "en": "Import failed: {error}"},

    # Profile dialog
    "profile_name_ph": {"ro": "ex: Popescu Ion", "en": "e.g.: Ion Popescu"},
    "profile_title_ph": {"ro": "ex: Director General", "en": "e.g.: General Director"},
    "profile_org_ph": {"ro": "ex: Organizația dvs.", "en": "e.g.: Your organization"},
    "profile_reason_ph": {"ro": "ex: Semnat de Popescu Ion", "en": "e.g.: Signed by Ion Popescu"},

    # Shortcuts dialog
    "shortcuts_title": {"ro": "Scurtături tastatură", "en": "Keyboard shortcuts"},

    # About dialog
    "about_title": {"ro": "Despre SignPDF", "en": "About SignPDF"},
})

# ── Designer hardcoded strings (full i18n) ────────────────────────────────────
_TRANSLATIONS.update({
    # Designer menu items
    "menu_designer_file": {"ro": "&Fișier", "en": "&File"},
    "menu_new_stamp": {"ro": "Ștampilă nouă", "en": "New stamp"},
    "menu_duplicate_stamp": {"ro": "Duplică ștampila curentă", "en": "Duplicate current stamp"},
    "menu_save_stamp": {"ro": "Salvează ștampila", "en": "Save stamp"},
    "menu_save_stamp_as": {"ro": "Salvează ca...", "en": "Save as..."},
    "menu_import_json": {"ro": "Import JSON...", "en": "Import JSON..."},
    "menu_export_json": {"ro": "Export JSON...", "en": "Export JSON..."},
    "menu_close": {"ro": "Închide", "en": "Close"},

    # Designer tabs
    "tab_container": {"ro": "Container", "en": "Container"},
    "tab_logo": {"ro": "Logo", "en": "Logo"},
    "tab_text": {"ro": "Text", "en": "Text"},
    "tab_placement": {"ro": "Plasare", "en": "Placement"},
    "tab_handwritten": {"ro": "Olograf", "en": "Handwritten"},

    # Designer messages
    "save_need_name": {"ro": "Introduceți un nume pentru ștampilă.", "en": "Enter a name for the stamp."},
    "save_success_title": {"ro": "Salvare reușită ✓", "en": "Save successful ✓"},
    "save_success_msg": {"ro": "Ștampila '{name}' a fost salvată cu succes!\n\nLocație:\n{path}\n\nDimensiune: {size} bytes", "en": "Stamp '{name}' saved successfully!\n\nLocation:\n{path}\n\nSize: {size} bytes"},
    "save_error_title": {"ro": "Eroare la salvare ✗", "en": "Save error ✗"},
    "save_error_msg": {"ro": "Nu s-a putut salva ștampila '{name}'!\n\nEroare: {error}\n\nDirector stamps: {dir}\nVerificați permisiunile!", "en": "Could not save stamp '{name}'!\n\nError: {error}\n\nStamps directory: {dir}\nCheck permissions!"},
    "save_as_title": {"ro": "Salvează ca...", "en": "Save as..."},
    "save_as_prompt": {"ro": "Nume ștampilă nouă:", "en": "New stamp name:"},
    "delete_confirm_title": {"ro": "Confirmare ștergere", "en": "Confirm deletion"},
    "delete_confirm_msg": {"ro": "Sigur doriți să ștergeți ștampila '{name}'?\n\nAcțiunea este permanentă și nu poate fi anulată.", "en": "Are you sure you want to delete stamp '{name}'?\n\nThis action is permanent and cannot be undone."},
    "delete_error_title": {"ro": "Eroare la ștergere", "en": "Delete error"},
    "delete_error_msg": {"ro": "Nu s-a putut șterge fișierul:\n{path}\n\nEroare: {error}", "en": "Could not delete file:\n{path}\n\nError: {error}"},
    "delete_success_title": {"ro": "Ștergere reușită", "en": "Deletion successful"},
    "stamp_deleted_msg": {"ro": "Ștampila '{name}' a fost ștearsă.", "en": "Stamp '{name}' has been deleted."},
    "stamp_deleted_file": {"ro": "Fișier eliminat: {path}", "en": "File removed: {path}"},
    "import_stamp_title": {"ro": "Import ștampilă JSON", "en": "Import stamp JSON"},
    "import_error_title": {"ro": "Eroare import", "en": "Import error"},
    "export_stamp_title": {"ro": "Export ștampilă JSON", "en": "Export stamp JSON"},
    "export_error_title": {"ro": "Eroare export", "en": "Export error"},
    "imported_msg": {"ro": "Importat: {name}", "en": "Imported: {name}"},
    "exported_msg": {"ro": "Exportat: {path}", "en": "Exported: {path}"},
    "unnamed_stamp": {"ro": "Fără nume", "en": "Unnamed"},
    "stamp_saved_to": {"ro": "Ștampila '{name}' salvată în {path}", "en": "Stamp '{name}' saved to {path}"},

    # Main preview widget occurrences
    "occ_found_count": {"ro": "Apariții găsite: {n}", "en": "Occurrences found: {n}"},
    "occ_variants_searched": {"ro": "Variante căutate: {v}", "en": "Variants searched: {v}"},
    "occ_page_variant": {"ro": "Pag. {p}: \"{v}\"", "en": "Pg. {p}: \"{v}\""},
    "occ_position_info": {"ro": "Poziție: ({x}, {y})", "en": "Position: ({x}, {y})"},

    # Main window misc hardcoded
    "cert_delete_title": {"ro": "Confirmare ștergere", "en": "Confirm deletion"},
    "name_variants_count": {"ro": "Variante nume: {n}", "en": "Name variants: {n}"},
    "shortcut_designer": {"ro": "Deschide Designer ștampilă", "en": "Open Stamp Designer"},
    "token_comm_error_title": {"ro": "Eroare de comunicare", "en": "Communication error"},
    "token_connect_error_title": {"ro": "Eroare la conectarea token-ului", "en": "Token connection error"},
    "token_connect_error_msg": {"ro": "Nu s-a putut realiza conexiunea la token.", "en": "Could not connect to the token."},
    "confirm_title": {"ro": "Confirmare", "en": "Confirmation"},
    "stamps_reloaded": {"ro": "Ștampile reîncărcate.", "en": "Stamps reloaded."},
    "debug_info_title": {"ro": "Informații debug", "en": "Debug information"},

    # Settings - TSA fallback
    "settings_tsa_urls": {"ro": "TSA fallback (un URL pe linie):", "en": "TSA fallback (one URL per line):"},
    "settings_tsa_hint": {
        "ro": "URL principal pentru timestamp RFC 3161. Se poate introduce manual.",
        "en": "Primary RFC 3161 timestamp URL. Can be entered manually.",
    },
    "settings_tsa_urls_hint": {
        "ro": "Servere încercate pe rând; poți scrie direct sau folosi Add URL.",
        "en": "Servers tried in order; type directly or use Add URL.",
    },
    "settings_tsa_add_url": {"ro": "Add URL", "en": "Add URL"},
    "settings_tsa_add_url_title": {"ro": "Adaugă TSA URL", "en": "Add TSA URL"},
    "settings_tsa_add_url_label": {"ro": "TSA URL:", "en": "TSA URL:"},
    "settings_tsa_urls_tip": {
        "ro": "Lista de servere TSA (Time Stamp Authority) încercate pe rând.\n"
              "Dacă primul eșuează, se încearcă următorul, etc.\n"
              "Dacă toate eșuează, semnarea se face fără timestamp.",
        "en": "List of TSA (Time Stamp Authority) servers tried in order.\n"
              "If the first fails, the next is tried, etc.\n"
              "If all fail, signing proceeds without timestamp.",
    },
    "settings_pades_profile": {
        "ro": "Profil dovezi PAdES:",
        "en": "PAdES evidence profile:",
    },
    "settings_auto_signing_preference": {
        "ro": "Prioritate Auto:",
        "en": "Auto priority:",
    },
    "settings_auto_signing_preference_hint": {
        "ro": "Când token-ul și certificatul digital sunt ambele disponibile, alege sursa folosită pentru semnare.",
        "en": "When both token and digital certificate are available, choose which source is used for signing.",
    },
    "settings_auto_signing_preference_tip": {
        "ro": "Afectează doar modul Auto. Modurile Token și Digital rămân explicite.",
        "en": "Only affects Auto mode. Token and Digital modes remain explicit.",
    },
    "auto_pref_token_first": {
        "ro": "Token primul",
        "en": "Token first",
    },
    "auto_pref_p12_first": {
        "ro": "Digital primul",
        "en": "Digital first",
    },
    "settings_pades_profile_hint": {
        "ro": "Controlează ce dovezi trebuie incluse în semnătura cu certificat.",
        "en": "Controls which evidence must be embedded in certificate signatures.",
    },
    "settings_pades_profile_tip": {
        "ro": "Standard încearcă timestamp, dar poate continua fără el. Profilurile stricte opresc semnarea dacă dovada cerută nu poate fi aplicată.",
        "en": "Standard tries timestamping, but can continue without it. Strict profiles stop signing if the required evidence cannot be applied.",
    },
    "pades_profile_standard": {
        "ro": "Standard - timestamp opțional",
        "en": "Standard - optional timestamp",
    },
    "pades_profile_timestamp_required": {
        "ro": "Timestamp obligatoriu",
        "en": "Timestamp required",
    },
    "pades_profile_ltv_required": {
        "ro": "LTV obligatoriu",
        "en": "LTV required",
    },
    "pades_profile_qualified_strict": {
        "ro": "Calificat strict",
        "en": "Qualified strict",
    },
    "pades_block_visual_fallback": {
        "ro": "Profilul PAdES selectat cere semnare cu certificat; semnarea vizuală/fallback-ul vizual nu poate include timestamp/LTV.",
        "en": "The selected PAdES profile requires certificate signing; visual-only signing or visual fallback cannot include timestamp/LTV.",
    },
    "settings_trust_store": {"ro": "Certificate CA de încredere:", "en": "Trusted CA certificates:"},
    "settings_trust_store_hint": {
        "ro": "Fișiere root/intermediate CA (.pem/.crt/.cer), câte unul pe linie.",
        "en": "Root/intermediate CA files (.pem/.crt/.cer), one per line.",
    },
    "settings_trust_store_add": {"ro": "Add CA...", "en": "Add CA..."},
    "settings_trust_store_browse": {
        "ro": "Selectează certificate CA de încredere",
        "en": "Select trusted CA certificates",
    },
    "filter_ca_certificates": {
        "ro": "Certificate CA (*.pem *.crt *.cer);;Toate fișierele (*)",
        "en": "CA certificates (*.pem *.crt *.cer);;All files (*)",
    },
    "settings_trust_store_tip": {
        "ro": "Căi către fișiere .pem/.crt/.cer cu certificate CA suplimentare.\n"
              "Un fișier per linie. Folosite la verificarea semnăturilor.",
        "en": "Paths to .pem/.crt/.cer files with additional CA certificates.\n"
              "One file per line. Used for signature verification.",
    },
    "settings_trust_store_desc": {
        "ro": ("Certificatele CA (Certificate Authority) sunt necesare pentru a valida lanțul de încredere\n"
               "al semnăturii tale digitale: certificatul tău → CA intermediar → CA root.\n"
               "De obicei, aplicația le descarcă automat. Adaugă manual doar dacă ai un certificat\n"
               "de la o CA care nu e recunoscută automat (câte un fișier .pem/.crt/.cer pe linie).\n"
               "Dacă folosești certificat self-signed sau doar semnătură vizuală, lasă gol."),
        "en": ("CA (Certificate Authority) certificates are needed to validate the trust chain\n"
               "of your digital signature: your cert → intermediate CA → root CA.\n"
               "Usually, the app downloads them automatically. Add manually only if you have\n"
               "a certificate from a CA that isn't auto-recognized (one .pem/.crt/.cer file per line).\n"
               "If using a self-signed certificate or visual-only signing, leave empty."),
    },

    # Certificate chain validation
    "verify_chain_valid": {"ro": "Lanț de certificare valid", "en": "Valid certificate chain"},
    "verify_chain_invalid": {"ro": "Lanț de certificare invalid", "en": "Invalid certificate chain"},
    "verify_chain_partial": {"ro": "Lanț de certificare parțial verificat", "en": "Partially verified certificate chain"},
    "verify_chain_depth": {"ro": "Adâncime lanț: {n} certificate", "en": "Chain depth: {n} certificates"},
    "verify_ca_issuer": {"ro": "Emis de CA: {ca}", "en": "Issued by CA: {ca}"},
    "verify_revoked": {"ro": "Certificat REVOCAT", "en": "Certificate REVOKED"},
    "verify_revocation": {"ro": "Revocare:", "en": "Revocation:"},
    "verify_revocation_ok": {"ro": "Verificată cu datele din document", "en": "Checked against the data stored in the document"},
    "verify_revocation_unknown": {"ro": "Neverificată (documentul nu conține date de revocare)", "en": "Not checked (the document carries no revocation data)"},
    "verify_changed_after": {"ro": "Document modificat după semnare", "en": "Document changed after signing"},
    "verify_changed_after_detail": {
        "ro": "Fișierul a fost modificat după această semnătură. Conținutul afișat poate diferi de cel semnat.",
        "en": "The file was changed after this signature. What you see may differ from what was signed.",
    },
    "verify_doc_timestamp": {"ro": "Marcă temporală de arhivare", "en": "Archive timestamp"},
    "verify_timestamp_unverified": {
        "ro": "Prezent, dar emitentul nu a putut fi verificat ({date})",
        "en": "Present, but its issuer could not be verified ({date})",
    },
    "verify_expired_valid_then": {
        "ro": "Certificatul a expirat între timp, dar era valabil la semnare",
        "en": "The certificate has expired since, but was valid when signing",
    },
    "verify_expired": {"ro": "Certificat expirat!", "en": "Certificate expired!"},
    "verify_not_yet_valid": {"ro": "Certificat nu este încă valid", "en": "Certificate not yet valid"},
    "verify_timestamp_ok": {"ro": "Timestamp verificat ({tsa})", "en": "Timestamp verified ({tsa})"},
    "verify_no_timestamp": {"ro": "Fără timestamp", "en": "No timestamp"},

    # Templates
    "menu_templates": {"ro": "Șabloane", "en": "Templates"},
    "template_apply": {"ro": "Aplică șablon", "en": "Apply template"},
    "template_edit": {"ro": "Editează șablon", "en": "Edit template"},
    "template_manage": {"ro": "Gestionează șabloane...", "en": "Manage templates..."},
    "template_save_current": {"ro": "Salvează ca șablon...", "en": "Save as template..."},
    "template_dialog_title": {"ro": "Șabloane de semnare", "en": "Signing templates"},
    "template_name": {"ro": "Nume șablon:", "en": "Template name:"},
    "template_description": {"ro": "Descriere:", "en": "Description:"},
    "template_applied": {"ro": "Șablon '{name}' aplicat.", "en": "Template '{name}' applied."},
    "template_saved": {"ro": "Șablon '{name}' salvat.", "en": "Template '{name}' saved."},
    "template_deleted": {"ro": "Șablon '{name}' șters.", "en": "Template '{name}' deleted."},
    "template_confirm_delete": {"ro": "Sigur doriți să ștergeți șablonul '{name}'?", "en": "Are you sure you want to delete template '{name}'?"},
    "template_none": {"ro": "Nu există șabloane. Salvați configurația curentă ca șablon.", "en": "No templates. Save the current configuration as a template."},
    "template_builtin_ml": {"ro": "Semnare în lot", "en": "Batch signing"},
    "template_builtin_ml_desc": {
        "ro": "Semnare loturi de documente cu plasare automată lângă numele semnatarului.",
        "en": "Batch signing of documents with automatic placement near signer's name.",
    },
    "template_builtin_acte": {"ro": "Semnare prima pagină", "en": "Sign first page"},
    "template_builtin_acte_desc": {
        "ro": "Semnare documente cu ștampilă fixă pe prima pagină și semnătură digitală.",
        "en": "Sign documents with fixed stamp on first page and digital signature.",
    },
    "template_builtin_minimal": {"ro": "Semnare rapidă (minimală)", "en": "Quick signing (minimal)"},
    "template_builtin_minimal_desc": {
        "ro": "Semnare rapidă cu ștampilă minimală în colțul dreapta-jos, fără logo.",
        "en": "Quick signing with minimal stamp at bottom-right, no logo.",
    },
})

# ── Settings / Profiles / UI hardcoded strings ────────────────────────────────
_TRANSLATIONS.update({
    # Settings dialog tabs
    "settings_tab_general": {"ro": "General", "en": "General"},
    "settings_tab_signing": {"ro": "Semnare digitala", "en": "Digital signing"},
    "settings_tab_conversion": {"ro": "Conversie documente", "en": "Document conversion"},
    "settings_tab_management": {"ro": "Gestionare", "en": "Management"},
    "settings_tab_advanced": {"ro": "Avansat", "en": "Advanced"},

    # Management tab — defaults visibility
    "mgmt_defaults_group": {"ro": "Ștampile și șabloane implicite", "en": "Default stamps & templates"},
    "mgmt_show_default_stamps": {"ro": "Afișează ștampilele implicite", "en": "Show default stamps"},
    "mgmt_show_default_templates": {"ro": "Afișează șabloanele implicite", "en": "Show default templates"},
    "mgmt_restore_stamps": {"ro": "Restaurează ștampilele implicite", "en": "Restore default stamps"},
    "mgmt_restore_templates": {"ro": "Restaurează șabloanele implicite", "en": "Restore default templates"},
    "mgmt_restore_stamps_desc": {
        "ro": "Readuce toate ștampilele implicite ascunse.",
        "en": "Un-hide all previously hidden default stamps.",
    },
    "mgmt_restore_templates_desc": {
        "ro": "Readuce toate șabloanele implicite ascunse.",
        "en": "Un-hide all previously hidden default templates.",
    },
    "mgmt_restore_stamps_confirm": {
        "ro": "Restaurați toate ștampilele implicite?\nCele ascunse vor redeveni vizibile.",
        "en": "Restore all default stamps?\nHidden ones will become visible again.",
    },
    "mgmt_restore_templates_confirm": {
        "ro": "Restaurați toate șabloanele implicite?\nCele ascunse vor redeveni vizibile.",
        "en": "Restore all default templates?\nHidden ones will become visible again.",
    },
    "mgmt_restore_done": {
        "ro": "Valorile implicite au fost restaurate.",
        "en": "Defaults have been restored.",
    },
    "mgmt_reset_group": {"ro": "Resetare aplicație", "en": "Application reset"},
    "mgmt_reset_all": {"ro": "Resetare completă", "en": "Full reset"},
    "mgmt_reset_all_desc": {
        "ro": "Șterge TOATE datele utilizatorului: ștampile, șabloane, setări, profil.",
        "en": "Delete ALL user data: stamps, templates, settings, profile.",
    },
    "mgmt_reset_all_confirm": {
        "ro": "ATENȚIE: Toate datele utilizatorului vor fi șterse!\n\n"
              "• Ștampile create de utilizator\n"
              "• Șabloane create de utilizator\n"
              "• Setări și profil\n\n"
              "Această acțiune nu poate fi anulată.\nContinuați?",
        "en": "WARNING: All user data will be deleted!\n\n"
              "• User-created stamps\n"
              "• User-created templates\n"
              "• Settings and profile\n\n"
              "This action cannot be undone.\nContinue?",
    },
    "mgmt_reset_all_done": {
        "ro": "Datele au fost șterse. Aplicația se va reîncărca.",
        "en": "Data has been deleted. The application will reload.",
    },
    "mgmt_export_config": {
        "ro": "Exportă configurația",
        "en": "Export configuration",
    },
    "mgmt_import_config": {
        "ro": "Importă configurația",
        "en": "Import configuration",
    },
    "mgmt_export_title": {
        "ro": "Exportă configurația",
        "en": "Export Configuration",
    },
    "mgmt_import_title": {
        "ro": "Importă configurația",
        "en": "Import Configuration",
    },
    "mgmt_export_done_title": {
        "ro": "Export realizat",
        "en": "Export Complete",
    },
    "mgmt_export_done": {
        "ro": "Configurația a fost exportată în:\n{path}",
        "en": "Configuration exported to:\n{path}",
    },
    "mgmt_import_done_title": {
        "ro": "Import realizat",
        "en": "Import Complete",
    },
    "mgmt_import_done": {
        "ro": "Import finalizat:\n• Setări: {settings}\n• Ștampile: {stamps}\n• Șabloane: {templates}",
        "en": "Import complete:\n• Settings: {settings}\n• Stamps: {stamps}\n• Templates: {templates}",
    },
    "mgmt_hidden_count": {
        "ro": "{n} ștampile implicite ascunse",
        "en": "{n} default stamps hidden",
    },
    "mgmt_hidden_templates_count": {
        "ro": "{n} șabloane implicite ascunse",
        "en": "{n} default templates hidden",
    },
    "stamp_hidden_info": {
        "ro": 'Ștampila implicită „{name}" a fost ascunsă.\nO puteți restaura din Setări → Gestionare.',
        "en": 'Default stamp "{name}" has been hidden.\nYou can restore it from Settings → Management.',
    },
    "template_hidden_info": {
        "ro": 'Șablonul implicit „{name}" a fost ascuns.\nÎl puteți restaura din Setări → Gestionare.',
        "en": 'Default template "{name}" has been hidden.\nYou can restore it from Settings → Management.',
    },

    # Settings form labels
    "settings_lang_label": {"ro": "Limbă / Language:", "en": "Language:"},
    "settings_pkcs11_lib_label": {"ro": "Bibliotecă PKCS#11:", "en": "PKCS#11 Library:"},
    "settings_config_file": {"ro": "Fișier configurație:", "en": "Configuration file:"},
    "settings_stamps_dir": {"ro": "Director ștampile:", "en": "Stamps directory:"},
    "settings_open_stamps_dir": {"ro": "Deschide directorul ștampilelor", "en": "Open stamps directory"},
    "settings_btn_open_folder": {"ro": "Deschide directorul", "en": "Open folder"},
    "settings_btn_reset": {"ro": "Resetare la valori implicite", "en": "Reset to defaults"},
    "settings_reset_confirm": {
        "ro": "Sigur doriți să resetați toate setările la valorile implicite?\n\nAceastă acțiune nu poate fi anulată.",
        "en": "Are you sure you want to reset all settings to defaults?\n\nThis action cannot be undone.",
    },

    # LibreOffice conversion tab
    "settings_lo_group": {"ro": "LibreOffice (conversie DOC/DOCX/ODT → PDF)", "en": "LibreOffice (DOC/DOCX/ODT → PDF conversion)"},
    "settings_lo_path": {"ro": "Cale soffice:", "en": "soffice path:"},
    "settings_lo_path_placeholder": {"ro": "Gol = auto-detect", "en": "Empty = auto-detect"},
    "settings_lo_autodetect": {"ro": "Auto-detect", "en": "Auto-detect"},
    "settings_lo_test": {"ro": "Testeaza", "en": "Test"},
    "settings_lo_info_group": {"ro": "Informații conversie", "en": "Conversion information"},
    "settings_lo_info_text": {
        "ro": "<b>Cu LibreOffice:</b> conversie fidelă a DOCX, DOC, ODT, XLSX, PPTX, RTF, TXT<br><br>"
              "<b>Fără LibreOffice:</b> conversie Python-only limitată "
              "(DOCX → text simplu, XLSX → tabel, TXT → PDF). "
              "ODT și PPTX necesită LibreOffice.",
        "en": "<b>With LibreOffice:</b> faithful conversion of DOCX, DOC, ODT, XLSX, PPTX, RTF, TXT<br><br>"
              "<b>Without LibreOffice:</b> limited Python-only conversion "
              "(DOCX → plain text, XLSX → table, TXT → PDF). "
              "ODT and PPTX require LibreOffice.",
    },
    "settings_lo_found": {"ro": "✅ <b>LibreOffice găsit:</b> {path}", "en": "✅ <b>LibreOffice found:</b> {path}"},
    "settings_lo_not_found": {
        "ro": "❌ <b>LibreOffice NU a fost găsit.</b> Conversia DOC/DOCX va folosi metoda Python (limitată).",
        "en": "❌ <b>LibreOffice NOT found.</b> DOC/DOCX conversion will use the Python method (limited).",
    },
    "settings_lo_autodetect_found": {"ro": "🔍 Găsit automat: {path}", "en": "🔍 Auto-detected: {path}"},
    "settings_lo_autodetect_not_found": {
        "ro": "🔍 Nu s-a găsit automat. Folosiți butonul [...] pentru a selecta manual.",
        "en": "🔍 Not auto-detected. Use the [...] button to select manually.",
    },
    "settings_lo_no_path": {"ro": "❌ Nu există cale LibreOffice de testat.", "en": "❌ No LibreOffice path to test."},
    "settings_lo_file_not_found": {"ro": "❌ Fișierul nu există: {path}", "en": "❌ File not found: {path}"},
    "settings_lo_responded": {"ro": "✅ LibreOffice a răspuns (cod: {code})", "en": "✅ LibreOffice responded (code: {code})"},
    "settings_lo_timeout": {"ro": "⚠ Timeout la testare (15s)", "en": "⚠ Test timeout (15s)"},
    "settings_lo_error": {"ro": "❌ Eroare: {error}", "en": "❌ Error: {error}"},
    "settings_browse_soffice": {"ro": "Selectați executabilul LibreOffice (soffice)", "en": "Select LibreOffice executable (soffice)"},
    "settings_browse_pkcs11": {"ro": "Selectați biblioteca PKCS#11", "en": "Select PKCS#11 library"},
    "settings_browse_output": {"ro": "Director ieșire implicit", "en": "Default output directory"},

    "profile_active_tag": {"ro": "ACTIV", "en": "ACTIVE"},
    "template_name_required": {"ro": "Numele este obligatoriu.", "en": "Name is required."},

    # Name not found dialog
    "nf_title_html": {"ro": "<b>⚠️ Numele nu a fost găsit</b><br><br>", "en": "<b>⚠️ Name not found</b><br><br>"},
    "nf_file_label": {"ro": "<b>Fișier:</b>", "en": "<b>File:</b>"},
    "nf_stamp_label": {"ro": "<b>Ștampilă:</b>", "en": "<b>Stamp:</b>"},
    "nf_page_label": {"ro": "<b>Pagina:</b>", "en": "<b>Page:</b>"},
    "nf_variants_label": {"ro": "<b>Variante căutate:</b><br>", "en": "<b>Searched variants:</b><br>"},
    "nf_what_to_do": {"ro": "<b>Ce doriți să faceți?</b>", "en": "<b>What would you like to do?</b>"},
    "nf_btn_place_default": {"ro": "Aplica la pozitia fixa", "en": "Place at default position"},
    "nf_tip_place_default": {"ro": "Plasează ștampila la poziția fixă implicită (bottom-right)", "en": "Place stamp at the default fixed position (bottom-right)"},
    "nf_btn_skip_page": {"ro": "Omite această pagină", "en": "Skip this page"},
    "nf_tip_skip_page": {"ro": "Nu se aplică ștampila pe această pagină, restul continuă", "en": "Don't stamp this page, continue with the rest"},
    "nf_btn_skip_file": {"ro": "Omite întreg fișierul", "en": "Skip entire file"},
    "nf_tip_skip_file": {"ro": "Nu se semnează acest fișier deloc, se continuă cu următorul", "en": "Don't sign this file at all, continue with the next"},
    "nf_btn_cancel_all": {"ro": "Oprește tot procesul de semnare", "en": "Stop entire signing process"},
    "nf_remember": {"ro": "Aplică această decizie pentru toate fișierele", "en": "Apply this decision for all files"},

    # Certificate generator warnings
    "cert_gen_missing_cn_title": {"ro": "Date lipsă", "en": "Missing data"},
    "cert_gen_missing_cn_msg": {"ro": "Numele (Common Name) este obligatoriu.", "en": "Name (Common Name) is required."},
    "cert_gen_pwd_short_title": {"ro": "Parola prea scurtă", "en": "Password too short"},
    "cert_gen_pwd_short_msg": {"ro": "Parola trebuie să aibă minim 4 caractere.", "en": "Password must be at least 4 characters."},
    "cert_gen_pwd_mismatch_title": {"ro": "Parolele nu coincid", "en": "Passwords don't match"},
    "cert_gen_pwd_mismatch_msg": {"ro": "Parola și confirmarea trebuie să fie identice.", "en": "Password and confirmation must be identical."},

    # Keyboard shortcuts
    "shortcut_add_files": {"ro": "Adaugă fișiere PDF", "en": "Add PDF files"},
    "shortcut_delete_files": {"ro": "Șterge fișierele selectate", "en": "Delete selected files"},
    "shortcut_select_all": {"ro": "Selectează toate fișierele", "en": "Select all files"},
    "shortcut_open_designer": {"ro": "Deschide Designer ștampilă", "en": "Open Stamp Designer"},
    "shortcut_reload_stamps": {"ro": "Reîncarcă ștampilele", "en": "Reload stamps"},
    "shortcut_sign_docs": {"ro": "Semnează documentele", "en": "Sign documents"},
    "shortcut_settings": {"ro": "Setări", "en": "Settings"},
    "shortcut_exit": {"ro": "Ieșire", "en": "Exit"},
    "shortcut_about": {"ro": "Despre SignPDF", "en": "About SignPDF"},
    "shortcut_help": {"ro": "Această listă", "en": "This list"},
    "shortcut_save_settings": {"ro": "Salvează setările", "en": "Save settings"},
    "shortcut_toggle_sidebar": {"ro": "Ascunde/Arată bara laterală", "en": "Toggle sidebar"},
    "shortcut_verify": {"ro": "Verifică semnăturile", "en": "Verify signatures"},
    "shortcut_undo": {"ro": "Anulează ultima acțiune", "en": "Undo last action"},
    "shortcut_redo": {"ro": "Refă ultima acțiune", "en": "Redo last action"},
    "shortcuts_header": {"ro": "<h3>⌨ Scurtături tastatură</h3>", "en": "<h3>⌨ Keyboard shortcuts</h3>"},

    # PKCS#11 / Token
    "pkcs11_lib_missing_title": {"ro": "Biblioteca PKCS#11 lipsește", "en": "PKCS#11 library missing"},
    "pkcs11_lib_missing_msg": {
        "ro": "Biblioteca PKCS#11 nu este configurată.\n\n"
              "Pași de urmat:\n"
              "1. Mergeți la Setări → Configurare\n"
              "2. Selectați fișierul bibliotecii PKCS#11\n"
              "   (de ex. libeTPkcs11.dylib, opensc-pkcs11.so)\n\n"
              "Dacă nu aveți instalat driver-ul token-ului,\n"
              "descărcați-l de pe site-ul producătorului.",
        "en": "PKCS#11 library is not configured.\n\n"
              "Steps to follow:\n"
              "1. Go to Settings → Configuration\n"
              "2. Select the PKCS#11 library file\n"
              "   (e.g. libeTPkcs11.dylib, opensc-pkcs11.so)\n\n"
              "If you don't have the token driver installed,\n"
              "download it from the manufacturer's website.",
    },
    "pkcs11_lib_not_found_title": {"ro": "Biblioteca PKCS#11 nu a fost găsită", "en": "PKCS#11 library not found"},
    "pkcs11_lib_not_found_msg": {
        "ro": "Fișierul bibliotecii PKCS#11 nu există:\n\n  {path}\n\n"
              "Verificați calea în Setări → Configurare\n"
              "sau reinstalați driver-ul token-ului.",
        "en": "PKCS#11 library file does not exist:\n\n  {path}\n\n"
              "Check the path in Settings → Configuration\n"
              "or reinstall the token driver.",
    },
    "pin_required_title": {"ro": "PIN necesar", "en": "PIN required"},
    "pin_required_msg": {"ro": "PIN-ul token-ului este obligatoriu pentru conectare.", "en": "Token PIN is required for connection."},
    "token_connecting": {"ro": "Conectare token PKCS#11...", "en": "Connecting PKCS#11 token..."},

    # Misc signing
    "signing_title": {"ro": "Semnare", "en": "Signing"},
    "signing_cancelled_log": {"ro": "⛔ Semnare anulată de utilizator.", "en": "⛔ Signing cancelled by user."},
    "signing_in_progress_close": {
        "ro": "Semnarea este în curs. Sigur doriți să închideți?",
        "en": "Signing is in progress. Are you sure you want to close?",
    },
    "signing_in_progress_title": {
        "ro": "Semnare în curs",
        "en": "Signing in progress",
    },
    "signing_in_progress_msg": {
        "ro": "O semnare este deja în curs (de ex. un folder monitorizat). Așteptați finalizarea înainte de a porni alta.",
        "en": "A signing run is already in progress (e.g. a watched folder). Wait for it to finish before starting another.",
    },

    # Template editor
    "template_name_placeholder": {"ro": "Numele șablonului", "en": "Template name"},
    "template_stamp_label": {"ro": "Ștampilă:", "en": "Stamp:"},
    "template_all_pages": {"ro": "Toate paginile", "en": "All pages"},
    "template_first_page": {"ro": "Prima pagină", "en": "First page"},
    "template_last_page": {"ro": "Ultima pagină", "en": "Last page"},
    "template_custom_page": {"ro": "Pagină specifică...", "en": "Specific page..."},
    "template_custom_page_label": {"ro": "Nr. pagină:", "en": "Page number:"},
    "template_manual_page": {"ro": "Manual (din preview)", "en": "Manual (from preview)"},
    "template_output_placeholder": {"ro": "Gol = locația fișierului", "en": "Empty = file location"},
    "template_output_label": {"ro": "Director ieșire:", "en": "Output directory:"},
    "template_browse_output": {"ro": "Director ieșire", "en": "Output directory"},
    "template_desc_placeholder": {"ro": "Descriere opțională", "en": "Optional description"},
    "template_pages_label": {"ro": "Pagini:", "en": "Pages:"},
    "template_pages_label_stamp": {"ro": "Pagini de ștampilat:", "en": "Pages to stamp:"},
    "template_pages_label_search": {"ro": "Pagini de căutat:", "en": "Pages to search:"},
    "template_best_match": {"ro": "Cea mai bună potrivire (o singură pagină)", "en": "Best match (single page)"},
    "template_side_right": {"ro": "Dreapta", "en": "Right"},
    "template_side_left": {"ro": "Stânga", "en": "Left"},
    "template_side_top": {"ro": "Sus", "en": "Above"},
    "template_side_bottom": {"ro": "Jos", "en": "Below"},
    "template_position_label": {"ro": "Poziție:", "en": "Position:"},
    "template_anchor_br": {"ro": "Jos-Dreapta", "en": "Bottom-Right"},
    "template_anchor_bl": {"ro": "Jos-Stânga", "en": "Bottom-Left"},
    "template_anchor_tr": {"ro": "Sus-Dreapta", "en": "Top-Right"},
    "template_anchor_tl": {"ro": "Sus-Stânga", "en": "Top-Left"},
    "template_anchor_center": {"ro": "Centru", "en": "Center"},
    "template_anchor_label": {"ro": "Ancoră:", "en": "Anchor:"},
    "template_margins_label": {"ro": "Margini:", "en": "Margins:"},
    "template_preview_check": {"ro": "Afișează previzualizare înainte de semnare", "en": "Show preview before signing"},

    # File selection / browsing
    "dialog_select_files": {"ro": "Selectați fișiere", "en": "Select files"},
    "dialog_select_cert": {"ro": "Selectați certificatul digital", "en": "Select digital certificate"},
    "dialog_output_dir": {"ro": "Director ieșire", "en": "Output directory"},

    # Executables filter (Windows)
    "filter_executables": {"ro": "Executabile (*.exe)", "en": "Executables (*.exe)"},

    # Template editor misc
    "template_edit_btn": {"ro": "Editare", "en": "Edit"},
    "template_auto_detect_tip": {
        "ro": "Plasare relativă la un text din document",
        "en": "Place relative to a text in the document",
    },

    # Menu items
    "menu_quit": {"ro": "Ieșire", "en": "Quit"},
    "menu_open_stamps_folder": {"ro": "📂 Deschide directorul ștampile", "en": "📂 Open stamps folder"},
    "menu_view": {"ro": "Vizualizare", "en": "View"},
    "menu_tools": {"ro": "Instrumente", "en": "Tools"},
    "menu_add_watch_folder": {"ro": "👁 Adaugă folder monitorizat...", "en": "👁 Add watch folder..."},
    "menu_stop_watching": {"ro": "⏹ Oprește monitorizarea", "en": "⏹ Stop watching all"},
    "menu_watched_folders": {"ro": "Foldere monitorizate", "en": "Watched folders"},
    "menu_no_folders": {"ro": "(niciun folder)", "en": "(no folders)"},
    "menu_shortcuts": {"ro": "Scurtături", "en": "Shortcuts"},
    "menu_documentation": {"ro": "Documentație", "en": "Documentation"},
    "help_window_title": {"ro": "Documentație SignPDF", "en": "SignPDF Documentation"},

    # Cert list dialog
    "cert_list_delete_btn": {"ro": "— Șterge", "en": "— Delete"},
    "cert_list_delete_confirm": {
        "ro": "Sigur doriți să ștergeți acest certificat?\n\n{cn}\n\n{path}",
        "en": "Are you sure you want to delete this certificate?\n\n{cn}\n\n{path}",
    },
    "cert_list_close_btn": {"ro": "Închide", "en": "Close"},

    # Watch folder dialog
    "dialog_watch_folder": {"ro": "Folder de monitorizat", "en": "Folder to watch"},

    # Menu - Stamp
    "menu_stamp": {"ro": "Ștampilă", "en": "Stamp"},
    "menu_reload_stamps": {"ro": "Reîncarcă ștampilele", "en": "Reload stamps"},

    # Theme
    "theme_light": {"ro": "Luminoasă", "en": "Light"},
    "theme_dark": {"ro": "Întunecată", "en": "Dark"},

    # Template management
    "template_builtin_no_delete": {
        "ro": "Șabloanele predefinite nu pot fi șterse. Folosiți Editare pentru a crea o copie.",
        "en": "Built-in templates cannot be deleted. Use Edit to create a copy.",
    },
    "template_copy_suffix": {"ro": " (copie)", "en": " (copy)"},
    "watch_already": {"ro": "👁 Folder deja monitorizat: {path}", "en": "👁 Folder already watched: {path}"},

    # Extra logos panel
    "grp_extra_logos": {"ro": "Logo-uri suplimentare", "en": "Additional logos"},
    "btn_add_extra_logo_tip": {"ro": "Adaugă logo suplimentar", "en": "Add extra logo"},
    "btn_remove_extra_logo_tip": {"ro": "Șterge logo selectat", "en": "Remove selected logo"},
    "extra_logo_placeholder": {"ro": "Calea către logo...", "en": "Path to logo..."},
    "extra_logo_file": {"ro": "Fișier:", "en": "File:"},
    "extra_logo_position": {"ro": "Poziție:", "en": "Position:"},
    "extra_logo_size": {"ro": "Dimensiune:", "en": "Size:"},
    "extra_logo_opacity": {"ro": "Opacitate:", "en": "Opacity:"},
    "extra_logo_margin": {"ro": "Margine:", "en": "Margin:"},
    "dialog_select_extra_logo": {"ro": "Selectați logo suplimentar", "en": "Select extra logo"},
    "dialog_select_logo": {"ro": "Selectați logo", "en": "Select logo"},

    # ── Signing log messages (main_window.py) ──
    "log_signing_start": {
        "ro": "Începe semnarea: {count} fișier(e)",
        "en": "Starting signing: {count} file(s)",
    },
    "log_stamp_name": {
        "ro": "Ștampilă: {name}",
        "en": "Stamp: {name}",
    },
    "log_signing_mode": {
        "ro": "Mod semnare: {mode}",
        "en": "Signing mode: {mode}",
    },
    "log_mode_fallback": {
        "ro": "  (mod original: {original} → fallback vizual)",
        "en": "  (original mode: {original} → visual fallback)",
    },
    "log_output_dir": {
        "ro": "Director ieșire: {dir}",
        "en": "Output directory: {dir}",
    },
    "log_output_overwrite_original": {
        "ro": "Ieșire: suprascrie PDF-ul original",
        "en": "Output: overwrite original PDF",
    },
    "signing_stopping": {
        "ro": "Se oprește semnarea...",
        "en": "Stopping signing...",
    },
    "log_saved": {
        "ro": "📁 Salvat: {path}",
        "en": "📁 Saved: {path}",
    },
    "log_result_summary": {
        "ro": "Rezultat: {success} semnate ✅  {skipped} omise ⚠️  {failed} erori ❌",
        "en": "Result: {success} signed ✅  {skipped} skipped ⚠️  {failed} errors ❌",
    },
    "log_result_statusbar": {
        "ro": "Terminat: {success} semnate, {skipped} omise, {failed} erori",
        "en": "Done: {success} signed, {skipped} skipped, {failed} errors",
    },
    "log_remembered_decision": {
        "ro": "↩️  Decizie memorată: {action} ({filename}, pag. {page})",
        "en": "↩️  Remembered decision: {action} ({filename}, p. {page})",
    },
    "mode_label_auto": {"ro": "Auto", "en": "Auto"},
    "mode_label_pkcs11": {"ro": "Token", "en": "Token"},
    "mode_label_p12": {
        "ro": "Digital ({name})",
        "en": "Digital ({name})",
    },
    "mode_label_visual_only": {
        "ro": "Doar ștampilă vizuală",
        "en": "Visual stamp only",
    },

    # ── Stamp position & page selection log (main_window.py) ──
    "log_stamp_repositioned_page": {
        "ro": "📍 Ștampilă '{name}' repoziționată pe pag. {page}: x={x}, y={y} pt",
        "en": "📍 Stamp '{name}' repositioned on p. {page}: x={x}, y={y} pt",
    },
    "log_stamp_repositioned": {
        "ro": "📍 Ștampilă '{name}' repoziționată: x={x}, y={y} pt",
        "en": "📍 Stamp '{name}' repositioned: x={x}, y={y} pt",
    },
    "pages_none": {"ro": "niciuna", "en": "none"},
    "pages_count": {
        "ro": "{count} pagini",
        "en": "{count} pages",
    },
    "log_pages_selected": {
        "ro": "📄 Ștampilă '{name}' — pagini selectate: {pages}",
        "en": "📄 Stamp '{name}' — selected pages: {pages}",
    },
    "log_stamp_position_reset": {
        "ro": "📍 Poziția ștampilei '{name}' resetată la configurația originală.",
        "en": "📍 Stamp '{name}' position reset to original config.",
    },

    # ── Signer engine messages (signer.py) ──
    "signer_no_active_stamp": {
        "ro": "Nicio configurație de stamp activă",
        "en": "No active stamp configuration",
    },
    "signer_cancel_name_not_found": {
        "ro": "⛔ Semnare anulată — nume negăsit pe pag. {page}",
        "en": "⛔ Signing cancelled — name not found on p. {page}",
    },
    "signer_pdf_password_protected": {
        "ro": "PDF-ul este protejat cu parolă la deschidere. Salvați o copie fără parolă și semnați copia.",
        "en": "This PDF needs a password to open. Save a copy without the password and sign the copy.",
    },
    "signer_pdf_protection_unsupported": {
        "ro": "PDF-ul are restricții de editare care nu permit adăugarea semnăturii. Salvați o copie fără restricții și semnați copia.",
        "en": "This PDF has editing restrictions that prevent adding a signature. Save a copy without them and sign the copy.",
    },
    "signer_visual_would_break_signatures": {
        "ro": "Documentul conține deja semnături digitale, iar o ștampilă fără certificat le-ar invalida. Semnați cu token sau certificat.",
        "en": "This document already carries digital signatures and a stamp without a certificate would invalidate them. Sign with a token or certificate.",
    },
    "signer_cancel_error": {
        "ro": "Anulat: nume negăsit pe pagina {page}",
        "en": "Cancelled: name not found on page {page}",
    },
    "signer_file_skipped": {
        "ro": "⚠️  Fișier omis — nume negăsit pe pag. {page}",
        "en": "⚠️  File skipped — name not found on p. {page}",
    },
    "signer_text_not_found_file_skipped": {
        "ro": "⚠️  Fișier omis — stringul din template nu a fost găsit",
        "en": "⚠️  File skipped — template string not found",
    },
    "skip_reason_template_string_not_found": {
        "ro": "stringul din template nu a fost găsit",
        "en": "template string not found",
    },
    "skip_reason_page_missing": {
        "ro": "documentul are {total} pagini, iar pagina cerută este {page}",
        "en": "the document has {total} page(s), but the stamp is set for page {page}",
    },
    "skip_reason_name_not_found": {
        "ro": "numele/stringul de căutare nu a fost găsit",
        "en": "name/search string not found",
    },
    "skip_reason_user_skipped": {
        "ro": "omis manual de utilizator",
        "en": "skipped manually by user",
    },
    "log_skipped_files_header": {
        "ro": "Fișiere omise:",
        "en": "Skipped files:",
    },
    "signer_page_skipped": {
        "ro": "⚠️  Pagina {page} omisă — nume negăsit",
        "en": "⚠️  Page {page} skipped — name not found",
    },
    "signer_fixed_position": {
        "ro": "📌 Poziție fixă pe pag. {page} (nume negăsit)",
        "en": "📌 Fixed position on p. {page} (name not found)",
    },
    "signer_stamp_applied": {
        "ro": "🏛️ Stamp '{name}' aplicat",
        "en": "🏛️ Stamp '{name}' applied",
    },
    "signer_p12_not_found": {
        "ro": "Mod P12 selectat, dar certificatul nu a fost gasit:\n{path}",
        "en": "P12 mode selected, but certificate not found:\n{path}",
    },
    "signer_p12_bad_password": {
        "ro": "Parola certificatului P12 este incorecta.\nCertificat: {name}\nEroare: {error}",
        "en": "P12 certificate password is incorrect.\nCertificate: {name}\nError: {error}",
    },
    "signer_p12_load_error": {
        "ro": "Eroare la incarcarea certificatului P12:\n{name}\n\n{error}",
        "en": "Error loading P12 certificate:\n{name}\n\n{error}",
    },
    "signer_multi_sign_start": {
        "ro": "🔐 Semnare multiplă: {count} semnături ({signer})...",
        "en": "🔐 Multi-sign: {count} signatures ({signer})...",
    },
    "signer_signature_n": {
        "ro": "🔐 Semnătura {idx}/{total}: {sig_name} ({stamp_name})",
        "en": "🔐 Signature {idx}/{total}: {sig_name} ({stamp_name})",
    },
    "signer_multi_sign_done": {
        "ro": "✅ {count} semnături digitale aplicate cu timestamp",
        "en": "✅ {count} digital signatures applied with timestamp",
    },
    "signer_signatures_plural": {
        "ro": "{count} semnături",
        "en": "{count} signatures",
    },
    "signer_single_sign_start": {
        "ro": "🔐 Aplicare semnătură digitală ({signer})...",
        "en": "🔐 Applying digital signature ({signer})...",
    },
    "signer_single_sign_done": {
        "ro": "✅ Semnătura {name} aplicată cu timestamp",
        "en": "✅ Signature {name} applied with timestamp",
    },
    "signer_visual_only_applied": {
        "ro": "✅ Stamp vizual aplicat (semnătura digitală dezactivată)",
        "en": "✅ Visual stamp applied (digital signature disabled)",
    },
    "signer_visual_no_cert": {
        "ro": "⚠️  Stamp vizual aplicat (niciun certificat disponibil)",
        "en": "⚠️  Visual stamp applied (no certificate available)",
    },
    "signer_visual_stamp_prerendered": {
        "ro": "🖼️  {count} stamp(uri) doar-vizuale desenate înainte de semnare",
        "en": "🖼️  {count} visual-only stamp(s) drawn before signing",
    },
    "signer_visual_stamp_xfa_skipped": {
        "ro": "⚠️  {count} stamp(uri) doar-vizuale omise: formularul XFA nu poate fi modificat",
        "en": "⚠️  {count} visual-only stamp(s) skipped: the XFA form cannot be modified",
    },
    "signer_pyhanko_missing": {
        "ro": "Nu s-a gasit SimpleSigner in pyhanko. Instalati: pip install pyhanko>=0.25",
        "en": "SimpleSigner not found in pyhanko. Install: pip install pyhanko>=0.25",
    },

    # ── PDF Preview Widget (pdf_preview_widget.py) ──
    "preview_rotation_tip": {
        "ro": "Rotire ștampilă",
        "en": "Stamp rotation",
    },
    "remove_signature": {
        "ro": "Șterge semnătura",
        "en": "Remove signature",
    },
    "preview_render_error": {
        "ro": "Eroare randare pagină: {error}",
        "en": "Page render error: {error}",
    },

    # ── Validation messages (validation.py) ──
    "val_out_of_range": {
        "ro": "{name}: valoarea {value} este în afara intervalului [{min_val}, {max_val}]",
        "en": "{name}: value {value} is outside range [{min_val}, {max_val}]",
    },
    "val_empty_name": {
        "ro": "Numele stamp-ului nu poate fi gol",
        "en": "Stamp name cannot be empty",
    },
    "val_scale": {"ro": "Scala", "en": "Scale"},
    "val_padding": {"ro": "Padding {side}", "en": "Padding {side}"},
    "val_bg_color_invalid": {
        "ro": "Culoare fundal invalidă: '{color}'",
        "en": "Invalid background color: '{color}'",
    },
    "val_bg_opacity": {"ro": "Opacitate fundal", "en": "Background opacity"},
    "val_border_color_invalid": {
        "ro": "Culoare bordură invalidă: '{color}'",
        "en": "Invalid border color: '{color}'",
    },
    "val_border_width": {"ro": "Grosime bordură", "en": "Border width"},
    "val_border_radius": {"ro": "Rază bordură", "en": "Border radius"},
    "val_border_opacity": {"ro": "Opacitate bordură", "en": "Border opacity"},
    "val_border_style_unknown": {
        "ro": "Stil bordură necunoscut: '{style}' (acceptate: {valid})",
        "en": "Unknown border style: '{style}' (accepted: {valid})",
    },
    "val_logo_size": {"ro": "Dimensiune logo", "en": "Logo size"},
    "val_logo_opacity": {"ro": "Opacitate logo", "en": "Logo opacity"},
    "val_logo_margin": {"ro": "Margine logo", "en": "Logo margin"},
    "val_logo_position_invalid": {
        "ro": "Poziție logo invalidă: '{position}' (acceptate: {valid})",
        "en": "Invalid logo position: '{position}' (accepted: {valid})",
    },
    "val_logo_no_source": {
        "ro": "Logo activat, dar fără sursă configurată",
        "en": "Logo enabled but no source configured",
    },
    "val_logo_file_missing": {
        "ro": "Fișier logo inexistent: {path}",
        "en": "Logo file not found: {path}",
    },
    "val_hw_width": {"ro": "Lățime semnătură", "en": "Signature width"},
    "val_hw_opacity": {"ro": "Opacitate semnătură", "en": "Signature opacity"},
    "val_hw_position_invalid": {
        "ro": "Poziție semnătură invalidă: '{position}'",
        "en": "Invalid signature position: '{position}'",
    },
    "val_hw_no_image": {
        "ro": "Semnătură olografă activată fără imagine",
        "en": "Handwritten signature enabled without image",
    },
    "val_hw_file_missing": {
        "ro": "Fișier semnătură inexistent: {path}",
        "en": "Signature file not found: {path}",
    },
    "val_no_text_lines": {
        "ro": "Nicio linie de text configurată",
        "en": "No text lines configured",
    },
    "val_font_size_line": {
        "ro": "Mărime font linia {n}",
        "en": "Font size line {n}",
    },
    "val_opacity_line": {
        "ro": "Opacitate linia {n}",
        "en": "Opacity line {n}",
    },
    "val_color_invalid_line": {
        "ro": "Culoare invalidă pe linia {n}: '{color}'",
        "en": "Invalid color on line {n}: '{color}'",
    },
    "val_font_weight_unknown_line": {
        "ro": "Stil font necunoscut pe linia {n}: '{weight}'",
        "en": "Unknown font weight on line {n}: '{weight}'",
    },
    "val_line_spacing": {"ro": "Spațiere linii", "en": "Line spacing"},
    "val_alignment_unknown": {
        "ro": "Aliniere necunoscută: '{alignment}'",
        "en": "Unknown alignment: '{alignment}'",
    },
    "val_placement_mode_invalid": {
        "ro": "Mod de plasare necunoscut: '{mode}'",
        "en": "Unknown placement mode: '{mode}'",
    },
    "val_page_selection_invalid": {
        "ro": "Selecție pagină invalidă: '{page}'",
        "en": "Invalid page selection: '{page}'",
    },
    "val_text_match_mode_invalid": {
        "ro": "Mod potrivire text invalid: '{mode}'",
        "en": "Invalid text match mode: '{mode}'",
    },
    "val_text_occurrence_mode_invalid": {
        "ro": "Mod apariții text invalid: '{mode}'",
        "en": "Invalid text occurrence mode: '{mode}'",
    },
    "val_anchor_unknown": {
        "ro": "Ancora necunoscută: '{anchor}'",
        "en": "Unknown anchor: '{anchor}'",
    },
    "val_margin_x": {"ro": "Margine X", "en": "Margin X"},
    "val_margin_y": {"ro": "Margine Y", "en": "Margin Y"},
    "val_no_name_variants": {
        "ro": "Auto-detect activat, dar fără variante de nume",
        "en": "Auto-detect enabled but no name variants",
    },
    "val_side_invalid": {
        "ro": "Latură de plasare invalidă: '{side}'",
        "en": "Invalid placement side: '{side}'",
    },
    "val_custom_no_page_number": {
        "ro": "Pagină 'custom' selectată, dar fără număr de pagină specificat",
        "en": "Custom page selected but no page number specified",
    },
    "val_page_number_invalid": {
        "ro": "Număr de pagină invalid: {number} (trebuie ≥ 1)",
        "en": "Invalid page number: {number} (must be ≥ 1)",
    },
    "val_custom_selection_empty": {
        "ro": "Selectare personalizată fără pagini selectate",
        "en": "Custom selection with no pages selected",
    },
    "val_no_stamps": {
        "ro": "Nicio configurație de stamp definită",
        "en": "No stamp configuration defined",
    },
    "val_no_active_stamps": {
        "ro": "Niciun stamp activ",
        "en": "No active stamps",
    },
    "val_multiple_digital": {
        "ro": "Mai multe stamp-uri ({count}) au semnare digitală activată; doar primul va primi semnătura criptografică",
        "en": "Multiple stamps ({count}) have digital signing enabled; only the first will receive the cryptographic signature",
    },
    "val_signing_mode_unknown": {
        "ro": "Mod de semnare necunoscut: '{mode}'",
        "en": "Unknown signing mode: '{mode}'",
    },
    "val_p12_no_cert": {
        "ro": "Mod P12 selectat, dar fără certificat specificat",
        "en": "P12 mode selected but no certificate specified",
    },
    "val_p12_file_missing": {
        "ro": "Fișier certificat P12 inexistent: {path}",
        "en": "P12 certificate file not found: {path}",
    },
    "val_not_a_dict": {
        "ro": "Datele nu sunt un dicționar valid",
        "en": "Data is not a valid dictionary",
    },
    "val_type_error": {
        "ro": "Câmp necunoscut sau tip invalid: {error}",
        "en": "Unknown field or invalid type: {error}",
    },
    "val_parse_error": {
        "ro": "Eroare la parsarea configurației: {error}",
        "en": "Error parsing configuration: {error}",
    },
    "val_unexpected_error": {
        "ro": "Eroare neașteptată: {error}",
        "en": "Unexpected error: {error}",
    },
    "val_file_not_found": {
        "ro": "Fișier inexistent: {path}",
        "en": "File not found: {path}",
    },
    "val_io_error": {
        "ro": "Nu se poate citi fișierul: {error}",
        "en": "Cannot read file: {error}",
    },
    "val_json_invalid": {
        "ro": "JSON invalid: {error}",
        "en": "Invalid JSON: {error}",
    },

    # ── Designer saved log (main_window.py) ──
    "log_stamp_updated_from_designer": {
        "ro": "Ștampilă '{name}' actualizată din designer.",
        "en": "Stamp '{name}' updated from designer.",
    },

    # ── Remaining log/UI messages (main_window.py) ──
    "log_cert_generated_set": {
        "ro": "Certificat generat si setat: {name}",
        "en": "Certificate generated and set: {name}",
    },
    "log_cert_selected": {
        "ro": "Certificat selectat: {name}",
        "en": "Certificate selected: {name}",
    },
    "log_token_disconnected": {
        "ro": "Token deconectat.",
        "en": "Token disconnected.",
    },
    "log_user_decision": {
        "ro": "👤 Decizie utilizator: {action} ({filename}, pag. {page})",
        "en": "👤 User decision: {action} ({filename}, p. {page})",
    },
    "log_fatal_error": {
        "ro": "EROARE FATALĂ: {msg}",
        "en": "FATAL ERROR: {msg}",
    },
    "log_settings_saved": {
        "ro": "Setări salvate.",
        "en": "Settings saved.",
    },

    # File dialog filters
    "filter_pdf_and_docs": {
        "ro": "PDF, documente si imagini (*.pdf {exts});;PDF (*.pdf);;Documente si imagini ({exts});;Toate fisierele (*)",
        "en": "PDF, documents and images (*.pdf {exts});;PDF (*.pdf);;Documents and images ({exts});;All files (*)",
    },
    "filter_certificates": {
        "ro": "Certificate (*.p12 *.pfx);;Toate fisierele (*)",
        "en": "Certificates (*.p12 *.pfx);;All files (*)",
    },

    # Certificate generator result
    "cert_gen_result_success": {
        "ro": "Certificat generat cu succes!\n\nFisier: {path}\nSubiect: {cn}\nOrganizatie: {org}\nValabil: {valid_from} - {valid_until}\nSHA-256: {fingerprint}...",
        "en": "Certificate generated successfully!\n\nFile: {path}\nSubject: {cn}\nOrganization: {org}\nValid: {valid_from} - {valid_until}\nSHA-256: {fingerprint}...",
    },
    "cert_gen_dialog_title": {
        "ro": "Certificat generat",
        "en": "Certificate generated",
    },
    "cert_gen_dialog_msg": {
        "ro": "Certificatul a fost salvat in:\n{path}\n\nDoriti sa-l setati ca certificat activ pentru semnare?",
        "en": "Certificate saved to:\n{path}\n\nDo you want to set it as the active signing certificate?",
    },
})

# ── Designer strings ──
_TRANSLATIONS.update({
    "dlg_pick_color": {"ro": "Selectați culoare", "en": "Pick color"},
    "stamp_saved_msg": {
        "ro": "✔ Ștampila '{name}' a fost salvată!",
        "en": "✔ Stamp '{name}' has been saved!",
    },
    "stamp_copy_suffix": {"ro": " (copie)", "en": " (copy)"},
    "text_line_empty": {"ro": "(gol)", "en": "(empty)"},
    "hw_info": {
        "ro": "Suprapune o imagine cu semnătura dvs. scanată\n(PNG cu fundal transparent recomandat)",
        "en": "Overlay a scanned signature image\n(PNG with transparent background recommended)",
    },
    "hw_browse": {"ro": "Selectare...", "en": "Browse..."},
    "hw_width_label": {"ro": "Lățime (pt):", "en": "Width (pt):"},
    "hw_opacity_label": {"ro": "Opacitate:", "en": "Opacity:"},
    "hw_tips": {
        "ro": "💡 Sfaturi:\n• Folosiți PNG cu fundal transparent\n• Semnați pe hârtie albă, fotografiați, eliminați fundalul\n• Lățimea recomandată: 60-120 pt\n• Opacitatea de 80-90% dă un aspect natural",
        "en": "💡 Tips:\n• Use PNG with transparent background\n• Sign on white paper, photograph, remove background\n• Recommended width: 60-120 pt\n• 80-90% opacity gives a natural look",
    },
    "hw_dlg_title": {"ro": "Selectați imaginea semnăturii", "en": "Select signature image"},
    "hw_dlg_filter": {
        "ro": "Imagini (*.png *.jpg *.jpeg *.svg *.webp);;Toate fișierele (*)",
        "en": "Images (*.png *.jpg *.jpeg *.svg *.webp);;All files (*)",
    },
    "hw_invalid_image": {"ro": "⚠️ Imagine invalidă", "en": "⚠️ Invalid image"},
    "hw_load_error": {"ro": "⚠️ Eroare la încărcare", "en": "⚠️ Loading error"},
    "hw_file_not_found": {"ro": "⚠️ Fișier negăsit", "en": "⚠️ File not found"},
    "bg_transparent": {"ro": "Transparent", "en": "Transparent"},
    "occ_page_info": {"ro": "Pag. {page}: \"{variant}\"", "en": "Page {page}: \"{variant}\""},
    "btn_close": {"ro": "Închide", "en": "Close"},
})

# ── UI Restyle & new features ──
_TRANSLATIONS.update({
    "btn_select": {"ro": "Selectare", "en": "Select"},
    "template_remove": {"ro": "Ștergere șablon", "en": "Remove template"},
    "template_remove_builtin": {
        "ro": "Șabloanele implicite nu pot fi șterse.",
        "en": "Built-in templates cannot be removed.",
    },
    "template_remove_confirm": {
        "ro": "Sigur doriți să ștergeți șablonul '{name}'?",
        "en": "Are you sure you want to remove template '{name}'?",
    },
    "template_removed": {"ro": "Șablon șters", "en": "Template removed"},
    "btn_delete_cert": {"ro": "Ștergere", "en": "Delete"},
    "cert_delete_no_cert": {
        "ro": "Niciun certificat selectat.",
        "en": "No certificate selected.",
    },
    "cert_delete_confirm": {
        "ro": "Sigur doriți să ștergeți certificatul?\n\n{path}",
        "en": "Are you sure you want to delete this certificate?\n\n{path}",
    },
    "cert_deleted": {"ro": "Certificat șters", "en": "Certificate deleted"},
    "token_connected": {"ro": "Token conectat", "en": "Token connected"},
    "verify_checking": {"ro": "Se verifică...", "en": "Checking..."},
    "verify_error": {"ro": "Eroare", "en": "Error"},
    "verify_sig_label": {"ro": "Semnătura", "en": "Signature"},
    "verify_integrity": {"ro": "Integritate", "en": "Integrity"},
    "verify_cert_type": {"ro": "Tip certificat", "en": "Certificate type"},
    # OCR / Tesseract
    "settings_ocr_group": {"ro": "Tesseract OCR (pentru scanări)", "en": "Tesseract OCR (for scans)"},
    "settings_ocr_info": {
        "ro": "Tesseract OCR permite detectarea numelor în documente scanate (PDF-uri imagine).\n"
              "Este necesar doar pentru funcția auto-detect pe documente fără text selectabil.",
        "en": "Tesseract OCR enables name detection in scanned documents (image PDFs).\n"
              "Required only for auto-detect on documents without selectable text.",
    },
    "settings_ocr_install": {"ro": "Instalare Tesseract (brew)", "en": "Install Tesseract (brew)"},
    "settings_ocr_installing": {
        "ro": "⏳ Se instalează Tesseract... verificați Terminal.",
        "en": "⏳ Installing Tesseract... check Terminal.",
    },
    "settings_ocr_not_found": {
        "ro": "⚠️ Tesseract nu este instalat. Rulați: brew install tesseract",
        "en": "⚠️ Tesseract not installed. Run: brew install tesseract",
    },
})

# ── New i18n keys (Phase 3) ──────────────────────────────────────────────────
_TRANSLATIONS.update({
    # PIN dialog
    "pin_save_keyring": {
        "ro": "Salveaz\u0103 PIN-ul \u00een keyring",
        "en": "Save PIN in keyring",
    },

    # Certificate list
    "cert_list_empty": {
        "ro": "(Niciun certificat generat)",
        "en": "(No certificates generated)",
    },
    "cert_valid_until": {
        "ro": "valabil p\u00e2n\u0103 la",
        "en": "valid until",
    },
    "cert_locked_tag": {
        "ro": "protejat cu parol\u0103",
        "en": "password-protected",
    },

    # Certificate detail labels
    "cert_detail_file": {"ro": "Fi\u0219ier", "en": "File"},
    "cert_detail_cn": {"ro": "Nume (CN)", "en": "Name (CN)"},
    "cert_detail_org": {"ro": "Organiza\u021bie", "en": "Organization"},
    "cert_detail_issuer": {"ro": "Emitent", "en": "Issuer"},
    "cert_detail_valid": {"ro": "Valabil", "en": "Valid"},
    "cert_detail_serial": {"ro": "Serial", "en": "Serial"},
    "cert_detail_status": {"ro": "Status", "en": "Status"},
    "cert_detail_fingerprint": {"ro": "SHA-256", "en": "SHA-256"},

    # Certificate generator placeholders
    "cert_gen_ou_ph": {"ro": "ex: Departament", "en": "e.g.: Department"},
    "cert_gen_email_ph": {"ro": "ex: email@example.com", "en": "e.g.: email@example.com"},

    # Token messages
    "token_connected_ok": {
        "ro": "Token conectat cu succes.",
        "en": "Token connected successfully.",
    },
    "token_connect_error": {
        "ro": "Eroare conectare token",
        "en": "Token connection error",
    },

    # Logo suggestions in designer
    "logo_suggestions_group": {
        "ro": "Logo-uri disponibile (din profiluri / \u0219abloane)",
        "en": "Available logos (from profiles / templates)",
    },
    "logo_suggestions_hint": {
        "ro": "Ap\u0103sa\u021bi pe un logo pentru a-l folosi \u00een \u0219tampil\u0103:",
        "en": "Click a logo to use it in the stamp:",
    },
    "btn_use_logo": {"ro": "Folose\u0219te", "en": "Use"},

    # Stamp save (short version for dialog)
    "stamp_saved_short": {
        "ro": "\u0218tampila \u201e{name}\u201d a fost salvat\u0103.",
        "en": "Stamp \u201c{name}\u201d has been saved.",
    },

    # PKCS#11 default paths
    "pkcs11_paths_hint": {
        "ro": "Loca\u021bii implicite:\n"
              "\u2022 macOS: /Library/Frameworks/eToken.framework/Versions/Current/libeTPkcs11.dylib\n"
              "          /usr/local/lib/opensc-pkcs11.so\n"
              "\u2022 Windows: C:\\Windows\\System32\\eTPKCS11.dll  |  C:\\Windows\\System32\\opensc-pkcs11.dll\n"
              "\u2022 Linux: /usr/lib/x86_64-linux-gnu/opensc-pkcs11.so  |  /usr/lib/libeTPkcs11.so",
        "en": "Default locations:\n"
              "\u2022 macOS: /Library/Frameworks/eToken.framework/Versions/Current/libeTPkcs11.dylib\n"
              "          /usr/local/lib/opensc-pkcs11.so\n"
              "\u2022 Windows: C:\\Windows\\System32\\eTPKCS11.dll  |  C:\\Windows\\System32\\opensc-pkcs11.dll\n"
              "\u2022 Linux: /usr/lib/x86_64-linux-gnu/opensc-pkcs11.so  |  /usr/lib/libeTPkcs11.so",
    },

    # Tesseract install instructions (all platforms)
    "settings_ocr_install_hint": {
        "ro": "Instalare:\n"
              "\u2022 macOS:   brew install tesseract\n"
              "\u2022 Windows: choco install tesseract  (sau desc\u0103rca\u021bi de pe github.com/UB-Mannheim/tesseract)\n"
              "\u2022 Linux:   sudo apt install tesseract-ocr  |  sudo dnf install tesseract",
        "en": "Installation:\n"
              "\u2022 macOS:   brew install tesseract\n"
              "\u2022 Windows: choco install tesseract  (or download from github.com/UB-Mannheim/tesseract)\n"
              "\u2022 Linux:   sudo apt install tesseract-ocr  |  sudo dnf install tesseract",
    },

    # Rotation buttons
    "btn_rotate": {
        "ro": "Rotire",
        "en": "Rotate",
    },
    "btn_rotate_left": {
        "ro": "\u27f2 St\u00e2nga",
        "en": "\u27f2 Left",
    },
    "btn_rotate_right": {
        "ro": "Dreapta \u27f3",
        "en": "Right \u27f3",
    },
    "rotate_left_tip": {
        "ro": "Rote\u0219te \u0219tampila cu -15\u00b0",
        "en": "Rotate stamp by -15\u00b0",
    },
    "rotate_right_tip": {
        "ro": "Rote\u0219te \u0219tampila cu +15\u00b0",
        "en": "Rotate stamp by +15\u00b0",
    },
    "rotation_tip": {
        "ro": "Rote\u0219te \u0219tampila cu 15\u00b0",
        "en": "Rotate stamp by 15\u00b0",
    },
    "settings_lo_install_mac": {
        "ro": "Instalează LibreOffice (brew)",
        "en": "Install LibreOffice (brew)",
    },
    "settings_lo_install_win": {
        "ro": "Descarcă LibreOffice",
        "en": "Download LibreOffice",
    },
    "settings_lo_install_linux": {
        "ro": "Instalează LibreOffice (apt)",
        "en": "Install LibreOffice (apt)",
    },
    "settings_lo_installing": {
        "ro": "Se instalează LibreOffice...",
        "en": "Installing LibreOffice...",
    },
    "suffix_years": {
        "ro": " ani",
        "en": " years",
    },
    "tray_show": {
        "ro": "Afișează SignPDF",
        "en": "Show SignPDF",
    },
    "tray_settings": {
        "ro": "Setări",
        "en": "Settings",
    },
    "tray_designer": {
        "ro": "Stamp Designer",
        "en": "Stamp Designer",
    },
    "tray_quit": {
        "ro": "Ieșire",
        "en": "Quit",
    },
    "tray_minimized": {
        "ro": "SignPDF rulează în fundal. Dublu-click pentru a deschide.",
        "en": "SignPDF is running in the background. Double-click to open.",
    },
})

# Preview page format
_TRANSLATIONS.update({
    "settings_page_format": {
        "ro": "Format pagină previzualizare:",
        "en": "Preview page format:",
    },
    "settings_close_to_tray": {
        "ro": "La închiderea ferestrei, lasă aplicația în bara de sistem",
        "en": "Keep the app in the system tray when the window is closed",
    },
    "settings_close_to_tray_hint": {
        "ro": "Dezactivat: butonul X închide complet aplicația. Activat: "
              "aplicația continuă să ruleze ascunsă în bara de sistem și se "
              "închide doar din meniul iconiței.",
        "en": "Off: the X button quits the application. On: it keeps running "
              "hidden in the system tray and only quits from the tray menu.",
    },
    "page_format_a4_portrait": {
        "ro": "A4 Portret",
        "en": "A4 Portrait",
    },
    "page_format_a4_landscape": {
        "ro": "A4 Peisaj",
        "en": "A4 Landscape",
    },
    "page_format_letter_portrait": {
        "ro": "Letter Portret",
        "en": "Letter Portrait",
    },
    "page_format_letter_landscape": {
        "ro": "Letter Peisaj",
        "en": "Letter Landscape",
    },
    "page_format_auto": {
        "ro": "Automat (din PDF)",
        "en": "Auto (from PDF)",
    },
})

# ── Name Not Found — interactive preview bar ──────────────────────────────
_TRANSLATIONS.update({
    "nnf_title": {
        "ro": "⚠ Numele nu a fost găsit în: {file} (pag. {page})",
        "en": "⚠ Name not found in: {file} (page {page})",
    },
    "nnf_variants_info": {
        "ro": "Variante căutate: {variants}",
        "en": "Searched variants: {variants}",
    },
    "nnf_drag_instruction": {
        "ro": "Trageți ștampila în poziția dorită sau alegeți o acțiune:",
        "en": "Drag the stamp to the desired position or choose an action:",
    },
    "nnf_btn_sign_here": {
        "ro": "Aplică semnătura pe această pagină",
        "en": "Apply signature on this page",
    },
    "nnf_btn_place_default": {
        "ro": "Poziție implicită",
        "en": "Default position",
    },
    "signer_custom_position": {
        "ro": "Pagina {page}: ștampilă plasată manual",
        "en": "Page {page}: stamp placed manually",
    },
    "nnf_remember_tip": {
        "ro": "Nu se poate memora o poziție personalizată",
        "en": "Cannot remember a custom position",
    },
    # ── Confirm Placement (multiple instances found) ──
    "confirm_placement_title": {
        "ro": "📍 Confirmă plasarea — {file} (pag. {page})",
        "en": "📍 Confirm placement — {file} (page {page})",
    },
    "confirm_placement_info": {
        "ro": "Găsit \"{variant}\" pe această pagină ({n} apariții). Confirmați plasarea.",
        "en": "Found \"{variant}\" on this page ({n} occurrence(s)). Confirm placement.",
    },
    "confirm_placement_instruction": {
        "ro": "Verificați poziția ștampilei sau mutați-o, apoi confirmați:",
        "en": "Verify the stamp position or move it, then confirm:",
    },
    "confirm_placement_compact": {
        "ro": 'Găsit "{variant}" pe pagina {page} ({n}x). Trageți pentru a ajusta.',
        "en": 'Found "{variant}" on page {page} ({n}x). Drag to adjust.',
    },
    "nnf_compact": {
        "ro": "Nume negăsit \u2014 pagina {page}. Căutat: {variants}",
        "en": "Name not found \u2014 page {page}. Searched: {variants}",
    },
    "tip_eutl_update": {
        "ro": ("\U0001f4a1 Dac\u0103 cititorul PDF arat\u0103 c\u0103 identitatea semnatarului nu a putut fi verificat\u0103, "
               "actualiza\u021bi lista de \u00eencredere a aplica\u021biei de verificare."),
        "en": ("\U0001f4a1 If the PDF reader shows that the signer's identity could not be verified, "
               "update the trust list in the verification app."),
    },
    # ── F11: LTV ──
    "settings_ltv_label": {
        "ro": "Activare LTV (Long Term Validation) \u2014 \u00eencorporeaz\u0103 CRL/OCSP \u00een semn\u0103tur\u0103",
        "en": "Enable LTV (Long Term Validation) \u2014 embed CRL/OCSP in signature",
    },
    "settings_ltv_tip": {
        "ro": ("LTV \u00eencorporeaz\u0103 informa\u021bii de validare (CRL/OCSP) \u00een semn\u0103tur\u0103,\n"
               "astfel \u00eenc\u00e2t aceasta poate fi verificat\u0103 chiar \u0219i dup\u0103 expirarea certificatului.\n"
               "Necesit\u0103 acces la internet \u00een momentul semn\u0103rii."),
        "en": ("LTV embeds validation info (CRL/OCSP) in the signature,\n"
               "so it can be verified even after the certificate expires.\n"
               "Requires internet access at signing time."),
    },
    "settings_ltv_desc": {
        "ro": ("F\u0103r\u0103 LTV, dup\u0103 expirarea certificatului, semnătura nu mai poate fi validat\u0103\n"
               "(serverele OCSP/CRL s-ar putea s\u0103 nu mai r\u0103spund\u0103). Cu LTV, dovezile de\n"
               "validitate sunt \u00eenglobate \u00een PDF la momentul semn\u0103rii.\n"
               "Relevant doar cu certificat digital emis de o CA real\u0103 (certSIGN, DigiSign etc.).\n"
               "Nu se aplic\u0103 pentru certificate self-signed sau semn\u0103tur\u0103 vizual\u0103."),
        "en": ("Without LTV, after the certificate expires, the signature can no longer be validated\n"
               "(OCSP/CRL servers may stop responding). With LTV, the validity proof is embedded\n"
               "in the PDF at signing time.\n"
               "Only relevant with a certificate issued by a real CA (certSIGN, DigiSign, etc.).\n"
               "Does not apply to self-signed certificates or visual-only signatures."),
    },
    "log_ltv_enabled": {
        "ro": "LTV activat \u2014 se \u00eencorporeaz\u0103 CRL/OCSP",
        "en": "LTV enabled \u2014 embedding CRL/OCSP",
    },
    "log_ltv_fallback": {
        "ro": "\u26a0\ufe0f LTV e\u0219uat \u2014 se semneaz\u0103 f\u0103r\u0103 LTV: {error}",
        "en": "\u26a0\ufe0f LTV failed \u2014 signing without LTV: {error}",
    },
    # ── F10: Auto-verify post-signing ──
    "log_verify_start": {
        "ro": "  \U0001f50d Verificare automat\u0103: {filename}",
        "en": "  \U0001f50d Auto-verify: {filename}",
    },
    "log_verify_ok": {
        "ro": "  \u2705 Verificare OK: integritate={integrity}, semn\u0103tur\u0103={valid}, timestamp={ts}",
        "en": "  \u2705 Verify OK: integrity={integrity}, signature={valid}, timestamp={ts}",
    },
    "log_verify_fail": {
        "ro": "  \u274c Verificare e\u0219uat\u0103: {error}",
        "en": "  \u274c Verify failed: {error}",
    },
    "log_verify_skip": {
        "ro": "  \u2139\ufe0f Verificare s\u0103rit\u0103 (doar vizual)",
        "en": "  \u2139\ufe0f Verify skipped (visual only)",
    },
    # ── F1: Watch folder config ──
    "watch_config_title": {
        "ro": "Configurare folder monitorizat",
        "en": "Configure watched folder",
    },
    "watch_config_folder": {
        "ro": "Folder:",
        "en": "Folder:",
    },
    "watch_config_template": {
        "ro": "Template:",
        "en": "Template:",
    },
    "watch_config_template_current": {
        "ro": "(template curent din UI)",
        "en": "(current UI template)",
    },
    "watch_config_glob": {
        "ro": "Filtru fi\u0219iere:",
        "en": "File filter:",
    },
    "watch_config_auto_sign": {
        "ro": "Semnare automat\u0103",
        "en": "Auto-sign",
    },
    "watch_config_output_dir": {
        "ro": "Folder ie\u0219ire (gol = acela\u0219i folder):",
        "en": "Output folder (empty = same folder):",
    },
    # ── F2: Signing rules ──
    "signing_rules_title": {
        "ro": "Reguli de semnare",
        "en": "Signing rules",
    },
    "signing_rules_desc": {
        "ro": "Asociaz\u0103 automat un template func\u021bie de numele fi\u0219ierului",
        "en": "Automatically assign a template based on filename",
    },
    "rule_col_pattern": {
        "ro": "Pattern",
        "en": "Pattern",
    },
    "rule_col_template": {
        "ro": "Template",
        "en": "Template",
    },
    "rule_col_mode": {
        "ro": "Mod potrivire",
        "en": "Match mode",
    },
    "rule_col_priority": {
        "ro": "Prioritate",
        "en": "Priority",
    },
    "rule_col_enabled": {
        "ro": "Activ",
        "en": "Enabled",
    },
    "rule_add": {
        "ro": "Adaug\u0103 regul\u0103",
        "en": "Add rule",
    },
    "rule_remove": {
        "ro": "\u0218terge regul\u0103",
        "en": "Remove rule",
    },
    "rule_mode_substring": {
        "ro": "Sub\u0219ir",
        "en": "Substring",
    },
    "rule_mode_glob": {
        "ro": "Glob (*?)",
        "en": "Glob (*?)",
    },
    # ── F3: Auto-sign ──
    "log_auto_sign_start": {
        "ro": "\U0001f916 Auto-semnare: {count} fi\u0219ier(e) din {folder}",
        "en": "\U0001f916 Auto-sign: {count} file(s) from {folder}",
    },
    "log_auto_sign_done": {
        "ro": "\U0001f916 Auto-semnare finalizat\u0103: {success} OK, {failed} e\u0219uate",
        "en": "\U0001f916 Auto-sign done: {success} OK, {failed} failed",
    },
    "log_auto_sign_no_template": {
        "ro": "\u26a0\ufe0f Auto-semnare: template \u201e{name}\u201d negăsit, se folose\u0219te template curent",
        "en": "\u26a0\ufe0f Auto-sign: template \u201c{name}\u201d not found, using current template",
    },
    # ── F6: Signing history ──
    "history_title": {
        "ro": "Istoric semn\u0103ri",
        "en": "Signing history",
    },
    "history_filter_today": {
        "ro": "Azi",
        "en": "Today",
    },
    "history_filter_week": {
        "ro": "S\u0103pt\u0103m\u00e2na",
        "en": "This week",
    },
    "history_filter_all": {
        "ro": "Toate",
        "en": "All",
    },
    "history_export_csv": {
        "ro": "Export CSV",
        "en": "Export CSV",
    },
    "history_no_entries": {
        "ro": "Nicio \u00eenregistrare",
        "en": "No entries",
    },
    "history_entry": {
        "ro": "{status} {filename} \u2014 {date}",
        "en": "{status} {filename} \u2014 {date}",
    },
    "history_exported": {
        "ro": "Istoric exportat: {path}",
        "en": "History exported: {path}",
    },
    # ── Watch folder import ──
    "btn_import_watch": {
        "ro": "Import",
        "en": "Import",
    },
    "log_import_watch": {
        "ro": "\U0001f4c2 Import: {count} fi\u0219ier(e) din {folder}",
        "en": "\U0001f4c2 Import: {count} file(s) from {folder}",
    },
    "log_import_watch_none": {
        "ro": "\u26a0\ufe0f Niciun folder monitorizat selectat",
        "en": "\u26a0\ufe0f No watched folder selected",
    },
    "log_import_watch_empty": {
        "ro": "\u2139\ufe0f Niciun fi\u0219ier de importat",
        "en": "\u2139\ufe0f No files to import",
    },
    # ── Signing Rules enhanced UX ──
    "signing_rules_help_title": {
        "ro": "Cum func\u021bioneaz\u0103 regulile?",
        "en": "How do rules work?",
    },
    "signing_rules_help_text": {
        "ro": (
            "Regulile asociaz\u0103 automat un template de semnare "
            "c\u00e2nd numele fi\u0219ierului con\u021bine un anumit text.\n\n"
            "\u2022 Mod Sub\u0219ir: se potrive\u0219te dac\u0103 textul apare oriunde \u00een "
            "numele fi\u0219ierului (ex: \u00abfactura\u00bb g\u0103se\u0219te \u00abfactura_123.pdf\u00bb)\n"
            "\u2022 Mod Glob: pattern cu wildcards (* = orice caractere, ? = un caracter, "
            "ex: \u00abcontract_*.pdf\u00bb)\n"
            "\u2022 Prioritate: regulile cu prioritate mai mare sunt verificate primele\n"
            "\u2022 Template: template-ul de semnare care se va aplica automat"
        ),
        "en": (
            "Rules automatically assign a signing template "
            "when the filename contains specific text.\n\n"
            "\u2022 Substring mode: matches if text appears anywhere in "
            "filename (e.g. 'invoice' finds 'invoice_123.pdf')\n"
            "\u2022 Glob mode: wildcard pattern (* = any chars, ? = one char, "
            "e.g. 'contract_*.pdf')\n"
            "\u2022 Priority: higher priority rules are checked first\n"
            "\u2022 Template: the signing template that will be applied automatically"
        ),
    },
    "signing_rules_example_title": {
        "ro": "Exemple:",
        "en": "Examples:",
    },
    "signing_rules_example_text": {
        "ro": (
            "  factura \u2192 Semnare acte (sub\u0219ir)\n"
            "  contract_* \u2192 Semnare lot (glob)\n"
            "  raport_*.pdf \u2192 Semnare rapid\u0103 (glob)"
        ),
        "en": (
            "  invoice \u2192 Document signing (substring)\n"
            "  contract_* \u2192 Batch signing (glob)\n"
            "  report_*.pdf \u2192 Quick signing (glob)"
        ),
    },
    # ── Template Manager enhanced description ──
    "tmpl_info_stamp": {
        "ro": "\u0218tampil\u0103",
        "en": "Stamp",
    },
    "tmpl_info_mode": {
        "ro": "Mod semnare",
        "en": "Signing mode",
    },
    "tmpl_info_pages": {
        "ro": "Pagini",
        "en": "Pages",
    },
    "tmpl_info_placement": {
        "ro": "Plasare",
        "en": "Placement",
    },
    "tmpl_info_fixed": {
        "ro": "Fix\u0103: {anchor}, margini {mx}\u00d7{my} pt",
        "en": "Fixed: {anchor}, margins {mx}\u00d7{my} pt",
    },
    "tmpl_info_auto_detect": {
        "ro": "Auto-detect: {side}, offset {ox},{oy} pt",
        "en": "Auto-detect: {side}, offset {ox},{oy} pt",
    },
    "tmpl_info_output": {
        "ro": "Ie\u0219ire",
        "en": "Output",
    },
    "tmpl_info_suffix": {
        "ro": "Sufix",
        "en": "Suffix",
    },
    "tmpl_info_preview": {
        "ro": "Previzualizare",
        "en": "Preview",
    },
    "tmpl_info_yes": {
        "ro": "Da",
        "en": "Yes",
    },
    "tmpl_info_no": {
        "ro": "Nu",
        "en": "No",
    },
    # ── Template Editor enhanced anchors ──
    "template_anchor_tc": {
        "ro": "Sus \u2013 centru",
        "en": "Top \u2013 center",
    },
    "template_anchor_cl": {
        "ro": "Centru \u2013 st\u00e2nga",
        "en": "Center \u2013 left",
    },
    "template_anchor_cr": {
        "ro": "Centru \u2013 dreapta",
        "en": "Center \u2013 right",
    },
    "template_anchor_bc": {
        "ro": "Jos \u2013 centru",
        "en": "Bottom \u2013 center",
    },
    "template_auto_detect_offset_x": {
        "ro": "Offset X",
        "en": "Offset X",
    },
    "template_auto_detect_offset_y": {
        "ro": "Offset Y",
        "en": "Offset Y",
    },
    # ── Template Editor v2: tabs, name_variants, scale, per-template rules ──
    "tmpl_tab_general": {
        "ro": "General",
        "en": "General",
    },
    "tmpl_tab_placement": {
        "ro": "Plasare",
        "en": "Placement",
    },
    "tmpl_tab_rules": {
        "ro": "Reguli",
        "en": "Rules",
    },
    "tmpl_name_variants_label": {
        "ro": "Variante nume",
        "en": "Name variants",
    },
    "tmpl_name_variants_tip": {
        "ro": "Textele care se caut\u0103 \u00een PDF pentru plasarea automat\u0103.\nUn text pe linie; pentru un bloc pe mai multe r\u00e2nduri, pune-l \u00eentre ghilimele.",
        "en": "Texts to search in PDF for automatic placement.\nOne text per line; wrap a multi-line block in quotes.",
    },
    "cond_pattern_name": {
        "ro": "Nume pattern",
        "en": "Pattern name",
    },
    "cond_filename_variants": {
        "ro": "Variante nume fișier",
        "en": "Filename variants",
    },
    "cond_filename_variants_tip": {
        "ro": "Subșiruri de căutat în NUMELE fișierului.\nUn termen pe linie.",
        "en": "Substrings to search in the FILENAME.\nOne term per line.",
    },
    "cond_string_variants": {
        "ro": "Variante text (conținut PDF)",
        "en": "String variants (PDF content)",
    },
    "cond_string_variants_tip": {
        "ro": "Texte de căutat ÎN INTERIORUL fișierului PDF.\nUn termen pe linie; pentru un bloc pe mai multe rânduri, folosește ghilimele.",
        "en": "Text to search INSIDE the PDF file.\nOne term per line; use quotes for a multi-line block.",
    },
    "tmpl_scale_label": {
        "ro": "Zoom \u0219tampil\u0103",
        "en": "Stamp zoom",
    },
    "tmpl_rules_section": {
        "ro": "Reguli de activare",
        "en": "Activation rules",
    },
    "tmpl_rules_tip": {
        "ro": "C\u00e2nd un fi\u0219ier con\u021bine acest text \u00een nume, se aplic\u0103 automat acest template.",
        "en": "When a filename contains this text, this template is auto-applied.",
    },
    "tmpl_rules_help": {
        "ro": (
            "Scrie textul de c\u0103utat \u00een numele fi\u0219ierului.\n"
            "Dac\u0103 folose\u0219ti * sau ? se face potrivire cu wildcards.\n\n"
            "Exemple:\n"
            "  factura \u2192 g\u0103se\u0219te factura_123.pdf\n"
            "  contract_* \u2192 g\u0103se\u0219te contract_vanzare.pdf\n"
            "  raport_????.pdf \u2192 g\u0103se\u0219te raport_2024.pdf"
        ),
        "en": (
            "Enter text to search for in filenames.\n"
            "Use * or ? for wildcard matching.\n\n"
            "Examples:\n"
            "  invoice \u2192 matches invoice_123.pdf\n"
            "  contract_* \u2192 matches contract_sale.pdf\n"
            "  report_????.pdf \u2192 matches report_2024.pdf"
        ),
    },
    "rule_col_pattern_short": {
        "ro": "Pattern",
        "en": "Pattern",
    },
    "rule_col_priority_short": {
        "ro": "Prioritate",
        "en": "Priority",
    },
    "cond_hint_priority": {
        "ro": "Număr întreg folosit doar când mai multe condiții se potrivesc aceluiași fișier. "
              "Câștigă valoarea mai mare: 20 bate 10. La egalitate rămâne prima condiție potrivită. "
              "0 este normal; valorile negative sunt utile pentru reguli fallback.",
        "en": "Integer used only when multiple conditions match the same file. "
              "The higher value wins: 20 beats 10. Equal values keep the first matching condition. "
              "0 is neutral; negative values are useful for fallback rules.",
    },
    "rule_col_active": {
        "ro": "Activ",
        "en": "Active",
    },
    # ── Offset & paper format ──
    "tmpl_offset_tip": {
        "ro": "Deplasare fa\u021b\u0103 de pozi\u021bia detectat\u0103 / ancora selectat\u0103.\nX = orizontal (+ dreapta, \u2013 st\u00e2nga)\nY = vertical (+ jos, \u2013 sus)",
        "en": "Offset from detected position / selected anchor.\nX = horizontal (+ right, \u2013 left)\nY = vertical (+ down, \u2013 up)",
    },
    "tmpl_paper_format": {
        "ro": "Format h\u00e2rtie",
        "en": "Paper format",
    },
    "tmpl_paper_dims": {
        "ro": "{w} \u00d7 {h} cm",
        "en": "{w} \u00d7 {h} cm",
    },
    # ── Conditional Rules (Tab 4 in Template Editor) ──
    "tmpl_tab_conditional": {
        "ro": "Condi\u021bii",
        "en": "Conditions",
    },
    "tmpl_cond_rules_tip": {
        "ro": "Reguli condiționate: omitere sau plasare diferită în funcție de numele fișierului și/sau textul din PDF.\n"
              "Dacă mai multe condiții se potrivesc, se aplică prioritatea numerică mai mare. "
              "Dacă nicio condiție nu se potrivește, se folosește plasarea de bază a template-ului.",
        "en": "Conditional rules: skip or change placement based on filename and/or PDF text.\n"
              "If multiple conditions match, the higher numeric priority is applied. "
              "If no condition matches, the base template placement is used.",
    },
    "cond_rules_list_title": {
        "ro": "Condiții",
        "en": "Conditions",
    },
    "cond_duplicate": {
        "ro": "Duplică",
        "en": "Duplicate",
    },
    "cond_no_rule_selected": {
        "ro": "Adaugă sau selectează o condiție pentru a edita potrivirea și comportamentul de semnare.",
        "en": "Add or select a condition to edit matching and signing behavior.",
    },
    "cond_section_when": {
        "ro": "Când",
        "en": "When",
    },
    "cond_section_then": {
        "ro": "Atunci",
        "en": "Then",
    },
    "cond_section_auto": {
        "ro": "Relativ la textul din PDF",
        "en": "Relative to PDF text",
    },
    "cond_section_fixed": {
        "ro": "Poziție fixă",
        "en": "Fixed position",
    },
    "cond_match_logic_hint": {
        "ro": "Dacă sunt completate și filename și text PDF, ambele trebuie să se potrivească. Lasă un câmp gol ca să fie ignorat.",
        "en": "If both filename and PDF text are filled, both must match. Leave one field empty to ignore it.",
    },
    "cond_validation_missing_match": {
        "ro": "Adaugă cel puțin o variantă de filename sau text PDF. Numele condiției este doar etichetă.",
        "en": "Add at least one filename or PDF text variant. The condition name is only a label.",
    },
    "cond_col_action": {
        "ro": "Acțiune",
        "en": "Action",
    },
    "cond_col_placement_summary": {
        "ro": "Plasare",
        "en": "Placement",
    },
    "cond_action_sign": {
        "ro": "Semnează",
        "en": "Sign",
    },
    "cond_action_skip": {
        "ro": "Omite",
        "en": "Skip",
    },
    "cond_inherit": {
        "ro": "(Moștenire)",
        "en": "(Inherit)",
    },
    "cond_detail_action": {
        "ro": "Acțiune",
        "en": "Action",
    },
    "cond_detail_placement": {
        "ro": "Mod plasare",
        "en": "Placement mode",
    },
    "cond_detail_offset": {
        "ro": "Offset",
        "en": "Offset",
    },
    "tmpl_fixed_placement": {
        "ro": "Poziție fixă",
        "en": "Fixed position",
    },
    "cond_placement_tip": {
        "ro": "Selectați 'Poziție fixă' pentru a suprascrie ancora/marginile.\n"
              "Selectați 'Auto-detectare' pentru a suprascrie latura/offset-ul.\n"
              "'Moștenire' folosește plasarea de bază a template-ului.",
        "en": "Select 'Fixed' to override anchor and margins.\n"
              "Select 'Auto-detect' to override side and offsets.\n"
              "'Inherit' uses the base template placement.",
    },
    "template_text_pages": {
        "ro": "Pagini cu text relevant (toate găsite)",
        "en": "Pages with relevant text (all found)",
    },
    "template_pages_search_tip": {
        "ro": "Cea mai bună potrivire caută în tot PDF-ul și alege o singură pagină/apariție cu scorul cel mai mare. Pagini cu text relevant semnează fiecare pagină care conține stringurile configurate; opțiunea Apariții valide decide una sau toate aparițiile de pe acea pagină.",
        "en": "Best match searches the whole PDF and chooses one page/occurrence with the highest score. Pages with relevant text signs every page containing the configured strings; Valid occurrences decides one or all occurrences on that page.",
    },
    "template_text_match_mode_label": {
        "ro": "Potrivire text:",
        "en": "Text match:",
    },
    "template_text_match_mode_tip": {
        "ro": "Pentru pagini cu text relevant: complet este sigur; parțial ajută la OCR, dar cere cuvinte distinctive.",
        "en": "For relevant-text pages: full is safest; partial helps OCR, but requires distinctive words.",
    },
    "template_text_occurrence_mode_label": {
        "ro": "Apariții valide:",
        "en": "Valid occurrences:",
    },
    "template_text_occurrence_mode_tip": {
        "ro": "Cel mai bun = o singură plasare pe pagină. Toate aparițiile valide = semnează fiecare bloc local coerent; textele împrăștiate nu sunt acceptate.",
        "en": "Best = one placement per page. Every valid occurrence = sign each coherent local block; scattered text is rejected.",
    },
    "template_occurrence_best": {
        "ro": "Cel mai bun bloc valid",
        "en": "Best valid block",
    },
    "template_occurrence_all_valid": {
        "ro": "Fiecare bloc valid",
        "en": "Every valid block",
    },
    "template_match_any_full": {
        "ro": "Oricare string complet",
        "en": "Any full string",
    },
    "template_match_all_full": {
        "ro": "Toate stringurile complet",
        "en": "All full strings",
    },
    "template_match_any_partial": {
        "ro": "Oricare string, permite parțial/OCR",
        "en": "Any string, allow partial/OCR",
    },
    "template_match_all_partial": {
        "ro": "Toate stringurile, permite parțial/OCR",
        "en": "All strings, allow partial/OCR",
    },
    # ── Conditional Rule detail field labels ──
    "cond_label_name": {
        "ro": "Nume condiție:",
        "en": "Condition name:",
    },
    "cond_hint_name": {
        "ro": "Doar pentru identificare — NU se folosește la potrivire.",
        "en": "For identification only — NOT used for matching.",
    },
    "cond_label_filename_variants": {
        "ro": "Variante filename:",
        "en": "Filename variants:",
    },
    "cond_hint_filename_variants": {
        "ro": "Secvențe căutate în NUMELE fișierului (câte una pe linie). "
              "Dacă oricare apare în filename → condiția e îndeplinită.",
        "en": "Substrings searched in the FILENAME (one per line). "
              "If any appears in the filename → condition is met.",
    },
    "cond_label_string_variants": {
        "ro": "Variante text PDF:",
        "en": "PDF text variants:",
    },
    "cond_hint_string_variants": {
        "ro": "Text căutat ÎN INTERIORUL PDF-ului (câte unul pe linie; blocurile pe mai multe rânduri pot fi între ghilimele). "
              "Dacă oricare e găsit pe vreo pagină → condiția e îndeplinită. "
              "Se folosește și ca text-țintă pentru plasarea automată a ștampilei.",
        "en": "Text searched INSIDE the PDF (one per line; multi-line blocks can be quoted). "
              "If any is found on a page → condition is met. "
              "Also used as target text for automatic stamp placement.",
    },
    "cond_label_match_mode": {
        "ro": "Mod potrivire:",
        "en": "Match mode:",
    },
    "cond_match_contains": {
        "ro": "Conține (se aplică când e găsit)",
        "en": "Contains (applies when found)",
    },
    "cond_match_not_contains": {
        "ro": "NU conține (se aplică când NU e găsit)",
        "en": "Does NOT contain (applies when NOT found)",
    },
    "cond_hint_match_mode": {
        "ro": "Normal: condiția se activează când variantele SUNT găsite. "
              "Inversat: condiția se activează când variantele NU sunt găsite.",
        "en": "Normal: condition triggers when variants ARE found. "
              "Inverted: condition triggers when variants are NOT found.",
    },
    "cond_hint_action": {
        "ro": "Semnează: aplică ștampila cu setările de mai jos. "
              "Omite: nu semna fișierele care se potrivesc (doar în modul automat/watched folders).",
        "en": "Sign: apply stamp with settings below. "
              "Skip: do not sign matching files (only in auto/watched folders mode).",
    },
    "cond_label_stamp": {
        "ro": "Ștampilă:",
        "en": "Stamp:",
    },
    "cond_hint_stamp": {
        "ro": "Moștenește = folosește ștampila din template-ul de bază. "
              "Altfel, selectează o ștampilă specifică pentru această condiție.",
        "en": "Inherit = use stamp from base template. "
              "Otherwise, select a specific stamp for this condition.",
    },
    "cond_label_placement": {
        "ro": "Mod plasare:",
        "en": "Placement mode:",
    },
    "cond_hint_placement": {
        "ro": "Moștenește = folosește modul din template-ul de bază. "
              "Auto-detect = caută textul din 'Variante text PDF' și plasează ștampila "
              "relativ la el (parte + offset). "
              "Fix = plasează ștampila la un punct fix pe pagină (ancoră + margini).",
        "en": "Inherit = use mode from base template. "
              "Auto-detect = search for text from 'PDF text variants' and place stamp "
              "relative to it (side + offset). "
              "Fixed = place stamp at a fixed point on the page (anchor + margins).",
    },
    "cond_label_side": {
        "ro": "Parte (auto-detect):",
        "en": "Side (auto-detect):",
    },
    "cond_hint_side": {
        "ro": "În ce parte față de textul găsit se plasează ștampila: "
              "Dreapta, Stânga, Sus, Jos. Se aplică doar în modul Auto-detect.",
        "en": "Which side of the found text to place the stamp: "
              "Right, Left, Top, Bottom. Only applies in Auto-detect mode.",
    },
    "cond_label_offset": {
        "ro": "Offset (auto-detect):",
        "en": "Offset (auto-detect):",
    },
    "cond_hint_offset": {
        "ro": "Deplasare suplimentară în cm față de poziția auto-detectată. "
              "X: + → dreapta, − → stânga. Y: + → jos, − → sus. "
              "Se aplică doar în modul Auto-detect.",
        "en": "Additional offset in cm from auto-detected position. "
              "X: + → right, − → left. Y: + → down, − → up. "
              "Only applies in Auto-detect mode.",
    },
    "cond_label_anchor": {
        "ro": "Ancoră (fix):",
        "en": "Anchor (fixed):",
    },
    "cond_hint_anchor": {
        "ro": "Punctul de referință pe pagină pentru plasarea fixă. "
              "Ex: 'Jos-Dreapta' = colțul din dreapta-jos. "
              "Se aplică doar în modul Fix.",
        "en": "Reference point on page for fixed placement. "
              "E.g.: 'Bottom-Right' = bottom-right corner. "
              "Only applies in Fixed mode.",
    },
    "cond_label_margins": {
        "ro": "Margini (fix):",
        "en": "Margins (fixed):",
    },
    "cond_hint_margins": {
        "ro": "Distanța în cm de la ancoră. "
              "X = distanța orizontală, Y = distanța verticală. "
              "Se aplică doar în modul Fix.",
        "en": "Distance in cm from anchor. "
              "X = horizontal distance, Y = vertical distance. "
              "Only applies in Fixed mode.",
    },
    "cond_label_scale": {
        "ro": "Scală:",
        "en": "Scale:",
    },
    "cond_hint_scale": {
        "ro": "Dimensiunea ștampilei: 0.00 = moștenește din template-ul de bază. "
              "1.00 = 100% (dimensiune originală). 0.50 = 50%, 2.00 = 200%.",
        "en": "Stamp size: 0.00 = inherit from base template. "
              "1.00 = 100% (original size). 0.50 = 50%, 2.00 = 200%.",
    },
    "cond_label_pages": {
        "ro": "Pagini:",
        "en": "Pages:",
    },
    "cond_hint_pages": {
        "ro": "Pe care pagini se aplică ștampila: "
              "Toate, Prima, Ultima, doar paginile care conțin textul relevant "
              "(din 'Variante text PDF') sau o singură pagină cu cea mai bună potrivire. "
              "Moștenește = setarea din template-ul de bază.",
        "en": "Which pages to apply stamp on: "
              "All, First, Last, only pages containing relevant text "
              "(from 'PDF text variants'), or one page with the best match. "
              "Inherit = setting from base template.",
    },
})

# ── Main Window Tab titles ──────────────────────────────────────────────────
_TRANSLATIONS.update({
    "tab_sign": {
        "ro": "Semnare",
        "en": "Sign",
    },
    "tab_designer": {
        "ro": "Designer ștampile",
        "en": "Stamp Designer",
    },
    "tab_log": {
        "ro": "Loguri",
        "en": "Logs",
    },
    "log_copy": {
        "ro": "Copiaz\u0103 log",
        "en": "Copy log",
    },
    "log_clear": {
        "ro": "Gole\u0219te log",
        "en": "Clear log",
    },
    "sign_group": {
        "ro": "Semnare",
        "en": "Signing",
    },
    "tab_signing_options": {
        "ro": "Opțiuni semnare",
        "en": "Signing Options",
    },
    "designer_placeholder_title": {
        "ro": "Designer \u0218tampil\u0103",
        "en": "Stamp Designer",
    },
    "designer_placeholder_desc": {
        "ro": "Crea\u021bi \u0219i personaliza\u021bi aspectul \u0219tampilei: text, logo, chenar, semn\u0103tur\u0103 olograf\u0103.",
        "en": "Create and customize stamp appearance: text, logo, border, handwritten signature.",
    },
    "designer_open_btn": {
        "ro": "Deschide Designer",
        "en": "Open Designer",
    },
    "history_open_file": {
        "ro": "Deschide fi\u0219ier",
        "en": "Open file",
    },
    "btn_edit": {
        "ro": "Editare",
        "en": "Edit",
    },
    "btn_delete": {
        "ro": "\u0218terge",
        "en": "Delete",
    },
    "btn_activate": {
        "ro": "Activeaz\u0103",
        "en": "Activate",
    },
    "rules_title": {
        "ro": "Reguli semnare",
        "en": "Signing Rules",
    },
    "rules_col_pattern": {
        "ro": "Model",
        "en": "Pattern",
    },
    "rules_col_template": {
        "ro": "\u0218ablon",
        "en": "Template",
    },
    "rules_col_enabled": {
        "ro": "Activ",
        "en": "Enabled",
    },
    "template_builtin_readonly": {
        "ro": "\u0218abloanele predefinite nu pot fi editate.",
        "en": "Built-in templates cannot be edited.",
    },
    "template_builtin_readonly_edit_copy": {
        "ro": "\u0218abloanele predefinite nu pot fi editate. Duplica\u021bi \u0219ablonul pentru modific\u0103ri.",
        "en": "Built-in templates are read-only. Duplicate to edit.",
    },
    "rules_col_stamp": {
        "ro": "\u0218tampil\u0103",
        "en": "Stamp",
    },
    "rule_label": {
        "ro": "Regul\u0103",
        "en": "Rule",
    },
    "rule_none": {
        "ro": "(F\u0103r\u0103 regul\u0103)",
        "en": "(No rule)",
    },
})

# ── Manual control translations ──────────────────────────────────────────────
_TRANSLATIONS.update({
    "manual_control_label": {
        "ro": "Control manual",
        "en": "Manual control",
    },
    "manual_control_tooltip": {
        "ro": "Aplică setările din template ca bază, dar controlezi manual paginile (Sign on this page) și poziția din preview.",
        "en": "Applies template settings as a base, but you manually control pages (Sign on this page) and position from preview.",
    },
    "manual_control_pages_cleared": {
        "ro": "Control manual activat — selectați paginile cu 'Semnează pe această pagină'",
        "en": "Manual control enabled — select pages with 'Sign on this page'",
    },
    "manual_placement_title": {
        "ro": "Plasare manuală — {file} ({n}/{total})",
        "en": "Manual placement — {file} ({n}/{total})",
    },
    "manual_placement_compact": {
        "ro": "Plasați ștampila \u2014 {file} ({n}/{total})",
        "en": "Place stamp \u2014 {file} ({n}/{total})",
    },
    "manual_placement_info": {
        "ro": "Trage\u021bi \u0219tampila \u00een pozi\u021bia dorit\u0103, apoi ap\u0103sa\u021bi \u00abSemneaz\u0103 aici\u00bb.",
        "en": "Drag the stamp to the desired position, then click 'Sign Here'.",
    },
    "manual_placement_instruction": {
        "ro": "Mutați ștampila cu mouse-ul în preview",
        "en": "Move the stamp with the mouse in the preview",
    },
    "manual_placement_log": {
        "ro": "Plasare manuală pentru {file} ({n}/{total}) — aștept confirmare...",
        "en": "Manual placement for {file} ({n}/{total}) — waiting for confirmation...",
    },
    "manual_place_hint": {
        "ro": "Place manually the selected stamp by clicking on the preview window.",
        "en": "Place manually the selected stamp by clicking on the preview window.",
    },
    "manual_overwrite_original": {
        "ro": "Suprascrie originalul",
        "en": "Overwrite original",
    },
    "manual_overwrite_original_tip": {
        "ro": "Se aplică doar când NU ai setat un director: bifat înlocuiește PDF-ul sursă, debifat salvează lângă sursă. Dacă setezi un director, rezultatul se salvează acolo indiferent de această bifă.",
        "en": "Only applies when NO directory is set: checked replaces the source PDF, unchecked saves next to the source. If you set a directory, the result is saved there regardless of this checkbox.",
    },
    "overwrite_missing_output": {
        "ro": "Semnarea nu a produs fișierul PDF temporar pentru suprascriere.",
        "en": "Signing did not produce the temporary PDF needed for overwrite.",
    },
    "overwrite_replace_failed": {
        "ro": "Nu am putut suprascrie PDF-ul original ({error}). Documentul semnat a fost salvat ca „{fallback}”. Închide fișierul dacă e deschis în alt program, apoi încearcă din nou.",
        "en": "Could not overwrite the original PDF ({error}). The signed document was saved as \"{fallback}\". Close the file if another program has it open, then try again.",
    },
    # ── Write access / permissions ──
    "output_dir_not_writable": {
        "ro": "Nu pot scrie în folderul „{folder}” ({error}).",
        "en": "Cannot write into the folder \"{folder}\" ({error}).",
    },
    "perm_title": {
        "ro": "Nu am drept de scriere",
        "en": "No write access",
    },
    "perm_folder_denied": {
        "ro": "Windows nu îmi permite să scriu în folderul „{folder}”.\n\nNu pot salva documentul semnat acolo până când contul tău nu primește drept de modificare pe acel folder. Apasă „{open_btn}” ca să deschizi permisiunile folderului, dă-i contului tău dreptul „Modificare”, apoi apasă „{retry_btn}”.",
        "en": "Windows will not let me write into the folder \"{folder}\".\n\nThe signed document cannot be saved there until your account is granted modify rights on that folder. Press \"{open_btn}\" to open the folder permissions, give your account the \"Modify\" right, then press \"{retry_btn}\".",
    },
    "perm_file_denied": {
        "ro": "Nu am drept de scriere pe fișierul „{name}” din folderul „{folder}”.\n\nApasă „{open_btn}” ca să deschizi permisiunile fișierului, dă-i contului tău dreptul „Modificare”, apoi apasă „{retry_btn}”.",
        "en": "I have no write access to the file \"{name}\" in the folder \"{folder}\".\n\nPress \"{open_btn}\" to open the file permissions, give your account the \"Modify\" right, then press \"{retry_btn}\".",
    },
    "perm_file_read_only": {
        "ro": "Fișierul „{name}” este marcat doar-citire.\n\nApasă „{open_btn}” și debifează „Doar în citire” în fila General, apoi apasă „{retry_btn}”.",
        "en": "The file \"{name}\" is marked read-only.\n\nPress \"{open_btn}\" and clear \"Read-only\" on the General tab, then press \"{retry_btn}\".",
    },
    "perm_file_locked": {
        "ro": "Fișierul „{name}” este deschis în alt program, deci nu poate fi înlocuit.\n\nÎnchide-l acolo, apoi apasă „{retry_btn}”.",
        "en": "The file \"{name}\" is open in another program, so it cannot be replaced.\n\nClose it there, then press \"{retry_btn}\".",
    },
    "perm_folder_missing": {
        "ro": "Folderul „{folder}” nu mai există sau nu este accesibil.\n\nVerifică dacă unitatea de rețea mai este conectată, apoi apasă „{retry_btn}”.",
        "en": "The folder \"{folder}\" no longer exists or cannot be reached.\n\nCheck that the network drive is still connected, then press \"{retry_btn}\".",
    },
    "perm_unknown": {
        "ro": "Nu pot scrie în „{folder}”: {detail}",
        "en": "I cannot write into \"{folder}\": {detail}",
    },
    "perm_holders": {
        "ro": "Fișierul este ținut deschis de: {holders}",
        "en": "The file is held open by: {holders}",
    },
    "perm_files_affected": {
        "ro": "Documente afectate: {files}",
        "en": "Affected documents: {files}",
    },
    "perm_btn_open": {
        "ro": "Deschide permisiunile",
        "en": "Open permissions",
    },
    "perm_btn_retry": {
        "ro": "Reîncearcă",
        "en": "Retry",
    },
    "perm_btn_cancel": {
        "ro": "Renunță",
        "en": "Cancel",
    },
    "perm_after_sign_intro": {
        "ro": "Documentul a fost semnat, dar nu a putut fi scris la destinație.",
        "en": "The document was signed, but it could not be written to its destination.",
    },
    "perm_now_writable": {
        "ro": "Accesul a fost acordat. Apasă din nou pe Semnează pentru documentele care au eșuat.",
        "en": "Access has been granted. Press Sign again for the documents that failed.",
    },
    "perm_still_denied": {
        "ro": "Accesul tot lipsește. Dacă folderul este pe un server sau pe o unitate de rețea, permisiunea trebuie dată de administratorul acelui server.",
        "en": "Access is still missing. If the folder lives on a server or a network drive, the permission has to be granted by that server's administrator.",
    },
    "template_place_hint": {
        "ro": "Modul Template folosește căutarea textului, regulile de pagină, poziționarea și metoda de certificat definite în template.",
        "en": "Template mode uses the selected template's text search, page rules, placement, and certificate method.",
    },
    "manual_missing_placements_warning": {
        "ro": "În Manual, fiecare PDF trebuie să aibă cel puțin o ștampilă plasată. Lipsesc: {files}",
        "en": "In Manual, each PDF needs at least one placed stamp. Missing: {files}",
    },
    "already_signed_by_user_confirm": {
        "ro": "Următoarele PDF-uri par deja semnate de utilizatorul curent:\n\n{files}\n\nContinuați și adăugați încă o semnătură?",
        "en": "The following PDFs appear to already be signed by the current user:\n\n{files}\n\nContinue and add another signature?",
    },
})

# ── Manual / Template mode switch translations ───────────────────────────────
_TRANSLATIONS.update({
    "approach_manual": {
        "ro": "Manual",
        "en": "Manual",
    },
    "approach_template": {
        "ro": "Template",
        "en": "Template",
    },
    "lbl_stamp_sign": {
        "ro": "Ștampilă",
        "en": "Stamp",
    },
    "lbl_placement": {
        "ro": "Plasare",
        "en": "Placement",
    },
    "lbl_page_selection": {
        "ro": "Pagină",
        "en": "Page",
    },
    "placement_fixed": {
        "ro": "Fixă",
        "en": "Fixed",
    },
    "placement_auto_detect": {
        "ro": "Auto-detect nume",
        "en": "Auto-detect name",
    },
    "page_all": {
        "ro": "Toate paginile",
        "en": "All pages",
    },
    "page_first": {
        "ro": "Prima pagină",
        "en": "First page",
    },
    "page_last": {
        "ro": "Ultima pagină",
        "en": "Last page",
    },
    "page_custom": {
        "ro": "Pagina:",
        "en": "Page:",
    },
    "anchor_top_left": {
        "ro": "Stânga-sus",
        "en": "Top-left",
    },
    "anchor_top_center": {
        "ro": "Centru-sus",
        "en": "Top-center",
    },
    "anchor_top_right": {
        "ro": "Dreapta-sus",
        "en": "Top-right",
    },
    "anchor_center_left": {
        "ro": "Stânga-centru",
        "en": "Center-left",
    },
    "anchor_center": {
        "ro": "Centru",
        "en": "Center",
    },
    "anchor_center_right": {
        "ro": "Dreapta-centru",
        "en": "Center-right",
    },
    "anchor_bottom_left": {
        "ro": "Stânga-jos",
        "en": "Bottom-left",
    },
    "anchor_bottom_center": {
        "ro": "Centru-jos",
        "en": "Bottom-center",
    },
    "anchor_bottom_right": {
        "ro": "Dreapta-jos",
        "en": "Bottom-right",
    },
})

# ── Batch signing report translations ─────────────────────────────────────────
_TRANSLATIONS.update({
    "dry_run_start": {
        "ro": "Verificare fără semnare: {count} fișier(e)",
        "en": "Dry-run validation: {count} file(s)",
    },
    "dry_run_plan_details": {
        "ro": "{count} semnătură/semnături planificate pe pag. {pages}",
        "en": "{count} planned stamp(s) on p. {pages}",
    },
    "dry_run_summary": {
        "ro": "Rezultat verificare: OK={ok}, omise={skipped}, eșuate={failed}",
        "en": "Dry-run result: OK={ok}, skipped={skipped}, failed={failed}",
    },
    "dry_run_statusbar": {
        "ro": "Verificare terminată: OK={ok}, omise={skipped}, eșuate={failed}",
        "en": "Validation done: OK={ok}, skipped={skipped}, failed={failed}",
    },
    "dry_run_conditional_skip": {
        "ro": "omis de regula condițională",
        "en": "skipped by conditional rule",
    },
    "skip_reason_conditional_rule": {
        "ro": "omis de regula condițională: {rule}",
        "en": "skipped by conditional rule: {rule}",
    },
    "batch_report_title": {
        "ro": "Raport semnare batch",
        "en": "Batch Signing Report",
    },
    "batch_report_success": {
        "ro": "Semnate cu succes: {count}",
        "en": "Successfully signed: {count}",
    },
    "batch_report_failed": {
        "ro": "Eșuate: {count}",
        "en": "Failed: {count}",
    },
    "batch_report_skipped": {
        "ro": "Omise (skip): {count}",
        "en": "Skipped: {count}",
    },
    "batch_report_auto_detect_fallback": {
        "ro": "Auto-detect a revenit la poziția fixă: {count} fișier(e)",
        "en": "Auto-detect fell back to fixed position: {count} file(s)",
    },
    "batch_report_auto_detect_fallback_notice": {
        "ro": "Auto-detect: numele nu a fost găsit în {file} (pag. {page}) — se folosește poziția fixă",
        "en": "Auto-detect: name not found in {file} (page {page}) — using fixed position",
    },
    "batch_report_duration": {
        "ro": "Durată: {seconds} secunde",
        "en": "Duration: {seconds} seconds",
    },
    "batch_report_summary": {
        "ro": "Detalii erori:",
        "en": "Error details:",
    },
    "batch_report_dialog_title": {
        "ro": "Raport semnare",
        "en": "Signing Report",
    },
    "batch_report_dialog_summary": {
        "ro": "Total: {total} fișiere | Reușite: {ok} | Eșuate: {fail} | Sărite: {skip} | Verificate: {verified}",
        "en": "Total: {total} files | Success: {ok} | Failed: {fail} | Skipped: {skip} | Verified: {verified}",
    },
    "batch_report_export_csv": {
        "ro": "Exportă CSV",
        "en": "Export CSV",
    },
    "batch_report_export_title": {
        "ro": "Exportă raportul",
        "en": "Export Report",
    },
    "batch_report_doubleclick_hint": {
        "ro": "Dublu-click pe o linie pentru a deschide fișierul semnat",
        "en": "Double-click a row to open the signed file",
    },
    "col_filename": {"ro": "Fișier", "en": "Filename"},
    "col_status": {"ro": "Status", "en": "Status"},
    "col_verify": {"ro": "Verificare", "en": "Verify"},
    "col_policy": {"ro": "Politică", "en": "Policy"},
    "col_details": {"ro": "Detalii", "en": "Details"},
    "col_output": {"ro": "Fișier rezultat", "en": "Output file"},
    "notify_signing_done": {
        "ro": "Semnare finalizată: {ok}/{total} fișiere semnate cu succes",
        "en": "Signing complete: {ok}/{total} files signed successfully",
    },
    # Recent files sidebar section
    "recent_files_header": {
        "ro": "RECENTE",
        "en": "RECENT",
    },
})

# ── Task 10: Conditional templates — auto-matching by filename patterns ──
_TRANSLATIONS.update({
    "template_auto_match": {
        "ro": "\u0218ablon sugerat automat: {name}",
        "en": "Auto-suggested template: {name}",
    },
    "template_rules_title": {
        "ro": "Reguli de potrivire",
        "en": "Matching Rules",
    },
    "template_add_rule": {
        "ro": "Adaug\u0103 regul\u0103",
        "en": "Add rule",
    },
    "template_remove_rule": {
        "ro": "\u0218terge regul\u0103",
        "en": "Remove rule",
    },
    "template_test_filename": {
        "ro": "Testeaz\u0103 cu fi\u0219ier:",
        "en": "Test with filename:",
    },
    "template_rule_pattern": {
        "ro": "Pattern (regex):",
        "en": "Pattern (regex):",
    },
    "template_rule_priority": {
        "ro": "Prioritate:",
        "en": "Priority:",
    },
    "template_test_match": {
        "ro": "Se potrive\u0219te!",
        "en": "Matches!",
    },
    "template_test_no_match": {
        "ro": "Nu se potrive\u0219te",
        "en": "No match",
    },
    "template_rules_tip": {
        "ro": "Defini\u021bi pattern-uri regex pentru a potrivi automat acest \u0219ablon cu fi\u0219iere pe baza numelui.",
        "en": "Define regex patterns to auto-match this template to files based on filename.",
    },
    "template_rule_regex_error": {
        "ro": "Regex invalid",
        "en": "Invalid regex",
    },

    # ── Cloud Signing ──
    "cloud_sign_title": {"ro": "Semnare \u00een cloud", "en": "Cloud Signing"},
    "cloud_sign_header": {"ro": "Conectare la serviciul de semnare", "en": "Connect to Signing Service"},
    "cloud_sign_service": {"ro": "Serviciu:", "en": "Service:"},
    "cloud_sign_username": {"ro": "Utilizator:", "en": "Username:"},
    "cloud_sign_username_hint": {"ro": "Email sau utilizator", "en": "Email or username"},
    "cloud_sign_password": {"ro": "Parola:", "en": "Password:"},
    "cloud_sign_otp": {"ro": "Cod OTP:", "en": "OTP Code:"},
    "cloud_sign_otp_hint": {"ro": "Op\u021bional - din aplica\u021bia mobil\u0103", "en": "Optional - from mobile app"},
    "cloud_sign_login": {"ro": "Autentificare", "en": "Login"},
    "cloud_sign_connecting": {"ro": "Se conecteaz\u0103...", "en": "Connecting..."},
    "cloud_sign_auth_ok": {"ro": "Autentificare reu\u0219it\u0103! Selecta\u021bi certificatul.", "en": "Authentication successful! Select a certificate."},
    "cloud_sign_auth_failed": {"ro": "Autentificare e\u0219uat\u0103. Verifica\u021bi datele.", "en": "Authentication failed. Check your credentials."},
    "cloud_sign_error": {"ro": "Eroare", "en": "Error"},
    "cloud_sign_no_certs": {"ro": "Nu s-au g\u0103sit certificate.", "en": "No certificates found."},
    "cloud_sign_select_cert": {"ro": "Selecta\u021bi certificatul de semnare:", "en": "Select signing certificate:"},
    "cloud_sign_select_cert_first": {"ro": "Selecta\u021bi un certificat din list\u0103.", "en": "Select a certificate from the list."},
    "cloud_sign_pin": {"ro": "PIN semnare:", "en": "Signing PIN:"},
    "cloud_sign_pin_hint": {"ro": "PIN-ul de semnare", "en": "Signing PIN"},
    "cloud_sign_use_cert": {"ro": "Folose\u0219te certificatul", "en": "Use Certificate"},
    "cloud_sign_unknown_service": {"ro": "Serviciu necunoscut", "en": "Unknown service"},
    "cloud_sign_custom_url": {"ro": "URL server CSC:", "en": "CSC server URL:"},
    "cloud_sign_enter_url": {"ro": "Introduceți URL-ul serverului CSC", "en": "Enter the CSC server URL"},
    "cloud_sign_ready": {"ro": "Cloud: certificat selectat \u2014 {name}", "en": "Cloud: certificate selected \u2014 {name}"},
    "cloud_sign_mode": {"ro": "Cloud", "en": "Cloud"},
    "mode_cloud": {"ro": "Cloud (certSIGN)", "en": "Cloud (certSIGN)"},
    "mode_label_cloud": {"ro": "Cloud", "en": "Cloud"},
    "status_cloud_ready": {"ro": "Cloud: certificat selectat", "en": "Cloud: certificate selected"},
    "status_cloud_not_configured": {"ro": "Cloud: autentifica\u021bi-v\u0103 mai \u00eent\u00e2i", "en": "Cloud: authenticate first"},
    "status_cloud_not_implemented": {
        "ro": "Cloud: certificat selectat, dar semnarea PDF prin CSC nu este implementat\u0103 \u00eenc\u0103",
        "en": "Cloud: certificate selected, but PDF signing through CSC is not implemented yet",
    },
    "settings_qualified_guard_title": {
        "ro": "Profil semnare calificat\u0103",
        "en": "Qualified signing profile",
    },
    "settings_qualified_guard_label": {
        "ro": "Activeaz\u0103 garduri pentru semnare calificat\u0103",
        "en": "Enable qualified-signing guard rails",
    },
    "settings_qualified_guard_hint": {
        "ro": "Blocheaz\u0103 fallback-ul vizual, certificatele generate local/self-signed \u0219i modurile neimplementate.",
        "en": "Blocks visual fallback, locally generated/self-signed certificates, and unimplemented modes.",
    },
    "settings_qualified_guard_tip": {
        "ro": "Nu certific\u0103 automat statutul QES; doar impune un flux mai strict pentru semnare cu certificat.",
        "en": "Does not certify QES status by itself; it enforces a stricter certificate-signing flow.",
    },
    "settings_qualified_policy_title": {
        "ro": "Politic\u0103 profil calificat",
        "en": "Qualified profile policy",
    },
    "settings_qualified_policy_hint": {
        "ro": "Cerin\u021be suplimentare aplicate c\u00e2nd profilul calificat este activ.",
        "en": "Additional requirements applied when the qualified profile is active.",
    },
    "settings_qualified_tsa_label": {
        "ro": "Timestamp TSA obligatoriu",
        "en": "Require TSA timestamp",
    },
    "settings_qualified_tsa_tip": {
        "ro": "Dac\u0103 toate serverele TSA e\u0219ueaz\u0103, semnarea se opre\u0219te \u00een loc s\u0103 continue f\u0103r\u0103 timestamp.",
        "en": "If all TSA servers fail, signing stops instead of continuing without a timestamp.",
    },
    "settings_qualified_ltv_label": {
        "ro": "For\u021beaz\u0103 LTV",
        "en": "Force LTV",
    },
    "settings_qualified_ltv_tip": {
        "ro": "Activeaz\u0103 \u00eencorporarea OCSP/CRL chiar dac\u0103 op\u021biunea LTV general\u0103 este oprit\u0103.",
        "en": "Enables OCSP/CRL embedding even if the general LTV option is off.",
    },
    "qualified_block_visual_fallback": {
        "ro": "Profilul calificat nu permite semnare vizual\u0103 sau fallback vizual.",
        "en": "The qualified profile does not allow visual-only signing or visual fallback.",
    },
    "qualified_block_cloud_unimplemented": {
        "ro": "Modul Cloud/CSC nu este conectat \u00eenc\u0103 la motorul real de semnare PDF.",
        "en": "Cloud/CSC mode is not connected to the real PDF signing engine yet.",
    },
    "qualified_block_self_signed_p12": {
        "ro": "Certificatul P12 generat local este self-signed: {path}",
        "en": "The locally generated P12 certificate is self-signed: {path}",
    },
    "qualified_block_no_tsa": {
        "ro": "Timestamp-ul este obligatoriu, dar nu este configurat niciun server TSA.",
        "en": "Timestamping is required, but no TSA server is configured.",
    },
    "qualified_block_uninspectable_cert": {
        "ro": "Certificatul activ nu poate fi inspectat; introduce\u021bi parola corect\u0103 sau selecta\u021bi alt certificat.",
        "en": "The active certificate cannot be inspected; enter the correct password or select another certificate.",
    },
    "qualified_block_self_signed_cert": {
        "ro": "Certificatul activ este self-signed: {name}",
        "en": "The active certificate is self-signed: {name}",
    },
    "qualified_preflight_blocked": {
        "ro": "Semnarea a fost oprit\u0103 de profilul calificat:\n\n{reasons}",
        "en": "Signing was stopped by the qualified profile:\n\n{reasons}",
    },
    "qualified_preflight_log": {
        "ro": "Profil calificat: semnare oprit\u0103: {reasons}",
        "en": "Qualified profile: signing stopped: {reasons}",
    },
    "signing_policy_preflight_blocked": {
        "ro": "Semnarea a fost oprit\u0103 de politica selectat\u0103:\n\n{reasons}",
        "en": "Signing was stopped by the selected policy:\n\n{reasons}",
    },
    "signing_policy_preflight_log": {
        "ro": "Politic\u0103 semnare: semnare oprit\u0103: {reasons}",
        "en": "Signing policy: signing stopped: {reasons}",
    },
    "signer_tsa_required_failed": {
        "ro": "Timestamp TSA obligatoriu: toate cele {count} servere TSA au e\u0219uat. Detalii: {details}",
        "en": "TSA timestamp required: all {count} TSA servers failed. Details: {details}",
    },
    "pkcs11_cert_select_btn": {
        "ro": "Select token",
        "en": "Select token",
    },
    "digital_cert_select_btn": {
        "ro": "Select digital",
        "en": "Select digital",
    },
    "pkcs11_cert_select_title": {
        "ro": "Certificate pe token PKCS#11",
        "en": "PKCS#11 token certificates",
    },
    "pkcs11_cert_select_hint": {
        "ro": "Alege certificatul care trebuie folosit pentru semnare. Alegerea salveaz\u0103 slotul, label-ul \u0219i ID-ul certificatului.",
        "en": "Choose the certificate to use for signing. The selection saves the slot, label, and certificate ID.",
    },
    "pkcs11_cert_use": {
        "ro": "Folose\u0219te certificatul",
        "en": "Use certificate",
    },
    "pkcs11_cert_token": {
        "ro": "Token",
        "en": "Token",
    },
    "pkcs11_cert_label": {
        "ro": "Label certificat",
        "en": "Certificate label",
    },
    "pkcs11_cert_id": {
        "ro": "ID certificat",
        "en": "Certificate ID",
    },
    "pkcs11_cert_scan_error": {
        "ro": "Nu pot citi certificatele de pe token: {error}",
        "en": "Could not read token certificates: {error}",
    },
    "pkcs11_cert_none_found": {
        "ro": "Nu s-au g\u0103sit certificate pe slotul selectat.",
        "en": "No certificates were found on the selected slot.",
    },
    "pkcs11_cert_selected_log": {
        "ro": "Certificat PKCS#11 selectat: {name} | Emitent: {issuer}",
        "en": "PKCS#11 certificate selected: {name} | Issuer: {issuer}",
    },
    "pkcs11_reconnect_required": {
        "ro": "Tokenul a fost deconectat; reconecta\u021bi-l pentru a folosi certificatul selectat.",
        "en": "Token disconnected; reconnect it to use the selected certificate.",
    },
    "pkcs11_saved_pin_cleared": {
        "ro": "\u26a0\ufe0f PIN gre\u0219it: PIN-ul salvat a fost \u0219ters ca s\u0103 nu fie retrimis automat (risc de blocare a tokenului). Reintroduce\u021bi PIN-ul corect.",
        "en": "\u26a0\ufe0f Incorrect PIN: the saved PIN was cleared to avoid auto-resending it (token lockout risk). Re-enter the correct PIN.",
    },
    "pkcs11_cert_selection_label": {
        "ro": "Certificat token",
        "en": "Token certificate",
    },
    "pkcs11_cert_selection_hint": {
        "ro": "Op\u021bional. Dac\u0103 tokenul are mai multe certificate, selecteaz\u0103 explicit certificatul \u0219i cheia.",
        "en": "Optional. If the token has multiple certificates, explicitly select the certificate and key.",
    },
    "pkcs11_cert_ids_label": {
        "ro": "ID-uri token",
        "en": "Token IDs",
    },
    "pkcs11_cert_ids_hint": {
        "ro": "Completate automat la selec\u021bie; editeaz\u0103 manual doar dac\u0103 driverul cere ID/label diferit pentru cheie.",
        "en": "Filled automatically on selection; edit manually only if the driver needs a different key ID/label.",
    },
    "pkcs11_cert_label_placeholder": {
        "ro": "cert label",
        "en": "cert label",
    },
    "pkcs11_key_label_placeholder": {
        "ro": "key label",
        "en": "key label",
    },
    "pkcs11_cert_id_placeholder": {
        "ro": "cert ID hex",
        "en": "cert ID hex",
    },
    "pkcs11_key_id_placeholder": {
        "ro": "key ID hex",
        "en": "key ID hex",
    },
    "pkcs11_token_label_placeholder": {
        "ro": "token label",
        "en": "token label",
    },
})
