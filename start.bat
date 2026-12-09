@echo off
cd /d "%~dp0"
rem Shengfang launcher, for when there is no Shengfang.exe.
rem All the real setup work happens in launcher.py; this file only has to
rem find a Python that can run it.
rem ASCII only on purpose: non-ASCII bytes in a .bat are misread by cmd on
rem machines whose OEM code page differs, which breaks quoting and carets.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

if exist ".venv\Scripts\pythonw.exe" goto have_venv
where pyw >nul 2>nul && goto have_py
where python >nul 2>nul && goto have_python
where uv >nul 2>nul && goto have_uv

echo.
echo No Python found on this machine.
echo   1) Install Python 3.12 from https://www.python.org/downloads/
echo      and then double-click this file again. This is the route that
echo      also works with Smart App Control turned on.
echo   2) Or use Shengfang.exe, which bundles Python - but note it is not
echo      code-signed, so Smart App Control refuses to run it.
echo.
pause
exit /b 1

:have_venv
start "" ".venv\Scripts\pythonw.exe" "%~dp0launcher.py"
exit /b 0

:have_py
start "" pyw -3 "%~dp0launcher.py"
exit /b 0

:have_python
start "" pythonw "%~dp0launcher.py"
exit /b 0

:have_uv
rem uv but no Python: let uv fetch one just to run the launcher.
rem _pysel.bat forbids that when Smart App Control is enforcing, because an
rem unsigned interpreter is refused with WinError 4551 and nothing says why.
call "%~dp0_pysel.bat"
start "" uv run --python 3.12 --no-project "%~dp0launcher.py"
exit /b 0