@echo off
rem Checks that the Python version in %1 is actually available to uv under the
rem rules _pysel.bat just set. Call it only after _pysel.bat.
if /i not "%UV_PYTHON_DOWNLOADS%"=="never" exit /b 0
uv python find %1 >nul 2>nul
if not errorlevel 1 exit /b 0
echo.
echo Shengfang needs Python %1 installed from python.org.
echo.
echo Smart App Control is enforcing on this PC, so an unsigned Python cannot be
echo used, and uv's downloaded builds are unsigned. Install the signed one:
echo.
if "%1"=="3.12" (
  echo     https://www.python.org/downloads/release/python-31210/
) else (
  echo     https://www.python.org/downloads/release/python-31011/
)
echo     (Windows installer 64-bit; "Install for me only" is enough)
echo.
echo Then run this setup again. You do not need to turn Smart App Control off.
echo.
exit /b 1
