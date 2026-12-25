"""Deterministic, scripted stand-in for a chat model (used when DEMO_MODE=1).

No network and no API key. It implements only the surface that the graph uses:

    llm.with_structured_output(Router, method="function_calling").with_retry(...).invoke(messages) -> Router
    llm.bind_tools(tools, tool_choice="required").invoke(messages)                              -> AIMessage(tool_calls)
    llm.invoke(prompt)                                                                           -> AIMessage(text)

Decisions are keyword rules over the (English) email, so the demo is reproducible.
It shows the mechanics of the agent (triage, tool calls, human approval, memory updates); it says
nothing about the quality of a real model.
"""
from __future__ import annotations

import ast
import re
from datetime import date
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

IGNORE_WORDS = ("newsletter", "unsubscribe", "discount", "% off", "promo", "deals", "sale ends")
NOTIFY_WORDS = ("alert", "invoice", "sign-in", "new login", "security notice", "no action required",
                "no immediate action", "fyi", "noreply", "monitor")
MEETING_WORDS = ("meeting", "meet ", " call", "slot", "agenda")
UNKNOWN_FACT_WORDS = ("api", "link", "documentation", "version", "accept", "support", "credentials", "password")
REVIEW_WORDS = ("review", "sign-off", "approve", "approval")

WEEKDAYS = {
    "Monday": ("monday",), "Tuesday": ("tuesday",), "Wednesday": ("wednesday",),
    "Thursday": ("thursday",), "Friday": ("friday",),
}
CANDIDATE_TIMES = ("10:00", "11:00", "12:00", "15:00", "16:00", "17:00")
MAX_LEARNED_LINES = 12


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def _text(m: Any) -> str:
    return m.content if isinstance(m, BaseMessage) else str(m)


def _field(email_text: str, name: str) -> str:
    m = re.search(rf"^{name}: ?(.*)$", email_text, re.M)
    return m.group(1).strip() if m else ""


def _address(sender: str) -> str:
    m = re.search(r"<([^>]+)>", sender)
    return (m.group(1) if m else sender).strip()


def _first_name(sender: str) -> str:
    name = sender.split("<")[0].strip().strip('"')
    if not name or "@" in name:
        return "there"
    if re.fullmatch(r"User \d+", name):  # generic placeholder senders ("User 1") keep their full name
        return name
    return name.split()[0]


def _body(email_text: str) -> str:
    return email_text.split("\n\n", 1)[1] if "\n\n" in email_text else email_text


def classify(email_text: str, triage_rules: str = "") -> tuple[str, str]:
    """Return (classification, reasoning) for an email rendered by graph.format_email."""
    sender = _address(_field(email_text, "From")).lower()
    rules = triage_rules.lower()
    # Rules learned from the human take precedence (written by DemoChatModel._update_profile)
    if sender and f"emails from {sender} should get a reply" in rules:
        return "respond", f"Learned rule: the user replies to {sender}."
    if sender and f"emails from {sender} do not need a reply" in rules:
        return "notify", f"Learned rule: emails from {sender} need no reply."
    low = email_text.lower()
    if _has(low, IGNORE_WORDS):
        return "ignore", "Looks like a newsletter or promotion."
    if _has(low, NOTIFY_WORDS):
        return "notify", "Automated alert, invoice or security notice: worth knowing, no reply needed."
    return "respond", "A direct request or question addressed to the user."


class _Bound:
    """Result of with_structured_output / bind_tools; supports .with_retry() as a no-op."""

    def __init__(self, fn):
        self._fn = fn

    def with_retry(self, *args, **kwargs) -> _Bound:
        return self

    def invoke(self, messages, *args, **kwargs):
        return self._fn(messages)


