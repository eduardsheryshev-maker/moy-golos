@echo off
chcp 65001 >nul
title Мой голос
set "PY=%~dp0runtime\env\Scripts\pythonw.exe"
if not exist "%~dp0runtime\env\gotovo.txt" set "PY="
if exist "%~dp0runtime\python.txt" set /p PY=<"%~dp0runtime\python.txt"
if not exist "%PY%" (
  echo Программа ещё не установлена.
  echo Запустите файл «Установка» из этой папки.
  pause
  exit /b 1
)
echo Открываю «Мой голос»...
"%PY:pythonw.exe=python.exe%" -c pass 2>nul
if errorlevel 1 (
  echo Программу перенесли в другую папку, её нужно подключить заново.
  echo Запустите файл «Установка» из этой папки. Голоса и озвучки останутся.
  pause
  exit /b 1
)
set PYTHONUTF8=1
"%PY:pythonw.exe=python.exe%" "%~dp0app\launch.py"
