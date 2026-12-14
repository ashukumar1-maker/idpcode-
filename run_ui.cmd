@echo off
rem Local validation UI on http://127.0.0.1:8765 (loopback only). Ctrl+C to stop.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m barcode_detector.adapters.ui_server --gt-dir ground-truth %*
