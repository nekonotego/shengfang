# -*- coding: utf-8 -*-
"""A stranger's PC: install, open, hear a line, uninstall. Run by .github/workflows/windows-install.yml.

    python tests/windows/check_install.py Shengfang-Setup-x.y.z.exe OUT_DIR

Exits non-zero at the first thing a new user would trip over. OUT_DIR gets screenshots and logs.
Not covered: the GPU engines, and how anything sounds. Those need a real PC and a pair of ears.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import ImageGrab

SETUP, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
APP = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Shengfang"
# 用户自己的东西，卸载时留着是说好的。别的都不该剩下
KEEP = {"outputs", "projects", "refs", "scripts", "video", "voices_cloned.json", "characters.json"}


def shot(name):
    try:
        ImageGrab.grab().save(OUT / (name + ".png"))
    except OSError as e:
        print("no screenshot:", e)


def step(text):
    print("== " + text, flush=True)


def fail(text):
    shot("failed")
    for log in ("launcher_log.txt", "app_log.txt"):
        if (APP / log).exists():
            data = (APP / log).read_text(encoding="utf-8", errors="replace")
            (OUT / log).write_text(data, encoding="utf-8")
            print("--- %s\n%s" % (log, data[-2500:]))
    raise SystemExit("FAILED: " + text)


def get(url, body=None):
    head = {"Content-Type": "application/json", "X-Shengfang": "1"} if body is not None else {}
    req = urllib.request.Request(url, headers=head, data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def find_port():
    for p in range(7860, 7880):
        try:
            if b'"busy"' in get("http://127.0.0.1:%d/api/busy" % p):
                return p
        except OSError:
            pass
    return None


step("install, no questions asked")
r = subprocess.run([str(SETUP), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=" + str(OUT / "setup.log")], timeout=600)
if r.returncode or not (APP / "Shengfang.exe").exists():
    fail("the installer ended with %s and Shengfang.exe is %s" % (r.returncode, "there" if (APP / "Shengfang.exe").exists() else "missing"))

step("double-click it for the first time")
t0 = time.time()
subprocess.Popen([str(APP / "Shengfang.exe")], cwd=str(APP))
port, seen = None, False
while time.time() - t0 < 1200 and not port:
    time.sleep(3)
    port = find_port()
    if not seen and time.time() - t0 > 20:
        shot("1-first-start")
        seen = True
if not port:
    fail("no window after 20 minutes")
print("ready after %d s on port %d" % (time.time() - t0, port))
time.sleep(12)
shot("2-main-window")
url = "http://127.0.0.1:%d" % port
if b"<html" not in get(url + "/").lower():
    fail("the page is empty")

step("one line of speech on the CPU")
if not (APP / "models" / "kokoro-v1.0.onnx").exists():
    fail("the preview voice was not downloaded")
item = json.loads(get(url + "/api/tts", {"text": "The shop opens at nine. Bring your own bag.", "lang": "en-us", "voice": "af_heart"}))
audio, rate = sf.read(str(APP / "outputs" / item["file"]))
print("%.1f s, peak %.2f" % (len(audio) / rate, np.abs(audio).max()))
if len(audio) / rate < 1.5 or np.abs(audio).max() < 0.05:
    fail("the file is silent or cut off")

step("close and uninstall")
subprocess.run(["taskkill", "/F", "/T", "/IM", "Shengfang.exe"], capture_output=True)
subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '%s*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" % APP], capture_output=True)
time.sleep(5)
# 引擎有十几 GB，这里不真装，只放一个占位的文件夹。名单从 app.py 里读，加了新引擎不用改这里
engines = sorted(set(re.findall(r'ROOT / "(\.venv-[\w-]+)"', (APP / "app.py").read_text(encoding="utf-8"))))
print("engine folders:", engines)
for name in engines + ["irodori", "cosyvoice"]:
    (APP / name / "Lib").mkdir(parents=True, exist_ok=True)
    (APP / name / "Lib" / "x.py").write_text("1")
subprocess.run([str(APP / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=600)
for _ in range(60):
    if not (APP / "unins000.exe").exists():
        break
    time.sleep(2)
time.sleep(5)
left = sorted(p.name for p in APP.iterdir()) if APP.exists() else []
print("left behind:", left)
if "outputs" not in left:
    raise SystemExit("FAILED: uninstalling deleted the user's audio")
extra = [n for n in left if n not in KEEP]
if extra:
    raise SystemExit("FAILED: uninstalling left these behind: " + ", ".join(extra))
print("OK")
