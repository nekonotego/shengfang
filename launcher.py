# -*- coding: utf-8 -*-
"""声坊 · 启动器。

双击打开的就是它。第一次运行时它负责把环境准备好（装 uv、建虚拟环境、装依赖、
下载 Kokoro 模型），全程显示进度，不再弹黑色命令行窗口。准备好之后它启动主程序，
确认主程序真的活起来了，才把自己关掉。

出错的话窗口会留着，日志就在上面，可以一键复制。

打包成 exe 之后这个文件就是入口（见 build_exe.bat），届时连系统 Python 都不需要：
uv 会自己下载一份 Python。
"""
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = "声坊"
# 打包后 exe 旁边才是真正的程序目录；没打包时就是本文件所在目录
HERE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
    else Path(__file__).resolve().parent
VENV = HERE / ".venv"
PY = VENV / "Scripts" / "python.exe"
PYW = VENV / "Scripts" / "pythonw.exe"
MODELS = HERE / "models"
# 模型文件和它的 SHA-256。下载完要核对：模型是会被 onnxruntime 直接加载执行的东西，
# 只靠 HTTPS 就等于「谁把这个地址换掉了我也不知道」。
# 这两个值是在开发机上对 2026-11-20 下载到的那两份文件算出来的（上游没有公布校验和）。
# 上游要是重新发布了同名文件，这里也要跟着更新，否则新下载的会被当成不对而删掉。
KOKORO = {
    "kokoro-v1.0.onnx": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
                         "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
    "voices-v1.0.bin": ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
                        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
PORTS = range(7860, 7880)
NO_WINDOW = 0x08000000 if os.name == "nt" else 0      # 子进程也不许弹控制台


class Cancelled(Exception):
    pass


# ---------------- 准备工作（跑在子线程里）----------------

def run(cmd, say, extra_env=None, **kw):
    say("$ " + (cmd if isinstance(cmd, str) else " ".join(str(c) for c in cmd)))
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(cmd, cwd=str(HERE), stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", bufsize=1,
                         creationflags=NO_WINDOW, env=env,
                         shell=isinstance(cmd, str), **kw)
    for line in p.stdout:
        line = line.rstrip()
        if line:
            say("  " + line[:200])
    code = p.wait()
    if code != 0:
        raise RuntimeError("命令失败（退出码 %s）" % code)


def find_uv():
    import shutil
    hit = shutil.which("uv")
    if hit:
        return hit
    for c in (Path.home() / ".local" / "bin" / "uv.exe", Path.home() / ".cargo" / "bin" / "uv.exe"):
        if c.exists():
            return str(c)
    return None


def ensure_uv(say):
    uv = find_uv()
    if uv:
        say("uv 已就位。")
        return uv
    say("第一次运行，正在安装 uv（Python 环境管理器）…")
    run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
         "irm https://astral.sh/uv/install.ps1 | iex"], say)
    uv = find_uv()
    if not uv:
        raise RuntimeError("装完 uv 之后仍然找不到它。可以手动安装一次再打开本程序。")
    return uv


def smart_app_control_on():
    """Windows 11 的「智能应用控制」是不是在强制执行。

    开着的时候它拒绝加载没有签名的 Python，而 uv 自己下载的那份没有签名，
    建出来的环境一启动就是 WinError 4551，界面上看不出任何原因。
    """
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\CI\Policy") as k:
            return winreg.QueryValueEx(k, "VerifiedAndReputablePolicyState")[0] == 1
    except (OSError, ImportError, ValueError):
        return False


def ensure_venv(uv, say):
    if PY.exists():
        say("Python 环境已就位。")
        return
    env = {}
    if smart_app_control_on():
        # 只认系统里装的签名版 Python，绝不让 uv 下载
        env = {"UV_PYTHON_PREFERENCE": "only-system", "UV_PYTHON_DOWNLOADS": "never"}
        say("检测到智能应用控制在强制执行，只使用系统里已签名的 Python。")
        probe = subprocess.run([uv, "python", "find", "3.12"],
                               cwd=str(HERE), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                               env=dict(os.environ, **env))
        if probe.returncode != 0:
            raise RuntimeError(
                "这台电脑开着「智能应用控制」，它不允许运行没有签名的 Python，\n"
                "而本程序自己下载的那份正是没有签名的。\n\n"
                "请先装一份 python.org 的签名版 Python 3.12：\n"
                "    https://www.python.org/downloads/\n"
                "（选 Windows installer 64-bit，“只为我安装”就够）\n"
                "装好之后再打开本程序即可。\n\n"
                "不需要关掉智能应用控制——它没法只放行一个程序，"
                "而且一旦关掉，要再打开只能重装 Windows。")
        say("正在创建 Python 环境…")
    else:
        say("正在创建 Python 环境（uv 会自己下载一份 Python，不用你装）…")
    run([uv, "venv", "--python", "3.12", str(VENV)], say, extra_env=env)
    say("正在安装依赖…")
    run([uv, "pip", "install", "--python", str(PY), "-r", str(HERE / "requirements.txt")], say)


