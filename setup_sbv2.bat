@echo off
rem Installs Style-Bert-VITS2 for Shengfang's "train a voice model" feature. Run once.
rem Training needs an NVIDIA GPU. Downloads about 6 GB (PyTorch, Style-Bert-VITS2 and its
rem pretrained JP-Extra model from Hugging Face). Shengfang runs this in the background.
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

call "%~dp0_gpusel.bat"
if /i not "%SF_GPU%"=="nvidia" (
  echo.
  echo Training a voice model needs an NVIDIA graphics card. None was found, so nothing was installed.
  exit /b 1
)
call "%~dp0_pysel.bat"
call "%~dp0_pyneed.bat" %SF_PY%
if errorlevel 1 exit /b 1

if not exist "sbv2\train_ms_jp_extra.py" (
  git clone https://github.com/litagin02/Style-Bert-VITS2 sbv2
  if errorlevel 1 goto :fail
)
cd sbv2
rem Pin Style-Bert-VITS2 2.7.0, the version sbv2_runner.py was written against.
git fetch --quiet origin
git reset --quiet --hard
git checkout --quiet d8148f3090ee5038ca7b4e4b327116c64467f952
if errorlevel 1 goto :fail

if exist .shengfang-setup-ok del .shengfang-setup-ok
if not exist ".venv\Scripts\python.exe" (
  uv venv --python %SF_PY% .venv
  if errorlevel 1 goto :fail
)
rem Its requirements ask for torch below 2.4, which cannot run on RTX 50-series cards.
rem Use the same PyTorch as Shengfang's engines (CUDA 12.8) instead.
echo torch==%SF_TORCH%> "%TEMP%\sf-sbv2-overrides.txt"
echo torchaudio==%SF_TORCH%>> "%TEMP%\sf-sbv2-overrides.txt"
rem faster-whisper 0.10 (transcription only, which Shengfang does not need) wants av 10, which has
rem no Windows wheel for Python 3.10, and old tokenizers, which drags transformers back to 2.x.
rem Pin a set that resolves together: newer faster-whisper, transformers 4.4x, and the gradio 4
rem that Style-Bert-VITS2 2.7 was written for (its preprocessing imports the gradio tabs).
echo faster-whisper==1.1.1>> "%TEMP%\sf-sbv2-overrides.txt"
echo transformers^>=4.40,^<4.50>> "%TEMP%\sf-sbv2-overrides.txt"
echo gradio^>=4.32,^<5>> "%TEMP%\sf-sbv2-overrides.txt"
rem pyopenjtalk (Japanese readings) still imports pkg_resources, which setuptools 81+ removed.
echo setuptools^<81>> "%TEMP%\sf-sbv2-overrides.txt"
call "%~dp0_torch.bat" ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail
uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt aivmlib --override "%TEMP%\sf-sbv2-overrides.txt" --extra-index-url %TORCH_INDEX% --index-strategy unsafe-best-match
if errorlevel 1 goto :fail
call "%~dp0_torch.bat" ".venv\Scripts\python.exe"
if errorlevel 1 goto :fail

echo Downloading the pretrained models ...
".venv\Scripts\python.exe" initialize.py --skip_default_models
if errorlevel 1 goto :fail
rem Shengfang only offers training once this marker exists (a half-finished setup leaves none).
echo ok> .shengfang-setup-ok
cd ..

echo.
echo Style-Bert-VITS2 installed. You can train voice models from the line library now.
pause
exit /b 0

:fail
echo.
echo Setup failed. Please copy the text above and send it to Claude.
pause
exit /b 1
