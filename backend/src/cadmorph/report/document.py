"""Printable human-readable report.pdf (T034, contracts/api.md).

Summary lines grouped by change type, each labeled with its delta_id
(SC-005: shared identifiers locate changes on the marked-up drawing), plus
revision identification (FR-014). Renders ONLY ChangeReport fields — the
grounded summary lines are reproduced verbatim, never rephrased.
"""

from __future__ import annotations

from pathlib import Path

import fitz

PAGE_W, PAGE_H = 595.0, 842.0  # A4 portrait
MARGIN = 48.0
LINE_H = 14.0

_GROUPS = ("added", "removed", "modified")


def write_document(report, out_path: str | Path) -> Path:
    doc = fitz.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    y = MARGIN

    def line(text: str, size: float = 10.0, indent: float = 0.0) -> None:
        nonlocal page, y
        if y > PAGE_H - MARGIN:
            page = doc.new_page(width=PAGE_W, height=PAGE_H)
            y = MARGIN
        page.insert_text(fitz.Point(MARGIN + indent, y), text, fontsize=size)
        y += LINE_H * (size / 10.0)

    line("CADMorph change report", size=16)
    y += LINE_H / 2
    line(f"V(n-1): {report.revisions['old'].source_filename}")
    line(f"V(n):   {report.revisions['new'].source_filename}")
    line(f"Page compared: {report.revisions['new'].page_index}")
    line(f"Outcome: {report.outcome}   Pipeline: {report.pipeline_version}", size=8)
    y += LINE_H

    if report.outcome == "no_changes":
        line("No changes detected between the two revisions.", size=12)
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
            line(f"{group.upper()} ({len(group_lines)})", size=12)
            for summary in group_lines:
                line(f"[{summary.delta_id}]  {summary.text}", size=9, indent=12.0)
            y += LINE_H / 2
        # Fail loudly if a future change_type is not in _GROUPS — a printed
        # report must never silently drop entries (Principle III).
        assert rendered == len(report.summary_lines), (
            f"{len(report.summary_lines) - rendered} summary line(s) have a "
            f"change_type outside {_GROUPS} and would be missing from the "
            "printed report"
        )

    doc.set_metadata({})
    doc.save(out_path, deflate=True, no_new_id=True)
    doc.close()
    return Path(out_path)
