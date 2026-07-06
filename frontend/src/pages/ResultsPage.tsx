// Results page (T038): sheet viewer + change list side by side, ONE
// change-type filter driving both (FR-017), download buttons for the
// marked-up drawing and the printable report.

import { useState } from "react";
import { ChangeList } from "../components/ChangeList";
import { OVERLAY_COLORS, SheetViewer } from "../components/SheetViewer";
import { ChangeReport, markupUrl, reportPdfUrl } from "../services/api";

const ALL_TYPES = ["added", "removed", "modified"] as const;

export function ResultsPage({
  comparisonId,
  report,
}: {
  comparisonId: string;
  report: ChangeReport;
}) {
  const [visibleTypes, setVisibleTypes] = useState<Set<string>>(new Set(ALL_TYPES));
  const [selectedId, setSelectedId] = useState<string | null>(null);

  function toggleType(type: string) {
    setVisibleTypes((previous) => {
      const next = new Set(previous);
      if (next.has(type)) {
        next.delete(type);
      } else {
        next.add(type);
      }
      return next;
    });
    setSelectedId(null);
  }

  return (
    <section aria-label="comparison results">
      <div role="group" aria-label="change type filter">
        {ALL_TYPES.map((type) => (
          <label key={type} style={{ marginRight: "1rem", color: OVERLAY_COLORS[type] }}>
            <input
              type="checkbox"
              checked={visibleTypes.has(type)}
              onChange={() => toggleType(type)}
            />{" "}
            {type}
          </label>
        ))}
      </div>
      <p>
        <a href={markupUrl(comparisonId)} download>
          Download marked-up drawing (PDF)
        </a>
        {" · "}
        <a href={reportPdfUrl(comparisonId)} download>
          Download printable report (PDF)
        </a>
      </p>
      <div style={{ display: "flex", gap: "1rem", alignItems: "flex-start", flexWrap: "wrap" }}>
        <div style={{ flex: "2 1 480px" }}>
          <SheetViewer
            comparisonId={comparisonId}
            report={report}
            visibleTypes={visibleTypes}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        </div>
        <div style={{ flex: "1 1 320px" }}>
          <ChangeList
            report={report}
            visibleTypes={visibleTypes}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        </div>
      </div>
    </section>
  );
}
