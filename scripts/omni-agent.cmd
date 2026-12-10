@echo off
rem OMNI agent launcher (Windows). Needs only Python 3.11+ and Ollama; no pip install.
if not defined OMNI_CWD set "OMNI_CWD=%CD%"
cd /d "%~dp0.."
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m agent.cli %*) else (python -m agent.cli %*)
exit /b %errorlevel%
