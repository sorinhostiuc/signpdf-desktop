"""
SignPDF -- Document Converter
Convert DOCX/DOC/ODT/images to PDF for signing.
Uses LibreOffice (soffice) in headless mode for documents,
PyMuPDF (fitz) or Pillow for images.
"""
from __future__ import annotations

import logging
import os
import platform
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

log = logging.getLogger(__name__)

# Image formats that can be embedded into a PDF page
IMAGE_EXTENSIONS: Set[str] = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif"}

# Supported document types that can be converted to PDF
CONVERTIBLE_EXTENSIONS: Set[str] = (
    {".docx", ".doc", ".odt", ".rtf", ".txt", ".xlsx", ".xls", ".pptx", ".ppt"}
    | IMAGE_EXTENSIONS
)
PDF_EXTENSION: str = ".pdf"
CONVERSION_TEMP_SUBDIR: str = "signpdf_converted"


def get_conversion_temp_dir() -> str:
    """Return the shared temporary directory used for converted PDFs."""
    return os.path.join(tempfile.gettempdir(), CONVERSION_TEMP_SUBDIR)


def is_conversion_temp_path(path: str) -> bool:
    """Return True when *path* is inside SignPDF's conversion temp folder."""
    if not path:
        return False
    try:
        candidate = os.path.normcase(os.path.abspath(os.path.normpath(path)))
        temp_dir = os.path.normcase(os.path.abspath(os.path.normpath(get_conversion_temp_dir())))
        return os.path.commonpath([candidate, temp_dir]) == temp_dir
    except (OSError, ValueError):
        return False


