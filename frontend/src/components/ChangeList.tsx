// Change list (T031/T037): one entry per delta with change type, grounded
// before/after values, delta_id, revision direction, no-changes state.
// Optional filter + selection props sync with the sheet overlay (FR-017/011).

import { ChangeReport, EntityDelta } from "../services/api";

function values(delta: EntityDelta): string | null {
  const before = delta.before?.dimension_value ?? delta.before?.text_payload ?? null;
  const after = delta.after?.dimension_value ?? delta.after?.text_payload ?? null;
  if (delta.change_type === "modified" && before !== after && (before || after)) {
    return `${before ?? "value unavailable"} → ${after ?? "value unavailable"}`;
  }
  return after ?? before;
}

interface ChangeListProps {
  report: ChangeReport;
  visibleTypes?: Set<string>;
  selectedId?: string | null;
  onSelect?: (deltaId: string | null) => void;
}

export function ChangeList({ report, visibleTypes, selectedId, onSelect }: ChangeListProps) {
  const summaries = new Map(report.summary_lines.map((line) => [line.delta_id, line]));
  const deltas = report.deltas.filter(
    (d) => !visibleTypes || visibleTypes.has(d.change_type),
  );
  return (
    <section aria-label="change list">
      <h2>
        Changes: {report.revisions.old.source_filename} → {report.revisions.new.source_filename}
      </h2>
      <p>
        Comparing V(n−1) “{report.revisions.old.source_filename}” with V(n) “
        {report.revisions.new.source_filename}” (page {report.revisions.new.page_index}).
      </p>
      {report.outcome === "no_changes" ? (
        <p role="status">
          <strong>No changes detected</strong> between the two revisions.
        </p>
      ) : deltas.length === 0 ? (
        <p role="status">No changes of the selected types.</p>
      ) : (
        <ol>
          {deltas.map((delta) => {
            const line = summaries.get(delta.delta_id);
            const value = values(delta);
            const selected = delta.delta_id === selectedId;
            return (
              <li
                key={delta.delta_id}
                onClick={() => onSelect?.(selected ? null : delta.delta_id)}
                aria-selected={selected}
                style={{
                  cursor: onSelect ? "pointer" : undefined,
                  background: selected ? "rgba(120, 160, 255, 0.18)" : undefined,
                }}
              >
                <strong data-change-type={delta.change_type}>{delta.change_type}</strong>
                {delta.modification_kinds.length > 0 && (
                  <> ({delta.modification_kinds.join(", ")})</>
                )}
                {": "}
                {line?.text ?? ""}
                {value && <div>Value: {value}</div>}
                <small>id: {delta.delta_id}</small>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
