@echo off
cd /d "%~dp0"
python -c "import CoolProp" 2>nul || python -m pip install -r requirements.txt
start "" pythonw app.py
