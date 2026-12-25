// Same-origin proxy to the Python backend. The browser never needs (or sees) the backend URL:
// it is read server-side from API_URL. Responses, including Server-Sent Events, are streamed through.
import type { NextRequest } from "next/server";

const API_URL = (process.env.API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const MAX_BODY_BYTES = 32 * 1024;

const UUID = "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}";
const ALLOWED: { method: "GET" | "POST"; pattern: RegExp }[] = [
  { method: "GET", pattern: /^(health|inbox|memory|outbox|calendar|evals)$/ },
  { method: "POST", pattern: /^(threads|reset)$/ },
  { method: "GET", pattern: new RegExp(`^threads/${UUID}(/events)?$`) },
  { method: "POST", pattern: new RegExp(`^threads/${UUID}/resume$`) },
];

function json(status: number, detail: string): Response {
  return Response.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

// Reads the body but stops (returns null) as soon as it exceeds MAX_BODY_BYTES, instead of buffering it all.
async function readCapped(request: NextRequest): Promise<string | null> {
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (!Number.isFinite(declared) || declared > MAX_BODY_BYTES) return null;
  if (!request.body) return "";
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  return new TextDecoder().decode(Buffer.concat(chunks));
}

async function forward(request: NextRequest, ctx: RouteContext<"/api/[...path]">, method: "GET" | "POST") {
  const { path } = await ctx.params;
  const joined = path.join("/");
  if (!ALLOWED.some((r) => r.method === method && r.pattern.test(joined))) {
    return json(404, "Not found");
  }

  const headers = new Headers();
  // The API rate-limits by this address. Next.js sets X-Forwarded-For to the socket address only when the
  // header is absent, so pass on the last entry: the one added by the nearest trusted reverse proxy, if any.
  // Without such a proxy in front (one that sets or appends this header), a client can forge it.
  const forwardedFor = request.headers.get("x-forwarded-for");
  const clientIp = forwardedFor?.split(",").pop()?.trim();
  if (clientIp) headers.set("X-Forwarded-For", clientIp);
  const lastEventId = request.headers.get("last-event-id");
  if (lastEventId && /^\d{1,6}$/.test(lastEventId)) headers.set("Last-Event-ID", lastEventId);

  let body: string | undefined;
  if (method === "POST") {
    const read = await readCapped(request);
    if (read === null) return json(413, "Request body too large");
    body = read;
    headers.set("Content-Type", "application/json");
  }

  const search = request.nextUrl.searchParams.get("after");
  const query = search && /^-?\d{1,6}$/.test(search) ? `?after=${search}` : "";

  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/api/${joined}${query}`, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal, // closing the browser's SSE connection closes the upstream one too
    });
  } catch {
    return json(502, "Backend unavailable");
  }

  const out = new Headers({ "Cache-Control": "no-store" });
  const contentType = upstream.headers.get("content-type");
  if (contentType) out.set("Content-Type", contentType);
  const retryAfter = upstream.headers.get("retry-after");
  if (retryAfter) out.set("Retry-After", retryAfter);
  if (contentType?.startsWith("text/event-stream")) {
    out.set("Cache-Control", "no-cache, no-transform");
    out.set("X-Accel-Buffering", "no");
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export async function GET(request: NextRequest, ctx: RouteContext<"/api/[...path]">) {
  return forward(request, ctx, "GET");
}

export async function POST(request: NextRequest, ctx: RouteContext<"/api/[...path]">) {
  return forward(request, ctx, "POST");
}
