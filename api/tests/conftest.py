"""Test setup: DEMO_MODE with a throwaway data folder. Env vars must be set before the app is imported."""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="email-agent-tests-"))
os.environ.update({
    "DEMO_MODE": "1",
    "AGENT_DATA_DIR": str(_TMP / "data"),
    "INBOX_PATH": str(ROOT / "data" / "inbox.json"),
    "EVALS_RESULTS_PATH": str(_TMP / "results.json"),
    "WEB_ORIGIN": "http://localhost:3000",
    "RATE_LIMIT_PER_MINUTE": "100000",
    "USER_NAME": "Alex",
})

from fastapi.testclient import TestClient  # noqa: E402

from api import main  # noqa: E402

INBOX = json.loads((ROOT / "data" / "inbox.json").read_text(encoding="utf-8"))


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        assert c.post("/api/reset").status_code == 200
        main.limiter.reset()
        yield c


def wait_status(client, thread_id: str, statuses=("waiting", "done", "error"), timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = client.get(f"/api/threads/{thread_id}").json()
        if state["status"] in statuses:
            return state
        time.sleep(0.05)
    raise AssertionError(f"thread {thread_id} did not reach {statuses}")


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
