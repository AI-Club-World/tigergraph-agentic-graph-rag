@echo off
rem Starts the app for the live demo: the API (http://127.0.0.1:8000) and the web UI
rem (http://localhost:5173, Round-2 page at /round2), each in its own window.
rem The graph must already be loaded (build.sh); no questions file is needed.
rem run.bat is different: it answers a questions file in batch (run.bat <questions.jsonl> <answers.jsonl>).
cd /d "%~dp0"
start "Backend API" /D "backend" cmd /k call run-backend.bat
start "Frontend UI" /D "frontend" cmd /k call run-frontend.bat
echo Started. Open http://localhost:5173/round2 once both windows report they are ready.
exit /b 0
