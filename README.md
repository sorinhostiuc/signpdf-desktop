# SignPDF

Desktop application for **signing PDF documents** with a configurable visual stamp and a cryptographic (PAdES) signature. It runs on macOS and Windows.

The application and its built-in stamps are in English. The text of every stamp can be edited, in any language.

## Installation

Download the file for your computer from the [latest release](https://github.com/sorinhostiuc/signpdf-desktop/releases/latest).

### Windows 10 and 11 (64-bit)

1. Run `SignPDF-Setup-<version>.exe`. Administrator rights are not needed for an installation under your own account.
2. The installer has no commercial code-signing certificate, so Windows SmartScreen may show a warning. Choose **More info → Run anyway**.

Unattended installation for one user: `SignPDF-Setup-<version>.exe /VERYSILENT /CURRENTUSER`. For all users, from an administrator prompt: `SignPDF-Setup-<version>.exe /VERYSILENT /ALLUSERS`.

### macOS 13 or later (Apple silicon)

1. Open `SignPDF-<version>-macOS-arm64.dmg` and drag `SignPDF.app` to **Applications**.
2. The application is not notarized by Apple. At the first start macOS refuses to open it; go to **System Settings → Privacy & Security** and choose **Open Anyway**.

On Intel Macs, run SignPDF from source.

### From source (macOS, Windows, Linux)

Python 3.11 or later is required.

```bash
git clone https://github.com/sorinhostiuc/signpdf-desktop.git
cd signpdf-desktop
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

### LibreOffice (optional)

[LibreOffice](https://www.libreoffice.org/download) converts Word, Excel, PowerPoint, OpenDocument and RTF files to PDF with their original layout. Without it, only the simplified conversions listed under [Document conversion](#document-conversion) are available.

## Features

### Signatures

- **PAdES signatures** made with a USB token or smart card (PKCS#11: SafeNet eToken, IDPrime and others) or with a `.p12`/`.pfx` certificate file.
- **Timestamps** from public servers, and long-term validation (LTV) data.
- **PAdES profiles**: Standard, Timestamp required, LTV required, and Qualified strict, which refuses self-signed certificates and visual-only output.
- **Auto** method: uses the token or the certificate file, in the order you set. If neither is available, only the visual stamp is applied.
- **Signature verification** for PDF files signed with SignPDF or with other programs.
- **Certificate generator** for self-signed `.p12` files, meant for testing.

Cloud signing services (CSC) are not supported yet.

### Visual stamp

- Stamp designer with live preview.
- Five built-in stamps: Standard, Official, Transparent, Compact and Minimal.
- One or more logos (PNG, SVG, JPG, WebP) with adjustable size and opacity.
- An image of the handwritten signature.
- Several lines of text with their own font, size, color and style.
- Border, background, padding, rounded corners and shadow.

### Placement

- **Auto-detect** finds the signer's name in the text of the PDF and places the stamp next to it.
- **Fixed** places the stamp at a corner or at the center, with margins.
- **Manual** places stamps where you click in the preview; each one can be moved, resized or deleted.
- Pages: all, first, last, a given page, pages chosen by hand, pages that contain a text, or the best match in the document.

### Many documents at once

- Whole folders, drag and drop, and a report at the end that can be exported to CSV.
- **Watched folders** add new files to the list, or sign them automatically. Automatic signing waits, and tells you why, while the token or the certificate password is missing.
- Templates store the stamp, signing method, placement, pages and output folder. Conditions change them for each file, by file name or by the text of the PDF.
- A result never replaces another result: the second file with the same name becomes `name (2).pdf`.

## First steps

1. **Create a profile** with the **+** button in the sidebar: name, title, organization, and the forms in which your name appears in documents (used by Auto-detect).
2. **Choose a signing method** in the signing bar: Auto, Token, Digital (certificate file) or Visual only. Settings holds the token library, the timestamp servers, the PAdES profile and the priority used by Auto.
3. **Choose a stamp**, or open the designer to make your own.

### Signing

1. Add files with **Ctrl+O** (**Cmd+O** on a Mac) or by drag and drop.
2. Choose how to work:
   - **Manual**: select a stamp and click in the preview at each place that needs it. Every PDF in the list needs at least one stamp.
   - **Template**: select a template, which decides the stamp, the pages, the placement and the signing method.
3. Check the position in the preview.
4. Press **Sign**.

In Manual, **Overwrite original** replaces the source PDF, only after the signature has been written successfully to a temporary file. In Template, the result goes to the output folder of the template; when that is empty, a source PDF is replaced by its signed version. Word, Excel and other non-PDF files are never changed: the signed PDF is saved next to them.

A PDF that already has a digital signature cannot receive a visual-only stamp, because that would invalidate the existing signature. It can receive another digital signature.

## Templates

### Pages

| Option | Effect |
|---|---|
| All / First / Last | Stamps these pages |
| Specific page | Stamps the page with the given number; shorter documents are skipped |
| Manual selection | Uses the pages ticked in the preview |
| Pages with relevant text | Stamps every page that contains the configured text |
| Best match | Looks through the whole document and stamps the most likely place for a signature |

For *Pages with relevant text*, **Text match** sets whether any or all of the texts are required, complete or partial. **Occurrences** sets whether the best block of the page is used, or each separate block.

### Conditions

Conditions are edited in **Templates → Conditions**. When none matches, the template applies unchanged.

- **Filename variants**: parts of the file name, one per line. One match is enough.
- **PDF text variants**: texts looked for in the PDF, one per line. Put a text that spans several lines between quotation marks:

  ```text
  "Document header
  committee signature"
  ```

- When both fields are filled in, both must match.
- **Match mode**: *Contains* or *Does NOT contain*.
- **Action**: *Sign*, with an optional change of stamp, placement, scale or pages, or *Skip*, which leaves the file unsigned and reports it as skipped.
- **Priority**: when several conditions match the same file, the highest number wins.

With Auto-detect placement, the PDF text variants are also the text next to which the stamp is placed.

## Variables in the stamp text

| Variable | Value | Example |
|---|---|---|
| `{profile}` | Full name from the profile | Popescu Ion |
| `{first_name}`, `{last_name}` | First name, last name | Ion, Popescu |
| `{title}`, `{title2}` | Titles from the profile | General Director |
| `{organization}`, `{org}` | Organization | Example Ltd. |
| `{email}` | E-mail address | ion@example.org |
| `{reason}` | Reason for signing | Approval |
| `{date}`, `{time}`, `{datetime}` | Date and time of signing | 07.02.2026, 14:35 |
| `{filename}` | Name of the document | contract.pdf |
| `{page}`, `{pages}` | Page number, number of pages | 3, 15 |
| `{department}` | Any custom field of the profile, by its name | IT |

## Document conversion

| Format | With LibreOffice | Without LibreOffice |
|---|---|---|
| DOCX, XLSX | Original layout | Simplified: text and tables only |
| DOC, XLS, PPT, PPTX, ODT, RTF | Original layout | Not converted |
| TXT | Yes | Yes |
| PNG, JPG, BMP, TIFF, WebP, GIF | Not needed | Yes |

Simplified conversions are reported in the log, and automatic signing refuses them, because the PDF may differ from the original document.

## Tokens (PKCS#11)

SignPDF looks for the library installed by your token's driver. If it is not found, set it in **Settings → Signing**. Typical locations:

| System | Library |
|---|---|
| macOS | `/usr/local/lib/libeTPkcs11.dylib`, `/usr/local/lib/libIDPrimePKCS11.dylib` |
| Windows | `C:\Windows\System32\eTPkcs11.dll`, `C:\Windows\System32\IDPrimePKCS11.dll` |
| Linux | `/usr/lib/libeTPkcs11.so`, `/usr/lib/libIDPrimePKCS11.so` |

The PIN is requested when signing. With **Save PIN in keyring**, it is kept in the system's password store (Keychain on macOS, Credential Manager on Windows).

## Keyboard shortcuts

On a Mac, use Cmd instead of Ctrl.

| Shortcut | Action |
|---|---|
| Ctrl+O | Add files |
| Ctrl+Shift+S | Sign; in the designer, save the stamp under another name |
| Ctrl+S | Save settings; in the designer, save the stamp |
| Ctrl+Z, Ctrl+Shift+Z | Undo, redo |
| Ctrl+A, Delete | Select all files, remove the selected files |
| Ctrl+Shift+V | Verify the signatures of a PDF |
| Ctrl+D | Stamp designer |
| Ctrl+R | Reload stamps |
| Ctrl+B | Show or hide the sidebar |
| Ctrl+, | Settings |
| Ctrl+H, F1, Ctrl+/ | Documentation, about, list of shortcuts |
| Ctrl+Q | Quit |

## Your data

Settings, profiles, stamps, templates, certificates and logs stay on your computer, in the `.signpdf` folder of your home directory. Uninstalling SignPDF keeps this folder. The application contacts timestamp servers, certificate authorities and the EU trusted lists when a signature needs them; documents are not uploaded.

## Building

Run the tests with `python -m pytest`.

**macOS**, in a virtual environment with `requirements-build.txt` installed:

```bash
./build_macos.sh --dmg
```

`./build_macos.sh --notarize` also signs and notarizes the application, with an Apple Developer ID; run `./build_macos.sh --help` for the environment variables it needs.

**Windows**, with Python and [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed:

```bat
build_windows.bat
```

The installer is written to `dist_win\`.

## License

SignPDF is distributed under the [GNU AGPL v3](LICENSE). © 2025-2026 Sorin Hostiuc. The libraries it uses keep their own licenses; PyMuPDF is published under the AGPL v3.

## Contributors

- Sorin Hostiuc, author
- Claude (Anthropic) and ChatGPT (OpenAI), assistance with writing the code
