@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Daily web scraping of Active and the other brands on Okala, Snapp Market and Digikala, then the market agent:
rem   brands (shelf, price, discount, stock), search ranks and suggestions, banners A/B/C, active.ir,
rem   problems found and retried once, comparison with the day before -> market_checks\<date>\compare.md,
rem   the run stored in the database and the market agent's items in the manager's approval queue (panel).
rem Needs HTTP_CONTACT in .env. Polite: robots.txt, 5 s gap, no login. Takes about 10-20 minutes.
rem   run_daily.bat          run now and keep the window open at the end
rem   run_daily.bat auto     run only if a slot is due or was missed, no pause (the scheduled tasks,
rem                          scripts\schedule_daily.bat; the Docker service does the same: docs\SCRAPING.md)
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
set AUTO=
set TRIGGER=manual
if /i "%~1"=="auto" (set AUTO=1& set TRIGGER=schedule)
if defined AUTO (%PY% -m app.connectors.collector check) else (%PY% -m app.connectors.daily_all --trigger %TRIGGER%)
set FAIL=%errorlevel%
if "%FAIL%"=="0" echo Everything collected.
if "%FAIL%"=="2" echo Collected with problems: the market agent put them in the panel (page: Banners and search words).
if "%FAIL%"=="1" echo Nothing collected. See market_checks\logs\ for the log.
if "%FAIL%"=="3" echo Another run is still going; this one was skipped.
if not defined AUTO pause
exit /b %FAIL%
