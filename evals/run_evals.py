"""Offline evaluation of the assistant on a labelled dataset.

Metrics:
  - triage accuracy (ignore / notify / respond)
  - first-action accuracy for 'respond' emails: is the first human-approval request the
    expected tool (write_email or schedule_meeting)? The graph stops at that interrupt,
    so nothing is sent.

    python -m evals.run_evals
"""
import json
import uuid

from src.email_agent.graph import build_graph
from src.email_agent.memory import load_store


def first_action(result: dict):
    if "__interrupt__" not in result:
        return None
    req = result["__interrupt__"][0].value
    return req.get("action") if req["type"] == "action" else req["type"]


def main():
    data = json.load(open("evals/dataset.json"))
    store = load_store("evals/_eval_memory.json")  # defaults only, never the learned memory
    graph = build_graph(store)

    triage_ok, action_ok, action_total, rows = 0, 0, 0, []
    for i, case in enumerate(data, 1):
        config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 40}
        result = graph.invoke({"email": case["email"]}, config)
        got = result.get("classification")
        ok = got == case["triage"]
        triage_ok += ok
        act = None
        if case["expected_tool"]:
            action_total += 1
            act = first_action(result)
            exp = case["expected_tool"]
            action_ok += act in exp if isinstance(exp, list) else act == exp
        rows.append((i, case["email"]["subject"], case["triage"], got, case["expected_tool"], act))
        print(f"[{i:2}] triage {got:8} (exp {case['triage']:8}) {'OK ' if ok else 'BAD'}"
              + (f" | action {act} (exp {case['expected_tool']})" if case["expected_tool"] else ""))

    print(f"\nTriage accuracy: {triage_ok}/{len(data)} = {triage_ok / len(data):.0%}")
    if action_total:
        print(f"First-action accuracy: {action_ok}/{action_total} = {action_ok / action_total:.0%}")


if __name__ == "__main__":
    main()
