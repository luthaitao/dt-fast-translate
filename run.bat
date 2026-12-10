@echo off
rem One-click run from source (no packaging required).
rem If "python" is not on PATH, set PYTHON_EXE to your Python interpreter.
set "PY=python"
if defined PYTHON_EXE set "PY=%PYTHON_EXE%"
start "" /min "%PY%" "%~dp0main.py"
