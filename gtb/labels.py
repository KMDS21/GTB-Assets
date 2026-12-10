"""Printable 90 x 50 mm asset labels (QR + Code 128)."""
from __future__ import annotations

import io
import os
from pathlib import Path

import qrcode
from barcode import Code128
from barcode.writer import ImageWriter
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.utils import simpleSplit

LABEL_SIZE = (90 * mm, 50 * mm)
NAVY = HexColor("#12293f")
BLUE = HexColor("#1f6fa8")
MUTED = HexColor("#5b6b7f")
LINE = HexColor("#c9d5e1")

_FONT = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_fonts_loaded = False


def _register_fonts() -> None:
    """Use a Unicode-capable TTF when available, otherwise built-in Helvetica."""
    global _FONT, _FONT_BOLD, _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True

    candidates = []
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates.append((windir / "Fonts" / "arial.ttf", windir / "Fonts" / "arialbd.ttf"))
    candidates.append(
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        )
    )
    for regular, bold in candidates:
        if regular.exists() and bold.exists():
            try:
                pdfmetrics.registerFont(TTFont("GTBSans", str(regular)))
                pdfmetrics.registerFont(TTFont("GTBSans-Bold", str(bold)))
                _FONT = "GTBSans"
                _FONT_BOLD = "GTBSans-Bold"
                return
            except Exception:
                continue


def _fit_size(text: str, font: str, max_width: float, start: float, minimum: float = 7.0) -> float:
    size = start
    while size > minimum and pdfmetrics.stringWidth(text, font, size) > max_width:
        size -= 0.5
    return size


def _qr_image(tag: str) -> io.BytesIO:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=1,
    )
    qr.add_data(tag)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#12293f", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer


def register_fonts() -> tuple[str, str]:
    """Return the (regular, bold) font names used by printable documents."""
    _register_fonts()
    return _FONT, _FONT_BOLD


def qr_image(tag: str) -> io.BytesIO:
    """PNG QR code for a tag, ready for reportlab Image()."""
    return _qr_image(tag)


def _barcode_image(tag: str) -> io.BytesIO | None:
    try:
        buffer = io.BytesIO()
        Code128(tag, writer=ImageWriter()).write(
            buffer,
            options={
                "write_text": False,
                "module_height": 6.0,
                "quiet_zone": 1.0,
                "dpi": 300,
            },
        )
        buffer.seek(0)
        return buffer
    except Exception:
        return None


def _draw_label(c: canvas.Canvas, asset) -> None:
    width, height = LABEL_SIZE
    c.setFillColor(NAVY)
    c.rect(0, height - 3 * mm, width, 3 * mm, fill=1, stroke=0)

    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.roundRect(1.6 * mm, 1.6 * mm, width - 3.2 * mm, height - 3.2 * mm, 2 * mm)

    c.setFillColor(NAVY)
    c.setFont(_FONT_BOLD, 8.5)
    c.drawString(4 * mm, height - 7.2 * mm, "GTB STEEL")
    c.setFillColor(MUTED)
    c.setFont(_FONT, 4.6)
    c.drawRightString(width - 4 * mm, height - 7.1 * mm, "ASSET TRACKING LABEL")

    tag = str(asset["asset_tag"])
    size = _fit_size(tag, _FONT_BOLD, width - 9 * mm, 15.5)
    c.setFillColor(NAVY)
    c.setFont(_FONT_BOLD, size)
    c.drawCentredString(width / 2, height - 14.6 * mm, tag)

    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    c.line(4 * mm, height - 16.4 * mm, width - 4 * mm, height - 16.4 * mm)

    c.setFillColor(BLUE)
    c.setFont(_FONT_BOLD, 6.3)
    c.drawString(4 * mm, height - 20.2 * mm, str(asset["category"]).upper())
    c.setFillColor(MUTED)
    c.setFont(_FONT, 5.8)
    c.drawString(4 * mm, height - 23.4 * mm, str(asset["tag_location"]))
    location = str(asset["current_location"])
    c.drawRightString(width - 4 * mm, height - 23.4 * mm, location[:42])

    description = str(asset["description"] or "").strip()
    max_width = width - 8 * mm
    lines = simpleSplit(description, _FONT, 6.4, max_width)
    if not lines:
        lines = [""]
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1].rstrip(" ,.;") + "…"
    c.setFillColor(HexColor("#1c2b3a"))
    c.setFont(_FONT, 6.4)
    for index, line in enumerate(lines):
        c.drawString(4 * mm, height - (28.0 + index * 3.4) * mm, line)

    identity = []
    if asset["brand"] or asset["model"]:
        identity.append(" ".join(part for part in (asset["brand"], asset["model"]) if part))
    if asset["serial_number"]:
        identity.append(f"S/N {asset['serial_number']}")
    if asset["assigned_to"]:
        identity.append(f"Assigned: {asset['assigned_to']}")
    c.setFillColor(MUTED)
    c.setFont(_FONT, 5.2)
    c.drawString(4 * mm, height - 36.2 * mm, "  ·  ".join(identity)[:78])

    qr_buffer = _qr_image(tag)
    c.drawImage(
        ImageReader(qr_buffer),
        width - 20.5 * mm,
        3.6 * mm,
        width=14.5 * mm,
        height=14.5 * mm,
        preserveAspectRatio=True,
        mask="auto",
    )

    barcode_buffer = _barcode_image(tag)
    if barcode_buffer is not None:
        c.drawImage(
            ImageReader(barcode_buffer),
            4 * mm,
            3.8 * mm,
            width=50 * mm,
            height=8.2 * mm,
            preserveAspectRatio=True,
            anchor="sw",
            mask="auto",
        )


def build_labels_pdf(rows) -> io.BytesIO:
    _register_fonts()
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=LABEL_SIZE, pageCompression=1)
    c.setTitle("GTB Steel asset labels")
    for asset in rows:
        _draw_label(c, asset)
        c.showPage()
    c.save()
    buffer.seek(0)
    return buffer
