# -*- coding: utf-8 -*-
"""把启动器打包成 Shengfang.exe。

原来这步是 .bat，但 cmd 对 UTF-8 中文注释的解析会错乱（rem 前缀被多字节字符吃掉，
整行被当成命令执行）。用 Python 做就没这问题，顺便也不用开命令行窗口。
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = ROOT / ".venv" / "bin" / "python"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def run(cmd, label):
    print("· %s" % label, flush=True)
    p = subprocess.run(cmd, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=NO_WINDOW)
    out = p.stdout.decode("utf-8", "replace")
    print(out[-4000:], flush=True)
    if p.returncode != 0:
        raise SystemExit("%s 失败（退出码 %s）" % (label, p.returncode))


def uv_path():
    import shutil
    hit = shutil.which("uv")
    if hit:
        return hit
    c = Path.home() / ".local" / "bin" / "uv.exe"
    return str(c) if c.exists() else None


def main():
    if not PY.exists():
        raise SystemExit("还没有 .venv，先把软件正常启动一次")
    uv = uv_path()
    # .venv 是 uv 建的，里面默认没有 pip，所以优先走 uv
    run([uv, "pip", "install", "--python", str(PY), "pyinstaller"] if uv
        else [str(PY), "-m", "pip", "install", "-q", "pyinstaller"], "安装 PyInstaller")
    run([str(PY), "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--noconsole",
         "--name", "Shengfang",
         "--icon", str(ROOT / "assets" / "shengfang.ico"),
         "--version-file", str(ROOT / "version_info.txt"),
         str(ROOT / "launcher.py")], "打包")
    built = ROOT / "dist" / "Shengfang.exe"
    if not built.exists():
        raise SystemExit("打包跑完了但没找到 dist/Shengfang.exe")
    target = ROOT / "Shengfang.exe"
    target.write_bytes(built.read_bytes())
    print("好了：%s （%.1f MB）" % (target, target.stat().st_size / 1e6), flush=True)


if __name__ == "__main__":
    main()
