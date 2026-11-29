#!/usr/bin/env bash
# Clean-machine start (macOS / Linux). Needs only Python 3.10+. Node is NOT needed: the UI is prebuilt in frontend/dist.
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
pip install -q -r requirements.txt
python -m core.experiment            # recompute results/results.json from the data file
python -m core.acceptance            # run the 18 workbook tests -> results/acceptance.json + acceptance_filled.xlsx
python -m pytest -q tests            # all gates must be green before the app starts
echo "Open http://localhost:8000"
uvicorn api.main:app --port 8000
