# Ambient email agent (LangGraph)

An email assistant that runs in the background over an inbox: it **triages** every message,
**drafts replies and schedules meetings**, and **asks a human before acting**. Every correction
the human makes is turned into **long-term memory**, so the assistant adapts to the user's style.

Built after the LangChain Academy course *Ambient Agents with LangGraph*. Runs on any
OpenAI-compatible LLM endpoint (e.g. a local Ollama server); the eval numbers below were measured
with a `gpt-oss` 120B model served through Ollama. A **web UI** and a **demo mode** (scripted model, no LLM
or API key needed) are described [below](#web-ui).

**Live demo:** <https://ambient-email-agent.vercel.app> (demo mode: scripted model, fictitious data,
no real email is sent). Front end on Vercel, API on Google Cloud Run; it may take a few seconds to
wake up. Use *Reset demo data* to start over.

![Approval request in the web UI](docs/screenshots/thread-approval.png)

## Architecture

```
START -> triage --ignore--> END
                --notify--> triage_interrupt --(human: ignore)--> END
                                             --(human: reply)---> llm_call
                --respond-> llm_call <-> interrupt_handler   (human approves actions)
                                    \-> END   (Done tool)
```

| Piece | What it does |
|---|---|
| `triage` | Structured output (`ignore` / `notify` / `respond`) driven by the learned *triage preferences* |
| `llm_call` | Tool-calling agent: `write_email`, `schedule_meeting`, `check_calendar_availability`, `today`, `Question`, `Done` |
| `interrupt_handler` | `interrupt()` before sending an email, booking a meeting or asking a question. Human can **accept**, **edit**, **ignore** or give **feedback** |
| Memory | LangGraph `Store` with three profiles (triage, response, calendar). Edits, dismissals and feedback are rewritten into the profiles by the LLM and persisted to `data/memory.json` |
| Checkpointer | `InMemorySaver`, so a paused thread resumes exactly where it stopped |

Tools are **mocks** that write to `data/outbox.json` and `data/calendar.json`, so the demo never
sends real email.

All names and addresses in the sample data, evals and tests ("User 1", `user1@example.com`, ...) are
fictitious placeholders on reserved example domains (`example.com` / `example.org` / `example.net`).

## Run (CLI)

```bash
pip install -r requirements.txt
# LLM settings come from env vars: LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, USER_NAME (default "Alex")
# or set DEMO_MODE=1 to use the scripted demo model (no LLM, no key, no network)

python run.py           # interactive: approve / edit / ignore / give feedback
python run.py --auto    # demo: accept every proposed action
python -m evals.run_evals                          # print the metrics
python -m evals.run_evals --json evals/results.json  # ...and write them for the web UI
```

## Evaluation

`evals/dataset.json` holds 10 labelled emails (English). The eval runs the real graph and stops at
the first human-approval request, so nothing is executed.

| Metric | Result |
|---|---|
| Triage accuracy | 10/10 in each of 3 runs |
| First action (write_email / schedule_meeting / Question) | 5/5, 5/5 and 4/5 in 3 runs |

Measured with a `gpt-oss` 120B model served through Ollama, 3 independent runs on the current
(English) dataset. In the 4/5 run the agent finished the "call with the client" case without
proposing any action. Demo mode results are not meaningful: the scripted model was written for this data.

Notes, to read the numbers honestly:
- It is a small dataset; it checks behaviour, not statistical performance.
- Two labels were set to `Question` on purpose: for questions about the user's own systems the
  agent is required to ask instead of inventing an answer. One "propose a slot" case accepts
  either booking a meeting or proposing it by email.

## What I learned / design choices
- **One approved action per step.** After `interrupt()` resumes, LangGraph re-runs the node from the
  top; handling a second approval in the same step would replay the first action's side effects.
- **Retry on structured output.** Some models occasionally call the router tool with a wrong name;
  `with_retry` makes triage robust.
- **Memory updates are minimal rewrites**, not appends, so the profiles stay short.

## Web UI

A Next.js front end over a FastAPI backend that runs the same graph. You pick an email, watch the
agent work live (triage, tool calls, results) and answer its approval requests from the browser.

```mermaid
flowchart LR
    B[Browser] -->|same origin /api/*| W["Next.js (web/)<br/>pages + Route Handler proxy"]
    W -->|"API_URL (server side only)<br/>JSON + SSE streamed through"| A["FastAPI (api/)"]
    A -->|worker threads, graph.stream| G["LangGraph graph<br/>(src/email_agent)"]
    G --> L{"get_llm()"}
    L -->|DEMO_MODE=1| D["Scripted demo model<br/>api/demo_llm.py"]
    L -->|DEMO_MODE=0| O["Any OpenAI-compatible endpoint<br/>LLM_BASE_URL / LLM_MODEL / LLM_API_KEY"]
    G --> F[("AGENT_DATA_DIR<br/>outbox.json, calendar.json, memory.json")]
```

