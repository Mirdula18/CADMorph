// Upload page (T030): two file inputs (V(n-1) / V(n)), page selector,
// status polling, rejection messages naming the offending file (FR-002).

import { useEffect, useRef, useState } from "react";
import { ChangeReport, createComparison, getReport, getStatus } from "../services/api";
import { ResultsPage } from "./ResultsPage";

const TERMINAL = new Set(["done", "failed", "rejected", "declined"]);
const POLL_MS = 1000;

export function ComparePage() {
  const [fileOld, setFileOld] = useState<File | null>(null);
  const [fileNew, setFileNew] = useState<File | null>(null);
  const [page, setPage] = useState(0);
  const [state, setState] = useState<string>("idle");
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<ChangeReport | null>(null);
  const [comparisonId, setComparisonId] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function poll(id: string) {
    try {
      const status = await getStatus(id);
      setState(status.state);
      if (!TERMINAL.has(status.state)) {
        timer.current = window.setTimeout(() => poll(id), POLL_MS);
        return;
      }
      if (status.state === "done") {
        setReport(await getReport(id));
      } else {
        // rejected/declined messages name the offending file (FR-002/FR-004)
        const fallback =
          status.reason === "alignment_failed"
            ? "The inputs do not appear to be revisions of the same sheet."
            : (status.reason ?? `comparison ${status.state}`);
        setError(status.message ?? fallback);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!fileOld || !fileNew) return;
    setError(null);
    setReport(null);
    setComparisonId(null);
    setState("uploading");
    try {
      const { comparison_id } = await createComparison(fileOld, fileNew, page);
      setComparisonId(comparison_id);
      setState("pending");
      poll(comparison_id);
    } catch (err) {
      setState("idle");
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const busy = state !== "idle" && !TERMINAL.has(state) && !report && !error;

  return (
    <main>
      <h1>CADMorph — drawing change detection</h1>
      <form onSubmit={submit}>
        <label>
          Previous revision V(n−1) (PDF):{" "}
          <input
            type="file"
            accept=".pdf"
            onChange={(e) => setFileOld(e.target.files?.[0] ?? null)}
          />
        </label>
        <br />
        <label>
          New revision V(n) (PDF):{" "}
          <input
            type="file"
            accept=".pdf"
            onChange={(e) => setFileNew(e.target.files?.[0] ?? null)}
          />
        </label>
        <br />
        <label>
          Page (multi-page PDFs):{" "}
          <input
            type="number"
            min={0}
            value={page}
            onChange={(e) => setPage(Number(e.target.value))}
          />
        </label>
        <br />
        <button type="submit" disabled={!fileOld || !fileNew || busy}>
          Compare
        </button>
      </form>
      {busy && <p role="status">Comparing… stage: {state}</p>}
      {error && <p role="alert">⚠ {error}</p>}
      {report && comparisonId && <ResultsPage comparisonId={comparisonId} report={report} />}
    </main>
  );
}
