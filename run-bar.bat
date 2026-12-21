@echo off
chcp 65001 >nul
title Skydive-Qwen4 console
cd /d "%~dp0"
".venv\Scripts\python.exe" app.py %*
