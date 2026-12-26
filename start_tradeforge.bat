@echo off
rem Starts the TradeForge backend and frontend together. Ctrl+C stops both.
title TradeForge
cd /d "%~dp0"
python start_tradeforge.py
if errorlevel 1 pause
