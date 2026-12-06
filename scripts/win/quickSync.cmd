@echo off
rem Starts a scan of one search in the running local app. See scripts\local\quick-sync.ps1. Usage: quickSync -SearchId <id> [-Pages 1]
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\local\quick-sync.ps1" %*
