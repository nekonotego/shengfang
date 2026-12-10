@echo off
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 goto :fail

call "%~dp0_gpusel.bat"
call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" %SF_PY%
if errorlevel 1 exit /b 1

if not exist ".venv-chatterbox\Scripts\python.exe" (
  uv venv --python %SF_PY% .venv-chatterbox
  if errorlevel 1 goto :fail
)
rem chatterbox-tts pins torch==2.6.0, whose CUDA builds have no sm_120 kernels.
rem Install it first, then put the chosen torch back on top. Same Python and torch
rem as the other engines, so uv hardlinks instead of downloading again.
uv pip install --python ".venv-chatterbox\Scripts\python.exe" chatterbox-tts==0.1.7
if errorlevel 1 goto :fail
call "%~dp0_torch.bat" ".venv-chatterbox\Scripts\python.exe"
if errorlevel 1 goto :fail
rem perth (the watermark) imports pkg_resources, which setuptools 81 removed.
rem Without it the watermarker silently becomes None.
uv pip install --python ".venv-chatterbox\Scripts\python.exe" "setuptools<81" soundfile numpy
if errorlevel 1 goto :fail
echo.
echo Chatterbox installed.
exit /b 0

:fail
echo.
echo Setup failed. See the log.
exit /b 1