def find_libreoffice(override_path: str = "") -> Optional[str]:
    """Auto-detect LibreOffice (soffice) binary path.
    
    If override_path is given and valid, use that directly.
    """
    # Check override first
    if override_path and os.path.isfile(override_path):
        log.info(f"LibreOffice (override): {override_path}")
        return override_path

    system = platform.system()

    candidates = []
    if system == "Darwin":
        candidates = [
            "/Applications/LibreOffice.app/Contents/MacOS/soffice",
            "/usr/local/bin/soffice",
            shutil.which("soffice") or "",
        ]
    elif system == "Windows":
        # Common install paths
        for prog_dir in [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")]:
            if prog_dir:
                candidates.append(os.path.join(prog_dir, "LibreOffice", "program", "soffice.exe"))
        candidates.append(shutil.which("soffice") or "")
        candidates.append(shutil.which("soffice.exe") or "")
    else:  # Linux
        candidates = [
            "/usr/bin/soffice",
            "/usr/bin/libreoffice",
            shutil.which("soffice") or "",
            shutil.which("libreoffice") or "",
        ]

    for path in candidates:
        if path and os.path.isfile(path):
            log.info(f"LibreOffice found: {path}")
            return path

    log.warning("LibreOffice not found")
    return None


def is_convertible(file_path: str) -> bool:
    """Check if a file can be converted to PDF."""
    ext = Path(file_path).suffix.lower()
    return ext in CONVERTIBLE_EXTENSIONS


def is_pdf(file_path: str) -> bool:
    """Check if a file is already a PDF."""
    return Path(file_path).suffix.lower() == PDF_EXTENSION


def convert_to_pdf(
    input_path: str,
    output_dir: Optional[str] = None,
    soffice_path: Optional[str] = None,
) -> Tuple[bool, str, str]:
    """
    Convert a document to PDF.

    Strategy:
    1. Try LibreOffice (best quality) if available
    2. Fall back to Python-only conversion (python-docx/openpyxl + reportlab)

    Returns:
        Tuple of (success, pdf_path, error_message)
    """
    input_path = os.path.abspath(input_path)
    if not os.path.isfile(input_path):
        return False, "", f"Fisierul nu exista: {input_path}"

    ext = Path(input_path).suffix.lower()
    if ext == PDF_EXTENSION:
        return True, input_path, ""

    if ext not in CONVERTIBLE_EXTENSIONS:
        return False, "", f"Format nesuportat: {ext}"

    # Output directory
    if output_dir is None:
        output_dir = os.path.dirname(input_path)
    os.makedirs(output_dir, exist_ok=True)

    # Strategy 1: For images, use Python directly (faster, no LibreOffice window)
    if ext in IMAGE_EXTENSIONS:
        return _convert_image_python(input_path, output_dir)

    # Strategy 2: Try LibreOffice for documents
    soffice = soffice_path or find_libreoffice()
    if soffice:
        ok, pdf_path, err = _convert_with_libreoffice(input_path, output_dir, soffice)
        if ok:
            return True, pdf_path, ""
        # LibreOffice failed, try Python fallback
        log.warning(f"LibreOffice conversion failed: {err}, trying Python fallback")

    # Strategy 3: Python-only conversion for documents
    if ext in IMAGE_EXTENSIONS:  # already handled above, but kept for safety
        return _convert_image_python(input_path, output_dir)
    elif ext in (".docx", ".doc"):
        return _convert_docx_python(input_path, output_dir)
    elif ext in (".xlsx", ".xls"):
        return _convert_xlsx_python(input_path, output_dir)
    elif ext in (".txt", ".rtf"):
        return _convert_text_python(input_path, output_dir)
    elif ext in (".pptx", ".ppt", ".odt"):
        if soffice:
            return False, "", f"Conversia a esuat cu LibreOffice pentru: {ext}"
        return False, "", (
            f"Formatul {ext} necesita LibreOffice.\n\n"
            "Instalati LibreOffice:\n"
            "  macOS: brew install --cask libreoffice\n"
            "  Windows: https://www.libreoffice.org/download\n"
            "  Linux: sudo apt install libreoffice"
        )

    return False, "", f"Nu se poate converti: {ext}"


def _convert_with_libreoffice(
    input_path: str, output_dir: str, soffice: str,
) -> Tuple[bool, str, str]:
    """Convert using LibreOffice headless mode."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_input = os.path.join(tmp_dir, os.path.basename(input_path))
        shutil.copy2(input_path, tmp_input)

        # Isolate the LibreOffice user profile per conversion. Without this, a
        # separately running soffice instance makes this call silently attach to
        # it (and hang / return 0 with no output), and concurrent conversions
        # collide on the shared profile.
        profile_dir = os.path.join(tmp_dir, "lo_profile")
        cmd = [
            soffice, f"-env:UserInstallation={Path(profile_dir).as_uri()}",
            "--headless", "--convert-to", "pdf",
            "--outdir", tmp_dir, tmp_input,
        ]

        # start_new_session lets us kill the whole process group on timeout:
        # soffice forks a soffice.bin child that subprocess alone would orphan.
        new_session = os.name == "posix"
        proc = None
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, start_new_session=new_session,
            )
            try:
                out, err_out = proc.communicate(timeout=120)
            except subprocess.TimeoutExpired:
                _kill_process_tree(proc, new_session)
                proc.communicate()
                return False, "", "Conversie expirata (timeout 2 minute)"

            if proc.returncode != 0:
                err = (err_out or "").strip() or (out or "").strip() or "Eroare necunoscuta"
                return False, "", f"Eroare LibreOffice: {err}"

            stem = Path(input_path).stem
            tmp_pdf = os.path.join(tmp_dir, f"{stem}.pdf")
            if not os.path.isfile(tmp_pdf):
                pdfs = list(Path(tmp_dir).glob("*.pdf"))
                if pdfs:
                    tmp_pdf = str(pdfs[0])
                else:
                    return False, "", "LibreOffice nu a generat fisierul PDF"

            final_pdf = _unique_output_path(output_dir, stem)
            shutil.move(tmp_pdf, final_pdf)
            return True, final_pdf, ""

        except Exception as e:
            if proc is not None and proc.poll() is None:
                _kill_process_tree(proc, new_session)
            return False, "", f"Eroare conversie: {e}"


def _kill_process_tree(proc: "subprocess.Popen", new_session: bool) -> None:
    """Kill *proc* and (on POSIX) its whole process group, so a forked
    soffice.bin child isn't left orphaned after a timeout/error."""
    try:
        if new_session:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _convert_docx_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert DOCX to PDF using python-docx + reportlab (Python-only)."""
    try:
        from docx import Document as DocxDocument
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
        from reportlab.lib import colors
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError as e:
        return False, "", (
            f"Biblioteca necesara lipsa: {e}\n\n"
            "Instalati: pip install python-docx reportlab\n"
            "Sau instalati LibreOffice pentru conversie completa."
        )

    try:
        doc = DocxDocument(input_path)
        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)

        # Setup styles
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(
            name='DocxNormal', parent=styles['Normal'],
            fontSize=11, leading=14, spaceAfter=6,
        ))
        styles.add(ParagraphStyle(
            name='DocxHeading1', parent=styles['Heading1'],
            fontSize=16, leading=20, spaceAfter=12, spaceBefore=12,
        ))
        styles.add(ParagraphStyle(
            name='DocxHeading2', parent=styles['Heading2'],
            fontSize=14, leading=17, spaceAfter=8, spaceBefore=8,
        ))
        styles.add(ParagraphStyle(
            name='DocxHeading3', parent=styles['Heading3'],
            fontSize=12, leading=15, spaceAfter=6, spaceBefore=6,
        ))

        story = []

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                story.append(Spacer(1, 6))
                continue

            # Build text with inline formatting
            parts = []
            for run in para.runs:
                t = run.text
                if not t:
                    continue
                # Escape HTML entities
                t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                if run.bold and run.italic:
                    parts.append(f"<b><i>{t}</i></b>")
                elif run.bold:
                    parts.append(f"<b>{t}</b>")
                elif run.italic:
                    parts.append(f"<i>{t}</i>")
                elif run.underline:
                    parts.append(f"<u>{t}</u>")
                else:
                    parts.append(t)

            formatted = "".join(parts) if parts else text

            # Choose style based on heading level
            style_name = 'DocxNormal'
            pstyle = para.style
            if pstyle and pstyle.name:
                sn = pstyle.name.lower()
                if 'heading 1' in sn or 'heading1' in sn:
                    style_name = 'DocxHeading1'
                elif 'heading 2' in sn or 'heading2' in sn:
                    style_name = 'DocxHeading2'
                elif 'heading 3' in sn or 'heading3' in sn:
                    style_name = 'DocxHeading3'

            # Alignment
            alignment_map = {
                0: TA_LEFT, 1: TA_CENTER, 2: TA_RIGHT, 3: TA_JUSTIFY,
            }
            al = alignment_map.get(
                para.alignment if para.alignment is not None else 0, TA_LEFT
            )

            ps = ParagraphStyle(
                f'para_{len(story)}', parent=styles[style_name], alignment=al,
            )
            story.append(Paragraph(formatted, ps))

        # Build tables
        for table in doc.tables:
            data = []
            for row in table.rows:
                data.append([cell.text for cell in row.cells])
            if data:
                t = Table(data, repeatRows=1)
                t.setStyle(TableStyle([
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                    ('FONTSIZE', (0, 0), (-1, -1), 9),
                    ('TOPPADDING', (0, 0), (-1, -1), 4),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ('BACKGROUND', (0, 0), (-1, 0), colors.Color(0.9, 0.9, 0.95)),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ]))
                story.append(Spacer(1, 8))
                story.append(t)
                story.append(Spacer(1, 8))

        if not story:
            story.append(Paragraph("(Document gol)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=A4,
            leftMargin=25*mm, rightMargin=20*mm,
            topMargin=20*mm, bottomMargin=20*mm,
        )
        pdf_doc.build(story)

        log.info(f"DOCX converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"Eroare conversie DOCX: {e}"


def _convert_xlsx_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert XLSX/XLS to PDF using openpyxl + reportlab (Python-only)."""
    try:
        import openpyxl
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
    except ImportError as e:
        return False, "", (
            f"Biblioteca necesara lipsa: {e}\n\n"
            "Instalati: pip install openpyxl reportlab\n"
            "Sau instalati LibreOffice pentru conversie completa."
        )

    try:
        wb = openpyxl.load_workbook(input_path, data_only=True)
        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)

        styles = getSampleStyleSheet()
        # Dedicated style — don't mutate the shared 'Normal' style in place
        # (other styles derive from it).
        cell_style = ParagraphStyle(
            'XlsxCell', parent=styles['Normal'], fontSize=8, leading=10,
        )

        story = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]

            if len(wb.sheetnames) > 1:
                story.append(Paragraph(
                    f"<b>Sheet: {sheet_name}</b>",
                    styles['Heading3'],
                ))
                story.append(Spacer(1, 6))

            # Read data
            data = []
            for row in ws.iter_rows(values_only=True):
                row_data = []
                for cell in row:
                    if cell is None:
                        row_data.append("")
                    else:
                        text = str(cell)
                        # Truncate very long cells
                        if len(text) > 100:
                            text = text[:97] + "..."
                        row_data.append(text)
                data.append(row_data)

            if not data:
                story.append(Paragraph("(Sheet gol)", styles['Normal']))
                continue

            # Skip completely empty rows at the end
            while data and all(c == "" for c in data[-1]):
                data.pop()

            if not data:
                continue

            # Determine column widths (auto-fit with max)
            max_cols = max(len(row) for row in data)
            # Normalize rows to same length
            for row in data:
                while len(row) < max_cols:
                    row.append("")

            # Calculate column widths based on content
            available_width = 540  # points (landscape A4 - margins)
            col_widths = []
            for col in range(max_cols):
                max_len = max(len(str(data[row][col])) for row in range(len(data)))
                col_widths.append(min(max(max_len * 5.5, 30), 200))

            # Scale to fit
            total = sum(col_widths)
            if total > available_width:
                scale = available_width / total
                col_widths = [w * scale for w in col_widths]

            # Wrap cell text in Paragraphs for word-wrap
            table_data = []
            for row in data:
                table_data.append([
                    Paragraph(str(c).replace("&", "&amp;").replace("<", "&lt;"), cell_style)
                    for c in row
                ])

            t = Table(table_data, colWidths=col_widths, repeatRows=1)
            t.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.5, colors.Color(0.7, 0.7, 0.7)),
                ('FONTSIZE', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 3),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                ('BACKGROUND', (0, 0), (-1, 0), colors.Color(0.85, 0.85, 0.92)),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.Color(0.97, 0.97, 0.97)]),
            ]))
            story.append(t)
            story.append(Spacer(1, 12))

        if not story:
            story.append(Paragraph("(Workbook gol)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=landscape(A4),
            leftMargin=15*mm, rightMargin=15*mm,
            topMargin=15*mm, bottomMargin=15*mm,
        )
        pdf_doc.build(story)

        log.info(f"XLSX converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"Eroare conversie XLSX: {e}"


def _convert_image_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert an image (JPG/PNG/BMP/TIFF/WebP/GIF) to a single-page PDF.

    Strategy:
    1. Try PyMuPDF (fitz) — already a project dependency.
    2. Fallback to Pillow if fitz fails for the format.
    """
    try:
        import fitz  # PyMuPDF — already used everywhere in SignPDF
    except ImportError:
        fitz = None  # type: ignore[assignment]

    stem = Path(input_path).stem
    final_pdf = _unique_output_path(output_dir, stem)

    # ── Strategy 1: PyMuPDF ──────────────────────────────────────────
    if fitz is not None:
        img = None
        doc = None
        try:
            img = fitz.open(input_path)
            # fitz.open on an image gives a document with 1 page whose
            # size equals the image pixel dimensions (interpreted as pts).
            # We want the image to fit on an A4 page with margins.
            a4_w, a4_h = 595.28, 841.89  # A4 in points
            margin = 36  # 0.5 inch
            max_w, max_h = a4_w - 2 * margin, a4_h - 2 * margin

            # Get image dimensions
            if img.page_count > 0:
                pg0 = img[0]
                iw, ih = pg0.rect.width, pg0.rect.height
            else:
                # Fallback: load as pixmap to get dimensions
                pix = fitz.Pixmap(input_path)
                iw, ih = pix.width, pix.height
                pix = None  # free

            # Scale to fit A4 while keeping aspect ratio
            scale = min(max_w / iw, max_h / ih, 1.0)  # don't upscale
            rw, rh = iw * scale, ih * scale

            # Center on A4
            x0 = (a4_w - rw) / 2
            y0 = (a4_h - rh) / 2

            doc = fitz.open()
            page = doc.new_page(width=a4_w, height=a4_h)
            rect = fitz.Rect(x0, y0, x0 + rw, y0 + rh)
            page.insert_image(rect, filename=input_path)
            doc.save(final_pdf)

            log.info(f"Image converted (fitz): {final_pdf}")
            return True, final_pdf, ""
        except Exception as e:
            log.warning(f"fitz image conversion failed: {e}, trying Pillow")
        finally:
            # Close both documents on every path (incl. exceptions/return) so
            # the file handle/document buffer is never leaked.
            for _doc in (doc, img):
                if _doc is not None:
                    try:
                        _doc.close()
                    except Exception:
                        pass

    # ── Strategy 2: Pillow ───────────────────────────────────────────
    try:
        from PIL import Image
    except ImportError:
        return False, "", (
            "Nu se poate converti imaginea.\n\n"
            "Instalati: pip install Pillow\n"
            "sau verificati ca PyMuPDF (fitz) este instalat."
        )

    try:
        im = Image.open(input_path)
        if im.mode in ("RGBA", "LA", "PA"):
            # PDF doesn't support alpha; composite on white
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")

        im.save(final_pdf, "PDF", resolution=150)
        im.close()

        log.info(f"Image converted (Pillow): {final_pdf}")
        return True, final_pdf, ""
    except Exception as e:
        return False, "", f"Eroare conversie imagine: {e}"


def _convert_text_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert plain text/RTF to PDF using reportlab."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError as e:
        return False, "", f"Biblioteca necesara lipsa: {e}"

    try:
        with open(input_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()

        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)
        styles = getSampleStyleSheet()

        story = []
        for line in text.split("\n"):
            line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if line.strip():
                story.append(Paragraph(line, styles['Normal']))
            else:
                story.append(Spacer(1, 8))

        if not story:
            story.append(Paragraph("(Fisier gol)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=A4,
            leftMargin=25*mm, rightMargin=20*mm,
            topMargin=20*mm, bottomMargin=20*mm,
        )
        pdf_doc.build(story)

        log.info(f"Text converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"Eroare conversie text: {e}"


def _unique_output_path(output_dir: str, stem: str) -> str:
    """Generate a unique output PDF path."""
    os.makedirs(output_dir, exist_ok=True)
    final_pdf = os.path.join(output_dir, f"{stem}.pdf")
    if os.path.exists(final_pdf):
        counter = 2
        while os.path.exists(final_pdf):
            final_pdf = os.path.join(output_dir, f"{stem}_{counter}.pdf")
            counter += 1
    return final_pdf


def convert_batch(
    file_paths: List[str],
    output_dir: Optional[str] = None,
    soffice_path: Optional[str] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> List[Tuple[str, bool, str, str]]:
    """
    Convert multiple files to PDF.

    Returns list of (original_path, success, pdf_path, error)
    """
    results = []
    soffice = soffice_path or find_libreoffice()

    for i, path in enumerate(file_paths):
        if progress_callback:
            progress_callback(i + 1, len(file_paths), os.path.basename(path))

        if is_pdf(path):
            results.append((path, True, path, ""))
        elif is_convertible(path):
            ok, pdf_path, err = convert_to_pdf(path, output_dir, soffice)
            results.append((path, ok, pdf_path, err))
        else:
            results.append((path, False, "", f"Format nesuportat: {Path(path).suffix}"))

    return results
