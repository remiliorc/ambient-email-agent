"""LLM factory.

    DEMO_MODE=1  -> deterministic scripted model (api/demo_llm.py): no network, no API key.
    otherwise    -> ChatOpenAI against any OpenAI-compatible endpoint configured by env vars:
                    LLM_BASE_URL, LLM_API_KEY, LLM_MODEL.
"""
import os


def demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "0").strip().lower() in ("1", "true", "yes", "on")


def get_llm():
    if demo_mode():
        from api.demo_llm import DemoChatModel

        return DemoChatModel(user_name=os.getenv("USER_NAME") or "Alex")

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=os.getenv("LLM_MODEL") or "gpt-oss:120b",
        base_url=os.getenv("LLM_BASE_URL") or "http://localhost:11434/v1",  # e.g. a local Ollama server
        api_key=os.getenv("LLM_API_KEY") or "not-needed",
        timeout=180,
        max_retries=2,
    )
