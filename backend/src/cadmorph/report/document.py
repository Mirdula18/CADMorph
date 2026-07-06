"""Printable structured change report (T034 extension, contracts/api.md).

Page sequence — populated exclusively from ChangeReport + RegistrationResult
data; no fabricated metrics (Constitution II):
  1. Cover: title, metrics dashboard, templated executive summary (no LLM)
  2. Revision A (baseline) full-sheet image
  3. Revision B (revised) full-sheet image
  4. Color-coded overlay image + legend (report/markup.py COLORS)
  5+ Structured summary table (auto-paginated, repeated header row),
     CH-id -> delta_id map, and the grounded summary lines grouped by
     change type (the api.md report.pdf contract keeps them)

Deterministic by construction (FR-013): ReportLab invariant mode (fixed
creation date and document ID), no wall clock anywhere in the output,
sheet images rendered by PyMuPDF from the source PDFs. Confidence appears
ONLY on semantic labels (GAT) and learned-tier match similarities — the
two genuinely inference-derived values in the pipeline (Constitution IV).

Severity rule (thresholds in cadmorph.config.SEVERITY):
    affected_area_pct >= 15 OR total_changes >= 50 -> High
    affected_area_pct >= 5  OR total_changes >= 10 -> Medium
    otherwise                                      -> Low
"""

from __future__ import annotations

import math
import re
from collections import Counter
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from cadmorph.deltas.models import ChangeReport, EntityDelta, EntityState
from cadmorph.models import RegistrationResult
from cadmorph.report.markup import COLORS
from cadmorph.report.overlay_render import render_overlay_png
from cadmorph.report.render import render_sheet
from cadmorph.report.severity import affected_area_pct, location_bin, severity

PAGE_SIZE = landscape(A4)
MARGIN = 36.0
HEADER_TITLE = "CADMorph Change Detection Report"
FOOTER_LEFT = "Confidential — automated vector-based analysis"
_GROUPS = ("added", "removed", "modified")
_VALUE_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z%]+)\s*$")


class NumberedCanvas(pdfcanvas.Canvas):
    """Two-pass canvas: buffers page states, then stamps header/footer with
    the true total page count ("Page X of Y") on every page but the cover."""

    _header_right = ""  # set per-document via _canvas_for()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_header_footer(total)
            super().showPage()
        super().save()

    def _draw_header_footer(self, total: int) -> None:
        if self._pageNumber == 1:
            return  # the cover page carries the title itself
        width, height = self._pagesize
        self.setFont("Helvetica", 7)
        self.setFillColor(colors.grey)
        self.drawString(MARGIN, height - 20, HEADER_TITLE)
        self.drawRightString(width - MARGIN, height - 20, self._header_right)
        self.drawString(MARGIN, 14, FOOTER_LEFT)
        self.drawRightString(width - MARGIN, 14, f"Page {self._pageNumber} of {total}")


def _canvas_for(header_right: str) -> type[NumberedCanvas]:
    return type("_DocCanvas", (NumberedCanvas,), {"_header_right": header_right})


# ---- grounded cell derivations (arithmetic on stored exact values only) ----


def _state_value(state: EntityState | None) -> str:
    if state is None:
        return "—"
    value = state.dimension_value if state.dimension_value is not None else state.text_payload
    return value if value is not None else "—"


def _entity_cell(delta: EntityDelta) -> str:
    state = delta.after if delta.after is not None else delta.before
    assert state is not None  # EntityDelta validator guarantees one side
    if state.semantic_label is not None:
        confidence = state.semantic_label.confidence or 0.0
        # the ONE place a per-entity confidence is shown: the GAT label is
        # genuinely inference-derived (provenance enforced by LabeledValue)
        return f"{state.semantic_label.value} ({confidence * 100:.0f}%)"
    return state.kind


def _change_type_cell(delta: EntityDelta) -> str:
    label = delta.change_type.capitalize()
    if delta.change_type == "modified" and delta.modification_kinds:
        label += f" ({', '.join(delta.modification_kinds)})"
    return label


def _delta_cell(delta: EntityDelta) -> str:
    """Dimension difference when both values parse with the same unit; else
    the moved displacement (before/after bbox-center distance — stored exact
    positions); else an em dash. Never an estimated or inferred quantity."""
    if delta.before is not None and delta.after is not None:
        old = _VALUE_RE.match(delta.before.dimension_value or "")
        new = _VALUE_RE.match(delta.after.dimension_value or "")
        if old and new and old.group(2) == new.group(2):
            diff = float(new.group(1)) - float(old.group(1))
            return f"{diff:+g} {new.group(2)}"
        if (
            "moved" in delta.modification_kinds
            and delta.before.position is not None
            and delta.after.position is not None
        ):
            (ax, ay), (bx, by) = delta.before.position, delta.after.position
            return f"{math.hypot(bx - ax, by - ay):.1f} pt"
    return "—"


