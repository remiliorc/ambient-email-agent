"""Long-term memory: user preferences kept in a LangGraph store and persisted to a JSON file.

Three profiles, each a short text the agent reads in its prompts and rewrites when the human
corrects it (edits a draft, ignores a suggestion, or gives feedback)."""
import json
import os

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

NAMESPACE = ("email_assistant",)

DEFAULTS = {
    "triage_preferences": (
        "Respond: direct questions or requests from colleagues/clients, meeting requests.\n"
        "Notify: system alerts, invoices, security notices, FYI messages that need no reply.\n"
        "Ignore: newsletters, marketing, promotions."
    ),
    "response_preferences": (
        "Reply in the language of the email. Be brief and professional. "
        "Sign with the user's name. Do not invent facts: if information is missing, ask with the Question tool."
    ),
    "calendar_preferences": "Meetings of 30 minutes by default, between 09:00 and 18:00, Monday to Friday.",
}


def load_store(path: str) -> InMemoryStore:
    store = InMemoryStore()
    saved = json.load(open(path)) if os.path.exists(path) else {}
    for key, default in DEFAULTS.items():
        store.put(NAMESPACE, key, {"text": saved.get(key, default)})
    return store


def save_store(store: BaseStore, path: str) -> None:
    data = {item.key: item.value["text"] for item in store.search(NAMESPACE)}
    json.dump(data, open(path, "w"), indent=2, ensure_ascii=False)


def get_memory(store: BaseStore, key: str) -> str:
    item = store.get(NAMESPACE, key)
    return item.value["text"] if item else DEFAULTS[key]


def update_memory(store: BaseStore, key: str, llm, feedback: str) -> str:
    """Ask the LLM to minimally rewrite one preference profile given new human feedback."""
    current = get_memory(store, key)
    prompt = (
        f"You maintain the user's '{key}' profile for an email assistant.\n"
        f"Current profile:\n{current}\n\nNew evidence from the user:\n{feedback}\n\n"
        "Rewrite the profile to include what this evidence teaches. Keep everything that still holds, "
        "change only what is needed, stay concise. Return only the new profile text."
    )
    new = llm.invoke(prompt).content.strip()
    if new:
        store.put(NAMESPACE, key, {"text": new})
    return new
