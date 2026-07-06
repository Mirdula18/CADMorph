// Sheet viewer (T036): server-rendered sheet.png with an SVG overlay drawn
// from delta JSON (never from pixels — Constitution I/III). The SVG viewBox
// is in PDF points, so anchor_bbox coordinates map 1:1; list <-> highlight
// selection is synced via delta_id.

import { ChangeReport, sheetUrl } from "../services/api";

// Keep in sync with backend report/markup.py COLORS.
export const OVERLAY_COLORS: Record<string, string> = {
  added: "#0a991a",
  removed: "#d91a1a",
  modified: "#f28c00",
};

interface SheetViewerProps {
  comparisonId: string;
  report: ChangeReport;
  visibleTypes: Set<string>;
  selectedId: string | null;
  onSelect: (deltaId: string | null) => void;
}

export function SheetViewer({
  comparisonId,
  report,
  visibleTypes,
  selectedId,
  onSelect,
}: SheetViewerProps) {
  const { sheet_width: w, sheet_height: h } = report.revisions.new;
  const visible = report.deltas.filter((d) => visibleTypes.has(d.change_type));
  return (
    <div style={{ position: "relative", display: "inline-block", maxWidth: "100%" }}>
      <img
        src={sheetUrl(comparisonId)}
        alt={`Sheet V(n): ${report.revisions.new.source_filename}`}
        style={{ display: "block", width: "100%" }}
      />
      <svg
        viewBox={`0 0 ${w} ${h}`}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
        onClick={() => onSelect(null)}
        aria-label="change highlights"
      >
        {visible.map((delta) => {
          const [x0, y0, x1, y1] = delta.anchor_bbox;
          const selected = delta.delta_id === selectedId;
          const color = OVERLAY_COLORS[delta.change_type];
          return (
            <rect
              key={delta.delta_id}
              x={x0 - 2}
              y={y0 - 2}
              width={x1 - x0 + 4}
              height={y1 - y0 + 4}
              fill={color}
              fillOpacity={selected ? 0.25 : 0.08}
              stroke={color}
              strokeWidth={selected ? 2.5 : 1.2}
              style={{ cursor: "pointer" }}
              data-delta-id={delta.delta_id}
              onClick={(event) => {
                event.stopPropagation();
                onSelect(selected ? null : delta.delta_id);
              }}
            >
              <title>{delta.delta_id}</title>
            </rect>
          );
        })}
      </svg>
    </div>
  );
}
