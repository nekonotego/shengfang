@echo off
cd /d "%~dp0"
rem Thin ASCII wrapper. All messages and the Chinese shortcut name live in
rem make_shortcut.py: non-ASCII bytes in a .bat get misread by cmd on any
rem machine whose OEM code page is not 936, which breaks quoting.

rem uv venv does not create pip, so install through uv, not .venv\Scripts\pip.exe
where uv >nul 2>nul && (uv pip install --python ".venv\Scripts\python.exe" pywebview) || (".venv\Scripts\python.exe" -m pip install pywebview)

".venv\Scripts\python.exe" "%~dp0make_shortcut.py"
if errorlevel 1 goto :fail
timeout /t 8 >nul
exit /b 0

:fail
echo.
echo Could not create the desktop shortcut.
timeout /t 20 >nul
exit /b 1