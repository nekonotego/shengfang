@echo off
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 goto :fail

set "TORCH_INDEX=https://download.pytorch.org/whl/cpu"
where nvidia-smi >nul 2>nul
if not errorlevel 1 set "TORCH_INDEX=https://download.pytorch.org/whl/cu128"

call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" 3.10
if errorlevel 1 exit /b 1

if not exist ".venv-chatterbox\Scripts\python.exe" (
  uv venv --python 3.10 .venv-chatterbox
  if errorlevel 1 goto :fail
)
rem chatterbox-tts pins torch==2.6.0, whose CUDA builds have no sm_120 kernels.
rem Install it first, then put torch 2.10.0 back on top. Same Python and torch
rem as the other engines, so uv hardlinks instead of downloading again.
uv pip install --python ".venv-chatterbox\Scripts\python.exe" chatterbox-tts==0.1.7
if errorlevel 1 goto :fail
uv pip install --python ".venv-chatterbox\Scripts\python.exe" torch==2.10.0 torchaudio==2.10.0 --index-url %TORCH_INDEX%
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
