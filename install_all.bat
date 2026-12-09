@echo off
title Shengfang setup
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%ProgramFiles%\Git\cmd;%PATH%"
set "LOG=%CD%\install_log.txt"

echo ==== shengfang setup > "%LOG%"
echo date: %DATE% %TIME% >> "%LOG%"
echo cwd: %CD% >> "%LOG%"

echo.
echo ===================================================
echo   Shengfang setup
echo   This downloads several GB and can take 30-60 min.
echo   Leave this window open until it says ALL DONE.
echo   Everything is logged to install_log.txt
echo ===================================================
echo.

echo [1/8] Checking this PC ...
echo ==== STEP 1 environment >> "%LOG%"
nvidia-smi >> "%LOG%" 2>&1
if errorlevel 1 (set "GPU=cpu") else (set "GPU=cu128")
echo ---- gpu mode: %GPU% >> "%LOG%"
echo       GPU mode: %GPU%
where uv >> "%LOG%" 2>&1
where git >> "%LOG%" 2>&1
where curl >> "%LOG%" 2>&1
where tar >> "%LOG%" 2>&1
where ffmpeg >> "%LOG%" 2>&1
winget --version >> "%LOG%" 2>&1
wmic logicaldisk get caption,freespace,size >> "%LOG%" 2>&1
echo PATH=%PATH% >> "%LOG%"

echo [2/8] Installing uv (Python environment manager) ...
echo ==== STEP 2 uv >> "%LOG%"
where uv >nul 2>nul
if errorlevel 1 powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex" >> "%LOG%" 2>&1
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
uv --version >> "%LOG%" 2>&1
echo ---- uv exit=%ERRORLEVEL% >> "%LOG%"

echo [3/8] Installing Git ...
echo ==== STEP 3 git >> "%LOG%"
where git >nul 2>nul
if errorlevel 1 winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements >> "%LOG%" 2>&1
set "PATH=%ProgramFiles%\Git\cmd;%PATH%"
git --version >> "%LOG%" 2>&1
echo ---- git exit=%ERRORLEVEL% >> "%LOG%"

echo [4/8] Installing FFmpeg ...
echo ==== STEP 4 ffmpeg >> "%LOG%"
where ffmpeg >nul 2>nul
if errorlevel 1 winget install --id Gyan.FFmpeg -e --source winget --accept-package-agreements --accept-source-agreements >> "%LOG%" 2>&1
echo ---- ffmpeg exit=%ERRORLEVEL% >> "%LOG%"

echo [5/8] Building the main app environment ...
echo ==== STEP 5 main venv >> "%LOG%"
if not exist ".venv\Scripts\python.exe" uv venv --python 3.12 .venv >> "%LOG%" 2>&1
uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt >> "%LOG%" 2>&1
echo ---- main venv exit=%ERRORLEVEL% >> "%LOG%"

echo [6/8] Downloading the Kokoro model (350 MB) ...
echo ==== STEP 6 kokoro models >> "%LOG%"
if not exist models mkdir models
for %%F in (kokoro-v1.0.onnx voices-v1.0.bin) do (
  if not exist "models\%%F" (
    curl.exe -L --fail -o "models\%%F.part" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/%%F" >> "%LOG%" 2>&1
    if not errorlevel 1 move /y "models\%%F.part" "models\%%F" >> "%LOG%" 2>&1
  )
)
dir models >> "%LOG%" 2>&1

echo [7/8] Installing Irodori-TTS (Japanese) - this is the long one ...
echo ==== STEP 7 irodori >> "%LOG%"
if not exist "irodori\infer.py" git clone https://github.com/Aratako/Irodori-TTS irodori >> "%LOG%" 2>&1
if exist "irodori\infer.py" (
  pushd irodori
  git fetch --quiet origin >> "%LOG%" 2>&1
  git checkout --quiet 382205679ebc32295b7d1bfb329327d04c8f4eed >> "%LOG%" 2>&1
  echo ---- irodori checkout exit=%ERRORLEVEL% >> "%LOG%"
  uv sync --extra %GPU% >> "%LOG%" 2>&1
  echo ---- irodori uv sync exit=%ERRORLEVEL% >> "%LOG%"
  popd
) else (
  echo ---- irodori clone FAILED >> "%LOG%"
)

echo [8/8] Installing Qwen3-TTS (English) ...
echo ==== STEP 8 qwen >> "%LOG%"
if not exist ".venv-qwen\Scripts\python.exe" uv venv --python 3.12 .venv-qwen >> "%LOG%" 2>&1
uv pip install --python ".venv-qwen\Scripts\python.exe" torch==2.8.0 torchaudio==2.8.0 --index-url https://download.pytorch.org/whl/%GPU% >> "%LOG%" 2>&1
echo ---- qwen torch exit=%ERRORLEVEL% >> "%LOG%"
uv pip install --python ".venv-qwen\Scripts\python.exe" qwen-tts==0.1.1 >> "%LOG%" 2>&1
echo ---- qwen-tts exit=%ERRORLEVEL% >> "%LOG%"

echo Verifying ...
echo ==== STEP 9 verify >> "%LOG%"
echo -- main venv >> "%LOG%"
".venv\Scripts\python.exe" -c "import kokoro_onnx, misaki, fastapi; print('main ok')" >> "%LOG%" 2>&1
echo -- qwen venv >> "%LOG%"
".venv-qwen\Scripts\python.exe" -c "import torch, qwen_tts; print('qwen', torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')" >> "%LOG%" 2>&1
echo -- irodori venv >> "%LOG%"
"irodori\.venv\Scripts\python.exe" -c "import torch; print('irodori', torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')" >> "%LOG%" 2>&1
echo ==== ALL DONE >> "%LOG%"

echo.
echo ===================================================
echo   ALL DONE. Tell Claude it is finished.
echo ===================================================
pause
