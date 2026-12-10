@echo off
rem Installs the PyTorch build chosen by _gpusel.bat into the environment whose
rem python.exe is %1. Call _gpusel.bat first.
if /i "%SF_GPU%"=="amd" goto :amd
uv pip install --python "%~1" torch==%SF_TORCH% torchaudio==%SF_TORCH% --index-url %TORCH_INDEX%
exit /b %ERRORLEVEL%

:amd
rem From AMD's guide "Install PyTorch for Radeon GPUs on Windows", ROCm 7.2.1.
set "RR=https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1"
uv pip install --python "%~1" "%RR%/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl" "%RR%/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl" "%RR%/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl" "%RR%/rocm-7.2.1.tar.gz"
if errorlevel 1 exit /b 1
uv pip install --python "%~1" "%RR%/torch-2.9.1%%2Brocm7.2.1-cp312-cp312-win_amd64.whl" "%RR%/torchaudio-2.9.1%%2Brocm7.2.1-cp312-cp312-win_amd64.whl"
exit /b %ERRORLEVEL%
