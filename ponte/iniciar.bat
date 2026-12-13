@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Ponte Arbel3D
.venv\Scripts\python ponte.py
pause
