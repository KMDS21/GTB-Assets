"""PDF documents: filtered asset register and single-asset record sheets."""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .config import WARRANTY_WINDOW_DAYS
from .labels import qr_image, register_fonts
from .utils import days_until, format_date, format_datetime

NAVY = colors.HexColor("#12293f")
BLUE = colors.HexColor("#1f6fa8")
MUTED = colors.HexColor("#5b6b7f")
INK = colors.HexColor("#18181b")
LINE = colors.HexColor("#d6dee7")
STRIPE = colors.HexColor("#f6f8fa")
LABEL_BG = colors.HexColor("#f4f6f8")

REGISTER_COLUMNS = [
    ("Asset tag", 32 * mm, "asset_tag"),
    ("Description", 82 * mm, "description"),
    ("Category", 28 * mm, "category"),
    ("Location", 40 * mm, "current_location"),
    ("Assigned to", 30 * mm, "assigned_to"),
    ("Warranty", 30 * mm, "warranty_expiry"),
    ("Status", 27 * mm, "status"),
]


def _styles() -> dict[str, ParagraphStyle]:
    regular, bold = register_fonts()
    return {
        "regular": regular,
        "bold": bold,
        "h1": ParagraphStyle(
            "h1", fontName=bold, fontSize=16, leading=19, textColor=NAVY, spaceAfter=1 * mm
        ),
        "h2": ParagraphStyle(
            "h2", fontName=bold, fontSize=10, leading=13, textColor=NAVY, spaceBefore=3 * mm, spaceAfter=1.5 * mm
        ),
        "eyebrow": ParagraphStyle(
            "eyebrow", fontName=bold, fontSize=7, leading=9, textColor=BLUE, spaceAfter=1 * mm
        ),
        "tag": ParagraphStyle(
            "tag", fontName=bold, fontSize=13, leading=16, textColor=INK
        ),
        "body": ParagraphStyle(
            "body", fontName=regular, fontSize=8.5, leading=11.5, textColor=INK
        ),
        "small": ParagraphStyle(
            "small", fontName=regular, fontSize=7.5, leading=10, textColor=MUTED
        ),
        "cell": ParagraphStyle(
            "cell", fontName=regular, fontSize=7.4, leading=9.2, textColor=INK
        ),
        "cell_tag": ParagraphStyle(
            "cell_tag", fontName=bold, fontSize=7.4, leading=9.2, textColor=NAVY
        ),
        "head": ParagraphStyle(
            "head", fontName=bold, fontSize=7.2, leading=9, textColor=colors.white
        ),
        "label": ParagraphStyle(
            "label", fontName=regular, fontSize=7.3, leading=9.2, textColor=MUTED
        ),
        "value": ParagraphStyle(
            "value", fontName=regular, fontSize=8.2, leading=10.4, textColor=INK
        ),
    }


def _p(value, style: ParagraphStyle) -> Paragraph:
    text = escape(str(value if value not in (None, "") else "—"))
    return Paragraph(text.replace("\n", "<br/>"), style)


def _filter_summary(filters: dict[str, str]) -> str:
    parts = []
    if filters.get("q"):
        parts.append(f'search "{filters["q"]}"')
    if filters.get("location"):
        parts.append(filters["location"])
    if filters.get("category"):
        parts.append(filters["category"])
    if filters.get("status"):
        parts.append(filters["status"])
    if filters.get("warranty") == "expiring":
        parts.append(f"warranty within {WARRANTY_WINDOW_DAYS} days")
    elif filters.get("warranty") == "expired":
        parts.append("warranty expired")
    return ", ".join(parts) if parts else "All assets"


def _warranty_label(value) -> str:
    if not value:
        return "—"
    label = format_date(value)
    remaining = days_until(value)
    if remaining is None:
        return label
    if remaining < 0:
        return f"{label} (expired)"
    if remaining <= WARRANTY_WINDOW_DAYS:
        return f"{label} ({remaining}d left)"
    return label


def _decorator(title: str, regular: str, bold: str):
    def draw(canvas, doc) -> None:
        width, height = doc.pagesize
        left = doc.leftMargin
        right = width - doc.rightMargin
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.setFont(bold, 8)
        canvas.drawString(left, height - 10 * mm, "GTB STEEL")
        canvas.setFillColor(MUTED)
        canvas.setFont(regular, 8)
        canvas.drawRightString(right, height - 10 * mm, title)
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(left, height - 12 * mm, right, height - 12 * mm)
        canvas.setFillColor(MUTED)
        canvas.setFont(regular, 7)
        canvas.drawString(left, 7 * mm, "GTB Steel Asset Management · Internal use only")
        canvas.drawRightString(right, 7 * mm, f"Page {doc.page}")
        canvas.restoreState()

    return draw


def _table_style(header_rows: int = 1) -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, header_rows - 1), BLUE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, LINE),
            ("ROWBACKGROUNDS", (0, header_rows), (-1, -1), [colors.white, STRIPE]),
            ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ]
    )


