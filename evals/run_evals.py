"""Offline evaluation of the assistant on a labelled dataset.

Metrics:
  - triage accuracy (ignore / notify / respond)
  - first-action accuracy for 'respond' emails: is the first human-approval request the
    expected tool (write_email or schedule_meeting)? The graph stops at that interrupt,
    so nothing is sent.

    python -m evals.run_evals
    python -m evals.run_evals --json evals/results.json   # also write the results (served by the web API)
"""
import argparse
import json
import os
import uuid
from datetime import UTC, datetime

from src.email_agent.graph import build_graph
from src.email_agent.llm import demo_mode
from src.email_agent.memory import load_store


def first_action(result: dict):
    if "__interrupt__" not in result:
        return None
    req = result["__interrupt__"][0].value
    return req.get("action") if req["type"] == "action" else req["type"]


def write_results(path: str, rows: list, triage_ok: int, action_ok: int, action_total: int) -> None:
    demo = demo_mode()
    results = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": "demo" if demo else "llm",
        "model": "scripted demo model" if demo else os.getenv("LLM_MODEL", ""),
        "note": ("DEMO_MODE: a scripted keyword model, not an LLM. These numbers only check the pipeline."
                 if demo else "Real LLM run on a small labelled dataset; it checks behaviour, not statistical performance."),
        "triage": {"correct": triage_ok, "total": len(rows)},
        "first_action": {"correct": action_ok, "total": action_total},
        "cases": [{"id": i, "subject": subj, "expected_triage": exp_t, "triage": got, "triage_ok": exp_t == got,
                   "expected_tool": exp_a, "first_action": act,
                   "action_ok": None if not exp_a else (act in exp_a if isinstance(exp_a, list) else act == exp_a)}
                  for i, subj, exp_t, got, exp_a, act in rows],
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"Results written to {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", metavar="PATH", help="also write the results as JSON to PATH")
    opts = parser.parse_args()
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
    if opts.json:
        write_results(opts.json, rows, triage_ok, action_ok, action_total)


if __name__ == "__main__":
    main()
