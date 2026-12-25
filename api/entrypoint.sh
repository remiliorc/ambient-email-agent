#!/bin/sh
set -e
# In DEMO_MODE, generate eval results with the scripted model once, so the /evals page has data.
# They are labelled "demo" and only show that the pipeline works.
if [ "${DEMO_MODE:-0}" = "1" ] && [ -n "${EVALS_RESULTS_PATH:-}" ] && [ ! -f "$EVALS_RESULTS_PATH" ]; then
  python -m evals.run_evals --json "$EVALS_RESULTS_PATH" > /dev/null || echo "eval generation skipped"
fi
exec uvicorn api.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-server-header
