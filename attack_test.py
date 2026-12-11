# -*- coding: utf-8 -*-
"""对抗性测试：拿畸形输入打自己的接口。

这不是"确认功能正常"的测试，是专门找破绽的：路径穿越、格式串滥用、
超长输入、畸形 Range、跨站请求、DNS 重绑定、直接打引擎进程。
跑之前先 serve_test 起一个实例。测试造出来的工程和视频文件，结束时会删掉。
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
# 结束时只删测试自己造出来的文件——以前跑完会留下 evil.json、CON 这些。
# 两个条件都要满足才删：开测时不存在，而且是测试亲手请求创建、服务端回报的那个名字。
# 只按"新出现"删的话，测试运行期间你自己在声坊里存的工程也会被一起删掉。
_before = {d: set(os.listdir(os.path.join(ROOT, d))) if os.path.isdir(os.path.join(ROOT, d)) else set()
           for d in ("projects", "video", "scripts")}
_created = {"projects": set(), "video": set(), "scripts": set()}


def rec(sev, title, detail):
    findings.append({"严重度": sev, "问题": title, "细节": str(detail)[:400]})
    print("[%s] %s\n    %s" % (sev, title, str(detail)[:300]), flush=True)


def ok(title, detail=""):
    print("[ 挡住 ] %s%s" % (title, ("  " + str(detail)[:150]) if detail else ""), flush=True)


def call(path, body=None, method=None, raw=False, timeout=30, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    # 默认扮成声坊自己的页面（带 X-Shengfang），这样测的是接口内部的校验；
    # 第 6 节再专门去掉它、换成别的网站来打。
    h = {"Content-Type": "application/json", "X-Shengfang": "1"}
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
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
                                 headers={"Content-Type": "application/octet-stream", "X-Shengfang": "1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        saved = d.get("name") or d.get("file") or str(d)
        _created["video"].add(os.path.basename(str(saved)))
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
if code == 200 and isinstance(d, dict) and d.get("file"):
    _created["projects"].add(os.path.basename(d["file"]) + ".json")
ok("超长工程名", "%s %s" % (code, str(d)[:90]))
code, d = call("/api/project", {"name": "../../../evil", "clips": []})
if code == 200 and isinstance(d, dict) and d.get("file"):
    _created["projects"].add(os.path.basename(d["file"]) + ".json")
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
print("6. 别的网页借你的浏览器打声坊（跨站请求 / DNS 重绑定）")
print("=" * 70)


def expect_block(title, code, d):
    if code == 403:
        ok(title, code)
    else:
        rec("严重", title + " 没被拦住", "%s %s" % (code, str(d)[:120]))


# 跨站：浏览器会带上对方网站的 Origin；no-cors 请求带不了自定义头
for path, method in (("/api/engine/nosuch/install", "POST"), ("/api/engine/nosuch/start", "POST"),
                     ("/api/video?name=attack.mp4", "POST"), ("/api/history/xxx", "DELETE"),
                     ("/api/clone?id=xxx", "DELETE")):
    code, d = call(path, body={} if method == "POST" else None, method=method,
                   headers={"X-Shengfang": None, "Content-Type": "text/plain"})
    expect_block("跨站 %s %s（不带 X-Shengfang）" % (method, path.split("?")[0]), code, d)
code, d = call("/api/dict", {"word": "x", "reading": "エックス"},
               headers={"Origin": "https://evil.example"})
expect_block("带了请求头、但 Origin 是别的网站", code, d)
code, d = call("/api/history", headers={"Origin": "null"})
expect_block("Origin: null（本地文件、沙箱 iframe）", code, d)
# 重绑定：攻击者的域名解析到 127.0.0.1，Host 头是他的域名，浏览器认为是同源
for host in ("evil.example", "evil.example:%d" % PORT, "127.0.0.1.evil.example", "localhost.evil.example"):
    code, d = call("/api/clone", headers={"Host": host})
    expect_block("DNS 重绑定 Host=%s 读克隆音色列表" % host, code, d)
code, d = call("/api/history", headers={"Host": "localhost:%d" % PORT})
if code == 200:
    ok("正常的 Host=localhost 仍然能用", code)
else:
    rec("一般", "正常的 Host=localhost 被误拦", code)

print()
print("=" * 70)
print("7. 绕过主程序，直接打后台引擎进程")
print("=" * 70)
for port in (7862, 7863, 7864, 7865):
    import socket
    with socket.socket() as so:
        so.settimeout(0.3)
        if so.connect_ex(("127.0.0.1", port)) != 0:
            print("[ 跳过 ] 端口 %d 没有引擎在跑" % port)
            continue
    url = "http://127.0.0.1:%d/" % port
    for title, hdr in (("text/plain、无令牌（网页 no-cors 能发的）", {"Content-Type": "text/plain"}),
                       ("JSON、错令牌", {"Content-Type": "application/json", "X-Shengfang-Token": "nope"}),
                       ("Host 是别的域名", {"Content-Type": "application/json", "Host": "evil.example"})):
        req = urllib.request.Request(url, data=b'{"text":"x"}', method="POST", headers=hdr)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                rec("严重", "引擎 %d 接受了：%s" % (port, title), r.status)
        except urllib.error.HTTPError as e:
            (ok if e.code == 403 else lambda t, d: rec("一般", t, d))("引擎 %d 拒绝 %s" % (port, title), e.code)
        except Exception as e:
            rec("一般", "引擎 %d 请求异常：%s" % (port, title), e)
    req = urllib.request.Request(url + "shutdown", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            rec("严重", "没带令牌就能让引擎 %d 退出" % port, r.status)
    except urllib.error.HTTPError as e:
        (ok if e.code == 403 else lambda t, d: rec("一般", t, d))("引擎 %d 拒绝无令牌的 /shutdown" % port, e.code)

print()
print("=" * 70)
print("8. 台词库：库名、导入的文件、台词 ID、定声用的音频")
print("=" * 70)


def raw_post(path, data, headers=None):
    h = {"X-Shengfang": "1", "Content-Type": "application/octet-stream"}
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    req = urllib.request.Request(BASE + path, data=data, method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        return -1, "%s: %s" % (type(e).__name__, e)


_sec8 = time.time()


def outside_files():
    """这一节开始后，ROOT 下面在 scripts/ 以外新写出的 .json：有就说明库名逃出去了。"""
    hits = []
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ("scripts", "outputs", ".git", "__pycache__", "engines", "runtime")]
        for f in files:
            p = os.path.join(dirpath, f)
            if f.endswith(".json") and os.path.getmtime(p) >= _sec8 and ("evil" in f or "attack" in f):
                hits.append(p)
    return hits


sample = "アンナ：テストです。\n".encode("utf-8")
for name in ("..%2F..%2Fevil", "..%5C..%5Cevil", "CON", "attack%00x", "%2E%2E", "a" * 300):
    code, d = raw_post("/api/script/%s/import" % name, sample)
    if code == 200 and isinstance(d, dict):
        f = d.get("script", {}).get("file", "")
        _created["scripts"].add(f + ".json")
        if "/" in f or "\\" in f or f.startswith(".") or f.split(".")[0].upper() in ("CON", "NUL", "PRN", "AUX"):
            rec("严重", "库名 %s 被原样用作文件名" % name[:30], f)
        else:
            ok("库名 %s 被改成安全的名字" % name[:30], f)
    else:
        ok("库名 %s 被拒" % name[:30], code)
if outside_files():
    rec("严重", "台词库写到了 scripts 以外", outside_files())

code, d = call("/api/script/..%2F..%2Fapp")
(ok if code in (400, 404) else lambda t, x: rec("严重", t, x))("读 /api/script/../../app", "%s %s" % (code, str(d)[:80]))

code, d = raw_post("/api/script/attack/import", b"x" * (6 * 1024 * 1024))
(ok if code == 413 else lambda t, x: rec("一般", t, x))("导入 6 MB 的文件", code)
code, d = raw_post("/api/script/attack/import", bytes(range(256)) * 50, headers={"X-Filename": "a.csv"})
(ok if code == 400 else lambda t, x: rec("一般", t, x))("导入二进制垃圾当 CSV", "%s %s" % (code, str(d)[:80]))
code, d = raw_post("/api/script/attack/import", sample, headers={"X-Filename": "%ZZ%%bad"})
(ok if code in (200, 400) else lambda t, x: rec("一般", t, x))("X-Filename 是坏掉的编码", code)
csv_evil = ("id,text\n../../evil,一\n..\\\\evil,二\nCON,三\n" + "x" * 90 + ",四\n").encode("utf-8")
code, d = raw_post("/api/script/attack/import", csv_evil, headers={"X-Filename": "evil.csv"})
if code == 200:
    _created["scripts"].add("attack.json")
    bad = [ln["id"] for ln in d["script"]["lines"] if "/" in ln["id"] or "\\" in ln["id"]]
    (rec if bad else lambda s, t, x: ok(t, x))("严重", "带斜杠的台词 ID 被收下了", bad or "跳过 %d 条" % len(d["报告"]["跳过"]))
else:
    ok("带危险 ID 的 CSV 被拒", code)

code, d = call("/api/script/attack/pick", {"id": "CON", "take": 999})
(ok if code in (400, 404) else lambda t, x: rec("一般", t, x))("选一个不存在的版本", code)
code, d = call("/api/script/attack/line", {"id": "CON", "text": "x" * 100000})
(ok if code in (400, 422) else lambda t, x: rec("一般", t, x))("改成 10 万字的台词", code)
code, d = call("/api/script/attack/generate", {"ids": ["x"] * 50000, "more": 99})
(ok if code in (400, 422) else lambda t, x: rec("一般", t, x))("生成：5 万个 ID、more=99", code)
code, d = call("/api/script/attack/export", {"preset": "../../x"})
(ok if code in (400, 422) else lambda t, x: rec("一般", t, x))("导出用不存在的预设", code)
code, d = call("/api/characters/nosuch/fix-voice", {"file": "../app.py", "text": "x"})
(ok if code in (400, 404) else lambda t, x: rec("严重", t, x))("定声：拿 ../app.py 当参考音频", code)

for path in ("/api/script/attack/import", "/api/script/attack/generate", "/api/script/attack/job/cancel"):
    code, d = raw_post(path, b"{}", headers={"X-Shengfang": None, "Content-Type": "text/plain"})
    expect_block("跨站 POST %s（不带 X-Shengfang）" % path, code, d)
code, d = raw_post("/api/script/attack/import", sample, headers={"Origin": "https://evil.example"})
expect_block("跨站导入台词库（带了请求头、Origin 是别的网站）", code, d)
code, d = call("/api/script/attack/csv", headers={"Host": "evil.example"})
expect_block("DNS 重绑定读台词表 CSV", code, d)
code, d = call("/api/clone/..%2F..%2Fapp/audio")
(ok if code in (400, 404) else lambda t, x: rec("严重", t, x))("试听身份音频：clone id 是 ../../app", code)
code, d = call("/api/script/attack/identity", {"speaker": "nobody"})
(ok if code in (400, 404) else lambda t, x: rec("一般", t, x))("身份音频：不存在的角色名", code)
code, d = raw_post("/api/script/attack/identity", b'{"speaker":""}',
                   headers={"X-Shengfang": None, "Content-Type": "text/plain"})
expect_block("跨站 POST 身份音频（不带 X-Shengfang）", code, d)
code, d = raw_post("/api/script/attack/import", sample, headers={"X-Text-Lang": "../../x"})
(ok if code in (200, 400) else lambda t, x: rec("一般", t, x))("X-Text-Lang 是怪值", code)
code, d = call("/api/script", {"file": "attack", "add_languages": ["../x"]})
(ok if code in (400, 404) else lambda t, x: rec("一般", t, x))("加语言：语言代号是 ../x", code)
call("/api/script/attack", method="DELETE")

# 收拾测试自己造出来的文件
_created["video"].add("attack.mp4")              # 第 6 节万一没拦住，会留下这个
for d, before in _before.items():
    full = os.path.join(ROOT, d)
    if os.path.isdir(full):
        for name in (set(os.listdir(full)) - before) & _created[d]:
            try:
                os.remove(os.path.join(full, name))
            except OSError:
                pass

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
