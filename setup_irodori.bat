@echo off
rem Installs the Irodori-TTS engine for Shengfang on Windows. Run once. An NVIDIA GPU is recommended.
rem Needs Git. The model is downloaded from Hugging Face the first time you generate.
setlocal
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  echo Installing uv, the Python environment manager ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 goto :fail

set "PATH=%ProgramFiles%\Git\cmd;%PATH%"
where git >nul 2>nul
if errorlevel 1 (
  echo Installing Git ...
  winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
)
where git >nul 2>nul
if errorlevel 1 goto :fail

if not exist "irodori\infer.py" (
  git clone https://github.com/Aratako/Irodori-TTS irodori
  if errorlevel 1 goto :fail
)
cd irodori
rem Pin the exact version that tts_worker.py was written against.
git fetch --quiet origin
git checkout --quiet 382205679ebc32295b7d1bfb329327d04c8f4eed
if errorlevel 1 goto :fail

call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" 3.10
if errorlevel 1 exit /b 1

set "EXTRA=cpu"
where nvidia-smi >nul 2>nul
if not errorlevel 1 set "EXTRA=cu128"
echo Using PyTorch backend: %EXTRA%
uv sync --python 3.10 --extra %EXTRA%
if errorlevel 1 goto :fail
cd ..

echo.
echo Irodori-TTS installed. Restart Shengfang with start.bat.
pause
exit /b 0

:fail
echo.
echo Setup failed. Please copy the text above and send it to Claude.
pause
exit /b 1
