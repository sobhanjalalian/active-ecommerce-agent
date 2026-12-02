@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Daily public collection of Active and the other laundry-detergent brands (Okala, Snapp Market, Digikala).
rem Needs HTTP_CONTACT in .env. Polite: robots.txt, 5 s gap, no login.
python -m app.connectors.daily_collect run
if errorlevel 1 (echo Collection failed. See the message above.) else python -m app.connectors.daily_collect show
pause
