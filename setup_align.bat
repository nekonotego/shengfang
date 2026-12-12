@echo off
cd /d "%~dp0"
rem Align component (v0.3): Qwen3-ForcedAligner-0.6B timestamps + Qwen3-ASR-0.6B transcription, Apache 2.0.
rem Own venv so it cannot break Qwen3-TTS dependencies (upstream recommends a clean Python 3.12).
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

if not exist ".venv-align\Scripts\python.exe" (
  uv venv --python %SF_PY% .venv-align
  if errorlevel 1 goto :fail
)
uv pip install --python ".venv-align\Scripts\python.exe" qwen-asr soundfile numpy pypinyin pyopenjtalk-plus
if errorlevel 1 goto :fail
rem qwen-asr may pull another torch: put back the build chosen for this GPU.
call "%~dp0_torch.bat" ".venv-align\Scripts\python.exe"
if errorlevel 1 goto :fail
echo.
echo Align component installed.
exit /b 0

:fail
echo.
echo Setup failed. See the log.
exit /b 1
