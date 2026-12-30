@echo off
setlocal
cd /d "%~dp0"
title VWAP Desk - Paper only
python -B server.py
if errorlevel 1 pause
