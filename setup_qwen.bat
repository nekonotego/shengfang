@echo off
rem Installs the Qwen3-TTS engine for Shengfang on Windows. Run once. Needs an NVIDIA GPU.
rem The models, about 4.5 GB each, are downloaded from Hugging Face the first time you generate.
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

call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" 3.10
if errorlevel 1 exit /b 1

set "TORCH_INDEX=https://download.pytorch.org/whl/cpu"
where nvidia-smi >nul 2>nul
if not errorlevel 1 set "TORCH_INDEX=https://download.pytorch.org/whl/cu128"
echo Using PyTorch index: %TORCH_INDEX%

if not exist ".venv-qwen\Scripts\python.exe" (
  uv venv --python 3.10 .venv-qwen
  if errorlevel 1 goto :fail
)
uv pip install --python ".venv-qwen\Scripts\python.exe" torch==2.10.0 torchaudio==2.10.0 --index-url %TORCH_INDEX%
if errorlevel 1 goto :fail
rem faster-qwen3-tts runs the same Qwen3-TTS weights with CUDA Graphs: about 11x faster on an
rem RTX 5060 Laptop, no flash-attention needed. It ships its own qwen_tts (qwen-tts-hf), so the
rem upstream qwen-tts package must not be installed next to it.
uv pip uninstall --python ".venv-qwen\Scripts\python.exe" qwen-tts >nul 2>nul
rem transformers 5.20 dropped a config field the qwen-tts-hf compat layer reads; 5.15.1 is verified.
uv pip install --python ".venv-qwen\Scripts\python.exe" faster-qwen3-tts==0.5.4 transformers==5.15.1
if errorlevel 1 goto :fail
rem keep the CUDA build of torch in case a dependency pulled a different one
uv pip install --python ".venv-qwen\Scripts\python.exe" torch==2.10.0 torchaudio==2.10.0 --index-url %TORCH_INDEX%
if errorlevel 1 goto :fail

echo.
echo Qwen3-TTS installed. Restart Shengfang with start.bat.
pause
exit /b 0

:fail
echo.
echo Setup failed. Please copy the text above and send it to Claude.
pause
exit /b 1
