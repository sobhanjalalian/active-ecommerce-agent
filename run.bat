@echo off
REM Clean-machine start (Windows). Needs only Python 3.10+. Node is NOT needed: the UI is prebuilt in frontend\dist.
cd /d "%~dp0"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt || exit /b 1
python -m core.experiment || exit /b 1
python -m core.acceptance || exit /b 1
python -m pytest -q tests || exit /b 1
echo Open http://localhost:8000
uvicorn api.main:app --port 8000
