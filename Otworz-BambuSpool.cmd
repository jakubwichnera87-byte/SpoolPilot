@echo off
chcp 65001 >nul
wscript.exe "%~dp0start-background.vbs"
timeout /t 2 /nobreak >nul
start "" "http://localhost:8090"
