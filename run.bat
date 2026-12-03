@echo off
rem Starts the app. The first run creates .venv and installs the one pinned
rem dependency (Pillow), checked against the hashes in requirements.txt.
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo Setting up .venv ...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt || goto :error
)

start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0

:error
echo.
echo Setup failed. You need Python 3.12-3.14 (64-bit) from python.org.
pause
exit /b 1
