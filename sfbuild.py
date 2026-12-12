# -*- coding: utf-8 -*-
"""声坊命令行：把台词库（或一份剧本文件）导出成游戏引擎能直接用的音频文件夹。

声坊要先开着：这个脚本只是调用正在运行的声坊，自己不加载模型。
只用 Python 标准库，任何 Python 3.8 以上都能跑，不用装东西。

例子：
    python sfbuild.py 第一章                       # 导出名叫「第一章」的台词库
    python sfbuild.py dialogue.csv --generate     # 先导入/更新剧本，把缺的句子生成完，再导出
    python sfbuild.py 第一章 --preset unity --out D:\\Game\\Assets\\VO
    python sfbuild.py 第一章 --langs ja,en           # 多语言台词库只导出其中几种

导出的规则和界面上「导出音频」一样：只导出已选定、而且不需要重做的句子；
没导出的句子和原因写在输出文件夹里的「导出说明.txt」。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

PORTS = range(7860, 7880)          # 和 launcher.py 一样：声坊从 7860 起找空端口
SCRIPT_EXT = (".csv", ".tsv", ".txt")


class Fail(Exception):
    pass


def request(base, path, body=None, method=None, headers=None, raw=False, timeout=120):
    h = {"X-Shengfang": "1"}
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(base + path, data=body, headers=h,
                                 method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return (data, dict(r.headers)) if raw else json.loads(data.decode("utf-8"))
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            text = json.loads(text).get("detail", text)
        except (ValueError, AttributeError):
            pass
        if isinstance(text, list):            # 422：参数超出范围
            text = "参数不对：" + "；".join("%s %s" % ((x.get("loc") or [""])[-1], x.get("msg", "")) for x in text)
        if "还没选声音" in str(text):
            text = str(text) + "。命令行没法选声音：先在声坊界面的台词库里给这些角色选好声音，再跑一次。"
        raise Fail(str(text)) from None


def find_app(port):
    for p in ([port] if port else PORTS):
        base = "http://127.0.0.1:%d" % p
        try:
            if isinstance(request(base, "/api/scripts", timeout=10), list):
                return base
        except Exception:
            continue
    raise Fail("没找到正在运行的声坊。先打开声坊，再跑这个命令"
               + ("（指定的端口 %d 上没有）" % port if port else "（查了 7860–7879 端口）") + "。")


def import_file(base, path, name, lang):
    with open(path, "rb") as f:
        data = f.read()
    d = request(base, "/api/script/%s/import" % urllib.parse.quote(name, safe=""), data,
                headers={"Content-Type": "application/octet-stream",
                         "X-Filename": urllib.parse.quote(os.path.basename(path)),
                         "X-Lang": lang or ""})
    rep = d["报告"]
    print("导入 %s → 台词库「%s」：新增 %d，改动 %d，不变 %d，已从剧本删除 %d"
          % (os.path.basename(path), d["script"]["name"], rep["新增"], rep["改动"],
             rep["不变"], rep["已从剧本删除"]))
    for s in rep["跳过"][:10]:
        print("  跳过：" + s)
    return d["script"]["file"]


def generate(base, file):
    q = urllib.parse.quote(file, safe="")
    lib = request(base, "/api/script/" + q)
    by_lang = lib.get("counts_by_lang") or {"": lib["counts"]}
    need = sum(c["todo"] + c["stale"] for c in by_lang.values())
    if not need:
        print("不用生成：没有待生成或需重做的句子。")
        return
    request(base, "/api/script/%s/generate" % q, {})
    print("生成 %d 句…" % need)
    last = None
    while True:
        time.sleep(2)
        j = request(base, "/api/script/%s/job" % q)
        line = "  %s %d/%d %s" % (j.get("phase") or "", j.get("done", 0), j.get("total", 0), j.get("current") or "")
        if line != last:
            print(line, flush=True)
            last = line
        if not j.get("running"):
            break
    for x in j.get("failed") or []:
        print("  失败：%s  %s" % (x.get("id"), x.get("原因")))


def safe_extract(zf, out):
    """只解出 zip 里的普通相对路径，防止 ../ 写到输出文件夹外面。"""
    out = os.path.abspath(out)
    for info in zf.infolist():
        target = os.path.abspath(os.path.join(out, info.filename))
        if os.path.commonpath([out, target]) != out:
            raise Fail("导出包里有不安全的路径：%s" % info.filename)
        if info.is_dir():
            os.makedirs(target, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            dst.write(src.read())


def stale_files(out, names):
    """上一次导出（按旧 manifest.csv）有、这一次没有的文件。只动 manifest 里列过的，不碰文件夹里别的东西。"""
    old = os.path.join(out, "manifest.csv")
    if not os.path.isfile(old):
        return []
    import csv
    keep = set(n.replace("\\", "/") for n in names)
    found = []
    try:
        with open(old, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                wav = (row.get("file") or "").replace("\\", "/")
                if not wav or wav in keep or ".." in wav.split("/"):
                    continue
                for ext in (".wav", ".srt", ".vtt", ".json"):
                    f = os.path.join(out, wav[:-4] + ext)
                    if os.path.isfile(f):
                        found.append(f)
    except (OSError, csv.Error):
        return []
    return found


def export(base, file, args):
    q = urllib.parse.quote(file, safe="")
    body = {"preset": args.preset, "strip_prefix": not args.keep_prefix}
    if args.subtitles:
        body["subtitles"] = True
    if args.langs:
        body["langs"] = [x.strip() for x in args.langs.split(",") if x.strip()]
    if args.lufs is not None:
        body["lufs"] = args.lufs
    data, headers = request(base, "/api/script/%s/export" % q, body, raw=True, timeout=600)
    rep = {}
    hv = {k.lower(): v for k, v in headers.items()}.get("x-export-report")
    if hv:
        try:
            rep = json.loads(urllib.parse.unquote(hv))
        except ValueError:
            pass
    out = args.out or os.path.join(os.getcwd(), "shengfang-" + file)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        stale = stale_files(out, zf.namelist())
        safe_extract(zf, out)
    for f in stale:                           # 剧本里删掉的句子：上次导出的文件也拿掉，不然引擎会继续导入它
        try:
            os.remove(f)
            print("  删掉了上次导出、这次已经没有的：%s" % os.path.relpath(f, out))
        except OSError:
            pass
    print("导出 %d 句到 %s" % (rep.get("导出", 0), out))
    skipped = rep.get("没导出") or []
    if skipped:
        print("没导出 %d 句，原因见「导出说明.txt」。" % len(skipped))
    return 0 if not skipped or args.allow_missing else 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sfbuild", description="把声坊台词库导出成游戏引擎用的音频文件夹（声坊要先开着）。")
    ap.add_argument("source", help="台词库名字，或者剧本文件（.csv / .tsv / .txt / Yarn Spinner 的 strings 表）")
    ap.add_argument("--preset", default="ue5", type=str.lower, choices=["ue5", "unity", "wwise", "fmod", "raw"],
                    help="导出预设：ue5、unity、wwise、fmod、raw（原样），和界面上的一样（默认 ue5）")
    ap.add_argument("--out", help="输出文件夹（默认是当前文件夹下的 shengfang-<台词库名>）")
    ap.add_argument("--name", help="导入剧本文件时用的台词库名字（默认用文件名）")
    ap.add_argument("--lang", help="新建台词库时用的语言代码，例如 ja-irodori、en-chatterbox")
    ap.add_argument("--generate", action="store_true", help="导出前先把待生成和需重做的句子生成完")
    ap.add_argument("--subtitles", action="store_true",
                    help="每句再出 .srt、.vtt 字幕和 .json 时间表（逐字时间要装「对齐与校对」组件）")
    ap.add_argument("--langs", help="只导出这几种语言，逗号分隔，如 ja,en（默认全部）")
    ap.add_argument("--lufs", type=float, help="响度目标，不写就用预设的")
    ap.add_argument("--keep-prefix", action="store_true", help="Yarn 的 ID 保留 line: 前缀（冒号会换成下划线）")
    ap.add_argument("--allow-missing", action="store_true", help="有句子没导出也算成功（退出码 0）")
    ap.add_argument("--port", type=int, help="声坊的端口（默认自动找）")
    args = ap.parse_args(argv)
    if args.lufs is not None and not -40 <= args.lufs <= 0:
        ap.error("--lufs 要在 -40 到 0 之间（常用 -16 或 -23）")
    try:
        base = find_app(args.port)
        src = args.source
        if os.path.isfile(src):
            if not src.lower().endswith(SCRIPT_EXT):
                raise Fail("剧本文件只认 .csv / .tsv / .txt。")
            name = args.name or os.path.splitext(os.path.basename(src))[0]
            file = import_file(base, src, name, args.lang)
        else:
            names = {x["file"]: x for x in request(base, "/api/scripts")}
            hit = [f for f, x in names.items() if f == src or x.get("name") == src]
            if not hit:
                raise Fail("没有叫「%s」的台词库，也不是一个文件。现有的：%s"
                           % (src, "、".join(x.get("name") or f for f, x in names.items()) or "（没有）"))
            file = hit[0]
        if args.generate:
            generate(base, file)
        return export(base, file, args)
    except Fail as e:
        print("出错了：" + str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断。生成任务还在声坊里跑的话，可以在界面上停止。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
