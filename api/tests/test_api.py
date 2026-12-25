import json

import pytest

from api import main, settings

from .conftest import INBOX, wait_status

EXPECTED_TRIAGE = {"e1": "respond", "e2": "ignore", "e3": "respond", "e4": "notify", "e5": "respond", "e6": "notify"}


def start(client, index: int) -> str:
    r = client.post("/api/threads", json={"email_index": index})
    assert r.status_code == 201, r.text
    return r.json()["thread_id"]


def run_to_completion(client, thread_id: str, decide) -> list[dict]:
    """Resume every interrupt with decide(pending) until the thread is done; return the pending payloads."""
    seen = []
    for _ in range(15):
        state = wait_status(client, thread_id)
        if state["status"] != "waiting":
            assert state["status"] == "done", state
            return seen
        seen.append(state["pending"])
        r = client.post(f"/api/threads/{thread_id}/resume", json=decide(state["pending"]))
        assert r.status_code == 200, r.text
    raise AssertionError("too many interrupts")


def auto_accept(pending: dict) -> dict:
    if pending["type"] == "notify":
        return {"type": "ignore"}
    if "accept" in pending["allowed"]:
        return {"type": "accept"}
    return {"type": "response", "args": "Yes, scanned PDFs are supported."}


def test_health_and_inbox(client):
    assert client.get("/api/health").json()["demo_mode"] is True
    emails = client.get("/api/inbox").json()["emails"]
    assert len(emails) == len(INBOX)
    assert all(e["last_run"] is None for e in emails)
    assert emails[0]["subject"] == INBOX[0]["subject"]


@pytest.mark.parametrize("index", range(len(INBOX)))
def test_each_inbox_email_runs_to_completion(client, index):
    tid = start(client, index)
    run_to_completion(client, tid, auto_accept)
    state = client.get(f"/api/threads/{tid}").json()
    assert state["classification"] == EXPECTED_TRIAGE[INBOX[index]["id"]]
    last = client.get("/api/inbox").json()["emails"][index]["last_run"]
    assert last == {"thread_id": tid, "status": "done", "classification": state["classification"]}


def test_full_inbox_auto_accept_fills_outbox_and_calendar(client):
    for i in range(len(INBOX)):
        run_to_completion(client, start(client, i), auto_accept)
    outbox = client.get("/api/outbox").json()["emails"]
    calendar = client.get("/api/calendar").json()["events"]
    assert {e["to"] for e in outbox} == {"user1@example.com", "user2@example.com", "user3@example.com"}
    assert len(calendar) == 1 and calendar[0]["attendees"] == ["user2@example.com"]
    user3 = next(e for e in outbox if e["to"] == "user3@example.com")
    assert "scanned PDFs are supported" in user3["content"]


def test_edit_flow_updates_outbox_and_memory(client):
    before = client.get("/api/memory").json()["profiles"]["response_preferences"]
    tid = start(client, 0)
    state = wait_status(client, tid)
    assert state["pending"]["action"] == "write_email"
    new_content = "Hi User 1, sure, I will look at it tomorrow morning. Cheers, Alex"
    r = client.post(f"/api/threads/{tid}/resume", json={"type": "edit", "args": {"content": new_content}})
    assert r.status_code == 200
    assert wait_status(client, tid)["status"] == "done"
    outbox = client.get("/api/outbox").json()["emails"]
    assert outbox[-1]["content"] == new_content
    assert outbox[-1]["subject"].startswith("Re: ")
    after = client.get("/api/memory").json()["profiles"]["response_preferences"]
    assert after != before and "I will look at it tomorrow morning" in after
    saved = json.loads((settings.DATA_DIR / "memory.json").read_text())
    assert saved["response_preferences"] == after


def test_edit_meeting_coerces_types_and_updates_calendar_memory(client):
    tid = start(client, 2)
    state = wait_status(client, tid)
    assert state["pending"]["action"] == "schedule_meeting"
    r = client.post(f"/api/threads/{tid}/resume", json={"type": "edit", "args": {
        "duration_minutes": "45", "attendees": "user2@example.com, extra@example.com"}})
    assert r.status_code == 200, r.text
    run_to_completion(client, tid, auto_accept)
    event = client.get("/api/calendar").json()["events"][-1]
    assert event["duration_minutes"] == 45 and event["attendees"] == ["user2@example.com", "extra@example.com"]
    assert "Prefer meetings of 45 minutes" in client.get("/api/memory").json()["profiles"]["calendar_preferences"]


