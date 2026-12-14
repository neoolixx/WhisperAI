@echo off
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
set "CHECK=import sys,struct; sys.exit(0 if sys.version_info >= (3,12) and struct.calcsize('P') == 8 else 1)"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "%CHECK%" >nul 2>&1
    if not errorlevel 1 goto install
    echo This .venv uses an incompatible Python. Rename it and run setup again.
    goto failed
)
for %%V in (3.14 3.13 3.12) do (
    py -%%V -c "%CHECK%" >nul 2>&1
    if not errorlevel 1 (
        py -%%V -m venv .venv
        if errorlevel 1 goto failed
        goto install
    )
)
python -c "%CHECK%" >nul 2>&1
if errorlevel 1 (
    echo Install 64-bit Python 3.12 or newer from python.org and run setup again.
    goto failed
)
python -m venv .venv
if errorlevel 1 goto failed
:install
echo Installing WhisperAI in its local environment...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py" --setup
if errorlevel 1 goto failed
exit /b 0

:failed
echo Setup did not finish. Check the message above.
pause
exit /b 1
