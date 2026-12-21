@echo off
chcp 65001 >nul
set "PY=%~dp0runtime\env\Scripts\pythonw.exe"
if exist "%~dp0runtime\python.txt" set /p PY=<"%~dp0runtime\python.txt"
if not exist "%PY%" (
  echo Программа ещё не установлена.
  echo Запустите файл «Установка» из этой папки.
  pause
  exit /b 1
)
set PYTHONUTF8=1
start "" "%PY%" "%~dp0app\launch.py"