| Page | What it shows |
|---|---|
| `/inbox` | The emails, a **Run agent** button, and the triage / status badges of the last run |
| `/threads/[id]` | Live timeline over Server-Sent Events, plus the approval card: **Accept**, **Edit** (a form with the action's fields), **Ignore** or **Feedback**. A `Question` gets an answer box; a `notify` email gets **Ignore** / **Reply with instructions** |
| `/outbox` | Emails sent and meetings booked (mock tools, local JSON files) |
| `/memory` | The three learned preference profiles, marked when they differ from the defaults |
| `/evals` | The results file written by `run_evals --json`, if present |

API (all under `/api`): `GET health`, `GET inbox`, `POST threads` (`{email_index}` or `{email}`),
`GET threads/{id}`, `GET threads/{id}/events` (SSE: `triage`, `tool_call`, `tool_result`,
`interrupt`, `resume`, `memory_update`, `done`, `error`), `POST threads/{id}/resume`
(`{type: accept|edit|ignore|response, args, interrupt_id}`; `interrupt_id`, the id of the
`interrupt` event being answered, is optional and makes a repeated or stale answer fail with 409), `GET memory`, `GET outbox`, `GET calendar`,
`GET evals`, `POST reset` (DEMO_MODE only).

### Run with Docker Compose

```bash
docker compose up --build        # http://localhost:3000, DEMO_MODE=1 by default
```

Only the web container publishes a port (bound to `127.0.0.1`); the API is reachable only through
the Next.js proxy. Agent data lives in the `agent-data` volume. In demo mode the API container
writes demo eval results on first start so the Evals page has something to show (they are
labelled as coming from the scripted model).

### Dev mode

```bash
# terminal 1: API
python -m venv .venv && . .venv/bin/activate
pip install -r api/requirements-dev.txt
DEMO_MODE=1 uvicorn api.main:app --reload --port 8000

# terminal 2: web
cd web && npm ci
API_URL=http://localhost:8000 npm run dev    # http://localhost:3000
```

Checks: `ruff check .`, `DEMO_MODE=1 pytest api/tests`, and in `web/`: `npm run lint`,
`npm run typecheck`, `npm run build`, `npm run e2e` (Playwright starts both servers; build first).

### DEMO_MODE vs real mode

| | `DEMO_MODE=1` | `DEMO_MODE=0` |
|---|---|---|
| Model | `api/demo_llm.py`: deterministic keyword rules over the email | `ChatOpenAI` against `LLM_BASE_URL` with `LLM_MODEL` / `LLM_API_KEY` |
| Network / key | none | any OpenAI-compatible endpoint (e.g. a local Ollama server) |
| Use | UI demo, tests, CI | the real assistant |
| Extras | banner in the UI, `POST /api/reset`, API docs disabled | API docs at `/api/docs` |

The demo model only reproduces the *mechanics* (triage, tool calls, approvals, memory rewrites) so
the UI can be tried without a model. Its eval scores are meaningless as a quality measure: it was
written to handle the demo data.

Configuration is through environment variables only; see `.env.example` (placeholders).

### Security notes

- Pydantic validation on every body (unknown fields rejected), 16 KB body cap, thread ids must be
  UUIDv4, edits are checked against the proposed action's fields and types.
- CORS limited to `WEB_ORIGIN`; per-IP in-memory rate limit; at most `MAX_THREADS` (50) runs kept,
  oldest finished ones evicted; generic error messages, no stack traces.
- The browser never talks to the API directly: a Route Handler proxies an allow-list of paths.
- Containers run as non-root users; images are scanned with Trivy in CI, secrets with gitleaks.

### Screenshots

Taken from the live demo (demo mode, fictitious data).

| | |
|---|---|
| ![Inbox](docs/screenshots/inbox.png) | ![Approval request](docs/screenshots/thread-approval.png) |
| **Inbox**: run the agent on any email | **Approval**: the agent proposes an action and waits |
| ![Outbox](docs/screenshots/outbox.png) | ![Memory](docs/screenshots/memory.png) |
| **Outbox**: sent emails and booked meetings | **Memory**: preferences learned from your edits |
| ![Finished run](docs/screenshots/thread-done.png) | ![Evals](docs/screenshots/evals.png) |
| **Finished run**: full live timeline | **Evals**: triage and first-action checks |
