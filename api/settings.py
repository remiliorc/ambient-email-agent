"""Runtime settings for the web API, read from environment variables."""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


DEMO_MODE = _flag("DEMO_MODE")
DATA_DIR = Path(os.getenv("AGENT_DATA_DIR", str(REPO_ROOT / "data"))).resolve()
# tools.py reads AGENT_DATA_DIR at import time: make sure it points at the same folder
os.environ["AGENT_DATA_DIR"] = str(DATA_DIR)

INBOX_PATH = Path(os.getenv("INBOX_PATH", str(REPO_ROOT / "data" / "inbox.json")))
MEMORY_PATH = DATA_DIR / "memory.json"
EVALS_RESULTS_PATH = Path(os.getenv("EVALS_RESULTS_PATH", str(REPO_ROOT / "evals" / "results.json")))

WEB_ORIGIN = os.getenv("WEB_ORIGIN", "http://localhost:3000")
TRUST_PROXY = _flag("TRUST_PROXY")  # take the client IP from X-Forwarded-For (only behind the web proxy)
MAX_BODY_BYTES = _int("MAX_BODY_BYTES", 16 * 1024)
RATE_LIMIT_PER_MINUTE = _int("RATE_LIMIT_PER_MINUTE", 240)
MAX_THREADS = _int("MAX_THREADS", 50)
MAX_WORKERS = _int("MAX_WORKERS", 4)
SSE_MAX_SECONDS = _int("SSE_MAX_SECONDS", 600)
SSE_KEEPALIVE_SECONDS = _int("SSE_KEEPALIVE_SECONDS", 15)
USER_NAME = os.getenv("USER_NAME", "Alex")
