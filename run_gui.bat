@echo off
rem ============================================================
rem  Busy Beaver Lab launcher
rem  Pins the FREE-THREADED Python 3.15t — the interpreter where
rem  your packages (Pillow, numba, numpy) are installed:
rem     D:\Python\python3.15t.exe
rem  Put this file next to BB_LAB_GUI.py (in d:\BB) and
rem  launch the lab by double-clicking run_gui.bat.
rem ============================================================
cd /d "%~dp0"
py -3.15t BB_LAB_GUI.py
pause
