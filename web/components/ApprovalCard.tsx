"use client";

import { useId, useState } from "react";

import { Button, Card, inputClass } from "@/components/ui";
import type { ArgValue, Interrupt, ResumeType } from "@/lib/api";

export interface ResumeAnswer {
  type: ResumeType;
  args?: string | Record<string, string | number | string[]>;
}

const ACTION_TITLE: Record<string, string> = {
  write_email: "Send this email?",
  schedule_meeting: "Book this meeting?",
  Question: "The agent has a question",
};

function toText(value: ArgValue): string {
  return Array.isArray(value) ? value.join(", ") : String(value);
}

function ArgsTable({ args }: { args: Record<string, ArgValue> }) {
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-[10rem_1fr]">
      {Object.entries(args).map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="font-medium text-zinc-600 dark:text-zinc-400">{key}</dt>
          <dd className="whitespace-pre-wrap break-words">{toText(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ApprovalCard({
  pending,
  busy,
  onSubmit,
}: {
  pending: Interrupt;
  busy: boolean;
  onSubmit: (answer: ResumeAnswer) => void;
}) {
  const id = useId();
  const [mode, setMode] = useState<"view" | "edit">("view");
  const [text, setText] = useState("");
  const initial = pending.type === "action" ? Object.fromEntries(Object.entries(pending.args).map(([k, v]) => [k, toText(v)])) : {};
  const [fields, setFields] = useState<Record<string, string>>(initial);

  if (pending.type === "notify") {
    return (
      <Card className="border-amber-300 dark:border-amber-800">
        <h2 className="text-lg font-semibold">Notification: no reply suggested</h2>
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          The agent thinks you should know about <strong>{pending.email.subject}</strong> but that it needs no reply.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="primary" disabled={busy} onClick={() => onSubmit({ type: "ignore" })}>
            Ignore
          </Button>
        </div>
        <form
          className="mt-4 space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) onSubmit({ type: "response", args: text.trim() });
          }}
        >
          <label htmlFor={`${id}-reply`} className="block text-sm font-medium">
            Or reply, with instructions for the agent
          </label>
          <textarea id={`${id}-reply`} rows={3} className={inputClass} value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} placeholder="e.g. Thank them and say I will free some space today" />
          <Button type="submit" disabled={busy || !text.trim()}>
            Reply with instructions
          </Button>
        </form>
      </Card>
    );
  }

  const isQuestion = pending.action === "Question";
  const canEdit = pending.allowed.includes("edit");

  if (isQuestion) {
    return (
      <Card className="border-orange-300 dark:border-orange-800">
        <h2 className="text-lg font-semibold">{ACTION_TITLE.Question}</h2>
        <p className="mt-2 whitespace-pre-wrap text-sm">{toText(pending.args.content ?? "")}</p>
        <form
          className="mt-4 space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) onSubmit({ type: "response", args: text.trim() });
          }}
        >
          <label htmlFor={`${id}-answer`} className="block text-sm font-medium">
            Your answer
          </label>
          <textarea id={`${id}-answer`} rows={3} className={inputClass} value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" disabled={busy || !text.trim()}>
              Send answer
            </Button>
            <Button variant="danger" disabled={busy} onClick={() => onSubmit({ type: "ignore" })}>
              Ignore
            </Button>
          </div>
        </form>
      </Card>
    );
  }

  function submitEdit() {
    if (pending.type !== "action") return;
    const changed: Record<string, string | number | string[]> = {};
    for (const [key, value] of Object.entries(fields)) {
      const original = pending.args[key];
      if (value === toText(original)) continue;
      if (Array.isArray(original)) changed[key] = value.split(",").map((s) => s.trim()).filter(Boolean);
      else if (typeof original === "number") changed[key] = Number(value);
      else changed[key] = value;
    }
    if (Object.keys(changed).length === 0) {
      onSubmit({ type: "accept" });
      return;
    }
    onSubmit({ type: "edit", args: changed });
  }

  return (
    <Card className="border-orange-300 dark:border-orange-800">
      <h2 className="text-lg font-semibold">{ACTION_TITLE[pending.action] ?? `Approve ${pending.action}?`}</h2>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
        Proposed action: <code className="font-mono">{pending.action}</code>
      </p>

      {mode === "view" ? (
        <div className="mt-4">
          <ArgsTable args={pending.args} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" disabled={busy} onClick={() => onSubmit({ type: "accept" })}>
              Accept
            </Button>
            {canEdit && (
              <Button disabled={busy} onClick={() => setMode("edit")}>
                Edit
              </Button>
            )}
            <Button variant="danger" disabled={busy} onClick={() => onSubmit({ type: "ignore" })}>
              Ignore
            </Button>
          </div>
        </div>
      ) : (
        <form
          className="mt-4 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            submitEdit();
          }}
        >
          {Object.entries(fields).map(([key, value]) => {
            const original = pending.args[key];
            const fieldId = `${id}-field-${key}`;
            return (
              <div key={key}>
                <label htmlFor={fieldId} className="block text-sm font-medium">
                  {key}
                  {Array.isArray(original) && <span className="font-normal text-zinc-500"> (comma separated)</span>}
                </label>
                {key === "content" ? (
                  <textarea id={fieldId} name={key} rows={8} className={`${inputClass} mt-1 font-mono`} value={value} maxLength={5000} onChange={(e) => setFields({ ...fields, [key]: e.target.value })} />
                ) : (
                  <input
                    id={fieldId}
                    name={key}
                    type={typeof original === "number" ? "number" : key === "day" ? "date" : key === "start_time" ? "time" : "text"}
                    className={`${inputClass} mt-1`}
                    value={value}
                    maxLength={300}
                    onChange={(e) => setFields({ ...fields, [key]: e.target.value })}
                  />
                )}
              </div>
            );
          })}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" disabled={busy}>
              Save and send
            </Button>
            <Button
              disabled={busy}
              onClick={() => {
                setFields(initial);
                setMode("view");
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}

      <form
        className="mt-6 space-y-2 border-t border-zinc-200 pt-4 dark:border-zinc-800"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) onSubmit({ type: "response", args: text.trim() });
        }}
      >
        <label htmlFor={`${id}-feedback`} className="block text-sm font-medium">
          Feedback for the agent (it will revise the proposal)
        </label>
        <textarea id={`${id}-feedback`} rows={2} className={inputClass} value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} placeholder="e.g. Mention that I am out of office on Monday" />
        <Button type="submit" disabled={busy || !text.trim()}>
          Send feedback
        </Button>
      </form>
    </Card>
  );
}