class DemoChatModel:
    def __init__(self, user_name: str = "Alex"):
        self.user_name = user_name

    # ----------------------------------------------------------------- plain text
    def invoke(self, prompt, *args, **kwargs) -> AIMessage:
        text = prompt if isinstance(prompt, str) else "\n".join(_text(m) for m in prompt)
        return AIMessage(content=self._update_profile(text))

    # ---------------------------------------------------------------- triage
    def with_structured_output(self, schema, **kwargs) -> _Bound:
        def run(messages):
            system = next((_text(m) for m in messages if isinstance(m, SystemMessage)), "")
            human = next((_text(m) for m in messages if isinstance(m, HumanMessage)), "")
            classification, reasoning = classify(human, system)
            return schema(reasoning=reasoning, classification=classification)

        return _Bound(run)

    # ---------------------------------------------------------------- agent
    def bind_tools(self, tools, **kwargs) -> _Bound:
        return _Bound(self._next_action)

    def _next_action(self, messages: list) -> AIMessage:
        name, args = self._decide(messages)
        call_id = f"call_{len(messages)}_{name}"
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])

    @staticmethod
    def _history(messages: list) -> list[tuple[str, dict, str]]:
        """[(tool name, args, tool result)] in order, from AIMessage tool calls + ToolMessages."""
        results = {m.tool_call_id: _text(m) for m in messages if isinstance(m, ToolMessage)}
        out = []
        for m in messages:
            if isinstance(m, AIMessage):
                for c in m.tool_calls:
                    out.append((c["name"], c["args"], results.get(c["id"], "")))
        return out

    def _decide(self, messages: list) -> tuple[str, dict]:
        system = next((_text(m) for m in messages if isinstance(m, SystemMessage)), "")
        request = next((_text(m) for m in messages if isinstance(m, HumanMessage)), "")
        email_text = request.split("\n\n", 1)[1] if request.startswith("Respond to this email") else request
        instructions = ""
        if "\n\nUser instructions:" in email_text:
            email_text, instructions = email_text.split("\n\nUser instructions:", 1)
            instructions = instructions.strip()
        hist = self._history(messages)
        names = [h[0] for h in hist]
        body_low = _body(email_text).lower()
        subject_low = _field(email_text, "Subject").lower()
        if len(hist) > 12:
            return "Done", {"done": True}

        # Meeting requests: today -> availability -> schedule_meeting -> confirmation email -> Done
        if _has(f" {subject_low} {body_low} ", MEETING_WORDS):
            if "today" not in names:
                return "today", {}
            days = next(r for n, _, r in hist if n == "today")
            if "check_calendar_availability" not in names:
                return "check_calendar_availability", {"day": self._pick_day(days, body_low)}
            meeting = self._last(hist, "schedule_meeting")
            if meeting is None or not meeting[2].startswith("Meeting '"):
                if meeting and meeting[2].startswith("User chose to ignore"):
                    return "Done", {"done": True}
                avail = self._last(hist, "check_calendar_availability")
                attempt = names.count("schedule_meeting")
                return "schedule_meeting", self._meeting_args(email_text, system, avail, attempt)
            return self._email_step(hist, email_text, self._confirmation(email_text, meeting[2]))

        # Questions about facts the assistant cannot know: ask the user first
        if "?" in body_low and _has(body_low, UNKNOWN_FACT_WORDS) and not instructions:
            question = self._last(hist, "Question")
            if question is None:
                return "Question", {"content": (
                    f"{_first_name(_field(email_text, 'From'))} is asking: \"{_body(email_text).strip()[:200]}\" "
                    "I cannot verify this from the email. What should I answer?")}
            answer = question[2].removeprefix("User feedback:").strip()
            if question[2].startswith("User chose to ignore") or not answer:
                return "Done", {"done": True}
            return self._email_step(hist, email_text, self._answer_reply(email_text, answer))

        return self._email_step(hist, email_text, self._generic_reply(email_text, instructions))

    # ------------------------------------------------------------- steps / helpers
    @staticmethod
    def _last(hist, name):
        found = [h for h in hist if h[0] == name]
        return found[-1] if found else None

    def _email_step(self, hist, email_text: str, content: str) -> tuple[str, dict]:
        last = self._last(hist, "write_email")
        if last and (last[2].startswith("Email sent") or last[2].startswith("User chose to ignore")):
            return "Done", {"done": True}
        if last and last[2].startswith("User feedback:"):
            feedback = last[2].removeprefix("User feedback:").strip()
            content = self._apply_feedback(last[1].get("content", content), feedback)
        subject = _field(email_text, "Subject")
        return "write_email", {
            "to": _address(_field(email_text, "From")),
            "subject": subject if subject.lower().startswith("re:") else f"Re: {subject}",
            "content": content,
        }

    def _sign(self, text: str, name: str) -> str:
        return f"Hi {name},\n\n{text}\n\nBest regards,\n{self.user_name}"

    def _generic_reply(self, email_text: str, instructions: str) -> str:
        name = _first_name(_field(email_text, "From"))
        if instructions:
            return self._sign(f"Thanks for your message. {instructions.rstrip('.')}.", name)
        if _has(email_text.lower(), REVIEW_WORDS):
            return self._sign("Thanks for sending this over. I will review it and send you my feedback "
                              "before the deadline.", name)
        return self._sign("Thanks for your email. I have noted your request and will get back to you shortly.", name)

    def _answer_reply(self, email_text: str, answer: str) -> str:
        name = _first_name(_field(email_text, "From"))
        if _has(answer.lower(), ("best judgment", "best judgement", "proceed")):
            return self._sign("Thanks for your question. I will check the details and get back to you shortly.", name)
        return self._sign(f"Thanks for your question. {answer.rstrip('.')}.", name)

    def _confirmation(self, email_text: str, meeting_result: str) -> str:
        name = _first_name(_field(email_text, "From"))
        m = re.search(r"scheduled on (\S+) at (\S+) for (\d+) min", meeting_result)
        if not m:
            return self._sign("I have scheduled the meeting. You will receive a calendar invitation.", name)
        day, start, minutes = m.groups()
        try:
            weekday = date.fromisoformat(day).strftime("%A") + " "
        except ValueError:
            weekday = ""
        return self._sign(f"I have scheduled a {minutes}-minute meeting on {weekday}{day} at {start}. "
                          "You will receive a calendar invitation.", name)

    @staticmethod
    def _apply_feedback(content: str, feedback: str) -> str:
        low = feedback.lower()
        if _has(low, ("short", "brief", "concise")):
            lines = [line for line in content.split("\n") if line.strip()]
            return "\n\n".join([lines[0], lines[1], "\n".join(lines[-2:])]) if len(lines) >= 4 else content
        parts = content.rsplit("\n\nBest regards,", 1)
        extra = feedback.rstrip(".") + "."
        return f"{parts[0]}\n\n{extra}\n\nBest regards,{parts[1]}" if len(parts) == 2 else f"{content}\n\n{extra}"

    @staticmethod
    def _pick_day(today_output: str, body_low: str) -> str:
        days = []
        for line in today_output.splitlines()[1:]:  # never today
            parts = line.split()
            if len(parts) == 2 and parts[1] in WEEKDAYS:
                days.append((parts[0], parts[1]))
        wanted = [d for d, w in days if _has(body_low, WEEKDAYS[w])]
        if wanted:
            return wanted[0]
        return days[0][0] if days else date.today().isoformat()

    @staticmethod
    def _meeting_args(email_text: str, system: str, avail, attempt: int) -> dict:
        body_low = _body(email_text).lower()
        m = re.search(r"(\d{2,3})[\s-]*min", body_low)
        learned = re.search(r"prefer meetings of (\d{2,3}) minutes", system.lower())
        minutes = int(m.group(1)) if m else int(learned.group(1)) if learned else 30
        day = avail[1].get("day") if avail else date.today().isoformat()
        booked = set(re.findall(r"(\d{2}:\d{2}) \(", avail[2])) if avail else set()
        free = [t for t in CANDIDATE_TIMES if t not in booked] or list(CANDIDATE_TIMES)
        subject = _field(email_text, "Subject") or "Meeting"
        return {
            "attendees": [_address(_field(email_text, "From"))],
            "subject": subject,
            "duration_minutes": minutes,
            "day": day,
            "start_time": free[min(attempt, len(free) - 1)],
        }

    # ------------------------------------------------------------- memory updates
    def _update_profile(self, prompt: str) -> str:
        current = re.search(r"Current profile:\n(.*?)\n\nNew evidence from the user:\n", prompt, re.S)
        evidence = re.search(r"New evidence from the user:\n(.*?)\n\nRewrite the profile", prompt, re.S)
        if not current or not evidence:
            return "OK"
        profile, ev = current.group(1).strip(), evidence.group(1).strip()
        lesson = self._lesson(ev)
        if not lesson or lesson in profile:
            return profile
        base, learned = profile.split("\nLearned from feedback:\n", 1) if "\nLearned from feedback:\n" in profile \
            else (profile, "")
        lines = [ln for ln in learned.splitlines() if ln.strip()] + [f"- {lesson}"]
        return f"{base}\nLearned from feedback:\n" + "\n".join(lines[-MAX_LEARNED_LINES:])

    @staticmethod
    def _lesson(ev: str) -> str:
        sender = _address(_field(ev, "From")).lower()
        if ev.startswith("The user wanted to REPLY") and sender:
            return f"Emails from {sender} should get a reply."
        if ev.startswith("The user dismissed the proposed") and sender:
            return f"Emails from {sender} do not need a reply."
        m = re.match(r"The user edited the proposed (\w+)\.\nBefore: (.*)\nAfter: (.*)", ev, re.S)
        if m:
            tool = m.group(1)
            try:
                before, after = ast.literal_eval(m.group(2)), ast.literal_eval(m.group(3))
            except (ValueError, SyntaxError):
                return f"The user edits proposed {tool} actions; double-check them."
            changed = [k for k in after if before.get(k) != after.get(k)]
            if tool == "schedule_meeting":
                if "duration_minutes" in changed:
                    return f"Prefer meetings of {after['duration_minutes']} minutes."
                if "start_time" in changed:
                    return f"Prefer meetings starting around {after['start_time']}."
                if "day" in changed:
                    return "Double-check the proposed meeting day with the requester's constraints."
                return "The user adjusts meeting details; keep proposals simple."
            if "content" in changed:
                snippet = " ".join(str(after["content"]).split())[:160]
                return f"Write replies in the user's own style, e.g.: \"{snippet}\""
            if "subject" in changed:
                return f"Preferred subject style, e.g.: \"{str(after['subject'])[:80]}\""
            if "to" in changed:
                return "Confirm the recipient before sending replies."
            return "The user adjusts drafted replies; keep them short."
        m = re.match(r"Feedback on the proposed \w+ .*?: (.*)$", ev, re.S)
        if m and m.group(1).strip():
            return f"User feedback: {' '.join(m.group(1).split())[:160]}"
        return ""
