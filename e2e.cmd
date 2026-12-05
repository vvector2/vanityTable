@echo off
rem Runs the end-to-end test. See scripts\local\e2e.ps1 and tests\e2e\README.md. Usage: e2e [--headed] [-KeepRunning]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\local\e2e.ps1" %*
