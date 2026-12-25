"""Runs graph threads in worker threads and records their progress as a list of events.

Each thread keeps an append-only event list (triage, tool_call, tool_result, interrupt, resume,
memory_update, done, error). The SSE endpoint replays it and then waits for new events.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from src.email_agent.graph import build_graph
from src.email_agent.memory import DEFAULTS, NAMESPACE, get_memory, load_store, save_store

from . import settings

log = logging.getLogger("email_agent.api")

TERMINAL = ("done", "error")
MAX_TEXT = 4000


class ThreadLimitError(Exception):
    """Every stored thread is still running, so none can be evicted."""


@dataclass
class ThreadRecord:
    id: str
    email: dict
    email_index: int | None
    created: float = field(default_factory=time.time)
    status: str = "running"
    classification: str | None = None
    pending: dict | None = None
    pending_id: int | None = None  # id of the 'interrupt' event that `pending` came from
    events: list[dict] = field(default_factory=list)
    call_names: dict[str, str] = field(default_factory=dict)
    subscribers: set = field(default_factory=set)  # {(loop, asyncio.Event)}

    @property
    def config(self) -> dict:
        return {"configurable": {"thread_id": self.id}, "recursion_limit": 40}


def _clip(value: Any) -> Any:
    if isinstance(value, str):
        return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + "…"
    if isinstance(value, dict):
        return {k: _clip(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v) for v in value]
    return value


class AgentRunner:
    def __init__(self):
        self.lock = threading.RLock()
        self.store_lock = threading.Lock()
        self.store = load_store(str(settings.MEMORY_PATH))
        self.checkpointer = InMemorySaver()
        self.graph = build_graph(self.store, self.checkpointer)
        self.threads: OrderedDict[str, ThreadRecord] = OrderedDict()
        self.pool = ThreadPoolExecutor(max_workers=settings.MAX_WORKERS, thread_name_prefix="agent")

    # ------------------------------------------------------------------ events
    def emit(self, rec: ThreadRecord, kind: str, data: dict | None = None, status: str | None = None) -> None:
        with self.lock:
            if status:
                rec.status = status
            if kind == "interrupt":
                rec.pending_id = len(rec.events)
            rec.events.append({"id": len(rec.events), "type": kind, "ts": time.time(), "data": _clip(data or {})})
            subscribers = list(rec.subscribers)
        for loop, event in subscribers:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:  # loop closed: the client is gone
                pass

    def snapshot(self, rec: ThreadRecord, start: int) -> tuple[list[dict], str]:
        with self.lock:
            return list(rec.events[start:]), rec.status

    # ------------------------------------------------------------------ threads
    def get(self, thread_id: str) -> ThreadRecord | None:
        with self.lock:
            return self.threads.get(thread_id)

    def create(self, email: dict, email_index: int | None) -> ThreadRecord:
        with self.lock:
            while len(self.threads) >= settings.MAX_THREADS:
                oldest = next((t for t in self.threads.values() if t.status != "running"), None)
                if oldest is None:
                    raise ThreadLimitError
                self._drop(oldest.id)
            rec = ThreadRecord(id=str(uuid.uuid4()), email=email, email_index=email_index)
            self.threads[rec.id] = rec
        self.pool.submit(self._run, rec, {"email": email})
        return rec

    def resume(self, rec: ThreadRecord, answer: dict, expected: dict | None = None) -> bool:
        """Resume a waiting thread. Returns False if it is no longer waiting on `expected` (a concurrent
        request already answered it), so one interrupt is never resumed twice."""
        with self.lock:
            if rec.status != "waiting" or rec.pending is None or (expected is not None and rec.pending is not expected):
                return False
            rec.pending = None
            rec.status = "running"
        self.emit(rec, "resume", {"type": answer["type"], "args": answer.get("args")})
        self.pool.submit(self._run, rec, Command(resume=answer))
        return True

    def _drop(self, thread_id: str) -> None:
        self.threads.pop(thread_id, None)
        try:
            self.checkpointer.delete_thread(thread_id)
        except Exception:  # pragma: no cover - best effort cleanup
            log.exception("could not delete checkpoint for thread")

    def any_running(self) -> bool:
        with self.lock:
            return any(t.status == "running" for t in self.threads.values())

    def reset(self) -> None:
        with self.lock:
            for tid in list(self.threads):
                self._drop(tid)
        with self.store_lock:
            for key, default in DEFAULTS.items():
                self.store.put(NAMESPACE, key, {"text": default})
            for name in ("outbox.json", "calendar.json", "memory.json"):
                path = settings.DATA_DIR / name
                if path.exists():
                    path.unlink()

    def memory(self) -> dict[str, str]:
        return {key: get_memory(self.store, key) for key in DEFAULTS}

    # ------------------------------------------------------------------ worker
    def _run(self, rec: ThreadRecord, graph_input: Any) -> None:
        before = self.memory()
        try:
            for chunk in self.graph.stream(graph_input, rec.config, stream_mode="updates"):
                for node, update in chunk.items():
                    self._on_update(rec, node, update)
            state = self.graph.get_state(rec.config)
            if state.interrupts:
                payload = _clip(state.interrupts[0].value)
                with self.lock:
                    rec.pending = payload
                self.emit(rec, "interrupt", payload, status="waiting")
            else:
                self._memory_event(rec, before)
                self.emit(rec, "done", {"classification": rec.classification}, status="done")
                return
        except Exception:
            log.exception("agent run failed")
            self.emit(rec, "error", {"message": "The agent failed while processing this email."}, status="error")
        finally:
            with self.store_lock:
                try:
                    save_store(self.store, str(settings.MEMORY_PATH))
                except OSError:
                    log.exception("could not save memory")
        self._memory_event(rec, before)

    def _memory_event(self, rec: ThreadRecord, before: dict) -> None:
        after = self.memory()
        changed = [k for k in after if after[k] != before.get(k)]
        if changed:
            self.emit(rec, "memory_update", {"keys": changed})

    def _on_update(self, rec: ThreadRecord, node: str, update: Any) -> None:
        if node == "__interrupt__":
            return  # reported once the stream stops, from the saved state
        if not isinstance(update, dict):
            return
        if node == "triage" and "classification" in update:
            with self.lock:
                rec.classification = update["classification"]
            self.emit(rec, "triage", {"classification": update["classification"]})
        for msg in update.get("messages") or []:
            if isinstance(msg, AIMessage):
                for call in msg.tool_calls:
                    rec.call_names[call["id"]] = call["name"]
                    self.emit(rec, "tool_call", {"name": call["name"], "args": call["args"]})
            elif isinstance(msg, ToolMessage):
                self.emit(rec, "tool_result", {"name": rec.call_names.get(msg.tool_call_id, "tool"),
                                               "content": str(msg.content)})

    # ------------------------------------------------------------------ views
    def state(self, rec: ThreadRecord) -> dict:
        values = self.graph.get_state(rec.config).values or {}
        messages = []
        for m in values.get("messages", []):
            role = "human" if isinstance(m, HumanMessage) else "ai" if isinstance(m, AIMessage) else \
                "tool" if isinstance(m, ToolMessage) else "other"
            item = {"role": role, "content": str(m.content)}
            if isinstance(m, AIMessage) and m.tool_calls:
                item["tool_calls"] = [{"name": c["name"], "args": c["args"]} for c in m.tool_calls]
            messages.append(item)
        with self.lock:
            return _clip({
                "id": rec.id, "email": rec.email, "email_index": rec.email_index, "created": rec.created,
                "status": rec.status, "classification": rec.classification, "pending": rec.pending,
                "pending_id": rec.pending_id if rec.pending is not None else None,
                "events": len(rec.events), "messages": messages,
            })

    def latest_by_index(self) -> dict[int, ThreadRecord]:
        with self.lock:
            out = {}
            for rec in self.threads.values():  # insertion order: newest wins
                if rec.email_index is not None:
                    out[rec.email_index] = rec
            return out


def sse_format(event: dict) -> str:
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


async def wait_for(event: asyncio.Event, timeout: float) -> bool:
    try:
        await asyncio.wait_for(event.wait(), timeout)
        return True
    except TimeoutError:
        return False