def ensure_window_lib(uv, say):
    probe = subprocess.run([str(PY), "-c", "import webview"], cwd=str(HERE),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
    if probe.returncode == 0:
        say("窗口组件已就位。")
        return
    say("正在安装窗口组件…")
    try:
        run([uv, "pip", "install", "--python", str(PY), "pywebview"], say)
    except RuntimeError:
        say("窗口组件装不上，等会儿会改用浏览器打开，不影响使用。")


def sha256(path, chunk=1 << 20):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def ensure_models(say):
    MODELS.mkdir(exist_ok=True)
    (HERE / "outputs").mkdir(exist_ok=True)
    for name, (url, want) in KOKORO.items():
        dest = MODELS / name
        if dest.exists() and dest.stat().st_size > 0:
            continue
        say("正在下载 %s …" % name)
        part = dest.with_suffix(dest.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                last = 0.0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if time.time() - last > 0.5:
                        last = time.time()
                        say("  %.0f MB%s" % (done / 1e6, " / %.0f MB" % (total / 1e6) if total else ""),
                            replace=True)
            got = sha256(part)
            if got != want:
                part.unlink(missing_ok=True)
                say("  %s 的校验和对不上（%s…），已删除。Kokoro 快速预览将不可用。" % (name, got[:16]))
                continue
            part.replace(dest)
        except Exception as e:
            part.unlink(missing_ok=True)
            # Kokoro 只是快速预览，下不动也能用主力引擎，不该卡住启动
            say("  下载失败（%s），跳过。Kokoro 快速预览将不可用。" % type(e).__name__)


def app_alive(port):
    """这个端口上的是不是界面本身。以前只看「端口上有人应答」，而上一轮留下的引擎
    进程也占着这个区间里的端口，于是主程序其实没起来也会被当成启动成功。"""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/busy" % port, timeout=1.5) as r:
            return b'"busy"' in r.read(200)
    except Exception:
        return False


def launch_app(say):
    exe = PYW if PYW.exists() else PY
    say("正在启动%s…" % APP_NAME)
    proc = subprocess.Popen([str(exe), str(HERE / "main.py")], cwd=str(HERE),
                            stdin=subprocess.DEVNULL,
                            stdout=open(HERE / "app_log.txt", "a", encoding="utf-8", errors="replace"),
                            stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                            env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
    end = time.time() + 90
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError("主程序启动后立刻退出了。详情见 app_log.txt。")
        if any(app_alive(p) for p in PORTS):
            say("启动成功。")
            return
        time.sleep(0.5)
    raise RuntimeError("等了 90 秒主程序还没响应。详情见 app_log.txt。")


def all_set() -> bool:
    """装齐了就不必再碰网络——离线也要能双击就用。"""
    if not PY.exists():
        return False
    # 直接 import app，而不是挑几个包来验：这样少一个依赖、少一行 import
    # 都会在这里暴露，而不是等窗口弹出来之后才崩。
    # （之前只验 webview/fastapi/uvicorn，app.py 后来加了 numpy 和 audio_post，
    #   漏装的话检查照样通过。）
    probe = subprocess.run([str(PY), "-c", "import webview, app"],
                           cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
    if probe.returncode != 0:
        return False
    return all((MODELS / n).exists() for n in KOKORO)


def prepare(say):
    if all_set():
        say("环境已就绪，直接启动。")
        launch_app(say)
        return
    uv = ensure_uv(say)
    ensure_venv(uv, say)
    ensure_window_lib(uv, say)
    ensure_models(say)
    launch_app(say)


# ---------------- 窗口 ----------------

def main():
    # 环境已经齐了就不该再打扰人：不开任何窗口，直接把应用拉起来。
    # 这个进度窗口只为首次安装存在。
    if all_set():
        try:
            launch_app(lambda *a, **k: None)
            return
        except Exception:
            pass          # 起不来再退回到下面的窗口，让人看见原因

    import tkinter as tk
    from tkinter import ttk

    win = tk.Tk()
    win.title(APP_NAME)
    win.geometry("640x230")
    win.configure(bg="#14181f")
    try:
        ico = HERE / "assets" / "shengfang.ico"
        if ico.exists():
            win.iconbitmap(str(ico))
    except Exception:
        pass

    tk.Label(win, text=APP_NAME, bg="#14181f", fg="#f4f7fc",
             font=("Microsoft YaHei UI", 20, "bold")).pack(pady=(22, 2))
    status = tk.Label(win, text="正在准备…", bg="#14181f", fg="#9aa5b5",
                      font=("Microsoft YaHei UI", 10))
    status.pack()
    bar = ttk.Progressbar(win, mode="indeterminate", length=520)
    bar.pack(pady=14)
    bar.start(12)

    box = tk.Text(win, height=10, bg="#0f1219", fg="#8d99ab", bd=0, highlightthickness=0,
                  insertbackground="#8d99ab", font=("Consolas", 9), wrap="none", state="disabled")
    # 日志默认收起：第一次装的人想看的是"还要多久"，不是 uv 的输出
    shown = {"on": False}

    def toggle_log():
        shown["on"] = not shown["on"]
        if shown["on"]:
            box.pack(fill="both", expand=True, padx=18, pady=(0, 10))
            more.configure(text="收起详情")
            win.geometry("640x420")
        else:
            box.pack_forget()
            more.configure(text="详情")
            win.geometry("640x230")

    more = tk.Button(win, text="详情", command=toggle_log, relief="flat",
                     bg="#14181f", fg="#6f7a8b", bd=0, font=("Microsoft YaHei UI", 9))
    more.pack(pady=(0, 6))

    buttons = tk.Frame(win, bg="#14181f")
    msgs = queue.Queue()
    done = {"ok": None, "error": None}

    logf = None
    try:
        logf = open(HERE / "launcher_log.txt", "w", encoding="utf-8", errors="replace", buffering=1)
        logf.write("--- %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
    except OSError:
        pass

    def say(text, replace=False):
        msgs.put((text, replace))
        if logf and not replace:      # 进度行刷得太频，不落盘
            try:
                logf.write(text + "\n")
            except OSError:
                pass

    def worker():
        try:
            prepare(say)
            done["ok"] = True
        except Exception as e:
            done["ok"] = False
            done["error"] = "%s: %s" % (type(e).__name__, e)
            if logf:
                import traceback
                try:
                    logf.write("失败：%s\n%s\n" % (done["error"], traceback.format_exc()))
                except OSError:
                    pass

    live = {"progress": False}      # 上一行是不是进度行

    def pump():
        wrote = False
        while True:
            try:
                text, replace = msgs.get_nowait()
            except queue.Empty:
                break
            wrote = True
            box.configure(state="normal")
            if replace and live["progress"]:
                box.delete("end-2l", "end-1l")      # 进度行就地刷新，不要刷屏
            live["progress"] = replace              # 第一条进度要新起一行，别吃掉标题
            box.insert("end", text + "\n")
            box.see("end")
            box.configure(state="disabled")
            if not replace and not text.startswith(("$", "  ")):
                status.configure(text=text)
        if done["ok"] is None:
            win.after(120 if wrote else 250, pump)
            return
        bar.stop()
        bar.pack_forget()
        if done["ok"]:
            status.configure(text="已启动，这个窗口可以关了。", fg="#7ee2a8")
            win.after(1200, win.destroy)            # 主窗口已经起来，自己退场
            return
        status.configure(text="没能启动。", fg="#e88f8f")
        if not shown["on"]:
            toggle_log()
        tk.Label(win, text=done["error"], bg="#14181f", fg="#e8c87e",
                 font=("Microsoft YaHei UI", 9), wraplength=580).pack(pady=(0, 6))

        def copy_log():
            win.clipboard_clear()
            win.clipboard_append(box.get("1.0", "end"))
            copy_btn.configure(text="已复制")

        copy_btn = tk.Button(buttons, text="复制日志", command=copy_log)
        copy_btn.pack(side="left", padx=6)
        tk.Button(buttons, text="重试", command=lambda: (win.destroy(), main())).pack(side="left", padx=6)
        tk.Button(buttons, text="关闭", command=win.destroy).pack(side="left", padx=6)
        buttons.pack(pady=(0, 14))

    threading.Thread(target=worker, daemon=True).start()
    win.after(200, pump)
    win.mainloop()


if __name__ == "__main__":
    main()
