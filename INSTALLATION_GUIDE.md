# AutoCare Express – Installation Guide

## Prerequisites
- Python 3.11+
- Git
- Modern web browser (Chrome, Edge, Firefox, Safari)

## Local Setup (Windows PowerShell)
```powershell
cd "C:\Users\SHAIK HUSSAIN\Downloads\autocare_express\autocare_express"
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip check
.\venv\Scripts\python.exe scripts\seed_and_migrate.py --demo
```

## One-Click Launch
Double-click `START_AUTOCARE.bat` or run:
```powershell
.\venv\Scripts\python.exe app.py
```
Open `http://localhost:5000`.

## Running Automated Tests
Double-click `RUN_TESTS.bat` or run:
```powershell
.\venv\Scripts\python.exe -m pytest -v
```
