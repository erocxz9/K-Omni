@echo off
rem OMNI agent launcher (Windows). Needs only Python 3.11+ and Ollama; no pip install.
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m agent.cli %*) else (python -m agent.cli %*)
exit /b %errorlevel%