def _confidence_cell(delta: EntityDelta) -> str:
    """Populated ONLY for learned-tier matches (Siamese similarity, an
    inference-derived LabeledValue). Exact/attribute tiers are deterministic
    and added/removed rows have no match — all of those show an em dash."""
    match = delta.match
    if match is not None and match.tier == "learned" and match.similarity is not None:
        return f"{float(match.similarity.value) * 100:.0f}%"
    return "—"


def summary_table_rows(report: ChangeReport) -> list[list[str]]:
    """Display rows for the structured summary table, in report order.

    Pure derivation from ChangeReport — separately unit-testable so the
    confidence-placement rules can be asserted negatively (confidence must
    be ABSENT everywhere it is not explicitly allowed), not just positively.
    Columns: ID, Change Type, Entity, Location, Old Value, New Value,
    Delta, Confidence.
    """
    new_rev = report.revisions["new"]
    rows: list[list[str]] = []
    for i, delta in enumerate(report.deltas):
        rows.append(
            [
                f"CH-{i + 1:03d}",
                _change_type_cell(delta),
                _entity_cell(delta),
                location_bin(delta.anchor_bbox, new_rev.sheet_width, new_rev.sheet_height),
                _state_value(delta.before),
                _state_value(delta.after),
                _delta_cell(delta),
                _confidence_cell(delta),
            ]
        )
    return rows


def _sheet_image(png_path: Path, sheet_w: float, sheet_h: float, reserve: float = 0.0) -> Image:
    avail_w = PAGE_SIZE[0] - 2 * MARGIN
    avail_h = PAGE_SIZE[1] - 2 * MARGIN - 44 - reserve  # heading + page header
    fit = min(avail_w / sheet_w, avail_h / sheet_h)
    return Image(str(png_path), width=sheet_w * fit, height=sheet_h * fit)


