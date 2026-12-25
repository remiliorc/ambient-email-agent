"use client";

import { useEffect, useState } from "react";

import { Badge, Card, Empty, ErrorNote, PageHeader } from "@/components/ui";
import { api, ApiError, errorMessage, type EvalResults } from "@/lib/api";

function Score({ label, value }: { label: string; value?: { correct: number; total: number } }) {
  if (!value || value.total === 0) return null;
  return (
    <Card>
      <p className="text-sm text-zinc-600 dark:text-zinc-400">{label}</p>
      <p className="mt-1 text-2xl font-semibold">
        {value.correct}/{value.total}
      </p>
    </Card>
  );
}

function tool(value: string | string[] | null) {
  if (value === null) return "—";
  return Array.isArray(value) ? value.join(" or ") : value;
}

export function EvalsView() {
  const [results, setResults] = useState<EvalResults | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<EvalResults>("evals")
      .then(setResults)
      .catch((err) => (err instanceof ApiError && err.status === 404 ? setMissing(true) : setError(errorMessage(err))));
  }, []);

  return (
    <>
      <PageHeader title="Evals" description="Triage and first-action checks on a small labelled dataset (evals/dataset.json). The run stops at the first approval request, so nothing is sent." />
      <ErrorNote message={error} />
      {missing && (
        <Empty>
          No results yet. Generate them with <code className="font-mono">python -m evals.run_evals --json evals/results.json</code>.
        </Empty>
      )}
      {results && (
        <div className="space-y-6">
          {results.mode === "demo" && (
            <p role="note" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100">
              These results come from the scripted demo model, not an LLM. They only show that the pipeline works.
            </p>
          )}
          <div className="grid gap-4 sm:grid-cols-3">
            <Score label="Triage" value={results.triage} />
            <Score label="First action" value={results.first_action} />
            <Card>
              <p className="text-sm text-zinc-600 dark:text-zinc-400">Model</p>
              <p className="mt-1 font-medium">{results.model || "—"}</p>
              {results.generated_at && <p className="text-xs text-zinc-500">{new Date(results.generated_at).toLocaleString()}</p>}
            </Card>
          </div>
          {results.note && <p className="text-sm text-zinc-600 dark:text-zinc-400">{results.note}</p>}
          {results.cases && (
            <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
              <table className="min-w-full divide-y divide-zinc-200 text-sm dark:divide-zinc-800">
                <caption className="sr-only">Per-case eval results</caption>
                <thead className="bg-zinc-50 text-left text-xs font-semibold uppercase tracking-wide text-zinc-600 dark:bg-zinc-950 dark:text-zinc-400">
                  <tr>
                    <th scope="col" className="px-4 py-3">#</th>
                    <th scope="col" className="px-4 py-3">Subject</th>
                    <th scope="col" className="px-4 py-3">Triage (expected)</th>
                    <th scope="col" className="px-4 py-3">First action (expected)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                  {results.cases.map((c) => (
                    <tr key={c.id}>
                      <td className="px-4 py-2">{c.id}</td>
                      <td className="px-4 py-2">{c.subject}</td>
                      <td className="px-4 py-2">
                        <Badge kind={c.triage_ok ? "done" : "error"}>{c.triage ?? "none"}</Badge>{" "}
                        <span className="text-zinc-500">({c.expected_triage})</span>
                      </td>
                      <td className="px-4 py-2">
                        {c.expected_tool === null ? (
                          <span className="text-zinc-400">—</span>
                        ) : (
                          <>
                            <Badge kind={c.action_ok ? "done" : "error"}>{c.first_action ?? "none"}</Badge>{" "}
                            <span className="text-zinc-500">({tool(c.expected_tool)})</span>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </>
  );
}