def build_register_pdf(rows, filters: dict[str, str], total: int) -> io.BytesIO:
    """A4-landscape register of the currently filtered asset list."""
    styles = _styles()
    regular, bold = styles["regular"], styles["bold"]
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=11 * mm,
        rightMargin=11 * mm,
        topMargin=18 * mm,
        bottomMargin=15 * mm,
        title="GTB Steel Asset Register",
        author="GTB Steel",
        subject="Filtered asset register",
    )

    generated = format_datetime(datetime.now().isoformat(timespec="seconds"))
    story = [
        Paragraph("Asset Register", styles["h1"]),
        Paragraph(
            f"Generated {generated} · {total} asset{'' if total == 1 else 's'} · "
            f"{_filter_summary(filters)}",
            styles["small"],
        ),
        Spacer(1, 4 * mm),
    ]

    if rows:
        header = [Paragraph(label, styles["head"]) for label, _width, _key in REGISTER_COLUMNS]
        data = [header]
        for row in rows:
            data.append(
                [
                    _p(row["asset_tag"], styles["cell_tag"]),
                    _p(row["description"], styles["cell"]),
                    _p(row["category"], styles["cell"]),
                    _p(row["current_location"], styles["cell"]),
                    _p(row["assigned_to"], styles["cell"]),
                    _p(_warranty_label(row["warranty_expiry"]), styles["cell"]),
                    _p(row["status"], styles["cell"]),
                ]
            )
        table = Table(
            data,
            colWidths=[width for _label, width, _key in REGISTER_COLUMNS],
            repeatRows=1,
        )
        table.setStyle(_table_style())
        story.append(table)
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("End of register.", styles["small"]))
    else:
        story.append(Paragraph("No assets matched the current filters.", styles["body"]))

    draw = _decorator("Asset Register", regular, bold)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    buffer.seek(0)
    return buffer


def build_asset_sheet(asset, transfers) -> io.BytesIO:
    """A4-portrait record sheet for one asset, including its QR code."""
    styles = _styles()
    regular, bold = styles["regular"], styles["bold"]
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=f"{asset['asset_tag']} asset record",
        author="GTB Steel",
        subject="Asset record sheet",
    )

    keepalive = []
    qr_buffer = qr_image(asset["asset_tag"])
    keepalive.append(qr_buffer)
    qr = Image(qr_buffer, width=30 * mm, height=30 * mm)

    title_block = [
        Paragraph("ASSET RECORD", styles["eyebrow"]),
        Paragraph(escape(str(asset["asset_tag"])), styles["tag"]),
        Spacer(1, 1 * mm),
        Paragraph(escape(str(asset["description"])), styles["h1"]),
        Paragraph(
            f"{escape(str(asset['category']))} · {escape(str(asset['current_location']))} · "
            f"{escape(str(asset['status']))}",
            styles["small"],
        ),
    ]
    head = Table([[title_block, qr]], colWidths=[146 * mm, 32 * mm])
    head.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
            ]
        )
    )

    fields = [
        ("Asset tag", asset["asset_tag"]),
        ("Status", asset["status"]),
        ("Category", asset["category"]),
        ("Tag location", asset["tag_location"]),
        ("Current location", asset["current_location"]),
        ("Department", asset["department"] or "—"),
        ("Assigned to", asset["assigned_to"] or "—"),
        ("Brand", asset["brand"] or "—"),
        ("Model", asset["model"] or "—"),
        ("Serial number", asset["serial_number"] or "—"),
        ("Purchase date", format_date(asset["purchase_date"]) or "—"),
        ("Warranty expiry", _warranty_label(asset["warranty_expiry"]) or "—"),
        ("Registered", format_datetime(asset["created_at"]) or "—"),
        ("Last updated", format_datetime(asset["updated_at"]) or "—"),
    ]

    rows = []
    for index in range(0, len(fields), 2):
        pair = fields[index:index + 2]
        row = []
        for label, value in pair:
            row.append(_p(label, styles["label"]))
            row.append(_p(value, styles["value"]))
        if len(pair) == 1:
            row.extend(["", ""])
        rows.append(row)

    details = Table(rows, colWidths=[26 * mm, 63 * mm, 26 * mm, 63 * mm])
    style = _table_style(header_rows=0)
    style.add("BACKGROUND", (0, 0), (0, -1), LABEL_BG)
    style.add("BACKGROUND", (2, 0), (2, -1), LABEL_BG)
    details.setStyle(style)

    story = [head, Spacer(1, 3 * mm), Paragraph("Asset details", styles["h2"]), details]

    if asset["notes"]:
        story.append(
            KeepTogether(
                [
                    Paragraph("Notes", styles["h2"]),
                    Paragraph(escape(str(asset["notes"])).replace("\n", "<br/>"), styles["body"]),
                ]
            )
        )

    story.append(Paragraph("Transfer history", styles["h2"]))
    if transfers:
        transfer_rows = [
            [
                Paragraph("Date", styles["head"]),
                Paragraph("From", styles["head"]),
                Paragraph("To", styles["head"]),
                Paragraph("Remarks", styles["head"]),
            ]
        ]
        for transfer in transfers:
            transfer_rows.append(
                [
                    _p(format_datetime(transfer["transfer_date"]), styles["cell"]),
                    _p(transfer["from_location"], styles["cell"]),
                    _p(transfer["to_location"], styles["cell"]),
                    _p(transfer["remarks"], styles["cell"]),
                ]
            )
        history = Table(transfer_rows, colWidths=[30 * mm, 38 * mm, 38 * mm, 72 * mm], repeatRows=1)
        history.setStyle(_table_style())
        story.append(history)
    else:
        story.append(Paragraph("No transfers recorded for this asset.", styles["small"]))

    draw = _decorator(f"{asset['asset_tag']} · Asset record", regular, bold)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    buffer.seek(0)
    return buffer
