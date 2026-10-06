@echo off
title Sistema IoT de Riego Predictivo - HMI Dashboard
echo ========================================================
echo  Lanzando Panel HMI del Sistema de Riego Predictivo...
echo ========================================================
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run_hmi.py
) else (
    python run_hmi.py
)
pause
