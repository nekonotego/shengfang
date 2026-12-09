"""在桌面建一个「声坊」快捷方式。

为什么不直接写在 .bat 里：快捷方式的名字和说明是中文，而 .bat 里的
非 ASCII 字符在 OEM 代码页不是 936 的机器上会被 cmd 逐字节误读，
引号和 ^ 续行跟着错位——这个坑之前已经踩过一次。
PowerShell 读 .ps1 时认 UTF-8 BOM，所以这里把脚本写成带 BOM 的临时文件再跑。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "声坊"
DESC = "声坊 — 本地语音合成"


def main() -> int:
    pyw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pyw.exists():
        print("找不到 %s，先把主程序的环境装好" % pyw)
        return 1
    launcher = ROOT / "launcher.py"
    icon = ROOT / "assets" / "shengfang.ico"

    ps = f"""
$ErrorActionPreference = 'Stop'
$desk = [Environment]::GetFolderPath('Desktop')
$link = Join-Path $desk '{NAME}.lnk'
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($link)
$s.TargetPath = '{pyw}'
$s.Arguments = '"{launcher}"'
$s.WorkingDirectory = '{ROOT}'
$s.IconLocation = '{icon}'
$s.Description = '{DESC}'
$s.Save()
Write-Host ('OK ' + $link)
""".lstrip()

    # 带 BOM 写出去，PowerShell 5.1 才会按 UTF-8 读
    fd, path = tempfile.mkstemp(suffix=".ps1")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(ps)
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-File", path],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    out = (r.stdout or "").strip()
    if r.returncode != 0:
        print("建快捷方式失败：")
        print((r.stderr or out or "没有输出")[-1500:])
        return 1
    print(out or "建好了")
    print("以后双击桌面上的「%s」就行，不会弹黑窗口。" % NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
