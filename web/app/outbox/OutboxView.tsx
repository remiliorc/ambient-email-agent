"use client";

import { useEffect, useState } from "react";

import { Card, Empty, ErrorNote, PageHeader } from "@/components/ui";
import { api, errorMessage, type CalendarEvent, type SentEmail } from "@/lib/api";

export function OutboxView() {
  const [emails, setEmails] = useState<SentEmail[] | null>(null);
  const [events, setEvents] = useState<CalendarEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api<{ emails: SentEmail[] }>("outbox"), api<{ events: CalendarEvent[] }>("calendar")])
      .then(([o, c]) => {
        setEmails([...o.emails].reverse());
        setEvents([...c.events].reverse());
      })
      .catch((err) => setError(errorMessage(err)));
  }, []);

  return (
    <>
      <PageHeader title="Outbox" description="Emails the agent sent and meetings it booked after your approval. Nothing leaves this demo: the tools write to local JSON files." />
      <ErrorNote message={error} />
      <div className="grid gap-8 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="sent-title">
          <h2 id="sent-title" className="mb-3 text-lg font-semibold">
            Sent emails {emails && <span className="text-sm font-normal text-zinc-500">({emails.length})</span>}
          </h2>
          {emails === null && !error && <p className="text-sm text-zinc-500">Loading…</p>}
          {emails?.length === 0 && <Empty>No emails sent yet.</Empty>}
          <ul className="space-y-3">
            {emails?.map((e, i) => (
              <li key={i}>
                <Card>
                  <article data-testid="sent-email">
                    <h3 className="font-medium">{e.subject}</h3>
                    <p className="text-sm text-zinc-600 dark:text-zinc-400">To: {e.to}</p>
                    <p className="mt-3 whitespace-pre-wrap text-sm">{e.content}</p>
                  </article>
                </Card>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="calendar-title">
          <h2 id="calendar-title" className="mb-3 text-lg font-semibold">
            Calendar {events && <span className="text-sm font-normal text-zinc-500">({events.length})</span>}
          </h2>
          {events === null && !error && <p className="text-sm text-zinc-500">Loading…</p>}
          {events?.length === 0 && <Empty>No meetings booked yet.</Empty>}
          <ul className="space-y-3">
            {events?.map((ev, i) => (
              <li key={i}>
                <Card>
                  <h3 className="font-medium">{ev.subject}</h3>
                  <p className="text-sm">
                    <time dateTime={`${ev.day}T${ev.start_time}`}>
                      {ev.day} at {ev.start_time}
                    </time>{" "}
                    · {ev.duration_minutes} min
                  </p>
                  <p className="text-sm text-zinc-600 dark:text-zinc-400">With: {ev.attendees.join(", ")}</p>
                </Card>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
