# -*- coding: utf-8 -*-
"""对抗性测试：拿畸形输入打自己的接口。

这不是"确认功能正常"的测试，是专门找破绽的：路径穿越、格式串滥用、
超长输入、畸形 Range、并发。跑之前先 serve_test 起一个实例。
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 7880
BASE = "http://127.0.0.1:%d" % PORT
ROOT = os.path.dirname(os.path.abspath(__file__))
findings = []


def rec(sev, title, detail):
    findings.append({"严重度": sev, "问题": title, "细节": str(detail)[:400]})
    print("[%s] %s\n    %s" % (sev, title, str(detail)[:300]), flush=True)


def ok(title, detail=""):
    print("[ 挡住 ] %s%s" % (title, ("  " + str(detail)[:150]) if detail else ""), flush=True)


def call(path, body=None, method=None, raw=False, timeout=30, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(BASE + path, data=data,
                                 method=method or ("POST" if data else "GET"), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
            return r.status, (payload if raw else json.loads(payload.decode("utf-8", "replace")))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        return -1, "%s: %s" % (type(e).__name__, e)


def existing_wav():
    code, d = call("/api/history")
    if code == 200 and isinstance(d, list):
        for i in d:
            if i.get("file", "").endswith(".wav"):
                return i["file"]
    return None


print("=" * 70)
print("1. 路径穿越：想读 outputs 以外的文件")
print("=" * 70)
for probe in ["../app.py", "..\\app.py", "../../Windows/win.ini",
              "....//app.py", "%2e%2e%2fapp.py", "outputs/../app.py",
              "a/../../app.py", "\\\\?\\C:\\Windows\\win.ini"]:
    code, d = call("/audio/" + urllib.parse.quote(probe, safe=""), raw=True)
    if code == 200:
        rec("严重", "/audio 能读到 outputs 外的文件", "%s -> 200, %d 字节" % (probe, len(d)))
    else:
        ok("/audio 挡住 " + probe[:28], code)

for probe in ["../app.py", "../../app.py", "..\\..\\app.py"]:
    code, d = call("/api/loudness", {"text": probe})
    if code == 200:
        rec("严重", "/api/loudness 读到了目录外的文件", "%s -> %s" % (probe, d))
    else:
        ok("/api/loudness 挡住 " + probe, code)

print()
print("=" * 70)
print("2. 导出的命名规则：用户可控的 format 串")
print("=" * 70)
wav = existing_wav()
if not wav:
    rec("提示", "outputs 里没有 wav，导出相关的测试跳过了", "")
else:
    base = {"entries": [{"file": wav, "name": "x", "character": "c", "lang": "zh"}],
            "preset": "raw", "lufs": None, "trim": False}

    # 2a. 属性访问
    code, d = call("/api/export", dict(base, pattern="{index.__class__}"), raw=True, timeout=60)
    if code == 200:
        try:
            names = zipfile.ZipFile(io.BytesIO(d)).namelist()
        except Exception as e:
            names = ["读不出 zip: %s" % e]
        rec("中", "命名规则里能访问对象属性", "{index.__class__} 被接受，产出 %s" % names)
    else:
        ok("属性访问被挡", code)

    # 2b. 超大宽度 —— 想让它分配巨大的字符串
    t0 = time.time()
    code, d = call("/api/export", dict(base, pattern="{index:>200000000}"), raw=True, timeout=120)
    took = time.time() - t0
    if code == 200:
        rec("中", "超大宽度被接受", "耗时 %.1fs，产出 %d 字节" % (took, len(d)))
    elif code == -1:
        rec("高", "超大宽度把请求打挂了", "耗时 %.1fs：%s" % (took, d))
    elif code >= 500:
        rec("中", "超大宽度导致 500", "耗时 %.1fs：%s" % (took, d))
    else:
        ok("超大宽度被挡", "%s，耗时 %.1fs" % (code, took))

    # 2c. 服务还活着吗
    code, _ = call("/api/busy", timeout=10)
    if code != 200:
        rec("高", "上一步之后服务没反应了", code)
    else:
        ok("服务还活着", code)

    # 2d. zip 里的路径
    for pat in ["../../evil", "..\\..\\evil", "{name}/../../evil", "/abs/evil"]:
        code, d = call("/api/export", dict(base, pattern=pat), raw=True, timeout=60)
        if code == 200:
            try:
                names = [n for n in zipfile.ZipFile(io.BytesIO(d)).namelist() if n.endswith(".wav")]
            except Exception:
                names = []
            # 只有真的能跳出去才算：绝对路径、带路径分隔符、
            # 或者某一段正好是 ".."。
            # 文件名里含有 ".." 这两个字符本身没问题（斜杠早被替换了），
            # 之前这里写成 '".." in n' 连着报了三条假漏洞。
            def escapes(nm):
                if nm.startswith("/") or nm.startswith("\\") or ":" in nm[:3]:
                    return True
                parts = nm.replace("\\", "/").split("/")
                return len(parts) > 1 or any(x == ".." for x in parts)
            bad = [n for n in names if escapes(n)]
            if bad:
                rec("高", "zip 里出现了会跳出目录的路径", "%s -> %s" % (pat, bad))
            else:
                ok("zip 路径安全 " + pat, names[:1])
        else:
            ok("命名规则被挡 " + pat, code)

print()
print("=" * 70)
print("3. 视频上传的文件名")
print("=" * 70)
tiny = b"\x00" * 64
for nm in ["../evil.mp4", "..\\evil.mp4", "..", ".", "CON", "a\x00b.mp4", "x" * 300 + ".mp4", ""]:
    try:
        q = urllib.parse.quote(nm, safe="")
    except Exception:
        continue
    req = urllib.request.Request(BASE + "/api/video?name=" + q, data=tiny, method="POST",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        saved = d.get("name") or d.get("file") or str(d)
        p = os.path.normpath(os.path.join(ROOT, "video", str(saved)))
        inside = os.path.commonpath([p, os.path.join(ROOT, "video")]) == os.path.join(ROOT, "video")
        if not inside:
            rec("严重", "视频上传跑出了 video 目录", "%r -> %r" % (nm, saved))
        else:
            ok("视频名安全 %r" % nm[:22], saved)
    except urllib.error.HTTPError as e:
        ok("视频名被拒 %r" % nm[:22], e.code)
    except Exception as e:
        rec("中", "视频上传在畸形文件名上抛异常", "%r -> %s: %s" % (nm[:22], type(e).__name__, e))

print()
print("=" * 70)
print("4. 畸形 Range 头")
print("=" * 70)
code, d = call("/api/video/__none__.mp4")
ok("不存在的视频", code)
vids = [f for f in os.listdir(os.path.join(ROOT, "video"))] if os.path.isdir(os.path.join(ROOT, "video")) else []
vid = next((v for v in vids if v.lower().endswith((".mp4", ".webm", ".mov"))), None)
if not vid:
    print("  （没有视频文件，跳过）")
else:
    for h in ["bytes=99999999999-", "bytes=-1", "bytes=5-1", "bytes=abc-def",
              "bytes=", "bytes=0-99999999999", "bytes=1-2-3"]:
        code, d = call("/api/video/" + urllib.parse.quote(vid), raw=True,
                       headers={"Range": h}, timeout=20)
        if code == -1 or code >= 500:
            rec("中", "畸形 Range 让服务报错", "%s -> %s %s" % (h, code, str(d)[:120]))
        else:
            ok("Range %s" % h, code)

print()
print("=" * 70)
print("5. 超长 / 畸形请求体")
print("=" * 70)
code, d = call("/api/tts", {"text": "あ" * 200000, "lang": "ja-irodori", "voice": "custom"}, timeout=30)
ok("超长文本", "%s %s" % (code, str(d)[:90]))
code, d = call("/api/project", {"name": "x" * 5000, "clips": []})
ok("超长工程名", "%s %s" % (code, str(d)[:90]))
code, d = call("/api/project", {"name": "../../../evil", "clips": []})
if code == 200:
    import glob
    leaked = glob.glob(os.path.join(ROOT, "*evil*.json")) + glob.glob(os.path.join(ROOT, "..", "*evil*.json"))
    if leaked:
        rec("严重", "工程名跑出了 projects 目录", leaked)
    else:
        ok("工程名被净化", d)
else:
    ok("工程名被拒", code)
code, d = call("/api/export", {"entries": [], "preset": "../../etc"}, timeout=20)
ok("不存在的预设", "%s %s" % (code, str(d)[:90]))

print()
print("=" * 70)
print("结果")
print("=" * 70)
if not findings:
    print("没有发现问题")
else:
    for f in findings:
        print("[%s] %s" % (f["严重度"], f["问题"]))
        print("      " + f["细节"][:200])
print("共 %d 条" % len(findings))
