"""Ambient email assistant built with LangGraph.

    START -> triage --ignore--> END
                    --notify--> triage_interrupt (human decides: ignore / respond)
                    --respond-> llm_call <-> interrupt_handler  (human-in-the-loop on actions)
                                       \\-> END when the Done tool is called

Human decisions are fed back into long-term memory (LangGraph store)."""
import os
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.store.base import BaseStore
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from .memory import get_memory, update_memory
from .tools import ACTION_TOOLS, HITL_TOOLS, TOOLS_BY_NAME, Done, Question

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")  # local Ollama by default
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-oss:120b-cloud")
USER_NAME = os.getenv("USER_NAME", "Alex")

llm = ChatOpenAI(model=LLM_MODEL, base_url=LLM_BASE_URL, api_key=LLM_API_KEY, timeout=180, max_retries=2)


class Router(BaseModel):
    """Decide how to handle an incoming email."""
    reasoning: str = Field(description="Short reasoning for the decision")
    classification: Literal["ignore", "notify", "respond"]


class State(MessagesState):
    email: dict
    classification: str


def format_email(e: dict) -> str:
    return f"From: {e.get('from')}\nTo: {e.get('to', '')}\nSubject: {e.get('subject')}\n\n{e.get('body')}"


# ----------------------------------------------------------------------- triage
def triage(state: State, store: BaseStore) -> Command[Literal["triage_interrupt", "llm_call", "__end__"]]:
    router = llm.with_structured_output(Router, method="function_calling").with_retry(stop_after_attempt=3)
    prompt = (
        f"You triage the inbox of {USER_NAME}.\n"
        f"Rules (learned from the user):\n{get_memory(store, 'triage_preferences')}\n\n"
        "Classify the email as ignore, notify or respond."
    )
    result = router.invoke([SystemMessage(content=prompt), HumanMessage(content=format_email(state["email"]))])
    update = {"classification": result.classification}
    if result.classification == "respond":
        update["messages"] = [HumanMessage(content=f"Respond to this email:\n\n{format_email(state['email'])}")]
        return Command(goto="llm_call", update=update)
    if result.classification == "notify":
        return Command(goto="triage_interrupt", update=update)
    return Command(goto=END, update=update)


def triage_interrupt(state: State, store: BaseStore) -> Command[Literal["llm_call", "__end__"]]:
    """Show a 'notify' email to the human, who can dismiss it or ask the agent to reply."""
    answer = interrupt({"type": "notify", "email": state["email"],
                        "allowed": ["ignore", "response"], "description": "Email classified as NOTIFY"})
    if answer.get("type") == "response":
        feedback = answer.get("args", "")
        update_memory(store, "triage_preferences", llm,
                      f"The user wanted to REPLY to an email the assistant marked as notify:\n"
                      f"{format_email(state['email'])}\nUser note: {feedback}")
        msg = HumanMessage(content=f"Respond to this email:\n\n{format_email(state['email'])}\n\nUser instructions: {feedback}")
        return Command(goto="llm_call", update={"messages": [msg]})
    return Command(goto=END)


# ---------------------------------------------------------------- response agent
def llm_call(state: State, store: BaseStore):
    system = (
        f"You are the email assistant of {USER_NAME}. Handle the email using the tools. "
        "Use today() before proposing dates and check_calendar_availability before scheduling. "
        "When a meeting is requested, schedule it AND send a short confirmation email. "
        "Never schedule for today: the earliest slot is tomorrow. "
        "You do not know facts about the user's projects or systems: if the email asks something you cannot "
        "verify from the email itself, use the Question tool instead of guessing. "
        "Call exactly one tool per step. Call Done when the email is fully handled.\n\n"
        f"Response preferences:\n{get_memory(store, 'response_preferences')}\n\n"
        f"Calendar preferences:\n{get_memory(store, 'calendar_preferences')}"
    )
    model = llm.bind_tools(ACTION_TOOLS + [Question, Done], tool_choice="required")
    return {"messages": [model.invoke([SystemMessage(content=system)] + state["messages"])]}


def interrupt_handler(state: State, store: BaseStore) -> Command[Literal["llm_call", "__end__"]]:
    """Run tool calls; pause for human approval on email/meeting/question actions."""
    outputs, goto, hitl_done = [], "llm_call", False
    for call in state["messages"][-1].tool_calls:
        name, args = call["name"], call["args"]
        if hitl_done:
            # One human-approved action per step: on resume this node re-runs from the top,
            # so a second interrupt here would replay the first action's side effects.
            outputs.append(ToolMessage(content="Not executed: one action at a time, call it again.",
                                       tool_call_id=call["id"]))
            continue
        if name not in HITL_TOOLS:
            result = TOOLS_BY_NAME[name].invoke(args)
            outputs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
            continue

        hitl_done = True
        allowed = ["ignore", "response"] if name == "Question" else ["accept", "edit", "ignore", "response"]
        answer = interrupt({"type": "action", "action": name, "args": args, "allowed": allowed,
                            "email": state["email"]})
        kind = answer.get("type")
        if name == "Question" and kind in ("accept", "edit"):
            kind = "response"  # a question can only be answered or dismissed
            answer = {"type": "response", "args": answer.get("args") or "Proceed with your best judgment."}

        if kind == "accept":
            outputs.append(ToolMessage(content=str(TOOLS_BY_NAME[name].invoke(args)), tool_call_id=call["id"]))
        elif kind == "edit":
            new_args = {**args, **answer["args"]}
            outputs.append(ToolMessage(content=str(TOOLS_BY_NAME[name].invoke(new_args)), tool_call_id=call["id"]))
            key = "response_preferences" if name == "write_email" else "calendar_preferences"
            update_memory(store, key, llm, f"The user edited the proposed {name}.\nBefore: {args}\nAfter: {new_args}")
        elif kind == "ignore":
            outputs.append(ToolMessage(content=f"User chose to ignore this {name}. Stop.", tool_call_id=call["id"]))
            update_memory(store, "triage_preferences", llm,
                          f"The user dismissed the proposed {name} for this email, so it should not have needed "
                          f"a reply:\n{format_email(state['email'])}")
            goto = END
        else:  # free-text feedback (or the answer to a Question)
            feedback = answer.get("args", "")
            outputs.append(ToolMessage(content=f"User feedback: {feedback}", tool_call_id=call["id"]))
            if name != "Question":
                key = "response_preferences" if name == "write_email" else "calendar_preferences"
                update_memory(store, key, llm, f"Feedback on the proposed {name} {args}: {feedback}")
    return Command(goto=goto, update={"messages": outputs})


def should_continue(state: State) -> Literal["interrupt_handler", "__end__"]:
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        if any(c["name"] == "Done" for c in last.tool_calls):
            return END
        return "interrupt_handler"
    return END


def build_graph(store: BaseStore, checkpointer=None):
    g = StateGraph(State)
    g.add_node("triage", triage)
    g.add_node("triage_interrupt", triage_interrupt)
    g.add_node("llm_call", llm_call)
    g.add_node("interrupt_handler", interrupt_handler)
    g.add_edge(START, "triage")
    g.add_conditional_edges("llm_call", should_continue, ["interrupt_handler", END])
    return g.compile(checkpointer=checkpointer or InMemorySaver(), store=store)
