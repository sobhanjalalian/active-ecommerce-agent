@echo off
chcp 65001 >nul
rem Register (or remove) the Windows scheduled tasks that run the daily web scraping and the market agent.
rem   scripts\schedule_daily.bat                  twice a day, at 09:00 and 17:00 (banners change during the day)
rem   scripts\schedule_daily.bat 08:30            once a day at 08:30
rem   scripts\schedule_daily.bat 08:30 13:00 19:00  up to four times a day
rem   scripts\schedule_daily.bat remove           delete the tasks
rem   scripts\schedule_daily.bat status           show the tasks and their last result
rem The tasks run "run_daily.bat auto" from the project folder while you are signed in to Windows.
rem If the computer is off at that time, that run is skipped; the panel then shows the problem "no fresh run".
cd /d "%~dp0\.."
set TASK=Active daily web scraping
if /i "%~1"=="remove" goto :remove
if /i "%~1"=="status" goto :status
call :remove_quiet
set TIMES=%*
if "%TIMES%"=="" set TIMES=09:00 17:00
set N=0
for %%T in (%TIMES%) do call :add %%T
echo Logs: market_checks\logs\   Run one now to check:  schtasks /Run /TN "%TASK% 1"
goto :end

:add
set T=%1
rem schtasks needs HH:MM, so 8:30 becomes 08:30
if "%T:~1,1%"==":" set T=0%T%
set /a N+=1
if %N% GTR 4 (echo At most four times a day; %T% skipped. & goto :eof)
schtasks /Create /F /SC DAILY /ST %T% /TN "%TASK% %N%" /TR "\"%CD%\run_daily.bat\" auto" >nul
rem check the task really exists: schtasks does not always set the error level
schtasks /Query /TN "%TASK% %N%" >nul 2>&1
if errorlevel 1 (echo Could not create the task for %T%: write the time as HH:MM, e.g. 08:30. & set /a N-=1 & goto :eof)
echo Scheduled: "%TASK% %N%" every day at %T%.
goto :eof

:remove_quiet
schtasks /Delete /F /TN "%TASK%" >nul 2>&1
for %%N in (1 2 3 4) do schtasks /Delete /F /TN "%TASK% %%N" >nul 2>&1
goto :eof

:remove
call :remove_quiet
echo Removed the scheduled tasks "%TASK% 1..4".
goto :end

:status
for %%N in (1 2 3 4) do schtasks /Query /FO LIST /V /TN "%TASK% %%N" 2>nul | findstr /i /c:"TaskName" /c:"Next Run Time" /c:"Last Run Time" /c:"Last Result" /c:"Start Time"
goto :end

:end
if /i not "%~1"=="quiet" pause