def test_ignore_flow_stops_and_learns_triage(client):
    tid = start(client, 0)
    wait_status(client, tid)
    assert client.post(f"/api/threads/{tid}/resume", json={"type": "ignore"}).status_code == 200
    assert wait_status(client, tid)["status"] == "done"
    assert client.get("/api/outbox").json()["emails"] == []
    triage = client.get("/api/memory").json()["profiles"]["triage_preferences"]
    assert "user1@example.com do not need a reply" in triage
    # the learned rule changes the next triage of the same sender
    tid2 = start(client, 0)
    assert wait_status(client, tid2)["classification"] == "notify"


def test_feedback_then_accept(client):
    tid = start(client, 0)
    wait_status(client, tid)
    r = client.post(f"/api/threads/{tid}/resume",
                    json={"type": "response", "args": "Mention that I am out of office on Monday"})
    assert r.status_code == 200
    state = wait_status(client, tid)
    assert state["pending"]["action"] == "write_email"
    assert "out of office on Monday" in state["pending"]["args"]["content"]
    run_to_completion(client, tid, auto_accept)
    assert "out of office on Monday" in client.get("/api/outbox").json()["emails"][-1]["content"]


def test_notify_reply_with_instructions(client):
    tid = start(client, 3)  # monitoring alert -> notify
    state = wait_status(client, tid)
    assert state["pending"]["type"] == "notify"
    assert client.post(f"/api/threads/{tid}/resume", json={"type": "accept"}).status_code == 422
    r = client.post(f"/api/threads/{tid}/resume", json={"type": "response", "args": "Thanks, I will free some space"})
    assert r.status_code == 200
    run_to_completion(client, tid, auto_accept)
    assert client.get("/api/outbox").json()["emails"][-1]["to"] == "alerts@example.com"


def test_custom_email(client):
    r = client.post("/api/threads", json={"email": {"from": "User 6 <user6@example.com>",
                                                    "subject": "Quick favour", "body": "Can you send me the slides?"}})
    assert r.status_code == 201
    tid = r.json()["thread_id"]
    run_to_completion(client, tid, auto_accept)
    assert client.get("/api/outbox").json()["emails"][-1]["to"] == "user6@example.com"
    assert client.get("/api/inbox").json()["emails"][0]["last_run"] is None


def test_sse_emits_events(client):
    tid = start(client, 2)  # meeting request
    with client.stream("GET", f"/api/threads/{tid}/events") as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        events = []
        for line in resp.iter_lines():
            if line.startswith("data: ") and line != "data: {}":
                events.append(json.loads(line[6:]))
            if events and events[-1]["type"] == "interrupt":
                break
    types = [e["type"] for e in events]
    assert types[0] == "triage" and events[0]["data"]["classification"] == "respond"
    assert "tool_call" in types and "tool_result" in types
    assert events[-1]["data"]["action"] == "schedule_meeting"

    run_to_completion(client, tid, auto_accept)
    with client.stream("GET", f"/api/threads/{tid}/events?after={events[-1]['id']}") as resp:
        body = resp.read().decode()
    assert "event: resume" in body and "event: done" in body and body.rstrip().endswith("event: end\ndata: {}")


def test_sse_last_event_id_replays_only_new_events(client):
    tid = start(client, 1)
    wait_status(client, tid)
    with client.stream("GET", f"/api/threads/{tid}/events", headers={"Last-Event-ID": "0"}) as resp:
        body = resp.read().decode()
    assert "event: triage" not in body and "event: done" in body


@pytest.mark.parametrize("payload", [
    {},
    {"email_index": -1},
    {"email_index": "x"},
    {"email_index": 0, "email": {"from": "a@example.com", "subject": "s", "body": "b"}},
    {"email": {"from": "not-an-address", "subject": "s", "body": "b"}},
    {"email": {"from": "a@example.com", "subject": "", "body": "b"}},
    {"email": {"from": "a@example.com", "subject": "s", "body": "b", "evil": 1}},
    {"email_index": 0, "extra": True},
])
def test_invalid_create_rejected(client, payload):
    r = client.post("/api/threads", json=payload)
    assert r.status_code == 422
    assert "Traceback" not in r.text


