// Types and browser-side helpers. The browser only talks to this Next.js app (/api/...);
// the Route Handler in app/api/[...path] forwards the call to the Python backend.

export type Classification = "ignore" | "notify" | "respond";
export type ThreadStatus = "running" | "waiting" | "done" | "error";
export type ResumeType = "accept" | "edit" | "ignore" | "response";

export interface Email {
  from: string;
  to?: string;
  subject: string;
  body: string;
}

export interface InboxEmail extends Email {
  index: number;
  id: string | null;
  last_run: { thread_id: string; status: ThreadStatus; classification: Classification | null } | null;
}

export type ArgValue = string | number | string[] | boolean;

export interface NotifyInterrupt {
  type: "notify";
  email: Email;
  allowed: ResumeType[];
  description?: string;
}

export interface ActionInterrupt {
  type: "action";
  action: string;
  args: Record<string, ArgValue>;
  allowed: ResumeType[];
  email: Email;
}

export type Interrupt = NotifyInterrupt | ActionInterrupt;

export interface ThreadState {
  id: string;
  email: Email;
  email_index: number | null;
  status: ThreadStatus;
  classification: Classification | null;
  pending: Interrupt | null;
  messages: { role: string; content: string; tool_calls?: { name: string; args: Record<string, ArgValue> }[] }[];
}

export type AgentEvent =
  | { id: number; ts: number; type: "triage"; data: { classification: Classification } }
  | { id: number; ts: number; type: "tool_call"; data: { name: string; args: Record<string, ArgValue> } }
  | { id: number; ts: number; type: "tool_result"; data: { name: string; content: string } }
  | { id: number; ts: number; type: "interrupt"; data: Interrupt }
  | { id: number; ts: number; type: "resume"; data: { type: ResumeType; args?: unknown } }
  | { id: number; ts: number; type: "memory_update"; data: { keys: string[] } }
  | { id: number; ts: number; type: "done"; data: { classification: Classification | null } }
  | { id: number; ts: number; type: "error"; data: { message: string } };

export const EVENT_TYPES: AgentEvent["type"][] = [
  "triage", "tool_call", "tool_result", "interrupt", "resume", "memory_update", "done", "error",
];

export interface SentEmail {
  to: string;
  subject: string;
  content: string;
}

export interface CalendarEvent {
  attendees: string[];
  subject: string;
  duration_minutes: number;
  day: string;
  start_time: string;
}

export interface MemoryResponse {
  profiles: Record<string, string>;
  defaults: Record<string, string>;
}

export interface EvalResults {
  generated_at?: string;
  mode?: string;
  model?: string;
  note?: string;
  triage?: { correct: number; total: number };
  first_action?: { correct: number; total: number };
  cases?: {
    id: number;
    subject: string;
    expected_triage: string;
    triage: string | null;
    triage_ok: boolean;
    expected_tool: string | string[] | null;
    first_action: string | null;
    action_ok: boolean | null;
  }[];
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: { method?: "GET" | "POST"; body?: unknown }): Promise<T> {
  const res = await fetch(`/api/${path}`, {
    method: init?.method ?? "GET",
    headers: init?.body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
    cache: "no-store",
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong";
}
