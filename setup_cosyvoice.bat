@echo off
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%ProgramFiles%\Git\cmd;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 goto :fail
where git >nul 2>nul
if errorlevel 1 (
  winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
)
set "PATH=%ProgramFiles%\Git\cmd;%PATH%"
where git >nul 2>nul
if errorlevel 1 goto :fail

call "%~dp0_gpusel.bat"
call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" %SF_PY%
if errorlevel 1 exit /b 1

rem The repo needs its submodules; Matcha-TTS lives under third_party
if not exist "cosyvoice\requirements.txt" (
  git clone --recursive https://github.com/FunAudioLLM/CosyVoice.git cosyvoice
  if errorlevel 1 goto :fail
)
cd cosyvoice
git submodule update --init --recursive
if errorlevel 1 goto :fail

if not exist ".venv\Scripts\python.exe" (
  rem Python 3.10: pyworld has no prebuilt wheel for 3.12 on Windows and would need
rem the MSVC build tools (several GB). 3.10 is also what CosyVoice officially targets.
rem AMD's PyTorch exists only for 3.12, so on AMD this is 3.12 (experimental).
  uv venv --python %SF_PY% .venv
  if errorlevel 1 goto :fail
)
rem Pin torch to the same build the other engines use so uv can hardlink it
call "%~dp0_torch.bat" ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail
rem openai-whisper needs pkg_resources at build time but does not declare it,
rem so install setuptools first and build without isolation
rem pyworld needs numpy at build time, openai-whisper needs pkg_resources;
rem neither declares it, so seed the env first and build without isolation
rem setuptools must stay under 81: pkg_resources was removed after that,
rem and cosyvoice.flow.flow_matching still imports it at load time.
uv pip install --python ".venv\Scripts\python.exe" "setuptools<81" wheel numpy Cython
if errorlevel 1 goto :fail
rem On AMD (Python 3.12) a few pins have no prebuilt wheels; py312-overrides.txt swaps them.
set "SF_OVR="
if /i "%SF_GPU%"=="amd" set SF_OVR=--override "%~dp0py312-overrides.txt"
uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt --index-strategy unsafe-best-match --no-build-isolation %SF_OVR%
if errorlevel 1 goto :fail
uv pip install --python ".venv\Scripts\python.exe" soundfile numpy huggingface_hub
rem requirements.txt pins torch 2.3.1; put the chosen build back
call "%~dp0_torch.bat" ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail

rem Model weights. Three files in the repo are never loaded on the inference
rem path, so skip them and save about 4.3 GB of disk and of download:
rem   llm.rl.pt                        - not referenced anywhere in the code
rem   speech_tokenizer_v3.batch.onnx   - only when the onnx_path env var is set
rem   flow.decoder.estimator.fp32.onnx - only needed to build a TensorRT engine
rem Set SF_COSY_FULL=1 before running to get everything.
set "SKIP=--skip"
if defined SF_COSY_FULL set "SKIP="
".venv\Scripts\python.exe" "%~dp0fetch_cosyvoice.py" %SKIP%
if errorlevel 1 goto :fail
cd ..
echo.
echo CosyVoice 3 installed.
exit /b 0

:fail
cd /d "%~dp0"
echo.
echo Setup failed. See the log.
exit /b 1
