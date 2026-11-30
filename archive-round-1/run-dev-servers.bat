@echo off
rem Round-1 launcher (moved from the repository root): opens the backend and frontend dev servers.
rem Run it from anywhere; it changes to the repository root first.
cd /d "%~dp0.."
echo Starting backend and frontend dev servers in parallel...
start "Backend Server" /D "backend" cmd /k call run-backend.bat
start "Frontend Dev Server" /D "frontend" cmd /k call run-frontend.bat
echo Both servers launched in separate command windows.
echo Press any key to exit this launcher window...
pause >nul
exit /b 0