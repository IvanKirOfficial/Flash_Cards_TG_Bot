@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
if not exist ".venv\ready" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
  echo ok> ".venv\ready"
)
".venv\Scripts\python.exe" setup_local.py || goto failed
".venv\Scripts\python.exe" -m flashcards
if errorlevel 1 goto failed
exit /b 0
:failed
echo See the message above or README.md for help.
pause
exit /b 1