def write_document(
    report: ChangeReport,
    out_path: str | Path,
    *,
    source_pdf_old: str | Path,
    source_pdf_new: str | Path,
    registration: RegistrationResult,
    page_index: int = 0,
) -> Path:
    out = Path(out_path)
    old_rev = report.revisions["old"]
    new_rev = report.revisions["new"]
    counts = Counter(d.change_type for d in report.deltas)
    total = len(report.deltas)
    pct = affected_area_pct(
        [d.anchor_bbox for d in report.deltas], new_rev.sheet_width, new_rev.sheet_height
    )
    sev = severity(pct, total)
    inlier_pct = registration.inlier_ratio * 100.0

    # Sheet images for pages 2-4. report_-prefixed on purpose: the API route
    # lazily caches its own sheet_{rev}.png WITH a transform sidecar json;
    # colliding names would leave the route a PNG without its metadata.
    png_old = out.parent / "report_sheet_old.png"
    png_new = out.parent / "report_sheet_new.png"
    png_overlay = out.parent / "report_overlay.png"
    render_sheet(source_pdf_old, png_old, page_index)
    render_sheet(source_pdf_new, png_new, page_index)
    render_overlay_png(source_pdf_new, report, png_overlay, page_index)

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("rpt_title", parent=styles["Title"], fontSize=22, leading=27)
    subtitle_style = ParagraphStyle(
        "rpt_subtitle", parent=styles["Normal"], fontSize=12,
        textColor=colors.grey, alignment=1,
    )
    heading = styles["Heading2"]
    body = styles["BodyText"]
    cell = ParagraphStyle("rpt_cell", parent=styles["BodyText"], fontSize=7, leading=8.5)
    small = ParagraphStyle(
        "rpt_small", parent=styles["BodyText"], fontSize=6, leading=7.5,
        textColor=colors.grey,
    )

    # ---- page 1: cover ----
    dash = [
        ["Source Format", "Vector PDF", "Sheet Size",
         f"{new_rev.sheet_width:g} pt × {new_rev.sheet_height:g} pt"],
        ["Total Changes", str(total), "Affected Area", f"{pct:.2f}%"],
        ["Added", str(counts.get("added", 0)), "Removed", str(counts.get("removed", 0))],
        ["Modified", str(counts.get("modified", 0)),
         "Registration Confidence", f"{inlier_pct:.1f}%"],
        ["Severity", sev, "Pipeline Version", report.pipeline_version],
    ]
    dashboard = Table(dash, colWidths=[125, 150, 165, 190], hAlign="CENTER")
    dashboard.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFEFEF")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EFEFEF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    if total:
        exec_summary = (
            f"{total} change(s) were detected: {counts.get('added', 0)} added, "
            f"{counts.get('removed', 0)} removed, {counts.get('modified', 0)} modified. "
            f"Approximately {pct:.2f}% of the sheet area was affected. "
            f"Registration confidence: {inlier_pct:.1f}%. Severity: {sev}."
        )
    else:
        exec_summary = (
            "No changes were detected between the two revisions. "
            f"Registration confidence: {inlier_pct:.1f}%. Severity: {sev}."
        )

    story: list = [
        Spacer(0, 80),
        Paragraph("AI-Powered Drawing Change Detection Report", title_style),
        Paragraph("Automated Vector-Based Difference Analysis", subtitle_style),
        Spacer(0, 22),
        dashboard,
        Spacer(0, 16),
        Paragraph("Executive Summary", heading),
        Paragraph(escape(exec_summary), body),
    ]

    # ---- pages 2-3: revision sheets ----
    for page_heading, png, rev in (
        (f"Revision A (Baseline) — {escape(old_rev.source_filename)}", png_old, old_rev),
        (f"Revision B (Revised) — {escape(new_rev.source_filename)}", png_new, new_rev),
    ):
        story += [
            PageBreak(),
            Paragraph(page_heading, heading),
            _sheet_image(png, rev.sheet_width, rev.sheet_height),
        ]

    # ---- page 4: color-coded overlay + legend ----
    legend = Table(
        [["", "Added", "", "Removed", "", "Modified"]],
        colWidths=[14, 70, 14, 76, 14, 76], hAlign="CENTER",
    )
    legend.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), colors.Color(*COLORS["added"])),
        ("BACKGROUND", (2, 0), (2, 0), colors.Color(*COLORS["removed"])),
        ("BACKGROUND", (4, 0), (4, 0), colors.Color(*COLORS["modified"])),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story += [
        PageBreak(),
        Paragraph("Color-Coded Change Overlay — V(n)", heading),
        _sheet_image(png_overlay, new_rev.sheet_width, new_rev.sheet_height, reserve=26),
        Spacer(0, 8),
        legend,
    ]

    # ---- page 5+: structured summary table ----
    story += [PageBreak(), Paragraph("Structured Change Summary", heading)]
    if not report.deltas:
        story.append(Paragraph("No changes detected between the two revisions.", body))
    else:
        head = ["ID", "Change Type", "Entity", "Location",
                "Old Value", "New Value", "Delta", "Confidence"]
        rows = summary_table_rows(report)
        data = [head] + [[Paragraph(escape(c), cell) for c in row] for row in rows]
        table = Table(
            data, colWidths=[38, 118, 96, 76, 128, 128, 78, 78],
            repeatRows=1, hAlign="LEFT",
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#333333")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F2F2F2")]),
        ]))
        story.append(table)
        # CH -> delta_id traceability map (SC-005: the shared identifiers
        # that locate each change on the marked-up drawing stay in the PDF)
        ch_map = "   ".join(
            f"CH-{i + 1:03d} = {d.delta_id}" for i, d in enumerate(report.deltas)
        )
        story += [Spacer(0, 10), Paragraph("Change ID map: " + escape(ch_map), small)]

    # ---- grounded summary lines, grouped (api.md report.pdf contract) ----
    story += [Spacer(0, 14), Paragraph("Change Descriptions (grounded summaries)", heading)]
    if report.outcome == "no_changes":
        story.append(Paragraph("No changes detected between the two revisions.", body))
    else:
        change_type = {d.delta_id: d.change_type for d in report.deltas}
        rendered = 0
        for group in _GROUPS:
            group_lines = [
                s for s in report.summary_lines if change_type.get(s.delta_id) == group
            ]
            rendered += len(group_lines)
            if not group_lines:
                continue
            story.append(Paragraph(f"{group.upper()} ({len(group_lines)})", styles["Heading4"]))
            for summary in group_lines:
                story.append(
                    Paragraph(f"[{escape(summary.delta_id)}]  {escape(summary.text)}", cell)
                )
        # Fail loudly if a future change_type is not in _GROUPS — a printed
        # report must never silently drop entries (Principle III).
        assert rendered == len(report.summary_lines), (
            f"{len(report.summary_lines) - rendered} summary line(s) have a "
            f"change_type outside {_GROUPS} and would be missing from the "
            "printed report"
        )

    doc = SimpleDocTemplate(
        str(out), pagesize=PAGE_SIZE,
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
        invariant=1,  # FR-013: fixed creation date + deterministic PDF ID
        title=HEADER_TITLE,
    )
    doc.build(story, canvasmaker=_canvas_for(report.pipeline_version))
    return out
