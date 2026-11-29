@echo off
title NEXSUS AI STARTUP

cd /d E:\Nexus_AI\NexsusAI

echo Starting NEXSUS AI...

REM Start Ollama if not running
curl -s http://127.0.0.1:11434/api/tags >nul

if errorlevel 1 (
    start "Ollama AI" cmd /k "ollama serve"
)

timeout /t 3 /nobreak >nul

REM Start Backend
start "NEXSUS Backend" cmd /k "cd /d E:\Nexus_AI\NexsusAI && venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000"

REM Start Frontend
start "NEXSUS Frontend" cmd /k "cd /d E:\Nexus_AI\NexsusAI && python -m http.server 5500"

timeout /t 4 /nobreak >nul

start http://localhost:5500

echo NEXSUS STARTUP COMPLETE!