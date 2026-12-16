# -*- coding: utf-8 -*-
"""声坊 · 桌面入口。

开一个真正的程序窗口（Windows 上用系统自带的 WebView2），不需要浏览器、没有地址栏。
关掉窗口就整个退出，后台引擎也跟着停（app.py 里注册了 atexit）。

没装 pywebview 或者系统缺 WebView2 运行时的话，会自动退回用浏览器打开，不至于起不来。
"""
import json
import socket
import sys
import urllib.request
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

def log(msg: str) -> None:
    # 启动器已经把 stdout 重定向到 app_log.txt 了，这里只管 print，
    # 再往文件里写一遍会出现重复行。
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


HOST = "127.0.0.1"
PORT = 7860
TITLE = "声坊 Shengfang"


class Server(uvicorn.Server):
    """跑在子线程里，所以不能让它装信号处理（那只能在主线程做）。"""

    def install_signal_handlers(self):
        pass


# 引擎各自占用的端口，界面不能抢。以前这里是写死的 {7861, 7862, 7863, 8001}，
# 而引擎后来占到了 7866：界面拿到 7864 之后，Chatterbox / CosyVoice / 对齐组件
# 就绑不上端口，看上去像「进程意外退出」。所以直接问 app.py 要。
def worker_ports(backend) -> set:
    return {w["port"] for w in backend.WORKERS.values()} | {8001}


def free_port(start: int, tries: int = 20, busy=frozenset()) -> int:
    for p in range(start, start + tries):
        if p in busy:
            continue
        with socket.socket() as s:
            if s.connect_ex((HOST, p)) != 0:
                return p
    return start


def wait_up(port: int, timeout: float = 60) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex((HOST, port)) == 0:
                return True
        time.sleep(0.2)
    return False


def main() -> int:
    import app as backend

    # 上次要是被强杀（任务管理器、断电），引擎进程会留下来占着显存，
    # 新开的引擎就会 CUDA OOM。所以开工第一件事是把它们收掉。
    try:
        stale = backend.reap_stale_workers()
        if stale:
            log("收掉了上次留下的引擎进程：%s" % "、".join(stale))
    except Exception as e:
        log("清理旧引擎进程时出错（不影响启动）：%s" % e)

    port = free_port(PORT, busy=worker_ports(backend))
    server = Server(uvicorn.Config(backend.app, host=HOST, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    if not wait_up(port):
        log("后台没能起来")
        return 1
    log("后台就绪，端口 %d" % port)
    url = f"http://{HOST}:{port}"

    # 主力日语引擎先在后台加载，省掉第一次合成的等待
    try:
        if backend.worker_status("irodori")["installed"]:
            backend.worker_start("irodori")
    except Exception:
        pass

    try:
        import webview
    except ImportError:
        log("没装 pywebview，改用浏览器打开：%s" % url)
        print("想要独立窗口的话：.venv\\Scripts\\pip install pywebview")
        webbrowser.open(url)
        return serve_forever()

    icon = ROOT / "assets" / "shengfang.ico"
    win = webview.create_window(TITLE, url, width=1280, height=880, min_size=(960, 640))

    def on_closing():
        """关窗就是退出，正在跑的生成和模型下载会一起没掉——先问一句。"""
        try:
            with urllib.request.urlopen(f"{url}/api/busy", timeout=8) as r:
                st = json.load(r)
        except Exception as e:
            log("关窗检查失败（%s），不挡路" % type(e).__name__)
            return True
        log("关窗检查：busy=%s %s" % (st.get("busy"), st.get("what", "")))
        if not st.get("busy"):
            return True
        return bool(win.create_confirmation_dialog(
            TITLE, "%s。\n关掉会中断它，确定关闭吗？" % st.get("what", "还有任务没完成")))

    try:
        win.events.closing += on_closing
    except Exception as e:                  # 老版本没有这个事件，不值得为它中断启动
        log("关闭确认装不上（%s），跳过" % type(e).__name__)
    log("窗口打开 pywebview=%s" % getattr(webview, "__version__", "?"))
    opened = time.time()
    try:
        webview.start(icon=str(icon)) if icon.exists() else webview.start()
    except TypeError:                      # 老版本的 pywebview 不认 icon
        webview.start()
    except Exception as e:                 # 多半是缺 WebView2 运行时
        log("开窗口失败（%s: %s），改用浏览器" % (type(e).__name__, e))
        webbrowser.open(url)
        return serve_forever()
    alive = time.time() - opened
    # 窗口是正常关掉的，还是压根没开起来？只看退出码分不出来，所以记一下它活了多久
    log("窗口关闭，存活 %.1f 秒%s" % (alive, "（太短，窗口很可能没真的打开）" if alive < 3 else ""))
    return 0


def serve_forever() -> int:
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
