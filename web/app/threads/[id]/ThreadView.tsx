"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { ApprovalCard, type ResumeAnswer } from "@/components/ApprovalCard";
import { Badge, Card, ErrorNote, StatusBadge } from "@/components/ui";
import {
  api,
  ApiError,
  errorMessage,
  EVENT_TYPES,
  type AgentEvent,
  type ArgValue,
  type Interrupt,
  type ThreadState,
  type ThreadStatus,
} from "@/lib/api";

function short(args: Record<string, ArgValue>): string {
  const parts = Object.entries(args).map(([k, v]) => {
    const text = Array.isArray(v) ? v.join(", ") : String(v);
    return `${k}: ${text.length > 60 ? `${text.slice(0, 60)}…` : text}`;
  });
  return parts.join(" · ") || "no arguments";
}

function describe(ev: AgentEvent): { title: string; detail?: string; tone: string } {
  switch (ev.type) {
    case "triage":
      return { title: `Triage: ${ev.data.classification}`, tone: "bg-sky-500" };
    case "tool_call":
      return ev.data.name === "Done"
        ? { title: "Agent finished handling the email", tone: "bg-emerald-500" }
        : { title: `Tool call: ${ev.data.name}`, detail: short(ev.data.args), tone: "bg-indigo-500" };
    case "tool_result":
      return { title: `Result of ${ev.data.name}`, detail: ev.data.content, tone: "bg-zinc-400" };
    case "interrupt":
      return {
        title: ev.data.type === "notify" ? "Waiting for you: notification" : `Waiting for your approval: ${ev.data.action}`,
        tone: "bg-orange-500",
      };
    case "resume": {
      const args = ev.data.args;
      const detail = typeof args === "string" ? args : args ? JSON.stringify(args) : undefined;
      return { title: `You chose: ${ev.data.type}`, detail, tone: "bg-orange-300" };
    }
    case "memory_update":
      return { title: `Memory updated: ${ev.data.keys.join(", ")}`, tone: "bg-fuchsia-500" };
    case "done":
      return { title: "Run complete", tone: "bg-emerald-600" };
    case "error":
      return { title: "Error", detail: ev.data.message, tone: "bg-red-600" };
  }
}

export function ThreadView() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [thread, setThread] = useState<ThreadState | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    api<ThreadState>(`threads/${id}`)
      .then((t) => active && setThread(t))
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) setNotFound(true);
        else setError(errorMessage(err));
      });

    // eslint-disable-next-line react-hooks/set-state-in-effect -- the stream replays every event from the start
    setEvents([]);
    const source = new EventSource(`/api/threads/${id}/events`);
    const onEvent = (msg: MessageEvent<string>) => {
      const ev = JSON.parse(msg.data) as AgentEvent;
      setEvents((prev) => (prev.some((p) => p.id === ev.id) ? prev : [...prev, ev]));
      if (ev.type === "interrupt" || ev.type === "resume") setSubmitting(false);
    };
    for (const type of EVENT_TYPES) source.addEventListener(type, onEvent as EventListener);
    source.addEventListener("end", () => source.close());
    return () => {
      active = false;
      source.close();
    };
  }, [id]);

  const { status, pending, pendingId, classification } = useMemo(() => {
    let status: ThreadStatus = "running";
    let pending: Interrupt | null = null;
    let pendingId = -1;
    let classification: string | null = null;
    for (const ev of events) {
      if (ev.type === "triage") classification = ev.data.classification;
      if (ev.type === "interrupt") {
        status = "waiting";
        pending = ev.data;
        pendingId = ev.id;
      } else if (ev.type === "resume") {
        status = "running";
        pending = null;
      } else if (ev.type === "done") status = "done";
      else if (ev.type === "error") status = "error";
    }
    return { status, pending, pendingId, classification };
  }, [events]);

  async function resume(answer: ResumeAnswer) {
    setSubmitting(true);
    setError(null);
    try {
      await api(`threads/${id}/resume`, { method: "POST", body: { ...answer, interrupt_id: pendingId } });
    } catch (err) {
      setError(errorMessage(err));
      setSubmitting(false);
    }
  }

  if (notFound) {
    return (
      <Card>
        <h1 className="text-xl font-semibold">Run not found</h1>
        <p className="mt-2 text-sm text-zinc-600 dark:text-zinc-400">
          It may have been cleared (the server keeps a limited number of runs in memory).{" "}
          <Link href="/inbox" className="text-indigo-700 underline dark:text-indigo-300">
            Back to the inbox
          </Link>
        </p>
      </Card>
    );
  }

  const email = thread?.email;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/inbox" className="text-sm text-indigo-700 underline dark:text-indigo-300">
          ← Inbox
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">{email?.subject ?? "Agent run"}</h1>
        <span data-testid="thread-status">
          <StatusBadge status={status} />
        </span>
        {classification && <Badge kind={classification} />}
      </div>
      <ErrorNote message={error} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-6">
          {email && (
            <Card>
              <h2 className="text-sm font-semibold uppercase tracking-wide text-zinc-500">Email</h2>
              <dl className="mt-2 space-y-1 text-sm">
                <div>
                  <dt className="inline font-medium">From: </dt>
                  <dd className="inline">{email.from}</dd>
                </div>
                <div>
                  <dt className="inline font-medium">Subject: </dt>
                  <dd className="inline">{email.subject}</dd>
                </div>
              </dl>
              <p className="mt-3 whitespace-pre-wrap text-sm">{email.body}</p>
            </Card>
          )}
          {pending && (
            <section aria-label="Approval needed" data-testid="approval-card">
              <ApprovalCard key={pendingId} pending={pending} busy={submitting} onSubmit={resume} />
            </section>
          )}
          {status === "done" && (
            <Card>
              <p className="text-sm">
                Finished.{" "}
                <Link href="/outbox" className="text-indigo-700 underline dark:text-indigo-300">
                  See the outbox
                </Link>{" "}
                or{" "}
                <Link href="/memory" className="text-indigo-700 underline dark:text-indigo-300">
                  what the agent learned
                </Link>
                .
              </p>
            </Card>
          )}
        </div>

        <section aria-labelledby="timeline-title">
          <h2 id="timeline-title" className="mb-3 text-sm font-semibold uppercase tracking-wide text-zinc-500">
            Live timeline
          </h2>
          <ol aria-live="polite" className="relative space-y-4 border-l border-zinc-200 pl-6 dark:border-zinc-800">
            {events.length === 0 && <li className="text-sm text-zinc-500">Waiting for the agent…</li>}
            {events.map((ev) => {
              const d = describe(ev);
              return (
                <li key={ev.id} className="relative" data-event-type={ev.type}>
                  <span aria-hidden className={`absolute -left-[1.85rem] top-1.5 h-3 w-3 rounded-full ring-4 ring-zinc-50 dark:ring-zinc-950 ${d.tone}`} />
                  <p className="text-sm font-medium">{d.title}</p>
                  {d.detail && <p className="mt-0.5 whitespace-pre-wrap break-words text-sm text-zinc-600 dark:text-zinc-400">{d.detail}</p>}
                  <p className="text-xs text-zinc-400">{new Date(ev.ts * 1000).toLocaleTimeString()}</p>
                </li>
              );
            })}
            {status === "running" && events.length > 0 && <li className="text-sm text-zinc-500">Agent is working…</li>}
          </ol>
        </section>
      </div>
    </div>
  );
}
