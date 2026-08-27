"""Renders the PDF export of a signed report.

Deliberately pure and synchronous: given the same inputs it always
produces the same bytes, with no I/O of its own. The caller (repository.py)
is responsible for holding the report row locked while this runs, so the
content it renders can't drift from what actually gets persisted — see
that module's docstring on `SELECT ... FOR UPDATE`.

What's immutable here is the *clinical content* (`content`, frozen the
moment the report is signed — see repository.edit_report) and the identity
of who signed it and when. The compiled document itself is regenerated
each time a note is added, so it always shows the complete, current notes
log — see repository._regenerate_pdf for where that happens.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

# fontTools (fpdf2's TTF subsetting dependency) logs every subsetting step
# at INFO level — harmless, but on a real report it's dozens of lines of
# glyph-table noise per PDF that bury the app's own (PHI-safe) log lines.
logging.getLogger("fontTools").setLevel(logging.WARNING)

# Vendored rather than relying on a system font: clinical text is
# clinician-authored free text — accented names, curly quotes pasted from
# elsewhere, an em dash — and fpdf2's built-in core fonts only cover
# latin-1. Without a real Unicode font, any of that throws
# FPDFUnicodeEncodingException and turns a signoff or a note into a 500.
# DejaVu Sans is redistributable (Bitstream Vera + public-domain
# additions) and covers the ranges this app is realistically going to see.
_FONTS_DIR = Path(__file__).parent / "fonts"
_REGULAR_FONT = _FONTS_DIR / "DejaVuSans.ttf"
_BOLD_FONT = _FONTS_DIR / "DejaVuSans-Bold.ttf"


@dataclass(frozen=True)
class PdfNote:
    author_name: str
    text: str
    created_at: datetime
    pre_signoff: bool


def _new_pdf() -> FPDF:
    pdf = FPDF(format="Letter")
    pdf.add_font("DejaVu", "", str(_REGULAR_FONT))
    pdf.add_font("DejaVu", "B", str(_BOLD_FONT))
    # These are short, text-only documents — compression saves negligible
    # bytes but makes the output opaque to any tooling (or test) that wants
    # to inspect it, so it's left off.
    pdf.set_compression(False)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    return pdf


def generate_report_pdf(
    *,
    patient_name: str,
    patient_id: str,
    session_id: str,
    clinician_name: str,
    content: str,
    signed_at: datetime,
    notes: list[PdfNote] | None = None,
) -> bytes:
    pdf = _new_pdf()

    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 10, "Clinical Report", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("DejaVu", "", 10)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 6, f"Patient: {patient_name}  (id: {patient_id})", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Session: {session_id}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(
        0,
        6,
        f"Signed by {clinician_name} on {signed_at.strftime('%Y-%m-%d %H:%M UTC')}",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_draw_color(200, 200, 200)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(6)

    pdf.set_text_color(20, 20, 20)
    pdf.set_font("DejaVu", "", 11)
    pdf.multi_cell(0, 6, content, new_x="LMARGIN", new_y="NEXT")

    if notes:
        pdf.ln(6)
        pdf.set_draw_color(200, 200, 200)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(6)

        pdf.set_text_color(20, 20, 20)
        pdf.set_font("DejaVu", "B", 13)
        pdf.cell(0, 8, "Notes", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        for note in notes:
            timing = "before sign-off" if note.pre_signoff else "after sign-off"
            pdf.set_font("DejaVu", "B", 10)
            pdf.set_text_color(60, 60, 60)
            pdf.multi_cell(
                0,
                5,
                f"{note.author_name} — {note.created_at.strftime('%Y-%m-%d %H:%M UTC')} "
                f"(added {timing})",
                new_x="LMARGIN",
                new_y="NEXT",
            )
            pdf.set_font("DejaVu", "", 10)
            pdf.set_text_color(20, 20, 20)
            pdf.multi_cell(0, 5, note.text, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)

    return bytes(pdf.output())
