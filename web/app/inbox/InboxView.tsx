"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Badge, Button, Empty, ErrorNote, PageHeader, StatusBadge } from "@/components/ui";
import { api, errorMessage, type InboxEmail } from "@/lib/api";

function senderName(from: string) {
  return from.split("<")[0].trim() || from;
}

export function InboxView() {
  const router = useRouter();
  const [emails, setEmails] = useState<InboxEmail[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | "reset" | null>(null);
  const [demo, setDemo] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api<{ emails: InboxEmail[] }>("inbox");
      setEmails(data.emails);
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data load
    void load();
    api<{ demo_mode: boolean }>("health").then((h) => setDemo(h.demo_mode)).catch(() => undefined);
  }, [load]);

  async function run(index: number) {
    setBusy(index);
    try {
      const { thread_id } = await api<{ thread_id: string }>("threads", { method: "POST", body: { email_index: index } });
      router.push(`/threads/${thread_id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  }

  async function reset() {
    if (!window.confirm("Clear the outbox, calendar, learned memory and all runs?")) return;
    setBusy("reset");
    try {
      await api("reset", { method: "POST" });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  const runButton = (e: InboxEmail) => (
    <Button variant="primary" onClick={() => run(e.index)} disabled={busy !== null} aria-label={`Run agent on: ${e.subject}`}>
      {busy === e.index ? "Starting…" : "Run agent"}
    </Button>
  );

  return (
    <>
      <PageHeader
        title="Inbox"
        description="Run the agent on an email. It triages the message, proposes actions and waits for your approval before sending anything."
      >
        {demo && (
          <Button variant="danger" onClick={reset} disabled={busy !== null}>
            Reset demo data
          </Button>
        )}
      </PageHeader>
      <ErrorNote message={error} />
      {emails === null && !error && <p aria-busy="true" className="text-sm text-zinc-500">Loading inbox…</p>}
      {emails?.length === 0 && <Empty>The inbox is empty.</Empty>}
      {emails && emails.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-zinc-200 bg-white shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
          <table className="min-w-full divide-y divide-zinc-200 text-sm dark:divide-zinc-800">
            <caption className="sr-only">Inbox emails and the result of the last agent run</caption>
            <thead className="bg-zinc-50 text-left text-xs font-semibold uppercase tracking-wide text-zinc-600 dark:bg-zinc-950 dark:text-zinc-400">
              <tr>
                <th scope="col" className="hidden px-4 py-3 sm:table-cell">From</th>
                <th scope="col" className="px-4 py-3">Subject</th>
                <th scope="col" className="px-4 py-3">Triage</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="hidden px-4 py-3 text-right sm:table-cell">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {emails.map((e) => (
                <tr key={e.index} data-testid={`email-row-${e.index}`} className="align-top">
                  <td className="hidden whitespace-nowrap px-4 py-3 font-medium sm:table-cell">{senderName(e.from)}</td>
                  <td className="px-4 py-3">
                    <div className="text-xs text-zinc-500 sm:hidden">{senderName(e.from)}</div>
                    <div className="font-medium">{e.subject}</div>
                    <div className="mt-2 sm:hidden">{runButton(e)}</div>
                    <div className="mt-0.5 hidden max-w-xl text-zinc-600 sm:line-clamp-2 dark:text-zinc-400">{e.body}</div>
                  </td>
                  <td className="px-4 py-3">
                    {e.last_run?.classification ? <Badge kind={e.last_run.classification} /> : <span className="text-zinc-400">—</span>}
                  </td>
                  <td className="px-4 py-3">
                    {e.last_run ? (
                      <Link href={`/threads/${e.last_run.thread_id}`} className="rounded focus-visible:outline-2 focus-visible:outline-indigo-600">
                        <StatusBadge status={e.last_run.status} />
                        <span className="sr-only"> — open run</span>
                      </Link>
                    ) : (
                      <span className="text-zinc-400">Not run</span>
                    )}
                  </td>
                  <td className="hidden whitespace-nowrap px-4 py-3 text-right sm:table-cell">{runButton(e)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
