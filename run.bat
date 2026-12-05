@echo off
rem Windows equivalent of run.sh: answer a question set, then self-score (public only) and update
rem out\r2\metrics.json.
rem Usage: run.bat questions_public.jsonl answers_public.jsonl
rem        run.bat questions_hidden.jsonl answers_hidden.jsonl
rem The metrics set (public or hidden) is inferred from the questions file name; otherwise public if the
rem first line has gold answers, else hidden. FRESH=1 removes the answers file first (a submission run);
rem otherwise an existing answers file is resumed. MECHANISMS=probe_hygiene=on,graph_off=off forwards the
rem live switches (unset: the environment decides, which is the submitted configuration). RUN_TIME_S=<seconds>
rem overrides the measured run time. .env is not sourced here; the Python code loads it itself.
setlocal EnableDelayedExpansion

if "%~2"=="" goto usage
if not "%~3"=="" goto usage

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
for %%I in ("%~1") do set "QUESTIONS=%%~fI"
for %%I in ("%~2") do set "ANSWERS=%%~fI"
for %%I in ("%~2") do if not exist "%%~dpI" mkdir "%%~dpI"
if not exist "%ROOT%\out\r2" mkdir "%ROOT%\out\r2"
set "METRICS=%ROOT%\out\r2\metrics.json"

set "HAS_GOLD=0"
python -c "import sys; sys.exit(0 if '\"status\"' in open(sys.argv[1], encoding='utf-8').readline() else 1)" "%QUESTIONS%"
if not errorlevel 1 set "HAS_GOLD=1"

for %%I in ("%QUESTIONS%") do set "QNAME=%%~nxI"
set "SET="
echo !QNAME! | findstr /i "hidden" >nul && set "SET=hidden"
if not defined SET echo !QNAME! | findstr /i "public" >nul && set "SET=public"
if not defined SET (
  if "%HAS_GOLD%"=="1" (set "SET=public") else (set "SET=hidden")
)

cd /d "%ROOT%\backend"
set "PYTHONPATH=%ROOT%\backend\src;%PYTHONPATH%"

if exist "%ANSWERS%" (
  if "%FRESH%"=="1" (
    del /q "%ANSWERS%" 2>nul
    del /q "%ANSWERS%.runtime" 2>nul
  ) else (
    echo run.bat: resuming %ANSWERS% ^(FRESH=1 to start over^) 1>&2
  )
)

set "MECH_ARGS="
if defined MECHANISMS set "MECH_ARGS=--mechanisms "%MECHANISMS%""

for /f %%t in ('python -c "import time; print(time.time())"') do set "START=%%t"
python -m ogr.cli r2-run --questions "%QUESTIONS%" --out "%ANSWERS%" !MECH_ARGS!
if errorlevel 1 exit /b %errorlevel%
for /f %%t in ('python -c "import sys,time; print(round(time.time() - float(sys.argv[1]), 1))" !START!') do set "ELAPSED=%%t"

rem total_run_time_s covers the whole set: a resume adds its seconds to the earlier ones kept in
rem "<answers>.runtime" (FRESH=1 starts over). RUN_TIME_S overrides the figure explicitly.
if defined RUN_TIME_S (
  set "ELAPSED=%RUN_TIME_S%"
) else (
  set "PREV=0"
  if exist "%ANSWERS%.runtime" set /p PREV=<"%ANSWERS%.runtime"
  for /f %%t in ('python -c "import sys; print(round(float(sys.argv[1]) + float(sys.argv[2]), 1))" !PREV! !ELAPSED!') do set "ELAPSED=%%t"
  > "%ANSWERS%.runtime" echo !ELAPSED!
)

if "%HAS_GOLD%"=="1" (
  python -m ogr.cli r2-score --questions "%QUESTIONS%" --answers "%ANSWERS%" --out "%ROOT%\out\r2\score_!SET!.json"
  if errorlevel 1 exit /b %errorlevel%
  python -m ogr.cli r2-metrics --set !SET! --answers "%ANSWERS%" --questions "%QUESTIONS%" --run-time-s !ELAPSED! --out "%METRICS%"
) else (
  python -m ogr.cli r2-metrics --set !SET! --answers "%ANSWERS%" --run-time-s !ELAPSED! --out "%METRICS%"
)
exit /b %errorlevel%

:usage
echo usage: %~nx0 ^<questions.jsonl^> ^<answers.jsonl^> 1>&2
exit /b 2
