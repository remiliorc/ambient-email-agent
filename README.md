# Ambient email agent (LangGraph)

An email assistant that runs in the background over an inbox: it **triages** every message,
**drafts replies and schedules meetings**, and **asks a human before acting**. Every correction
the human makes is turned into **long-term memory**, so the assistant adapts to the user's style.

Built after the LangChain Academy course *Ambient Agents with LangGraph*. Runs on any
OpenAI-compatible LLM endpoint; tested with a local Ollama serving `gpt-oss:120b-cloud`.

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

## Run

```bash
pip install -r requirements.txt
# optional: LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, USER_NAME (defaults: local Ollama, gpt-oss:120b-cloud, "Alex")

python run.py           # interactive: approve / edit / ignore / give feedback
python run.py --auto    # demo: accept every proposed action
python -m evals.run_evals
```

## Evaluation

`evals/dataset.json` holds 10 labelled emails (Spanish). The eval runs the real graph and stops at
the first human-approval request, so nothing is executed.

| Metric | Result |
|---|---|
| Triage accuracy | 10/10 |
| First action (write_email / schedule_meeting / Question) | 5/5 |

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
