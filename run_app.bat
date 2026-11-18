@echo off
REM One-click launcher for Basketball All Net AI (Windows).
REM Creates .venv on first run, installs requirements, starts the Streamlit app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -3.11 -m venv .venv 2>nul || py -3.12 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\streamlit.exe" (
    echo Installing requirements...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
".venv\Scripts\python.exe" -m streamlit run app.py
pause
