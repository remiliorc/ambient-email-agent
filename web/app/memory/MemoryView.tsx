"use client";

import { useEffect, useState } from "react";

import { Badge, Card, ErrorNote, PageHeader } from "@/components/ui";
import { api, errorMessage, type MemoryResponse } from "@/lib/api";

const TITLES: Record<string, { title: string; help: string }> = {
  triage_preferences: { title: "Triage", help: "Which emails to ignore, notify about or answer." },
  response_preferences: { title: "Replies", help: "How replies should be written." },
  calendar_preferences: { title: "Calendar", help: "How meetings should be booked." },
};

export function MemoryView() {
  const [memory, setMemory] = useState<MemoryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<MemoryResponse>("memory")
      .then(setMemory)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  return (
    <>
      <PageHeader
        title="Memory"
        description="Long-term preferences. When you edit a proposal, ignore it or give feedback, the agent rewrites the matching profile and uses it on the next email."
      />
      <ErrorNote message={error} />
      {memory === null && !error && <p className="text-sm text-zinc-500">Loading…</p>}
      <div className="grid gap-4 lg:grid-cols-3">
        {memory &&
          Object.entries(memory.profiles).map(([key, text]) => {
            const changed = text !== memory.defaults[key];
            return (
              <Card key={key}>
                <section aria-labelledby={`mem-${key}`} data-testid={`memory-${key}`}>
                  <div className="flex items-center justify-between gap-2">
                    <h2 id={`mem-${key}`} className="font-semibold">
                      {TITLES[key]?.title ?? key}
                    </h2>
                    {changed ? <Badge kind="respond">Learned</Badge> : <Badge kind="ignore">Default</Badge>}
                  </div>
                  <p className="mt-1 text-xs text-zinc-500">{TITLES[key]?.help}</p>
                  <pre className="mt-3 whitespace-pre-wrap break-words font-sans text-sm">{text}</pre>
                </section>
              </Card>
            );
          })}
      </div>
    </>
  );
}
