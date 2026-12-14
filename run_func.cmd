@echo off
rem Azure Function locally on http://localhost:7071/api/detect (Azure Functions Core Tools required). Ctrl+C to stop.
cd /d "%~dp0"
set VIRTUAL_ENV=%~dp0.venv
set PATH=%~dp0.venv\Scripts;%PATH%
set PYTHONPATH=%~dp0src
func start --port 7071 %*
