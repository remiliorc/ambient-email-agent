"""Process the inbox with the ambient email assistant, asking you to approve its actions.

    python run.py            # interactive: you accept / edit / ignore / give feedback
    python run.py --auto     # demo: accept every proposed action automatically
"""
import json
import sys
import uuid

from langgraph.types import Command

from src.email_agent.graph import build_graph
from src.email_agent.memory import load_store, save_store

MEMORY_FILE = "data/memory.json"


def ask_human(req: dict, auto: bool) -> dict:
    if req["type"] == "notify":
        e = req["email"]
        print(f"\n[NOTIFY] {e['subject']}  (from {e['from']})")
        if auto:
            return {"type": "ignore"}
        choice = input("  (i)gnore / (r)eply with instructions: ").strip().lower()
        if choice.startswith("r"):
            return {"type": "response", "args": input("  Instructions: ")}
        return {"type": "ignore"}

    print(f"\n[ACTION] {req['action']}")
    print(json.dumps(req["args"], indent=2, ensure_ascii=False))
    if auto:
        return {"type": "accept"} if "accept" in req["allowed"] else {"type": "response", "args": "Use your best judgment."}
    opts = "/".join(f"({a[0]}){a[1:]}" for a in req["allowed"])
    choice = input(f"  {opts}: ").strip().lower()[:1]
    if choice == "a" and "accept" in req["allowed"]:
        return {"type": "accept"}
    if choice == "e" and "edit" in req["allowed"]:
        field = input(f"  Field to edit {list(req['args'])}: ").strip()
        return {"type": "edit", "args": {field: input("  New value: ")}}
    if choice == "i":
        return {"type": "ignore"}
    return {"type": "response", "args": input("  Feedback / answer: ")}


def main():
    auto = "--auto" in sys.argv
    store = load_store(MEMORY_FILE)
    graph = build_graph(store)
    inbox = json.load(open("data/inbox.json"))

    for email in inbox:
        print("\n" + "=" * 70 + f"\n{email['subject']}  <-  {email['from']}")
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 40}
        result = graph.invoke({"email": email}, config)
        print(f"  triage: {result.get('classification')}")
        while "__interrupt__" in result:
            answer = ask_human(result["__interrupt__"][0].value, auto)
            result = graph.invoke(Command(resume=answer), config)
        save_store(store, MEMORY_FILE)

    print("\nDone. Sent emails: data/outbox.json | Calendar: data/calendar.json | Learned preferences: data/memory.json")


if __name__ == "__main__":
    main()
