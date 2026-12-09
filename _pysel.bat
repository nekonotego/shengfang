@echo off
rem Picks which Python uv is allowed to use.
rem
rem Shengfang prefers a Python installed from python.org, because those builds
rem are Authenticode-signed by the Python Software Foundation. uv's own
rem downloaded CPython builds are NOT signed, and Windows Smart App Control
rem (Windows 11, "App and browser control" in Windows Security) refuses to load
rem an unsigned interpreter, so an engine built on one fails to start with no
rem obvious reason.
rem
rem When Smart App Control is enforcing we therefore refuse to fall back to an
rem unsigned Python and say so, instead of building an environment that cannot
rem run. Smart App Control cannot allow a single program, and turning it off is
rem irreversible (re-enabling it requires reinstalling Windows), so the fix is
rem to install Python from python.org rather than to weaken the setting.
set "UV_PYTHON_PREFERENCE=system"
set "SF_SAC=0"
for /f "tokens=3" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy" /v VerifiedAndReputablePolicyState 2^>nul') do set "SF_SAC=%%a"
if /i not "%SF_SAC%"=="0x1" exit /b 0
set "UV_PYTHON_PREFERENCE=only-system"
set "UV_PYTHON_DOWNLOADS=never"
echo Smart App Control is enforcing: only a signed Python will be used.
exit /b 0
