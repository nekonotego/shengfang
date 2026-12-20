"""声坊 · 给 Claude 用的连接器（MCP，stdio）。只用 Python 标准库。

Claude 桌面版启动它（声坊里点「连接到 Claude」会写好设置），它把 Claude 的工具调用转成
声坊本机接口（127.0.0.1:7860～7879）的请求：设计声音、存角色、定声、台词库生成、
声线检查、导出、训练声音模型。声坊没开着的时候，工具会回答「先打开声坊」。

协议：每行一条 JSON-RPC 2.0 消息（MCP 的 stdio 传输）。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PORTS = range(7860, 7880)
PROTOCOL = "2025-06-18"
_base = {"url": ""}


class ShengfangError(Exception):
    pass


def _call(path: str, body=None, method: str | None = None, raw: bool = False, timeout: float = 600,
          headers: dict | None = None):
    h = {"X-Shengfang": "1"}
    data = None
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    elif isinstance(body, (bytes, str)):
        data = body.encode("utf-8") if isinstance(body, str) else body
        h["Content-Type"] = "application/octet-stream"
    h.update(headers or {})
    req = urllib.request.Request(_base["url"] + path, data=data, headers=h,
                                 method=method or ("POST" if data is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read()
            if raw:
                return payload, dict(r.headers)
            return json.loads(payload.decode("utf-8")) if payload else {}
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        try:
            text = json.loads(text).get("detail", text)
        except (ValueError, AttributeError):
            pass
        raise ShengfangError(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)) from None


def find_app() -> None:
    if _base["url"]:
        try:
            _call("/api/scripts", timeout=5)
            return
        except Exception:
            _base["url"] = ""
    for p in PORTS:
        _base["url"] = f"http://127.0.0.1:{p}"
        try:
            if isinstance(_call("/api/scripts", timeout=3), list):
                return
        except Exception:
            continue
    _base["url"] = ""
    raise ShengfangError("没找到正在运行的声坊（查了 7860–7879 端口）。请先打开声坊。")


def q(name: str) -> str:
    return urllib.parse.quote(name, safe="")


def _summary(lib: dict) -> dict:
    """台词库太大，不整个给 Claude：只给计数、角色分配和每句的状态。"""
    langs = lib.get("languages") or []
    lines = []
    for ln in lib.get("lines", []):
        per = ln.get("langs") or {}
        lines.append({"id": ln["id"], "speaker": ln.get("speaker"), "group": ln.get("group"),
                      "text": ln.get("text"),
                      "status": {L: (per.get(L) or {}).get("status") for L in langs} or ln.get("status"),
                      "takes": len(ln.get("takes") or []), "pick": ln.get("pick"),
                      "suspect": ln.get("suspect")})
    return {"file": lib.get("file"), "name": lib.get("name"), "lang": lib.get("lang"), "languages": langs,
            "counts": lib.get("counts_by_lang") or lib.get("counts"), "cast": lib.get("cast"), "lines": lines}


# ---------------- 工具 ----------------

def t_status(a):
    return {"engines": [{k: e.get(k) for k in ("key", "title", "installed", "ready", "error")}
                        for e in _call("/api/engines")],
            "busy": _call("/api/busy"), "training": _call("/api/train"), "address": _base["url"]}


def t_voices(a):
    return _call("/api/voices")


def t_characters(a):
    return _call("/api/characters")


def t_speak(a):
    body = {k: a[k] for k in ("text", "lang", "voice", "instruct", "style", "seed", "character", "pitch", "speed",
                              "cfg_speaker", "cfg_caption") if a.get(k) is not None}
    r = _call("/api/tts", body)
    r["path"] = r.get("path") or r.get("file")
    return r


def t_save_character(a):
    return _call("/api/characters", {k: a[k] for k in ("id", "name", "lang", "voice", "seed", "instruct", "speed",
                                                         "pitch", "cfg_speaker", "cfg_caption", "note")
                                     if a.get(k) is not None})


def t_fix_voice(a):
    return _call(f"/api/characters/{q(a['character_id'])}/fix-voice", {"file": a["file"], "text": a.get("text", "")})


def t_libraries(a):
    return _call("/api/scripts")


def t_library(a):
    return _summary(_call(f"/api/script/{q(a['library'])}"))


def t_import(a):
    r = _call(f"/api/script/{q(a['library'])}/import", a["content"],
              headers={"X-Filename": urllib.parse.quote(a.get("filename") or "lines.csv"),
                       "X-Lang": a.get("engine") or ""})
    return {"report": r.get("报告"), "library": _summary(r["script"])}


def t_cast(a):
    return _summary(_call("/api/script", {"file": a["library"],
                                           "cast": {a["speaker"]: {"character": a["character_id"]}}}))


def t_generate(a):
    body = {"ids": a.get("ids") or [], "more": a.get("more", 0), "langs": a.get("langs") or []}
    _call(f"/api/script/{q(a['library'])}/generate", body)
    if not a.get("wait", True):
        return {"started": True}
    deadline = time.time() + float(a.get("wait_seconds", 1800))
    while time.time() < deadline:
        j = _call(f"/api/script/{q(a['library'])}/job")
        if not j.get("running"):
            return {"job": j}
        time.sleep(3)
    return {"job": _call(f"/api/script/{q(a['library'])}/job"), "note": "还在生成；稍后用 library_job 再看"}


def t_job(a):
    return _call(f"/api/script/{q(a['library'])}/job")


def t_pick(a):
    body = {"id": a["id"], "take": a.get("take"), "prune": a.get("prune", False)}
    if a.get("lang"):
        body["lang"] = a["lang"]
    _call(f"/api/script/{q(a['library'])}/pick", body)
    return {"ok": True}


def t_consistency(a):
    return _call(f"/api/script/{q(a['library'])}/consistency?lang={q(a.get('lang', ''))}")


def t_check(a):
    _call(f"/api/script/{q(a['library'])}/check", {"langs": a.get("langs") or []})
    return {"started": True, "note": "听写校对在后台跑：用 library_job 看进度，跑完再用 library 看 suspect"}


def t_export(a):
    body = {"preset": a.get("preset", "sbv2"), "langs": a.get("langs") or []}
    data, headers = _call(f"/api/script/{q(a['library'])}/export", body, raw=True)
    import os
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs",
                       f"export-{a['library']}-{body['preset']}.zip")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    rep = headers.get("X-Export-Report") or headers.get("x-export-report") or "%7B%7D"
    return {"zip": out, "report": json.loads(urllib.parse.unquote(rep))}


def t_train_status(a):
    return _call("/api/train")


def t_train_install(a):
    return _call("/api/train/install", {})


def t_train_start(a):
    return _call("/api/train", {"library": a["library"], "epochs": a.get("epochs", 100), "batch": a.get("batch", 2)})


def t_train_cancel(a):
    return _call("/api/train/cancel", {})


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}


def obj(props: dict, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


TOOLS = [
    ("status", "声坊的状态：各引擎装没装、加载没有，正在忙什么，训练进度。先调这个确认声坊开着。", obj({}), t_status),
    ("voices", "能用的语言/引擎和声音列表（lang 代号如 ja-irodori、ja-qwen；voice 如 custom、design、ref:<克隆>、cap:<预置>）。",
     obj({}), t_voices),
    ("characters", "已存的角色（固定声线）：id、名字、lang、voice（ref: 开头的是已定声的克隆音色）、seed。", obj({}), t_characters),
    ("speak", "生成一句试听。用声音描述设计声音时：lang=ja-irodori + voice=custom（或 ja-qwen + voice=design），"
              "描述写在 instruct；不给 seed 会随机一个并返回，满意的那条用 save_character 存下来。"
              "也可以只给 character（角色 id）用角色的整套设置。返回生成的文件名 file（outputs 里）和 seed。",
     obj({"text": S, "lang": S, "voice": S, "instruct": S, "style": S, "seed": I, "character": S,
          "pitch": N, "speed": N, "cfg_speaker": N, "cfg_caption": N}, ["text"]), t_speak),
    ("save_character", "把一组设置（通常是 speak 里满意的那条的 lang/voice/instruct/seed）存成角色；给 id 就是改已有的角色。",
     obj({"name": S, "lang": S, "voice": S, "seed": I, "instruct": S, "speed": N, "pitch": N,
          "cfg_speaker": N, "cfg_caption": N, "id": S, "note": S}, ["name", "lang", "voice", "seed"]),
     t_save_character),
    ("fix_voice", "定声：用一条满意的生成结果（file）当这个角色的参考音频，改成克隆音色。之后同一个角色永远是同一个人。"
                  "text 写那条说的内容。训练声音模型前必须先定声。",
     obj({"character_id": S, "file": S, "text": S}, ["character_id", "file"]), t_fix_voice),
    ("libraries", "所有台词库。", obj({}), t_libraries),
    ("library", "一个台词库的概况：每句的 id、风格分组、状态、版本数、是否可能念错。",
     obj({"library": S}, ["library"]), t_library),
    ("library_import", "导入台词（CSV：id,speaker,text,direction,group；或「角色名：台词」纯文本）。台词库不存在就新建；"
                       "engine 是新建时原文用的引擎，如 ja-irodori。",
     obj({"library": S, "content": S, "filename": S, "engine": S}, ["library", "content"]), t_import),
    ("library_cast", "把台词库里的说话人（speaker）分配给一个角色。",
     obj({"library": S, "speaker": S, "character_id": S}, ["library", "speaker", "character_id"]), t_cast),
    ("library_generate", "生成台词库：不给 ids 就生成所有待生成/需重做的；给 ids + more=N 就给这些句子各再加 N 个版本。"
                         "默认等到生成完（最多 wait_seconds 秒）。",
     obj({"library": S, "ids": {"type": "array", "items": S}, "more": I, "langs": {"type": "array", "items": S},
          "wait": {"type": "boolean"}, "wait_seconds": N}, ["library"]), t_generate),
    ("library_job", "台词库后台任务（生成、听写校对）的进度。", obj({"library": S}, ["library"]), t_job),
    ("library_pick", "选定某句的第几个版本（从 0 数）；prune=true 顺便删掉没选中的版本。",
     obj({"library": S, "id": S, "take": I, "prune": {"type": "boolean"}, "lang": S}, ["library", "id", "take"]),
     t_pick),
    ("voice_check", "声线一致性检查：选定版本里音高、音色跟同一风格其他句子对不上的句子（像换了个人）。"
                    "跑偏的用 library_generate(ids, more=2) 重做，再选跟大家一致的版本，查到没有为止。",
     obj({"library": S, "lang": S}, ["library"]), t_consistency),
    ("listen_check", "听写校对：用语音识别把版本听一遍，标出可能念错的。", obj({"library": S, "langs": {"type": "array", "items": S}},
                                                                ["library"]), t_check),
    ("export", "导出台词库，zip 存在声坊的 outputs 文件夹。preset：sbv2（学习数据）、raw、ue5、unity、wwise、fmod、renpy。",
     obj({"library": S, "preset": S, "langs": {"type": "array", "items": S}}, ["library"]), t_export),
    ("train_status", "训练声音模型：环境装没装、进行到第几步第几轮、结果 .aivmx 在哪、日志最后几行。", obj({}), t_train_status),
    ("train_install", "在后台安装训练环境（Style-Bert-VITS2，约 6 GB，需要 NVIDIA 显卡）。", obj({}), t_train_install),
    ("train_start", "用台词库训练声音模型（自动排除跑偏、念错、太短太长的句子），做成 AivisSpeech 用的 .aivmx。"
                    "batch：8 GB 显存用 2。训练要几个小时，用 train_status 看进度。",
     obj({"library": S, "epochs": I, "batch": I}, ["library"]), t_train_start),
    ("train_cancel", "停止训练。", obj({}), t_train_cancel),
]
BY_NAME = {name: fn for name, _, _, fn in TOOLS}


def handle(msg: dict):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
        return {"protocolVersion": ver, "capabilities": {"tools": {}},
                "serverInfo": {"name": "shengfang", "title": "声坊 Shengfang", "version": "1.0"},
                "instructions": "声坊是本机的语音合成软件。先用 status 确认它开着；设计声音用 speak，满意的存成角色、"
                                "定声；台词库用 library_* 工具；训练前用 voice_check 把跑偏的句子都重做掉。"}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]}
    if method == "tools/call":
        p = msg.get("params") or {}
        fn = BY_NAME.get(p.get("name"))
        if fn is None:
            raise KeyError(f"没有这个工具：{p.get('name')}")
        try:
            find_app()
            result = fn(p.get("arguments") or {})
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": False}
        except ShengfangError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:  # noqa: BLE001  工具出错要回给 Claude，不能让整个连接断掉
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if mid is None:                                    # 通知（notifications/*）不用回
        return None
    raise KeyError(f"不支持的方法：{method}")


def main() -> None:
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is None:
                continue
            reply = {"jsonrpc": "2.0", "id": mid, "result": res}
        except Exception as e:  # noqa: BLE001
            if mid is None:
                continue
            reply = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": str(e)}}
        out.write(json.dumps(reply, ensure_ascii=False) + "\n")
        out.flush()


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    main()
