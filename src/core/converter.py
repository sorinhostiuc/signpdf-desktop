"""
SignPDF -- Document Converter
Convert DOCX/DOC/ODT/images to PDF for signing.
Uses LibreOffice (soffice) in headless mode for documents,
PyMuPDF (fitz) or Pillow for images.
"""
from __future__ import annotations

import hashlib
import io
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
SIMPLIFIED_CONVERSION_NOTE: str = (
    "Converted without LibreOffice: pictures, headers, footers and the exact "
    "layout are not kept. Check the PDF before signing it."
)


def get_conversion_temp_dir() -> str:
    """Return the shared temporary directory used for converted PDFs."""
    return os.path.join(tempfile.gettempdir(), CONVERSION_TEMP_SUBDIR)


def conversion_dir_for(source_path: str) -> str:
    """Temporary folder for one source file.

    Files with the same name from different folders must not share a PDF name.
    """
    key = os.path.normcase(os.path.abspath(source_path))
    digest = hashlib.sha256(key.encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return os.path.join(get_conversion_temp_dir(), digest)


def find_supported_files(folder: str) -> List[str]:
    """Every PDF or convertible file under *folder*, in a stable order.

    Hidden files and Office lock files ("~$name.docx") are left out.
    """
    found = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            if name.startswith((".", "~$")):
                continue
            if is_pdf(name) or is_convertible(name):
                found.append(os.path.join(root, name))
    return found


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
        Tuple of (success, pdf_path, message). After a success the message is
        empty, or says what the simplified conversion leaves out.
    """
    input_path = os.path.abspath(input_path)
    if not os.path.isfile(input_path):
        return False, "", f"File not found: {input_path}"

    ext = Path(input_path).suffix.lower()
    if ext == PDF_EXTENSION:
        return True, input_path, ""

    if ext not in CONVERTIBLE_EXTENSIONS:
        return False, "", f"Unsupported format: {ext}"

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
    if ext == ".docx":
        ok, pdf_path, err = _convert_docx_python(input_path, output_dir)
    elif ext == ".xlsx":
        ok, pdf_path, err = _convert_xlsx_python(input_path, output_dir)
    elif ext == ".txt":
        return _convert_text_python(input_path, output_dir)
    elif soffice:
        return False, "", f"LibreOffice could not convert this {ext} file."
    else:
        return False, "", (
            f"{ext} files need LibreOffice (free): "
            "https://www.libreoffice.org/download"
        )
    if ok:
        return True, pdf_path, SIMPLIFIED_CONVERSION_NOTE
    return False, "", err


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
                try:
                    proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
                return False, "", "The conversion did not finish in 2 minutes."

            if proc.returncode != 0:
                err = (err_out or "").strip() or (out or "").strip() or "unknown error"
                return False, "", f"LibreOffice error: {err}"

            stem = Path(input_path).stem
            tmp_pdf = os.path.join(tmp_dir, f"{stem}.pdf")
            if not os.path.isfile(tmp_pdf):
                pdfs = list(Path(tmp_dir).glob("*.pdf"))
                if pdfs:
                    tmp_pdf = str(pdfs[0])
                else:
                    return False, "", "LibreOffice did not produce a PDF."

            final_pdf = _unique_output_path(output_dir, stem)
            shutil.move(tmp_pdf, final_pdf)
            return True, final_pdf, ""

        except Exception as e:
            if proc is not None and proc.poll() is None:
                _kill_process_tree(proc, new_session)
            return False, "", f"Conversion error: {e}"


def _kill_process_tree(proc: "subprocess.Popen", new_session: bool) -> None:
    """Kill *proc* and (on POSIX) its whole process group, so a forked
    soffice.bin child isn't left orphaned after a timeout/error."""
    try:
        if new_session:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        elif os.name == "nt":
            # soffice.exe only starts soffice.bin, which would stay behind.
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _register_pdf_fonts() -> Tuple[str, str]:
    """Register a system font with full Romanian letters; (normal, bold) names.

    The built-in PDF fonts have no comma-below s and t, so those letters would
    be missing from the document that gets signed.
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from .stamp.renderer import _find_system_fonts

    if "SignPDF" in pdfmetrics.getRegisteredFontNames():
        return "SignPDF", "SignPDF-Bold"
    fonts = _find_system_fonts()
    normal = fonts.get("normal", "")
    if not normal.lower().endswith(".ttf"):
        raise RuntimeError("no suitable system font was found; install LibreOffice")

    def pick(key: str) -> str:
        path = fonts.get(key, "")
        return path if path.lower().endswith(".ttf") and os.path.isfile(path) else normal

    pdfmetrics.registerFont(TTFont("SignPDF", normal))
    pdfmetrics.registerFont(TTFont("SignPDF-Bold", pick("bold")))
    pdfmetrics.registerFont(TTFont("SignPDF-Italic", pick("italic")))
    pdfmetrics.registerFont(TTFont("SignPDF-BoldItalic", pick("bolditalic")))
    pdfmetrics.registerFontFamily(
        "SignPDF", normal="SignPDF", bold="SignPDF-Bold",
        italic="SignPDF-Italic", boldItalic="SignPDF-BoldItalic",
    )
    return "SignPDF", "SignPDF-Bold"


def _pdf_styles():
    """ReportLab sample styles that use the registered font."""
    from reportlab.lib.styles import getSampleStyleSheet
    normal, bold = _register_pdf_fonts()
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        if hasattr(style, "fontName"):
            style.fontName = bold if "Bold" in style.fontName else normal
    return styles


def _convert_docx_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert DOCX to PDF using python-docx + reportlab (Python-only)."""
    try:
        from docx import Document as DocxDocument
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
        from reportlab.lib import colors
    except ImportError as e:
        return False, "", (
            f"A required library is missing: {e}"
        )

    try:
        doc = DocxDocument(input_path)
        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)

        # Setup styles
        styles = _pdf_styles()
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

        from docx.table import Table as DocxTable
        from docx.text.paragraph import Paragraph as DocxParagraph

        cell_style = ParagraphStyle(
            'DocxCell', parent=styles['DocxNormal'], fontSize=9, leading=11, spaceAfter=0,
        )

        def _escape(value: str) -> str:
            return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        # Paragraphs and tables in the order they have in the document.
        for child in doc.element.body.iterchildren():
            kind = child.tag.rsplit('}', 1)[-1]
            if kind == 'tbl':
                data = [
                    [Paragraph(_escape(cell.text).replace("\n", "<br/>"), cell_style)
                     for cell in row.cells]
                    for row in DocxTable(child, doc).rows
                ]
                width = max((len(row) for row in data), default=0)
                if width:
                    for row in data:
                        row.extend([""] * (width - len(row)))
                    t = Table(data, repeatRows=1, colWidths=[165 * mm / width] * width)
                    t.setStyle(TableStyle([
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                        ('TOPPADDING', (0, 0), (-1, -1), 4),
                        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ]))
                    story.extend([Spacer(1, 8), t, Spacer(1, 8)])
                continue
            if kind != 'p':
                continue
            para = DocxParagraph(child, doc)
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

            formatted = "".join(parts) if parts else _escape(text)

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

        if not story:
            story.append(Paragraph("(empty document)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=A4,
            leftMargin=25*mm, rightMargin=20*mm,
            topMargin=20*mm, bottomMargin=20*mm,
        )
        pdf_doc.build(story)

        log.info(f"DOCX converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"DOCX conversion error: {e}"


def _convert_xlsx_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert XLSX/XLS to PDF using openpyxl + reportlab (Python-only)."""
    try:
        import openpyxl
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib import colors
    except ImportError as e:
        return False, "", (
            f"A required library is missing: {e}"
        )

    try:
        wb = openpyxl.load_workbook(input_path, data_only=True)
        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)

        styles = _pdf_styles()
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
                        row_data.append(text)
                data.append(row_data)

            if not data:
                story.append(Paragraph("(empty sheet)", styles['Normal']))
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
                ('FONTNAME', (0, 0), (-1, 0), 'SignPDF-Bold'),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.Color(0.97, 0.97, 0.97)]),
            ]))
            story.append(t)
            story.append(Spacer(1, 12))

        if not story:
            story.append(Paragraph("(empty workbook)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=landscape(A4),
            leftMargin=15*mm, rightMargin=15*mm,
            topMargin=15*mm, bottomMargin=15*mm,
        )
        pdf_doc.build(story)

        log.info(f"XLSX converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"XLSX conversion error: {e}"


def _image_pages(input_path: str) -> Optional[List[bytes]]:
    """PNG data for every page of the image, or None to embed the file as it is.

    Scanned TIFF files can have many pages, and phone photos carry a rotation
    flag that only Pillow applies.
    """
    from PIL import Image, ImageOps, ImageSequence

    with Image.open(input_path) as im:
        multi = im.format == "TIFF" and getattr(im, "n_frames", 1) > 1
        rotated = im.getexif().get(0x0112, 1) not in (0, 1)
        if im.format in ("JPEG", "PNG", "BMP", "GIF", "TIFF") and not multi and not rotated:
            return None
        pages = []
        for frame in (ImageSequence.Iterator(im) if multi else [im]):
            page = ImageOps.exif_transpose(frame) or frame
            if page.mode not in ("1", "L", "RGB", "RGBA"):
                page = page.convert("RGBA" if "A" in page.mode else "RGB")
            buffer = io.BytesIO()
            page.save(buffer, "PNG")
            pages.append(buffer.getvalue())
        return pages


def _convert_image_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert an image to a PDF with A4 pages, one for each image page."""
    import fitz  # PyMuPDF

    final_pdf = _unique_output_path(output_dir, Path(input_path).stem)
    a4_w, a4_h = 595.28, 841.89  # points
    margin = 36  # 0.5 inch
    try:
        sources = _image_pages(input_path) or [Path(input_path).read_bytes()]
        with fitz.open() as doc:
            for data in sources:
                pix = fitz.Pixmap(data)
                iw, ih = pix.width, pix.height
                pix = None
                # Fit the page, never enlarge.
                scale = min((a4_w - 2 * margin) / iw, (a4_h - 2 * margin) / ih, 1.0)
                rw, rh = iw * scale, ih * scale
                x0, y0 = (a4_w - rw) / 2, (a4_h - rh) / 2
                page = doc.new_page(width=a4_w, height=a4_h)
                page.insert_image(fitz.Rect(x0, y0, x0 + rw, y0 + rh), stream=data)
            doc.save(final_pdf, garbage=3, deflate=True)
        log.info(f"Image converted: {final_pdf}")
        return True, final_pdf, ""
    except Exception as e:
        return False, "", f"Image conversion error: {e}"


def _convert_text_python(input_path: str, output_dir: str) -> Tuple[bool, str, str]:
    """Convert plain text/RTF to PDF using reportlab."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    except ImportError as e:
        return False, "", f"A required library is missing: {e}"

    try:
        raw = Path(input_path).read_bytes()
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            text = raw.decode("utf-16")
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                # Older Windows text files in Central European encoding.
                text = raw.decode("cp1250", errors="replace")

        stem = Path(input_path).stem
        final_pdf = _unique_output_path(output_dir, stem)
        styles = _pdf_styles()

        story = []
        for line in text.split("\n"):
            line = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if line.strip():
                story.append(Paragraph(line, styles['Normal']))
            else:
                story.append(Spacer(1, 8))

        if not story:
            story.append(Paragraph("(empty file)", styles['Normal']))

        pdf_doc = SimpleDocTemplate(
            final_pdf, pagesize=A4,
            leftMargin=25*mm, rightMargin=20*mm,
            topMargin=20*mm, bottomMargin=20*mm,
        )
        pdf_doc.build(story)

        log.info(f"Text converted (Python): {final_pdf}")
        return True, final_pdf, ""

    except Exception as e:
        return False, "", f"Text conversion error: {e}"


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
            results.append((path, False, "", f"Unsupported format: {Path(path).suffix}"))

    return results
