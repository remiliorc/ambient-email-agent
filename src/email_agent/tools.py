"""Mock email/calendar tools. They write to local JSON files instead of real services,
so the agent can be run safely as a demo."""
import json
import os
import threading
from datetime import date, timedelta

from langchain_core.tools import tool
from pydantic import BaseModel, Field

DATA_DIR = os.getenv("AGENT_DATA_DIR", "data")
_WRITE_LOCK = threading.Lock()  # the web API may run several threads at once


def _append(file: str, record: dict) -> None:
    path = os.path.join(DATA_DIR, file)
    with _WRITE_LOCK:
        items = json.load(open(path)) if os.path.exists(path) else []
        items.append(record)
        with open(path, "w") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)


@tool
def write_email(to: str, subject: str, content: str) -> str:
    """Write and send an email reply."""
    _append("outbox.json", {"to": to, "subject": subject, "content": content})
    return f"Email sent to {to} with subject '{subject}'"


@tool
def schedule_meeting(attendees: list[str], subject: str, duration_minutes: int, day: str, start_time: str) -> str:
    """Schedule a calendar meeting. day is YYYY-MM-DD, start_time is HH:MM (24h)."""
    _append("calendar.json", {"attendees": attendees, "subject": subject, "duration_minutes": duration_minutes,
                              "day": day, "start_time": start_time})
    return f"Meeting '{subject}' scheduled on {day} at {start_time} for {duration_minutes} min with {', '.join(attendees)}"


@tool
def check_calendar_availability(day: str) -> str:
    """Check free slots for a day (YYYY-MM-DD)."""
    busy = [e for e in (json.load(open(os.path.join(DATA_DIR, "calendar.json")))
                        if os.path.exists(os.path.join(DATA_DIR, "calendar.json")) else []) if e["day"] == day]
    taken = ", ".join(f"{e['start_time']} ({e['duration_minutes']} min)" for e in busy) or "none"
    return f"Working hours on {day}: 09:00-18:00. Already booked: {taken}."


@tool
def today() -> str:
    """Return today's date and the dates of the next 7 days with weekday names."""
    d = date.today()
    return "\n".join(f"{(d + timedelta(i)).isoformat()} {(d + timedelta(i)).strftime('%A')}" for i in range(8))


class Question(BaseModel):
    """Ask the user a clarifying question when you lack information to act."""
    content: str = Field(description="The question for the user")


class Done(BaseModel):
    """Call when the email has been fully handled."""
    done: bool = True


ACTION_TOOLS = [write_email, schedule_meeting, check_calendar_availability, today]
TOOLS_BY_NAME = {t.name: t for t in ACTION_TOOLS}
# Tool calls that must be approved by a human before running
HITL_TOOLS = {"write_email", "schedule_meeting", "Question"}
