@echo off
rem Installs the Irodori-TTS engine for Shengfang on Windows. Run once. A GPU is recommended.
rem Needs Git. The model is downloaded from Hugging Face the first time you generate:
rem 1.4 GB on NVIDIA (the author's INT8 weights), 4.7 GB elsewhere.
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
rem Pin the exact version that tts_worker.py was written against (Irodori-TTS v5).
rem reset first: irodori_compat.py edits two tracked files and uv rewrites uv.lock,
rem and a later upgrade must not trip over those local changes.
git fetch --quiet origin
git reset --quiet --hard
git checkout --quiet 671c62b078acc6477662488d12da8e5814029e45
if errorlevel 1 goto :fail

call "%~dp0_gpusel.bat"
call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" %SF_PY%
if errorlevel 1 exit /b 1

rem v5 asks for Python 3.12 because of one line; make it run on 3.10 so its PyTorch can be
rem shared with the other engines instead of stored a second time (see irodori_compat.py).
uv run --no-project --python %SF_PY% python "%~dp0irodori_compat.py" .
if errorlevel 1 goto :fail

rem Irodori's own lock file has CPU, CUDA 12.8 and Intel XPU builds. Its ROCm build is
rem Linux-only, so for AMD sync the CPU one and then swap in AMD's Windows torch.
rem (Irodori asks for torch 2.10 and AMD's is 2.9.1: experimental, may not load.)
if /i "%SF_GPU%"=="amd" goto :amd
set "EXTRA=cpu"
if /i "%SF_GPU%"=="nvidia" set "EXTRA=cu128"
if /i "%SF_GPU%"=="intel" set "EXTRA=xpu"
echo Using PyTorch backend: %EXTRA%
uv sync --python %SF_PY% --extra %EXTRA%
if errorlevel 1 goto :fail
goto :synced

:amd
rem The lock file pins sentencepiece 0.1.99, which has no Python 3.12 wheel for Windows,
rem so install from pyproject with py312-overrides.txt instead of syncing the lock.
if not exist ".venv\Scripts\python.exe" (
  uv venv --python %SF_PY% .venv
  if errorlevel 1 goto :fail
)
uv pip install --python ".venv\Scripts\python.exe" ".[cpu]" --override "%~dp0py312-overrides.txt"
if errorlevel 1 goto :fail
call "%~dp0_torch.bat" ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail

:synced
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
