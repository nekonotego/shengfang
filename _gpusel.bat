@echo off
rem Decides which PyTorch build the engines get. Call it from a setup script.
rem
rem   SF_GPU   nvidia | amd | intel | cpu
rem   SF_PY    Python version for the engine environments
rem   SF_TORCH PyTorch version
rem
rem NVIDIA is the supported, tested path (CUDA 12.8 builds).
rem AMD and Intel are EXPERIMENTAL: the scripts are written from the vendors'
rem install guides but have not been run on real AMD or Intel hardware.
rem   AMD:   AMD's own PyTorch for Windows (ROCm 7.2.1). It only exists for
rem          Python 3.12 and Windows 11, and only for newer cards
rem          (RX 9000 series, RX 7700 and up, Radeon PRO W7800/W7900, Ryzen AI Max).
rem   Intel: PyTorch's XPU build, for Arc graphics (A/B series, Core Ultra).
rem Anything else gets the CPU build: everything works, slowly.
rem
rem To force a choice, set SHENGFANG_GPU=nvidia, amd, intel or cpu before running.
set "SF_GPU="
if defined SHENGFANG_GPU set "SF_GPU=%SHENGFANG_GPU%"
if defined SF_GPU goto :chosen
where nvidia-smi >nul 2>nul
if not errorlevel 1 set "SF_GPU=nvidia"
if defined SF_GPU goto :chosen
for /f "usebackq delims=" %%g in (`powershell -NoProfile -Command "$n=(Get-CimInstance Win32_VideoController).Name -join ';'; if($n -match 'NVIDIA'){'nvidia'}elseif($n -match 'RX 9\d\d\d' -or $n -match 'RX 7[7-9]\d\d' -or $n -match 'R9700' -or $n -match 'W7[89]\d\d' -or $n -match '80[56]0S'){'amd'}elseif($n -match 'Arc'){'intel'}else{'cpu'}"`) do set "SF_GPU=%%g"
if not defined SF_GPU set "SF_GPU=cpu"

:chosen
set "SF_PY=3.10"
set "SF_TORCH=2.10.0"
set "TORCH_INDEX=https://download.pytorch.org/whl/cpu"
if /i "%SF_GPU%"=="nvidia" set "TORCH_INDEX=https://download.pytorch.org/whl/cu128"
if /i "%SF_GPU%"=="intel" set "TORCH_INDEX=https://download.pytorch.org/whl/xpu"
if /i "%SF_GPU%"=="amd" (
  set "SF_PY=3.12"
  set "SF_TORCH=2.9.1"
  set "TORCH_INDEX="
)
echo GPU: %SF_GPU%   Python: %SF_PY%   PyTorch: %SF_TORCH%
if /i "%SF_GPU%"=="amd" echo AMD support is experimental. Needs Windows 11 and AMD driver 26.2.2 or newer.
if /i "%SF_GPU%"=="intel" echo Intel support is experimental. Needs a current Intel Arc graphics driver.
if /i "%SF_GPU%"=="cpu" echo No supported GPU found: the engines will run on the CPU, which is slow.
exit /b 0