def test_invalid_inputs_rejected(client):
    assert client.post("/api/threads", json={"email_index": 999}).status_code == 404
    assert client.get("/api/threads/not-a-uuid").status_code == 422
    assert client.get("/api/threads/00000000-0000-1000-8000-000000000000").status_code == 422  # uuid1
    assert client.get("/api/threads/2f1b6c1e-8f3a-4c55-9a4e-2b7d1c9e0f11").status_code == 404
    assert client.post("/api/threads", content="{not json", headers={"content-type": "application/json"}).status_code == 422
    big = {"email": {"from": "a@example.com", "subject": "s", "body": "x" * (settings.MAX_BODY_BYTES + 10)}}
    assert client.post("/api/threads", json=big).status_code == 413

    tid = start(client, 0)
    wait_status(client, tid)
    url = f"/api/threads/{tid}/resume"
    assert client.post(url, json={"type": "launch"}).status_code == 422
    assert client.post(url, json={"type": "edit", "args": "text"}).status_code == 422
    assert client.post(url, json={"type": "edit", "args": {"bcc": "x@example.com"}}).status_code == 422
    assert client.post(url, json={"type": "edit", "args": {"to": "nope"}}).status_code == 422
    assert client.post(url, json={"type": "response", "args": "  "}).status_code == 422
    assert client.post(url, json={"type": "accept"}).status_code == 200
    wait_status(client, tid, ("done",))
    assert client.post(url, json={"type": "accept"}).status_code == 409


def test_cors_only_allows_configured_origin(client):
    ok = client.options("/api/inbox", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options("/api/inbox", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers
    r = client.get("/api/inbox", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_docs_disabled_in_demo_mode(client):
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404


def test_security_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_rate_limit(client):
    old = main.limiter.per_minute
    main.limiter.per_minute = 5
    try:
        codes = [client.get("/api/health").status_code for _ in range(7)]
    finally:
        main.limiter.per_minute = old
        main.limiter.reset()
    assert codes[:5] == [200] * 5 and codes[-1] == 429


def test_thread_cap_evicts_oldest(client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_THREADS", 3)
    ids = []
    for _ in range(4):
        ids.append(start(client, 1))  # newsletter: finishes right away
        wait_status(client, ids[-1])
    assert client.get(f"/api/threads/{ids[0]}").status_code == 404
    assert client.get(f"/api/threads/{ids[-1]}").status_code == 200
    assert len(main.runner.threads) <= 3


def test_evals_endpoint(client):
    path = settings.EVALS_RESULTS_PATH
    if path.exists():
        path.unlink()
    assert client.get("/api/evals").status_code == 404
    path.write_text(json.dumps({"mode": "demo", "triage": {"correct": 1, "total": 1}}))
    assert client.get("/api/evals").json()["mode"] == "demo"


def test_reset_clears_data(client):
    run_to_completion(client, start(client, 0), auto_accept)
    assert client.get("/api/outbox").json()["emails"]
    assert client.post("/api/reset").status_code == 200
    assert client.get("/api/outbox").json()["emails"] == []
    assert client.get("/api/inbox").json()["emails"][0]["last_run"] is None


def test_stale_resume_is_not_applied_to_the_next_interrupt(client):
    tid = start(client, 2)  # meeting request: schedule_meeting, then the confirmation email
    first = wait_status(client, tid)
    assert first["pending"]["action"] == "schedule_meeting"
    answer = {"type": "accept", "interrupt_id": first["pending_id"]}
    assert client.post(f"/api/threads/{tid}/resume", json=answer).status_code == 200
    second = wait_status(client, tid)
    assert second["pending"]["action"] == "write_email"
    # the same answer sent again (double click, client retry) must not accept the email
    assert client.post(f"/api/threads/{tid}/resume", json=answer).status_code == 409
    assert json.loads((settings.DATA_DIR / "calendar.json").read_text())[-1]["subject"]
    assert not (settings.DATA_DIR / "outbox.json").exists()
    assert client.get(f"/api/threads/{tid}").json()["status"] == "waiting"
