"""声坊 · 本地语音与音效工作台

运行：python app.py   然后打开 http://127.0.0.1:7860

引擎（全部免费、本地运行）：
- Kokoro v1.0（ONNX）  日语 / 英语，内置，CPU 即可
- AivisSpeech          日语，更自然；需要另外打开 AivisSpeech 应用（本程序通过它的本地接口调用）
- Qwen3-TTS            日语 / 英语，建议用显卡（NVIDIA 正式支持，AMD / Intel 实验性）；先运行 setup_qwen 安装
- Irodori-TTS          日语（带笑声、叹气等表现），建议用显卡；先运行 setup_irodori 安装
"""
import atexit
import base64
import csv
import functools
import io
import json
import math
import os
import random
import re
import secrets
import socket
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "kokoro-v1.0.onnx"
VOICES = ROOT / "models" / "voices-v1.0.bin"
OUT = ROOT / "outputs"
HISTORY = OUT / "history.json"
DICT = ROOT / "dict.json"
MIXES = ROOT / "voices_custom.json"
CLONES = ROOT / "voices_cloned.json"
CHARACTERS = ROOT / "characters.json"
PRESETS = ROOT / "presets.json"
REFS = ROOT / "refs"
MAX_REF_SECONDS = 30        # 官方说合计约 30 秒就能拿到大部分相似度收益
MAX_VIDEO_BYTES = 8 * 1024 ** 3      # 上传的视频：再大就不是配音素材了，别把硬盘写满
MAX_CLONE_BYTES = 120 * 1024 * 1024  # 一次克隆收下的录音合计上限（单个 60 MB）
KANA = re.compile(r"^[ぁ-ゖァ-ヺー]+$")
MAX_CHARS = 5000

AIVIS_URL = os.environ.get("AIVIS_URL", "http://127.0.0.1:10101")
AIVIS_LANG = "ja-aivis"

IRODORI = ROOT / "irodori"
COSY = ROOT / "cosyvoice"
SBV2_DIR = ROOT / "sbv2"                 # Style-Bert-VITS2：训练声音模型用（setup_sbv2.bat 装）
MOCK = set(filter(None, os.environ.get("SHENGFANG_MOCK", "").split(",")))  # 仅测试用：SHENGFANG_MOCK=qwen,irodori


def venv_python(venv: Path):
    return next((p for p in (venv / "Scripts" / "python.exe", venv / "bin" / "python") if p.exists()), None)


# 后台引擎进程。每个引擎有自己的 Python 环境，模型常驻内存。
WORKERS = {
    "qwen": {
        "title": "Qwen3-TTS", "python": venv_python(ROOT / ".venv-qwen"), "port": 7862, "setup": "setup_qwen",
        "cmd": [str(ROOT / "tts_worker.py"), "--engine", "qwen"], "files": [],
    },
    "cosyvoice": {
        "title": "CosyVoice 3", "python": venv_python(COSY / ".venv"), "port": 7865,
        "setup": "setup_cosyvoice",
        "cmd": [str(ROOT / "tts_worker.py"), "--engine", "cosyvoice", "--repo", str(COSY)],
        "files": [COSY / "pretrained_models" / "Fun-CosyVoice3-0.5B" / "cosyvoice3.yaml"],
    },
    "chatterbox": {
        "title": "Chatterbox", "python": venv_python(ROOT / ".venv-chatterbox"), "port": 7864,
        "setup": "setup_chatterbox",
        "cmd": [str(ROOT / "tts_worker.py"), "--engine", "chatterbox"], "files": [],
    },
    "irodori": {
        "title": "Irodori-TTS", "python": venv_python(IRODORI / ".venv"), "port": 7863, "setup": "setup_irodori",
        "cmd": [str(ROOT / "tts_worker.py"), "--engine", "irodori", "--repo", str(IRODORI)], "files": [],
    },
    # 不是语音引擎：给台词库导出字幕时间、听写校对（v0.3）
    "align": {
        "title": "对齐与校对", "python": venv_python(ROOT / ".venv-align"), "port": 7866, "setup": "setup_align",
        "cmd": [str(ROOT / "tts_worker.py"), "--engine", "align"], "files": [],
    },
}

# 同一台电脑上开两份声坊（比如测试版和正式版装在不同文件夹）时，引擎端口会撞：
# 两边的令牌不同，会互相把对方的引擎当成"上次留下的"停掉。用这个变量把整组端口挪开。
try:
    _PORT_SHIFT = int(os.environ.get("SHENGFANG_WORKER_PORT_BASE", "7862")) - 7862
except ValueError:
    _PORT_SHIFT = 0
if 0 < 7862 + _PORT_SHIFT < 65000:
    for _w in WORKERS.values():
        _w["port"] += _PORT_SHIFT

for _n in MOCK & {"qwen", "irodori", "chatterbox", "cosyvoice", "align"}:
    WORKERS[_n]["python"] = Path(sys.executable)
    WORKERS[_n]["cmd"].append("--mock")
_procs = {}

QWEN_SPEAKERS = [  # 官方 README 列出的 9 个预设音色：(名字, 母语, 说明, 性别)
    ("Ono_Anna", "ja", "日语女声 · 轻快", "f"), ("Ryan", "en", "英语男声 · 有节奏感", "m"), ("Aiden", "en", "美式英语男声 · 阳光", "m"),
    ("Vivian", "zh", "中文女声 · 明亮", "f"), ("Serena", "zh", "中文女声 · 温柔", "f"), ("Uncle_Fu", "zh", "中文男声 · 低沉", "m"),
    ("Dylan", "zh", "北京话男声", "m"), ("Eric", "zh", "四川话男声", "m"), ("Sohee", "ko", "韩语女声 · 温暖", "f"),
]
# 预置的“声音描述”，给 Qwen3-TTS（声音设计）和 Irodori-TTS（caption）共用：(键, 性别, 界面名, 日语描述, 英语描述)
VOICE_PRESETS = [
    ("f_calm30", "f", "30 多岁女性 · 沉稳", "30代の落ち着いた女性。やわらかく自然な声で、友達と話すようなくだけた口調。",
     "A calm woman in her thirties with a soft, natural voice, speaking casually as if chatting with a friend."),
    ("f_bright20", "f", "20 多岁女性 · 明快", "20代の明るく元気な女性。テンポよく、楽しそうに話す。",
     "A bright, energetic woman in her twenties who speaks at a lively pace and sounds like she is enjoying herself."),
    ("f_cool", "f", "成熟女性 · 低沉冷静", "低めの声の大人の女性。クールで淡々としているが、冷たくはない。",
     "A grown woman with a lower-pitched voice, cool and matter-of-fact without sounding cold."),
    ("f_gentle50", "f", "50 多岁女性 · 温和", "50代の穏やかで優しい女性。ゆっくりと、相手を安心させるように話す。",
     "A gentle woman in her fifties who speaks slowly and reassuringly."),
    ("f_sleepy", "f", "年轻女性 · 慵懒", "20代後半の女性。少し眠そうで気だるげ、力の抜けた話し方。",
     "A woman in her late twenties who sounds a little sleepy and laid-back, speaking with no effort at all."),
    ("f_news", "f", "女性 · 清晰播报", "はきはきとした聞き取りやすい女性。丁寧で落ち着いた説明口調。",
     "A woman with crisp, easy-to-follow delivery, explaining things politely and calmly."),
    ("m_calm30", "m", "30 多岁男性 · 沉稳", "30代の落ち着いた男性。自然体で、友達と話すようなくだけた口調。",
     "A relaxed man in his thirties, speaking naturally and casually as if chatting with a friend."),
    ("m_bright20", "m", "20 多岁男性 · 爽朗", "20代の明るく爽やかな男性。少し早口で、親しみやすい話し方。",
     "A cheerful, fresh-sounding man in his twenties who talks a little fast and is easy to like."),
    ("m_deep40", "m", "40 多岁男性 · 低沉", "40代の低く渋い声の男性。ゆったりと余裕のある話し方。",
     "A man in his forties with a deep, mellow voice and an unhurried, confident way of speaking."),
    ("m_gentle60", "m", "60 多岁男性 · 温和", "60代の穏やかな男性。優しく、少しかすれた声でゆっくり話す。",
     "A gentle man in his sixties with a kind, slightly husky voice who speaks slowly."),
    ("m_blunt", "m", "男性 · 粗声直率", "ぶっきらぼうで少し荒っぽい男性。短く言い切るが、根は優しい。",
     "A blunt, slightly rough-spoken man who keeps it short but is kind underneath."),
    ("m_news", "m", "男性 · 清晰播报", "はきはきとした聞き取りやすい男性。丁寧で落ち着いた説明口調。",
     "A man with crisp, easy-to-follow delivery, explaining things politely and calmly."),
]
PRESET_BY_KEY = {v[0]: v for v in VOICE_PRESETS}

# Kokoro 的预置混合音色：两个内置音色按比例混合。(语言, 性别, 音色 A, 音色 B, B 的比例)
DEFAULT_MIXES = [
    ("ja", "m", "jm_kumo", "am_michael", 0.4), ("ja", "m", "jm_kumo", "am_fenrir", 0.4), ("ja", "m", "jm_kumo", "bm_george", 0.4),
    ("ja", "m", "jm_kumo", "am_onyx", 0.5), ("ja", "m", "jm_kumo", "am_puck", 0.4),
    ("ja", "f", "jf_alpha", "af_heart", 0.4), ("ja", "f", "jf_tebukuro", "af_bella", 0.4),
    ("ja", "f", "jf_gongitsune", "bf_emma", 0.4), ("ja", "f", "jf_nezumi", "af_nicole", 0.4),
]

# 语言标签 -> (引擎, 传给引擎的语言)
ENGINE_LANGS = {"en-chatterbox": ("chatterbox", "en"),
                "zh-cosyvoice": ("cosyvoice", "zh"),
                "ja-qwen": ("qwen", "ja"), "en-qwen": ("qwen", "en"),
                "zh-qwen": ("qwen", "zh"), "ko-qwen": ("qwen", "ko"),
                "fr-qwen": ("qwen", "fr"), "es-qwen": ("qwen", "es"),
                "it-qwen": ("qwen", "it"), "ja-irodori": ("irodori", "ja")}

# Kokoro 的语言代码 -> (界面显示名, 音色前缀)
LANGS = {
    "ja": ("日本語 · Kokoro（快速预览）", ("jf_", "jm_")),
    "en-us": ("English US · Kokoro（快速预览）", ("af_", "am_")),
    "en-gb": ("English UK · Kokoro（快速预览）", ("bf_", "bm_")),
}

app = FastAPI(title="声坊")
# 可重入：_make_fixed_clone 自己要锁住克隆清单的读—改—写，而「定声」那条路
# 进来时已经拿着这把锁在改角色了。普通的 Lock 在那里会死锁。
_lock = threading.RLock()


# ---------- 来源校验 ----------
# 只监听 127.0.0.1 挡不住浏览器：你开着声坊时打开的任何网页，都能往这里发请求。
#   · 跨站请求：表单或 no-cors 的 fetch 不需要预检，空请求体的 POST、原样读取请求体的
#     上传接口都会被执行（启动安装、覆盖视频文件）。
#   · DNS 重绑定：攻击者把自己的域名临时解析到 127.0.0.1，浏览器就把他的页面当成本站，
#     接口返回的内容全都读得到——包括用你克隆的声音生成任意一句话再下载走。
# 对策两条：Host 必须是本机名字（重绑定时 Host 是攻击者的域名）；会改东西的请求必须带
# 自定义请求头（跨站带自定义头就要预检，而这里不回 CORS 头，预检必然失败）。
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
CLIENT_HEADER = "x-shengfang"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _hostname(value: str) -> str:
    value = (value or "").strip().lower()
    if value.startswith("["):                       # [::1]:7860
        return value[1:value.find("]")] if "]" in value else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


# ---------- 服务端的消息翻译（给 /v1 用）----------
# 界面的 i18n.js 里已经有服务端中文消息的英文、日文版（整句词典 + 片段规则 + 子串替换）。
# 接口直接读同一份表，同样的规则在 Python 里再走一遍：一处维护，界面和接口说的话一致。
_I18N = {}


def _js_str(raw: str) -> str:
    try:
        return json.loads('"' + raw + '"')
    except ValueError:
        return raw


def _load_i18n() -> dict:
    if _I18N:
        return _I18N
    try:
        src = (ROOT / "i18n.js").read_text(encoding="utf-8")
    except OSError:
        _I18N["ok"] = False
        return _I18N
    pair = re.compile(r'"((?:[^"\\\n]|\\.)*)"\s*:\s*"((?:[^"\\]|\\.)*)"', re.S)

    def block(start, end):
        a = src.index(start); b = src.index(end, a)
        return {_js_str(k): _js_str(v) for k, v in pair.findall(src[a:b])}
    dicts = {"en": block("var EN = {", "var JA = {"), "ja": block("var JA = {", "var PATTERNS")}

    def rules(start, end):
        out = []
        a = src.index(start); b = src.index("];", a)
        for m in re.finditer(r"\[\s*/((?:[^/\\\n]|\\.)+)/([a-z]*)\s*,\s*\{([^}]*)\}\s*\]", src[a:b]):
            reps = {lang: _js_str(v) for lang, v in re.findall(r'(en|ja)\s*:\s*"((?:[^"\\]|\\.)*)"', m.group(3))}
            try:
                rx = re.compile(m.group(1))
            except re.error:
                continue
            out.append((rx, 0 if "g" in m.group(2) else 1,
                        {k: re.sub(r"\$(\d)", r"\\g<\1>", v) for k, v in reps.items()}))
        return out
    short_ok = {"显卡", "内置", "种子"}
    subs = {lang: sorted(((k, v) for k, v in d.items() if (len(k) >= 3 or k in short_ok) and k != v),
                         key=lambda kv: -len(kv[0])) for lang, d in dicts.items()}
    _I18N.update(ok=True, dicts=dicts, patterns=rules("var PATTERNS", ""), post=rules("var POST", ""), subs=subs)
    return _I18N


def server_text(text: str, lang: str) -> str:
    """把一条中文消息翻成 en/ja，规则和 i18n.js 的 translate() 一样；翻不了就原样返回。"""
    t = _load_i18n()
    if lang not in ("en", "ja") or not t.get("ok") or not text:
        return text
    hit = t["dicts"][lang].get(text)
    if hit is None:
        piece, used = text, False
        for rx, count, reps in t["patterns"]:
            if lang in reps and rx.search(piece):
                piece, used = rx.sub(reps[lang], piece, count=count), True
        for k, v in t["subs"][lang]:
            if k in piece:
                piece, used = piece.replace(k, v), True
        hit = piece if used else None
    if hit is None:
        return text
    if lang == "en":
        for rx, count, reps in t["post"]:
            if "en" in reps:
                hit = rx.sub(reps["en"], hit, count=count)
        hit = hit.rstrip()
    return hit


def api_language(request: Request) -> str:
    """接口的消息用什么语言：看 Accept-Language，zh 给中文、ja 给日文，其余（包括不写）给英文。"""
    first = (request.headers.get("accept-language") or "").split(",")[0].strip().lower()
    return "zh" if first.startswith("zh") else ("ja" if first.startswith("ja") else "en")


# 本机程序（语音助手、脚本、编辑器插件）调用 /v1 时不会带 X-Shengfang。放行的条件：
# 没有 Origin（浏览器发 POST 一定带，不管同站跨站），而且 Content-Type 不是那三种「简单」类型
# （application/json、text/csv 这些网页想跨站发都得先预检，这里不回 CORS 头，预检必然失败）。
# Host 校验照旧，挡 DNS 重绑定。
API_ON = os.environ.get("SHENGFANG_API", "1") != "0"     # 环境变量设成 0：强制关，界面里也打不开
API_SETTINGS = ROOT / "api_settings.json"                    # 引擎页「本机接口」开关的状态，默认开


def api_enabled() -> bool:
    if not API_ON:
        return False
    try:
        return bool(json.loads(API_SETTINGS.read_text(encoding="utf-8")).get("enabled", True))
    except (OSError, ValueError, AttributeError):
        return True


# 浏览器不经预检就能跨站发出的三种类型（CORS 的「简单请求」）。不带类型也不行。
SIMPLE_TYPES = {"", "application/x-www-form-urlencoded", "multipart/form-data", "text/plain"}


def _local_program(request: Request) -> bool:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    return (api_enabled() and request.url.path.startswith("/v1/") and request.headers.get("origin") is None
            and ctype not in SIMPLE_TYPES)


@app.exception_handler(RequestValidationError)
async def _bad_input(request: Request, exc: RequestValidationError):
    # 默认的处理会把原始输入（可能是 NaN、无穷）原样放进回应，JSON 编不出来就变成 500
    errs = [{"loc": list(e.get("loc", [])), "msg": str(e.get("msg", ""))} for e in exc.errors()]
    return JSONResponse({"detail": errs}, status_code=422)


async def _translate_error(resp, lang: str):
    body = b"".join([chunk async for chunk in resp.body_iterator])
    try:
        data = json.loads(body)
    except ValueError:
        return Response(body, status_code=resp.status_code, headers=dict(resp.headers))
    if isinstance(data, dict) and isinstance(data.get("detail"), str):
        data["detail"] = server_text(data["detail"], lang)
    keep = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-length", "content-type")}
    return JSONResponse(data, status_code=resp.status_code, headers=keep)


def _refuse(request: Request, status: int, msg: str) -> JSONResponse:
    if request.url.path.startswith("/v1/"):
        msg = server_text(msg, api_language(request))
    return JSONResponse({"detail": msg}, status_code=status)


@app.middleware("http")
async def _guard(request: Request, call_next):
    if _hostname(request.headers.get("host", "")) not in LOCAL_HOSTS:
        return _refuse(request, 403, "只接受来自本机的访问")
    origin = request.headers.get("origin")
    if origin is not None and _hostname(urllib.parse.urlsplit(origin).netloc) not in LOCAL_HOSTS:
        return _refuse(request, 403, "不接受来自其他网页的请求")
    if request.url.path.startswith("/v1/") and not api_enabled():
        return _refuse(request, 404, "本机接口已关闭")
    if request.method not in SAFE_METHODS and request.headers.get(CLIENT_HEADER) != "1" \
            and not _local_program(request):
        return _refuse(request, 403, "本机程序调用 /v1 时，POST 要带 application/json 这类 Content-Type，而且不能带 Origin"
                       if request.url.path.startswith("/v1/") else "缺少 X-Shengfang 请求头")
    resp = await call_next(request)
    if request.url.path.startswith("/v1/") and resp.status_code >= 400 \
            and resp.headers.get("content-type", "").startswith("application/json"):
        resp = await _translate_error(resp, api_language(request))
    # 不许别的网页用 iframe 把声坊嵌进去（点击劫持：iframe 里的页面自己就带 X-Shengfang）
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return resp
_kokoro = None
_ja_g2p = None


# ---------- 通用 ----------

def _load_worker_token() -> str:
    """引擎进程只认带这个令牌的请求。存在文件里而不是每次现生成：
    程序重启后接着用上次留下的引擎（见 worker_status 的"收养"）时，令牌还对得上。"""
    path = ROOT / ".worker_token"
    try:
        tok = path.read_text(encoding="utf-8").strip()
    except OSError:
        tok = ""
    if len(tok) < 32:
        tok = secrets.token_hex(24)
        try:
            path.write_text(tok, encoding="utf-8")
        except OSError:
            pass                                    # 写不进去就只在本次运行里有效
    return tok


WORKER_TOKEN = _load_worker_token()


def http_json(url: str, data=None, timeout: float = 5, method=None):
    body = None if data is None else json.dumps(data).encode("utf-8")
    if body is None and method == "POST":
        body = b""
    headers = {"Content-Type": "application/json"}
    if url.startswith("http://127.0.0.1:") and not url.startswith(AIVIS_URL):
        headers["X-Shengfang-Token"] = WORKER_TOKEN
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"),
                                 headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------- 数据文件 ----------
# 以前一律 write_text 直接覆盖、读到坏文件就当空列表。两件事凑在一起很危险：
# 写到一半崩溃留下半个文件，下次读出来是空列表，再写一次就把整份历史、
# 克隆音色清单覆盖没了，而且全程没有任何提示。

def read_json_list(path: Path) -> list:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")      # 读不了（被占用等）就让它报错，绝不当成空的
    try:
        data = json.loads(text)
        if not isinstance(data, list):           # 合法 JSON 但不是列表（比如手改坏了）同样不能悄悄覆盖
            raise ValueError("不是列表")
    except ValueError:
        bak = path.with_name(f"{path.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
        try:
            os.replace(path, bak)
            print(f"{path.name} 已损坏，原文件改名保存为 {bak.name}，从空列表重新开始", flush=True)
        except OSError:
            raise HTTPException(500, f"{path.name} 已损坏，而且没法备份它；请手动检查这个文件")
        return []
    return data


def dump_json(data) -> str:
    """写进文件之前先编码。allow_nan=False 是关键：默认会把 NaN、Infinity 原样写进去，
    那不是合法的 JSON——Python 还读得回来，但接口再也回不出去（JSONResponse 编不动，
    每次请求都 500），等于把这份数据永久锁死。宁可当场拒绝这一次保存。"""
    try:
        return json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False)
    except ValueError:
        raise HTTPException(400, "数据里有 NaN 或无穷大，存不了")


def write_json(path: Path, data) -> None:
    """先写临时文件再整体替换：中途崩溃也只会留下旧文件，不会留下半个新文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dump_json(data), encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:                  # Windows 上杀毒或预览偶尔会短暂占住目标文件
            if attempt == 4:
                raise
            time.sleep(0.2)


# annotate 一次要把克隆音色和角色清单各查几百遍（每个角色 × 每种语言好几次），
# 每查一次都在重新读、重新解析一个 json 文件；台词库列表还要对每个库各来一轮。
# 这个范围内两份清单各读一次就够。只有读的路径进来，写的路径照旧直接读文件。
_reads = threading.local()


class cached_reads:
    def __enter__(self):
        self.prev = getattr(_reads, "cache", None)
        if self.prev is None:
            _reads.cache = {}
        return self

    def __exit__(self, *exc):
        _reads.cache = self.prev
        return False


def _cached(key: str, read):
    c = getattr(_reads, "cache", None)
    if c is None:
        return read()
    if key not in c:
        c[key] = read()
    return c[key]


def load_history() -> list:
    return read_json_list(HISTORY)


def add_history(items: list) -> None:
    with _lock:
        write_json(HISTORY, items + load_history())


def split_sentences(text: str, limit: int = 300) -> list:
    """按句子切开，再合并成不超过 limit 字的小段。"""
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?\n])", text) if p.strip()]
    chunks, cur = [], ""
    for p in parts:
        if cur and len(cur) + len(p) > limit:
            chunks.append(cur)
            cur = ""
        cur += p
    if cur:
        chunks.append(cur)
    return chunks


# ---------- Kokoro ----------

def kokoro():
    global _kokoro
    if _kokoro is None:
        if not MODEL.exists() or not VOICES.exists():
            raise HTTPException(500, "找不到模型文件，请确认 models 文件夹里有 kokoro-v1.0.onnx 和 voices-v1.0.bin")
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(str(MODEL), str(VOICES))
    return _kokoro


def mix_id(a: str, b: str, ratio: float) -> str:
    return f"mix:{a}:{b}:{ratio:.2f}"


def parse_mix(voice: str):
    """'mix:jm_kumo:am_michael:0.40' -> (a, b, ratio)；格式不对或音色不存在时返回 None。"""
    parts = voice.split(":")
    if len(parts) != 4 or parts[0] != "mix":
        return None
    names = kokoro().get_voices()
    try:
        ratio = float(parts[3])
    except ValueError:
        return None
    if parts[1] not in names or parts[2] not in names or not 0 <= ratio <= 1:
        return None
    return parts[1], parts[2], ratio


def kokoro_voice(voice: str):
    """内置音色直接用名字；混合音色返回两个音色向量的加权平均。"""
    m = parse_mix(voice)
    if m is None:
        return voice
    a, b, ratio = m
    k = kokoro()
    return (k.get_voice_style(a) * (1 - ratio) + k.get_voice_style(b) * ratio).astype(np.float32)


def load_clones() -> list:
    """克隆音色：[{"id","name","engine","file","ref_text"}, ...]"""
    return _cached("clones", lambda: read_json_list(CLONES))


def save_clones(items: list) -> None:
    write_json(CLONES, items)


def longest_clip(paths: list) -> str:
    def dur(p):
        try:
            return sf.info(p).duration
        except Exception:
            return 0.0
    return max(paths, key=dur)


def guess_lang(text: str) -> str:
    """按文字稿的字符猜参考音频的语言。CosyVoice 靠它决定走零样本还是跨语种：
    拿日语参考配日语文字稿去读中文时若走零样本，模型会跑飞，十几分钟出不来一句。
    没有文字稿返回空串（CosyVoice 本来就走跨语种）；有文字稿却猜不出，返回 "und"，
    它和任何目标语言都不相等，同样走跨语种——最多像得少一点，不会卡住。"""
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "zh"
    if re.search(r"[A-Za-z]", text):
        return "en"
    return "und" if text.strip() else ""


def clone_files(c: dict) -> list:
    """兼容早期只存了单个 file 的词条。"""
    return list(c.get("files") or ([c["file"]] if c.get("file") else []))


def find_clone(voice: str):
    """'ref:<id>' -> 词条，找不到或参考音频丢了返回 None。"""
    if not voice.startswith("ref:"):
        return None
    cid = voice[4:]
    for c in load_clones():
        files = clone_files(c)
        if c["id"] == cid and files and all((REFS / f).exists() for f in files):
            return c
    return None


def load_mixes() -> list:
    return read_json_list(MIXES)


def ja_g2p():
    global _ja_g2p
    if _ja_g2p is None:
        from misaki import ja
        _ja_g2p = ja.JAG2P()
    return _ja_g2p


def load_dict() -> list:
    """读音词典：[{"word": "降り", "reading": "おり"}, ...]"""
    return read_json_list(DICT)


def apply_dict(text: str) -> str:
    """把词典里的词替换成片假名读音（长词优先）。"""
    import jaconv
    for e in sorted(load_dict(), key=lambda e: -len(e["word"])):
        text = text.replace(e["word"], jaconv.hira2kata(e["reading"]))
    return text


def ja_reading(text: str) -> str:
    """整段文本的平假名读音，和 Kokoro 合成时用的是同一个分词器。"""
    import jaconv
    g = ja_g2p()
    return "".join(jaconv.kata2hira(w.feature.kana or w.surface) for w in g.tagger(g._normalize_text(apply_dict(text))))


def ja_phonemes(text: str) -> str:
    g = ja_g2p()
    out = []
    for p in split_sentences(apply_dict(text), limit=1):
        r = g(p)
        out.append(r if isinstance(r, str) else r[0])
    return " ".join(out)


# ---------- AivisSpeech ----------

def aivis_speakers():
    """AivisSpeech 没开时返回 None。"""
    try:
        return http_json(f"{AIVIS_URL}/speakers", timeout=1.5)
    except Exception:
        return None


def aivis_synthesize(text: str, style_id: int, speed: float, emotion: float, tempo: float):
    """按句分段调用 AivisSpeech（官方建议每次 500 字以内），再把各段拼起来。"""
    pieces, sr = [], None
    for chunk in split_sentences(text):
        q = urllib.parse.urlencode({"text": chunk, "speaker": style_id})
        query = http_json(f"{AIVIS_URL}/audio_query?{q}", method="POST", timeout=60)
        query["speedScale"] = speed
        query["intonationScale"] = emotion          # AivisSpeech 中表示“感情表现的强度”
        query["tempoDynamicsScale"] = tempo         # 语速的缓急变化，越大越有“活人感”
        req = urllib.request.Request(f"{AIVIS_URL}/synthesis?speaker={style_id}", data=json.dumps(query).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=300) as r:
            audio, sr = sf.read(io.BytesIO(r.read()), dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        pieces.append(audio)
        pieces.append(np.zeros(int(sr * 0.12), dtype="float32"))
    return np.concatenate(pieces[:-1]), sr


# ---------- 忙碌状态 ----------
# 关窗就等于退出，正在跑的生成和十几 G 的模型下载会一起没掉。
# 所以得有个地方说清楚"现在有没有正在干的事"，好在关窗前拦一下。

_busy = {"n": 0, "what": ""}
_ready_seen: dict = {}      # 哪个引擎已经加载完过，给 /api/busy 做快速判断
_busy_lock = threading.Lock()


class busy:
    def __init__(self, what: str):
        self.what = what

    def __enter__(self):
        with _busy_lock:
            _busy["n"] += 1
            _busy["what"] = self.what
        return self

    def __exit__(self, *exc):
        with _busy_lock:
            _busy["n"] = max(0, _busy["n"] - 1)
            if _busy["n"] == 0:
                _busy["what"] = ""
        return False


def busy_route(what: str):
    """把一个接口整个算作「忙」。关窗确认靠 /api/busy，没标上的长活（生成身份音频、
    导出整个台词库、重做角色的台词）在关窗时不会拦一下，正在跑的东西会跟着没掉。"""
    def deco(fn):
        @functools.wraps(fn)
        def inner(*a, **kw):
            with busy(what):
                return fn(*a, **kw)
        return inner
    return deco


def busy_what() -> str:
    with _busy_lock:
        return _busy["what"] if _busy["n"] else ""


@app.get("/api/busy")
def busy_state():
    """给窗口的关闭确认用。加载中的引擎也算忙——那通常意味着正在下模型。"""
    with _busy_lock:
        n, what = _busy["n"], _busy["what"]
    if not n and training_running():
        return {"busy": True, "what": "正在训练声音模型（关掉声坊训练就会停）"}
    if not n:
        # 这里不能去探引擎的 HTTP 状态：四个引擎各自超时能叠到十秒，
        # 关窗那一下等不起（之前就是这么超时的，确认框压根没弹出来）。
        for name, proc in list(_procs.items()):
            if proc.poll() is None and not _ready_seen.get(name):
                return {"busy": True,
                        "what": f"{WORKERS[name]['title']} 正在加载（首次会下载模型）"}
    return {"busy": bool(n), "what": what}


# ---------- 后台引擎进程 ----------

# Windows 上 python.exe / cmd.exe 都是控制台程序，不加这个标志，
# 每启动一个引擎、每装一次依赖都会弹一个黑窗口出来。
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def worker_url(name: str) -> str:
    return f"http://127.0.0.1:{WORKERS[name]['port']}"


def last_error(name: str, keep: int = 3) -> str:
    """从引擎日志末尾挑出最像错误的几行。
    「详情见日志」是最没用的报错——人得自己去翻，我也得多跑一趟。"""
    path = OUT / f"{name}_worker.log"
    try:
        lines = [l.strip() for l in path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    except OSError:
        return f"看不到 outputs/{name}_worker.log"
    if not lines:
        return f"outputs/{name}_worker.log 是空的"
    for i in range(len(lines) - 1, -1, -1):          # 最后一个异常行往往最说明问题
        if any(k in lines[i] for k in ("Error", "error:", "Exception", "Traceback", "错误")):
            return " / ".join(lines[i:i + keep])[:300]
    return " / ".join(lines[-keep:])[:300]


def worker_installed(name: str) -> bool:
    """只看装没装（看文件），不碰网络。Windows 上连一个没人监听的本机端口要等约 2 秒，
    台词库列表每个角色、每种语言都要问一次，用 worker_status 会拖到十几秒。"""
    w = WORKERS[name]
    return w["python"] is not None and all(f.exists() for f in w["files"])


def worker_status(name: str) -> dict:
    w = WORKERS[name]
    installed = worker_installed(name)
    st = {"installed": installed, "running": False, "ready": False, "error": None, "device": None,
          "title": w["title"], "load_seconds": None}
    if not installed:
        st["error"] = f"{w['title']} 还没安装，请先运行 {w['setup']}。"
        return st
    proc = _procs.get(name)
    # 端口上有人应答就算在跑，不管是不是本程序启动的。
    # 否则重启一次应用，之前的引擎就成了连不上的孤儿。
    adopted = False
    if proc is None or proc.poll() is not None:
        try:
            http_json(worker_url(name), timeout=2)
            adopted = True
        except Exception:
            adopted = False
    if adopted or (proc is not None and proc.poll() is None):
        st["running"] = True
        st["adopted"] = adopted
        try:
            r = http_json(worker_url(name), timeout=2)
            st.update(ready=r["ready"], error=r["error"], device=r["device"], gpu=r.get("gpu"),
                      load_seconds=r.get("load_seconds"))
            # 水印状态：Chatterbox 会报上来。不是"可用"就要让人看见——
            # 文档里承诺了输出带 PerTh 水印，名不副实比没有更糟。
            if r.get("watermark") and r["watermark"] != "可用":
                st["warning"] = "PerTh 水印没有生效：" + r["watermark"]
            if st["ready"]:
                _ready_seen[name] = True
        except Exception:
            pass  # 进程刚启动，端口还没开
    elif proc is not None and not adopted:
        if proc.returncode == 0:
            # 退出码 0 = 收到 /shutdown 正常退出（比如别处点了「释放显存」）：是停了，不是出错
            _procs.pop(name, None)
        else:
            st["error"] = f"{w['title']} 进程意外退出：{last_error(name)}"
    return st


_online = {"checked": 0.0, "ok": True}


def looks_online() -> bool:
    """断网时 HuggingFace 的库会一遍遍重试，引擎要卡很久才肯用本地缓存。
    开引擎前快速探一下，离线就直接告诉它们走本地。结果缓存 5 分钟。"""
    if time.time() - _online["checked"] < 300:
        return _online["ok"]
    # 用 HTTPS 请求而不是裸 TCP：走公司代理的机器裸连会失败，
    # 那样会被误判成离线，反而把本来能下的模型锁死。
    ok = False
    try:
        urllib.request.urlopen("https://huggingface.co/api/whoami-v2", timeout=2.5)
        ok = True
    except urllib.error.HTTPError:
        ok = True                      # 401/403 也说明网是通的
    except Exception:
        ok = False
    _online.update(checked=time.time(), ok=ok)
    return ok


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def worker_stop(name: str) -> None:
    """停掉一个引擎，不管它是不是这次启动的。

    以前只停 _procs 里的——也就是本次运行亲手启动的。程序重启后被"收养"的
    上一轮引擎不在里面，切换引擎时不会被停掉，两个引擎同时占着显存，8 GB 的卡
    直接生成失败。收养来的进程不是本进程的子进程，所以请它自己退出（带令牌的
    /shutdown），老版本留下、不认 /shutdown 的，再按 pid 文件收掉。"""
    proc = _procs.pop(name, None)                 # 主动关掉的不算"意外退出"
    print(f"[engine] 停 {name}", flush=True)
    if proc is not None and proc.poll() is None:
        proc.terminate()
    port = WORKERS[name]["port"]
    if _port_open(port):
        try:
            http_json(worker_url(name) + "/shutdown", data={}, timeout=3)
        except Exception:
            pass
    for _ in range(50):                           # 等显存真正放出来，最多 10 秒
        if not _port_open(port):
            break
        time.sleep(0.2)
    else:
        reap_stale_workers([name])
    try:
        (OUT / f"{name}.pid").unlink(missing_ok=True)
    except OSError:
        pass


# 启动引擎必须串行。不加锁时两个请求（对轨页生成的同时在引擎页点了启动、开了两个窗口）
# 会各起一个进程：一个抢到端口，另一个绑不上端口退出，而 _procs 里记下的偏偏是退出的那个，
# 真正在跑的反而没人管，关掉声坊后还留在后台占着显存。
_start_lock = threading.Lock()


def worker_start(name: str) -> None:
    """启动一个引擎。显存有限，所以同一时间只保留一个后台引擎，其他的先停掉。"""
    if training_running():
        raise HTTPException(409, "正在训练声音模型，显卡被占满了：等训练结束（或停止训练）再生成")
    with _start_lock:
        _worker_start_locked(name)


def _worker_start_locked(name: str) -> None:
    for other in WORKERS:
        if other != name and (other in _procs or _port_open(WORKERS[other]["port"])):
            worker_stop(other)
    proc = _procs.get(name)
    if proc is not None and proc.poll() is None:
        return
    if _port_open(WORKERS[name]["port"]):
        return          # 端口上已经有这个引擎（上一轮留下的），直接沿用，再起一个只会绑不上端口
    w = WORKERS[name]
    OUT.mkdir(exist_ok=True)
    log = open(OUT / f"{name}_worker.log", "a", encoding="utf-8")  # 追加，方便回看历史
    argv = [str(w["python"])] + list(w["cmd"])
    if w.get("std_args", True):
        argv += ["--out-dir", str(OUT), "--port", str(w["port"])]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
               SHENGFANG_WORKER_TOKEN=WORKER_TOKEN)
    if not looks_online():
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1")
        print(f"检测到离线，{name} 将只用本地已下载的模型", flush=True)
    proc = subprocess.Popen(argv, cwd=w.get("cwd"), stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW)
    _procs[name] = proc
    # 记下 pid：如果程序被强杀（任务管理器、断电、调试时 kill），atexit 不会跑，
    # 这个 worker 就成了孤儿，继续占着三五 GB 显存，下次启动直接 CUDA OOM。
    # 下次启动靠这个文件把它收掉。
    try:
        (OUT / f"{name}.pid").write_text(str(proc.pid), encoding="utf-8")
    except OSError:
        pass


_serving = {"on": False}


@app.on_event("startup")
def _mark_serving():
    _serving["on"] = True


@app.on_event("shutdown")
def _on_shutdown():
    # 被 SIGTERM 正常停掉时也收掉引擎（只靠 atexit，有的启动方式下引擎会变成孤儿进程）
    _stop_workers()


@atexit.register
def _stop_workers():
    if _serving["on"] and training_running():   # 关掉声坊时训练跟着停，别留一个看不见的进程占着显卡
        train_cancel()
    for name, proc in list(_procs.items()):
        if proc.poll() is None:
            proc.terminate()
        try:
            (OUT / f"{name}.pid").unlink(missing_ok=True)
        except OSError:
            pass
    # 收养来的引擎（上一轮留下的）不是本进程的子进程，terminate 管不到，请它自己退出。
    # 只有真正跑起来服务过的进程才这么做：启动器检查环境时会 import app 再退出，
    # 那一下不能把正在被别的声坊用着的引擎关掉。
    if not _serving["on"]:
        return
    for name in WORKERS:
        if name not in _procs and _port_open(WORKERS[name]["port"]):
            try:
                http_json(worker_url(name) + "/shutdown", data={}, timeout=2)
            except Exception:
                pass


def _cmdline(pid: int) -> str:
    """Windows：某个进程的完整命令行；查不到返回空串。"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                           capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW)
        return (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def reap_stale_workers(names=None) -> list:
    """收掉上次没能正常退出时留下的 worker。

    只认 pid 文件里记下的进程，而且动手前核对进程名确实是 python——
    按端口盲杀太危险，7863 也可能被完全无关的程序占着，
    而 pid 是会被系统回收再分配给别人的。
    """
    reaped = []
    for name in (names or WORKERS):
        f = OUT / f"{name}.pid"
        if not f.exists():
            continue
        try:
            pid = int(f.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            f.unlink(missing_ok=True)
            continue
        alive_python = False
        if pid == os.getpid():
            pass                                   # 系统把旧 pid 分给了本程序：绝不能杀自己
        elif os.name == "nt":
            # 只认命令行里确实是 tts_worker.py 的进程。pid 会被系统回收再分配，
            # 只看「是不是 python」会误杀别的 python——包括另一个声坊本身
            # （v0.3 实测：后台声坊在切换引擎时无声无息地消失）。
            alive_python = "tts_worker.py" in _cmdline(pid)
        else:
            # 同样核对命令行：pid 被回收给了别的程序就不能动它
            try:
                cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except OSError:
                cmd = ""
            if not cmd and sys.platform == "darwin":
                try:
                    cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                                         text=True, timeout=5).stdout
                except (OSError, subprocess.SubprocessError):
                    cmd = ""
            alive_python = "tts_worker.py" in cmd
        if alive_python:
            print(f"[reap] 收掉残留的 {name} 引擎进程 pid {pid}", flush=True)
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                                   timeout=10, creationflags=NO_WINDOW)
                else:
                    os.kill(pid, 15)
                reaped.append(f"{name}(pid {pid})")
            except (OSError, subprocess.SubprocessError):
                pass
        f.unlink(missing_ok=True)
    return reaped


# ---------- 接口 ----------

class TTSRequest(BaseModel):
    text: str
    lang: str = "ja"
    voice: str = "jf_alpha"
    speed: float = Field(1.0, ge=0.5, le=2.0)
    emotion: float = Field(1.0, ge=0.0, le=2.0)   # 仅 AivisSpeech
    tempo: float = Field(1.0, ge=0.0, le=2.0)     # 仅 AivisSpeech
    cfg_speaker: float = Field(5.0, ge=1.0, le=10.0)   # 仅 Irodori：越大越贴近参考录音
    cfg_caption: float = Field(3.0, ge=1.0, le=10.0)   # 仅 Irodori：越大越照着文字描述演
    pitch: float = Field(0.0, ge=-12.0, le=12.0)       # 音高微调（半音）
    no_history: bool = False                           # 剧本模式逐行生成时不写历史
    # 种子要落在引擎收得下的范围里：torch.manual_seed 不收负数和超大整数
    seed: int | None = Field(None, ge=0, le=2 ** 31 - 1)   # 固定它，说话人就固定
    character: str = ""                                # 角色 id：用它就等于套用整套声线设置
    instruct: str = ""                            # Qwen3-TTS 的语气指示/声音描述，Irodori-TTS 的声音描述
    style: str = ""                               # 演法（情绪、导演备注）：Irodori 当风格描述，别的引擎接在 instruct 后面
    exaggeration: float | None = Field(None, ge=0.0, le=2.0)   # 仅 Chatterbox：夸张度（表演强度）


class SFXRequest(BaseModel):
    prompt: str
    seconds: float = Field(3.0, ge=1.0, le=5.0)
    n: int = Field(1, ge=1, le=4)


class TextRequest(BaseModel):
    text: str


class DictEntry(BaseModel):
    word: str
    reading: str


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "index.html").read_text(encoding="utf-8")


@app.get("/api/presets")
def presets():
    """音效和音乐的预置提示词库。想加自己的词条，直接改 presets.json。"""
    try:
        return json.loads(PRESETS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sfx": [], "music": []}


@app.get("/api/voices")
def voices():
    result = []
    speakers = aivis_speakers()
    if speakers:
        vs = [{"id": str(st["id"]), "name": sp["name"], "gender": st["name"]} for sp in speakers for st in sp.get("styles", [])]
        result.append({"code": AIVIS_LANG, "label": "日本語 · AivisSpeech", "engine": "aivis", "voices": vs})
    if worker_installed("irodori"):
        vs = [{"id": "ref:" + c["id"], "name": c["name"], "gender": "我克隆的音色", "sex": None, "cloned": True}
              for c in load_clones() if c["engine"] == "irodori"]
        vs += [{"id": "custom", "name": "自己描述声音", "gender": "只用下面的描述", "sex": None}]
        vs += [{"id": "cap:" + k, "name": zh, "gender": "预置描述", "sex": sex} for k, sex, zh, _, _ in VOICE_PRESETS]
        result.append({"code": "ja-irodori", "label": "日本語 · Irodori", "engine": "irodori", "voices": vs,
                       "instruct": "声音描述 / 补充（用日语写；选了预置音色时可留空）", "placeholder": "例：落ち着いた、近い距離感の女性話者。親しい相手にくだけた雰囲気で話している。"})
    # CosyVoice 和 Chatterbox 不依赖 Qwen：以前这两段写在「装了 Qwen」的判断里面，
    # 只装了英语或中文引擎的人在界面上根本看不到它们。
    cv = worker_status("cosyvoice")
    if cv["installed"]:
        cv_voices = [{"id": "ref:" + c["id"], "name": c["name"], "gender": "我克隆的音色",
                      "sex": None, "cloned": True}
                     for c in load_clones() if c["engine"] == "cosyvoice"]
        # CosyVoice 是零样本模型，本身没有内置音色，但仓库自带一段中文参考
        # 音频，已经接成默认音色，所以装好就能直接生成。
        # （之前这里写"还没有音色，先克隆一个"，是接上默认参考之前的旧话。）
        cv_voices.append({"id": "default", "name": "自带示例音色",
                          "gender": "中文女声 · 装好就能用", "sex": "f"})
        result.append({"code": "zh-cosyvoice", "label": "中文 · CosyVoice 3",
                       "engine": "cosyvoice", "voices": cv_voices,
                       "instruct": "语气指示（可留空）", "placeholder": "例：用四川话，语速稍快"})
    cb = worker_status("chatterbox")
    if cb["installed"]:
        cb_voices = [{"id": "ref:" + c["id"], "name": c["name"], "gender": "我克隆的音色",
                      "sex": None, "cloned": True}
                     for c in load_clones() if c["engine"] == "chatterbox"]
        cb_voices.append({"id": "default", "name": "默认音色", "gender": "内置", "sex": None})
        result.append({"code": "en-chatterbox", "label": "English · Chatterbox",
                       "engine": "chatterbox", "voices": cb_voices,
                       "instruct": "", "placeholder": ""})
    if worker_installed("qwen"):
        design = [{"id": "ref:" + c["id"], "name": c["name"], "gender": "我克隆的音色", "sex": None, "cloned": True}
                  for c in load_clones() if c["engine"] == "qwen"]
        design += [{"id": "design", "name": "自己描述声音", "gender": "只用下面的描述", "sex": None}]
        design += [{"id": "design:" + k, "name": zh, "gender": "预置描述", "sex": sex} for k, sex, zh, _, _ in VOICE_PRESETS]
        for code, label, native in (("ja-qwen", "日本語 · Qwen3", "ja"), ("en-qwen", "English · Qwen3", "en"),
                                    ("zh-qwen", "中文 · Qwen3", "zh"), ("ko-qwen", "한국어 · Qwen3", "ko"),
                                    ("fr-qwen", "Français · Qwen3", "fr"), ("es-qwen", "Español · Qwen3", "es"),
                                    ("it-qwen", "Italiano · Qwen3", "it")):
            order = sorted(QWEN_SPEAKERS, key=lambda s: s[1] != native)
            result.append({"code": code, "label": label, "engine": "qwen",
                           "voices": design + [{"id": n, "name": n.replace("_", " "), "gender": d, "sex": sex} for n, _, d, sex in order],
                           "instruct": "语气指示 / 声音描述（选“自己描述声音”时必填，其他情况可留空）",
                           "placeholder": "例：30代の落ち着いた女性。友達と話すような、自然でくだけた話し方。 / A relaxed man in his thirties, chatting casually with a friend."})
    # Kokoro 只是快速预览。它没装好不该拖垮整个音色列表——
    # 主力引擎（Irodori / Qwen3）装了就该能用。
    try:
        names = sorted(kokoro().get_voices())
    except Exception as e:
        print(f"Kokoro 不可用，跳过它的音色：{type(e).__name__}", flush=True)
        names = []
    for code, (label, prefixes) in (LANGS.items() if names else []):
        vs = [{"id": n, "name": n.split("_", 1)[1].capitalize(), "gender": ("女声" if n[1] == "f" else "男声") + " · " + n, "sex": n[1]}
              for n in names if n.startswith(prefixes)]
        short = lambda n: n.split("_", 1)[1].capitalize()
        for lang, sex, a, b, ratio in DEFAULT_MIXES:
            if lang == code and a in names and b in names:
                vs.append({"id": mix_id(a, b, ratio), "name": f"{short(a)} × {short(b)}", "sex": sex,
                           "gender": ("女声" if sex == "f" else "男声") + " · 预置混合"})
        for m in load_mixes():
            if m["lang"] == code and parse_mix(m["id"]):
                vs.append({"id": m["id"], "name": m["name"], "sex": m["sex"], "custom": True,
                           "gender": ("女声" if m["sex"] == "f" else "男声") + " · 我的混合"})
        result.append({"code": code, "label": label, "engine": "kokoro", "voices": vs})
    # 主力引擎排在前面：日语 Irodori、英语 Qwen3；Kokoro 只作快速预览
    order = ["ja-irodori", "en-qwen", "zh-cosyvoice", "en-chatterbox", "zh-qwen", "ja-qwen", "ko-qwen", "fr-qwen",
             "es-qwen", "it-qwen", AIVIS_LANG, "ja", "en-us", "en-gb"]
    # 排序表漏了某个语言不该让整个接口 500——没列出来的排到最后就好
    result.sort(key=lambda l: order.index(l["code"]) if l["code"] in order else len(order))
    for l in result:
        if l["engine"] == "aivis":
            for v in l["voices"]:
                v["sex"] = None
    return {"langs": result, "aivis": speakers is not None, "kokoro_voices": names}


@app.post("/api/tts")
def tts(req: TTSRequest):
    with busy("正在合成语音"):
        return generate_one(req)


# ---------- 本机程序调用的统一接口（/v1）----------
# 声坊能做的事，别的软件都能通过 /v1 调用：说一句话（自家格式和 OpenAI 格式）、查声音、
# 管引擎、整套台词库流程（导入、配角色、加语言、生成、看进度、导出）。规则统一：
# 只收本机程序（见 _local_program），返回 JSON 或音频，出错时 {"detail": "..."}。
# 文档在 docs/api.md，机器可读的说明在 GET /v1/openapi.json。
API_VERSION = 1
API_LANGS = ("ja", "en", "zh", "ko", "fr", "es", "it")
QWEN_NAMES = {s[0].lower(): s[0] for s in QWEN_SPEAKERS}
# OpenAI 的音色名（很多软件只让你从这几个里选）。存一个同名角色就能换成你自己的声音。
OPENAI_VOICES = {**{n: "Ryan" for n in ("alloy", "echo", "fable", "onyx", "ash", "verse", "ballad", "cedar")},
                 **{n: "Serena" for n in ("nova", "shimmer", "coral", "sage", "marin")}}
AUDIO_TYPES = {"wav": "audio/wav", "flac": "audio/flac", "mp3": "audio/mpeg", "ogg": "audio/ogg", "opus": "audio/ogg",
               "pcm": "audio/pcm"}


def app_version() -> str:
    try:
        m = re.search(r"filevers=\((\d+), (\d+), (\d+)", (ROOT / "version_info.txt").read_text(encoding="utf-8"))
        return ".".join(m.groups()) if m else ""
    except OSError:
        return ""


class SpeakRequest(BaseModel):
    text: str = Field(..., max_length=MAX_CHARS)
    lang: str = Field("", max_length=20)
    voice: str = Field("", max_length=120)
    style: str = Field("", max_length=500)              # 演法，如 "whispering, scared"
    speed: float | None = Field(None, ge=0.5, le=2.0, allow_inf_nan=False)
    seed: int | None = Field(None, ge=0, le=2 ** 31 - 1)
    format: str = Field("wav", max_length=8)            # wav / flac / mp3 / ogg / opus


LATIN_HINTS = {
    "es": set("el la los las de que y en un una es por para con no se lo como más pero su al del ¿ ¡ qué cómo está".split()),
    "fr": set("le la les de des et en un une est pour pas que qui dans sur avec ce cette je vous nous c'est".split()),
    "it": set("il lo la gli le di che e un una è per non con sono del della questo come ma".split()),
    "en": set("the and is are of to in that it for you with on this be have not".split()),
}


def guess_latin(text: str) -> str:
    """拉丁字母的文字：靠特殊字母和常用词分出西、法、意、英。OpenAI 格式的请求不带语言，
    不分的话西语、法语、意大利语全会被当成英语念。"""
    t = text.lower()
    if any(ch in t for ch in "ñ¿¡"):
        return "es"
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœæáíóúñ']+|[¿¡]", t)
    score = {k: sum(w in v for w in words) for k, v in LATIN_HINTS.items()}
    score["fr"] += sum(ch in t for ch in "çœêâûî") * 2
    score["it"] += t.count("è") + t.count("ò") + t.count("ì")
    best = max(score, key=score.get)
    return best if score[best] else "en"


def api_lang(lang: str, text: str) -> str:
    code = (lang or "").strip().lower().replace("_", "-").split("-")[0]
    if not code:
        code = guess_lang(text)
        if code == "en":
            code = guess_latin(text)
    if code not in API_LANGS:
        raise HTTPException(400, f"不支持的语言：{lang or code}（可用：{'、'.join(API_LANGS)}）")
    return code


def api_request(text: str, code: str, voice: str) -> TTSRequest:
    """把 (语言, 声音名) 变成一条声坊的生成请求。
    角色本来的语言用它自己的引擎；别的语言交给 Qwen3-TTS，同一个声音、种子、音高，所以音色不变。"""
    v = (voice or "").strip()
    qwen = f"{code}-qwen"
    ch = next((c for c in load_characters() if v and (c.get("id") == v or c.get("name", "").lower() == v.lower())), None)
    if ch:
        tag = ch.get("lang", "")
        if tag in ENGINE_LANGS and ENGINE_LANGS[tag][1] == code and worker_installed(ENGINE_LANGS[tag][0]):
            return TTSRequest(text=text, lang=tag, voice=ch.get("voice", ""), character=ch["id"], no_history=True)
        return TTSRequest(text=text, lang=qwen, voice=ch.get("voice", ""), instruct=ch.get("instruct", ""),
                          seed=ch.get("seed"), speed=ch.get("speed", 1.0), pitch=ch.get("pitch", 0.0),
                          no_history=True)
    if v.lower() in QWEN_NAMES:
        return TTSRequest(text=text, lang=qwen, voice=QWEN_NAMES[v.lower()], no_history=True)
    if v.lower() in OPENAI_VOICES:          # 只认 OpenAI 音色名的软件：给一个性别相近的预设音色
        return TTSRequest(text=text, lang=qwen, voice=OPENAI_VOICES[v.lower()], no_history=True)
    if v.startswith("ref:") and find_clone(v):
        return TTSRequest(text=text, lang=xlang_default(code) or qwen, voice=v, no_history=True)
    if v.startswith(("cap:", "design:")) and v.split(":", 1)[1] in PRESET_BY_KEY:
        tag = "ja-irodori" if code == "ja" and worker_installed("irodori") else qwen
        return TTSRequest(text=text, lang=tag, voice=v, no_history=True)
    names = [c.get("name") for c in load_characters()][:20]
    raise HTTPException(400, (f"找不到声音「{v}」。" if v else "请在 voice 里写一个角色名。")
                        + (f"现有角色：{'、'.join(names)}。" if names else "先在声坊里把喜欢的声音存成角色。")
                        + "可用的名字都在 GET /v1/voices 里")


def api_runaway(text: str, seconds: float) -> bool:
    """按字数估个正常时长（中日韩约每秒 5 字，其他约每秒 12 个字母），超出两倍半再加 3 秒就算跑飞。"""
    cjk = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", text))
    expected = cjk / 5 + (len(text) - cjk) / 12
    return float(seconds or 0) > 3 + 2.5 * expected


def api_speak(req: SpeakRequest):
    """所有「说一句话」的接口都走这里。返回 (wav 路径, 时长) 或一个 503 回应。
    引擎没加载好：回 503 + Retry-After，同时在后台拉起来；声坊正忙别的事时不去换引擎。"""
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "文本不能为空")
    fmt = (req.format or "wav").lower()
    if fmt not in AUDIO_TYPES:
        raise HTTPException(400, f"不支持的格式：{fmt}（可用：{'、'.join(AUDIO_TYPES)}）")
    tts_req = api_request(text, api_lang(req.lang, text), req.voice)
    over = {k: v for k, v in (("style", req.style.strip()), ("speed", req.speed), ("seed", req.seed)) if v}
    if over and not tts_req.character:
        tts_req = tts_req.model_copy(update=over)
    elif req.style.strip():
        tts_req = tts_req.model_copy(update={"style": req.style.strip()})
    engine = ENGINE_LANGS[tts_req.lang][0]
    st = worker_status(engine)
    if not st["installed"]:
        raise HTTPException(503, st["error"])
    if not st["ready"]:
        if not st["running"]:
            if busy_state()["busy"]:
                return JSONResponse({"detail": f"声坊正在忙：{busy_what() or '有任务在跑'}，稍后再试"},
                                    status_code=503, headers={"Retry-After": "30"})
            threading.Thread(target=worker_start, args=(engine,), daemon=True).start()
        return JSONResponse({"detail": f"{st['title']} 正在加载，大约一分钟后再试"},
                            status_code=503, headers={"Retry-After": "60"})
    with busy("本机程序在合成语音"):
        item = generate_one(tts_req)
        if api_runaway(text, item["duration"]):
            # 偶尔模型停不下来（实测一句 40 个字母的西语出了 29 秒）。助手放出来就是半分钟的胡话。
            (OUT / item["file"]).unlink(missing_ok=True)
            if tts_req.seed is not None:          # 种子固定：重来还是一样，让调用方换别的声音
                raise HTTPException(502, f"这句生成出了 {item['duration']} 秒，明显太长，已丢弃")
            item = generate_one(tts_req)
            if api_runaway(text, item["duration"]):
                (OUT / item["file"]).unlink(missing_ok=True)
                raise HTTPException(502, f"这句生成出了 {item['duration']} 秒，明显太长，已丢弃")
    return OUT / item["file"], item["duration"]


def api_audio(path: Path, seconds, fmt: str) -> Response:
    """把生成好的 wav 按要求的格式发出去，发完就删（不进历史，免得 outputs 被塞满）。"""
    fmt = fmt.lower()
    headers = {"X-Shengfang-Seconds": str(seconds)}
    try:
        if fmt == "wav":
            return Response(path.read_bytes(), media_type="audio/wav", headers=headers)
        audio, sr = sf.read(str(path), dtype="float32")
        buf = io.BytesIO()
        if fmt == "flac":
            sf.write(buf, audio, sr, format="FLAC")
        elif fmt == "mp3":
            sf.write(buf, audio, sr, format="MP3")
        elif fmt == "ogg":
            sf.write(buf, audio, sr, format="OGG", subtype="VORBIS")
        elif fmt == "pcm":                          # OpenAI 的 pcm：无文件头、24 kHz、16 位、单声道
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            if sr != 24000:
                audio = apx.resample(audio, sr, 24000)
            buf.write((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        else:                                       # opus：只收 8/12/16/24/48 kHz，统一成 48 kHz
            if sr != 48000:
                audio, sr = apx.resample(audio, sr, 48000), 48000
            sf.write(buf, audio, sr, format="OGG", subtype="OPUS")
        return Response(buf.getvalue(), media_type=AUDIO_TYPES[fmt], headers=headers)
    finally:
        path.unlink(missing_ok=True)


@app.post("/v1/tts", tags=["speech"])
def api_tts(req: SpeakRequest):
    """说一句话。voice 写角色名（推荐）、Qwen3-TTS 预设名、ref:克隆音色 或 cap:声音描述。"""
    r = api_speak(req)
    return r if isinstance(r, Response) else api_audio(r[0], r[1], req.format)


class OpenAISpeech(BaseModel):
    """OpenAI 的 /v1/audio/speech 格式，现成的软件改个地址就能用。model 不看。"""
    model: str = Field("", max_length=80)
    input: str = Field(..., max_length=MAX_CHARS)
    voice: str = Field("", max_length=120)
    response_format: str = Field("mp3", max_length=8)
    speed: float = Field(1.0, ge=0.25, le=4.0, allow_inf_nan=False)
    instructions: str = Field("", max_length=500)
    language: str = Field("", max_length=20)          # 不是 OpenAI 的字段：不填就从文字猜


@app.post("/v1/audio/speech", tags=["speech"])
def api_openai_speech(req: OpenAISpeech):
    fmt = req.response_format.lower()
    sp = SpeakRequest(text=req.input, lang=req.language, voice=req.voice, style=req.instructions,
                      speed=min(2.0, max(0.5, req.speed)) if req.speed != 1.0 else None, format=fmt)
    r = api_speak(sp)
    return r if isinstance(r, Response) else api_audio(r[0], r[1], fmt)


@app.get("/v1/voices", tags=["speech"])
def api_voices():
    """能在 voice 里写的名字：角色（推荐）、克隆音色、预置声音描述、Qwen3-TTS 预设音色。"""
    return {"langs": list(API_LANGS),
            "characters": [{"name": c.get("name"), "id": c.get("id"),
                            "lang": ENGINE_LANGS.get(c.get("lang", ""), ("", ""))[1]} for c in load_characters()],
            "clones": [{"voice": "ref:" + c["id"], "name": c.get("name", "")} for c in load_clones() if c.get("id")],
            "designs": [{"voice": "cap:" + v[0], "name": v[2], "description": v[4]} for v in VOICE_PRESETS],
            "presets": [s[0] for s in QWEN_SPEAKERS]}


class LocalApiSwitch(BaseModel):
    enabled: bool


@app.get("/api/local-api")
def local_api_state(request: Request):
    """给引擎页的「本机接口」面板：开没开、是不是被环境变量强制关了、地址。"""
    port = request.url.port or 7860
    return {"enabled": api_enabled(), "forced_off": not API_ON, "base": f"http://127.0.0.1:{port}/v1"}


@app.post("/api/local-api")
def local_api_switch(req: LocalApiSwitch, request: Request):
    if not API_ON:
        raise HTTPException(409, "启动时设置了 SHENGFANG_API=0，本机接口被强制关闭")
    write_json(API_SETTINGS, {"enabled": req.enabled})
    return local_api_state(request)


@app.get("/v1/health", tags=["system"])
def api_health():
    """声坊在不在、什么版本、哪些引擎装了和加载好了。"""
    return {"name": "Shengfang", "version": app_version(), "api": API_VERSION, "busy": busy_state(),
            "engines": [{"name": n, "installed": s["installed"], "running": s["running"], "ready": s["ready"]}
                        for n, s in ((n, worker_status(n)) for n in WORKERS)]}


@app.get("/v1/openapi.json", include_in_schema=False)
def api_openapi():
    """只含 /v1 的机器可读说明，给别的软件生成客户端用。"""
    spec = app.openapi()
    return {**spec, "info": {"title": "Shengfang local API", "version": f"{API_VERSION}.{app_version()}"},
            "paths": {k: v for k, v in spec["paths"].items() if k.startswith("/v1/")}}


# ---------- 角色（固定声线）----------
# 描述型音色（cap:/design:）每次都会临时捏一个说话人出来，同一句话生成两遍
# 就是两个人在说。关键是种子：种子固定，说话人就固定。
# 所以每次生成都记下种子，听到满意的那条就存成角色，之后这个角色说什么都是同一个人。

def load_characters() -> list:
    return _cached("characters", lambda: read_json_list(CHARACTERS))


def save_characters(items: list) -> None:
    write_json(CHARACTERS, items)


def find_character(cid: str):
    return next((c for c in load_characters() if c["id"] == cid), None)


class CharacterRequest(BaseModel):
    """范围要和 TTSRequest 一模一样。角色一旦指定，generate_one 是用
    model_copy(update=...) 把它套上去的，而 model_copy 不做校验——所以这里漏掉的
    上下界等于整条生成路径都没有上下界：pitch=99999 会让引擎抛
    OverflowError，speed=NaN 更糟，它会被写进 characters.json，
    之后每次 GET /api/characters 都 500（见 dump_json）。"""
    name: str = Field(..., max_length=40)
    lang: str = Field(..., max_length=40)
    voice: str = Field(..., max_length=120)
    seed: int = Field(..., ge=0, le=2 ** 31 - 1)
    instruct: str = Field("", max_length=2000)
    speed: float = Field(1.0, ge=0.5, le=2.0, allow_inf_nan=False)
    cfg_speaker: float = Field(5.0, ge=1.0, le=10.0, allow_inf_nan=False)
    cfg_caption: float = Field(3.0, ge=1.0, le=10.0, allow_inf_nan=False)
    pitch: float = Field(0.0, ge=-12.0, le=12.0, allow_inf_nan=False)
    id: str | None = Field(None, max_length=40)
    note: str = Field("", max_length=500)


@app.get("/api/characters")
def list_characters():
    return load_characters()


@app.post("/api/characters")
def put_character(req: CharacterRequest):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "角色得有名字")
    data = req.model_dump()
    data["name"] = name
    data["id"] = req.id or uuid.uuid4().hex[:10]
    if any(c["name"] == name and c["id"] != data["id"] for c in load_characters()):
        raise HTTPException(400, f"已经有叫「{name}」的角色了，换个名字")
    data["created"] = time.strftime("%Y-%m-%d %H:%M")
    with _lock:
        items = [c for c in load_characters() if c["id"] != data["id"]]
        items.insert(0, data)
        save_characters(items[:200])
    return data


@app.delete("/api/characters/{cid}")
def drop_character(cid: str):
    with _lock:
        save_characters([c for c in load_characters() if c["id"] != cid])
    return {"ok": True}


def generate_one(req: TTSRequest) -> dict:
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "文本不能为空")
    if len(text) > MAX_CHARS:
        raise HTTPException(400, f"文本太长，最多 {MAX_CHARS} 字")
    started = time.time()

    character = find_character(req.character) if req.character else None
    if character:                      # 角色一旦指定，整套声线设置都听它的
        req = req.model_copy(update={k: character[k] for k in
                                     ("lang", "voice", "instruct", "speed",
                                      "cfg_speaker", "cfg_caption", "pitch", "seed")
                                     if k in character})
    if req.lang in ENGINE_LANGS:
        engine, lang = ENGINE_LANGS[req.lang]
        voice, instruct = req.voice, req.instruct.strip()
        clone = find_clone(voice)
        prefix, _, key = voice.partition(":")
        if not clone and prefix == "ref":
            raise HTTPException(400, "这个克隆音色的参考音频找不到了，请重新上传")
        st = worker_status(engine)
        if not st["ready"]:
            raise HTTPException(409, st["error"] or f"{st['title']} 还没加载好")
        if clone:
            paths = [str((REFS / f).resolve()) for f in clone_files(clone)]
            ref_text = clone.get("ref_text") or ""
            # Irodori 用整组 ref_wavs；Qwen、Chatterbox、CosyVoice 只收单个——
            # 取最长的一段，而不是第一段（第一段可能只有一两秒）。
            payload_ref = {"ref_wavs": paths, "ref_wav": longest_clip(paths), "ref_text": ref_text,
                           "ref_lang": guess_lang(ref_text)}
            voice = "clone"
        else:
            payload_ref = {}
        if prefix in ("design", "cap") and key:
            if key not in PRESET_BY_KEY:
                raise HTTPException(400, "没有这个预置音色")
            desc = PRESET_BY_KEY[key][{"ja": 3, "zh": 2}.get(lang, 4)]   # 其余语言用英文描述
            # 老版本存的角色，instruct 里已经带了预置描述：别再拼一遍（每生成一次就多叠一遍，声音就变了）
            while instruct.startswith(desc):
                instruct = instruct[len(desc):].strip()
            voice, instruct = ("design" if engine == "qwen" else "custom"), (desc + " " + instruct).strip()
        if engine == "irodori":
            style = req.style.strip()
        else:
            # [soft giggle] 这类标签只有 Irodori 认，别的引擎会把它念出来
            text = slib.strip_tags(text) or text
            instruct, style = " ".join(x for x in (instruct, req.style.strip()) if x), ""
        # 没指定就现掷一个并记下来——这样任何一条生成结果事后都能被"固定"成角色
        seed = req.seed if req.seed is not None else random.randrange(1, 2 ** 31)
        payload = {"text": apply_dict(text) if lang == "ja" else text, "lang": lang, "voice": voice,
                   "instruct": instruct, "style": style, "speed": req.speed, "pitch": req.pitch, "seed": seed,
                   "cfg_speaker": req.cfg_speaker, "cfg_caption": req.cfg_caption, **payload_ref}
        if req.exaggeration is not None:
            payload["emotion"] = req.exaggeration         # Chatterbox 的 worker 把它当 exaggeration
        try:
            r = http_json(worker_url(engine), data=payload, timeout=7200)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                # 令牌对不上：多半是令牌文件被删过，而上一轮的引擎还开着。停掉它，下次生成会用新令牌重新拉起。
                worker_stop(engine)
                raise HTTPException(409, f"{WORKERS[engine]['title']} 是上一次运行留下的，已经停掉了，请再点一次生成")
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error", "生成失败")
            except ValueError:
                msg = f"生成失败（{e.code}）"
            raise HTTPException(502, msg)
        item = {
            "id": r["file"].rsplit("-", 1)[1][:-4], "kind": "tts", "file": r["file"], "text": text,
            "seed": seed, "character": character["name"] if character else "",
            # instruct 只记用户自己写的那部分：存成角色时不能把预置描述也存进去
            "character_id": req.character, "instruct": req.instruct.strip(), "lang": req.lang,
            "voice": req.voice, "speed": req.speed, "pitch": req.pitch,
            "cfg_speaker": req.cfg_speaker, "cfg_caption": req.cfg_caption, "duration": r["seconds"],
            "took": round(time.time() - started, 1), "created": time.strftime("%Y-%m-%d %H:%M"),
        }
        if not req.no_history:
            add_history([item])
        return item

    if req.lang == AIVIS_LANG:
        if not req.voice.lstrip("-").isdigit():
            raise HTTPException(400, "音色和语言不匹配")
        try:
            with _lock:
                audio, sr = aivis_synthesize(apply_dict(text), int(req.voice), req.speed, req.emotion, req.tempo)
        except urllib.error.HTTPError as e:
            raise HTTPException(502, f"AivisSpeech 返回错误（{e.code}）：{e.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, OSError):
            raise HTTPException(502, "连不上 AivisSpeech，请确认 AivisSpeech 应用开着")
        tag = "aivis"
    else:
        if req.lang not in LANGS:
            raise HTTPException(400, "不支持的语言")
        k = kokoro()
        builtin = req.voice in k.get_voices() and req.voice.startswith(LANGS[req.lang][1])
        if not builtin and parse_mix(req.voice) is None:
            raise HTTPException(400, "音色和语言不匹配")
        with _lock:
            style = kokoro_voice(req.voice)
            if req.lang == "ja":
                audio, sr = k.create(ja_phonemes(text), voice=style, speed=req.speed, lang="ja", is_phonemes=True)
            else:
                audio, sr = k.create(text, voice=style, speed=req.speed, lang=req.lang)
        tag = re.sub(r"[^A-Za-z0-9_.-]", "-", req.voice)  # 冒号不能出现在 Windows 文件名里
        peak = float(np.abs(audio).max()) if len(audio) else 0.0
        if peak > 0.98:
            audio = audio / peak * 0.98  # 有些音色会超过满刻度，保存前压回去，避免破音
    if len(audio) == 0:
        raise HTTPException(500, "没有生成出音频，请换一段文本再试")

    OUT.mkdir(exist_ok=True)
    item_id = uuid.uuid4().hex[:10]
    filename = f"{time.strftime('%Y%m%d-%H%M%S')}-{tag}-{item_id}.wav"
    sf.write(str(OUT / filename), audio, sr)
    item = {
        "id": item_id, "kind": "tts", "file": filename, "text": text, "lang": req.lang, "voice": req.voice,
        # Kokoro / AivisSpeech 本来就是固定音色，没有随机说话人这回事
        "seed": None, "character": character["name"] if character else "",
        "character_id": req.character, "instruct": req.instruct,
        "speed": req.speed, "duration": round(len(audio) / sr, 1),
        "took": round(time.time() - started, 1), "created": time.strftime("%Y-%m-%d %H:%M"),
    }
    if not req.no_history:
        add_history([item])
    return item


class CombineRequest(BaseModel):
    files: list[str]
    gap: float = Field(0.4, ge=0.0, le=3.0)
    title: str = "对白"


@app.post("/api/combine")
def combine(req: CombineRequest):
    """把剧本里逐行生成的音频接成一整条，行间留停顿。"""
    if not req.files:
        raise HTTPException(400, "没有要合并的音频")
    if len(req.files) > 500:
        raise HTTPException(400, "一次最多合并 500 行")
    pieces, sr = [], None
    for name in req.files:
        path = (OUT / name).resolve()
        if path.parent != OUT.resolve() or path.suffix != ".wav" or not path.exists():
            raise HTTPException(400, f"找不到音频 {name}")
        audio, this_sr = sf.read(str(path), dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
        if sr is None:
            sr = this_sr
        elif this_sr != sr:
            raise HTTPException(400, "这些音频的采样率不一致，没法接在一起（请用同一个引擎生成）")
        pieces.append(audio)
        pieces.append(np.zeros(int(sr * req.gap), dtype="float32"))
    audio = np.concatenate(pieces[:-1])
    item_id = uuid.uuid4().hex[:10]
    filename = f"{time.strftime('%Y%m%d-%H%M%S')}-scene-{item_id}.wav"
    sf.write(str(OUT / filename), audio, sr)
    item = {"id": item_id, "kind": "scene", "file": filename, "text": req.title,
            "lang": "scene", "voice": f"{len(req.files)} 行", "speed": 1.0,
            "duration": round(len(audio) / sr, 1), "took": 0.0, "created": time.strftime("%Y-%m-%d %H:%M")}
    add_history([item])
    return item


MAX_ZIP_ENTRIES = 1000


def new_zip_file():
    """zip 先写到临时文件，超过 32 MB 自动落盘。以前三处导出都在 BytesIO 里拼整个 zip，
    内存里要同时放下整包、再复制一份给回应（实测 /api/zip 给 5000 条 = 166 MB）。"""
    return tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)


def zip_response(tmp, headers: dict):
    """把临时文件里的 zip 分块送出去，送完就删。"""
    size = tmp.tell()
    tmp.seek(0)

    def body():
        with tmp:
            while True:
                chunk = tmp.read(1 << 20)
                if not chunk:
                    break
                yield chunk
    return StreamingResponse(body(), media_type="application/zip",
                             headers={**headers, "Content-Length": str(size)})


class ZipEntry(BaseModel):
    file: str
    name: str = ""


class ZipRequest(BaseModel):
    entries: list[ZipEntry] = Field(..., max_length=MAX_ZIP_ENTRIES)


@app.post("/api/zip")
def make_zip(req: ZipRequest):
    """把剧本的每一行打包成一个 zip 下载。"""
    if not req.entries:
        raise HTTPException(400, "没有要打包的音频")
    buf = new_zip_file()
    used = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, e in enumerate(req.entries, 1):
            path = (OUT / e.file).resolve()
            if path.parent != OUT.resolve() or path.suffix != ".wav" or not path.exists():
                continue
            safe = re.sub(r'[\\/:*?"<>|]', "-", (e.name or path.stem)).strip() or path.stem
            arc = f"{n:03d}-{safe}.wav"
            while arc in used:
                arc = f"{n:03d}-{safe}-{uuid.uuid4().hex[:4]}.wav"
            used.add(arc)
            z.write(str(path), arcname=arc)
    if not used:
        raise HTTPException(400, "这些音频都找不到了")
    return zip_response(buf, {"Content-Disposition": 'attachment; filename="shengfang-script.zip"'})


class MusicRequest(BaseModel):
    prompt: str
    lyrics: str = ""
    seconds: float = Field(30.0, ge=10.0, le=300.0)
    steps: int = Field(8, ge=1, le=30)
    n: int = Field(1, ge=1, le=4)
    lang: str = "ja"


@app.post("/api/music")
def music(req: MusicRequest):
    # 音乐引擎（ACE-Step）已移除：它在 Windows 上硬锁 torch 2.7.1，
    # 没法和别的引擎共用同一份 torch，光环境加模型就独占约 17 GB，
    # 而且从头到尾没成功生成过一次。
    raise HTTPException(501, "音乐生成已移除（占用过大且未能跑通）。语音不受影响。")


# ---------- 引擎安装 ----------
# setup_*.bat 原本是让人双击的，这里直接在后台跑它，日志回显到界面上，
# 省得用户自己去文件夹里找脚本。脚本结尾有 pause，所以 stdin 必须给 DEVNULL，
# 不然它会一直等一个永远不会来的回车。

SETUP_NOTES = {
    "cosyvoice": "CosyVoice 3，中文主力（阿里通义，Apache 2.0）。用官方的 RL 版权重：官方公布的中文字错率 0.81%（基础版 1.21%），带 18 种方言，"
                 "语气指示里可以写「用四川话」「语速稍快」这类要求。\n"
                 "它和其他引擎的区别：没有内置音色，声音完全由一段参考音频决定。"
                 "本程序已经接好仓库自带的一段中文女声，所以装完就能直接生成；"
                 "要做自己的角色，在「试音」页的「克隆音色」里上传 5–10 秒干净录音，存成角色之后"
                 "同一个角色每次都是同一个声音。",
    "chatterbox": "Chatterbox（Resemble AI，MIT），可选的英语引擎。开发方 2026 年 8 月起已停止维护；"
                  "v0.3.3 起英语默认改用 Qwen3-TTS，不装它也完全可以。"
                  "5–10 秒录音就能克隆。输出带听不见的 PerTh 水印，用来标明这是 AI 生成的。",
    "qwen": "Qwen3-TTS（阿里，Apache 2.0）。英语主力，也负责韩语、法语、西班牙语、意大利语，"
            "中日也能兜底。有预设音色，也能用文字描述声音。预设、描述、克隆各是一个模型，第一次用到时才下载（克隆用的 Base 约 4.5 GB）。",
    "irodori": "Irodori-TTS v5，日语主力（Aratako，MIT），能做笑声叹气这类表情；"
               "在文本里写 [soft giggle]、[pause] 这类英文标签控制演法。N 卡用作者发布的 INT8 权重（1.4 GB）。"
               "MIT 之外作者另有伦理限制：不许未经本人同意冒充别人的声音。",
    "align": "对齐与校对（阿里 Qwen3-ForcedAligner 和 Qwen3-ASR，Apache 2.0）。不是语音引擎："
             "台词库导出时给每个字算出起止时间，做字幕文件、逐字时间表和 2D 口型；"
             "也用来听写生成的台词，找出念错的版本。不装也能导出整句字幕。\n"
             "显存里一次只放一个引擎：加载它会把正在用的语音引擎先换下来。",
}
_installs: dict = {}


def install_state(name: str) -> dict:
    cur = _installs.get(name)
    if cur is None:
        return {"installing": False, "returncode": None, "seconds": 0, "tail": ""}
    code = cur["proc"].poll()
    tail = ""
    try:
        lines = cur["path"].read_text(encoding="utf-8", errors="replace").splitlines()
        tail = "\n".join(lines[-40:])
    except OSError:
        pass
    return {"installing": code is None, "returncode": code,
            "seconds": int(time.time() - cur["started"]), "tail": tail}


def install_start(name: str, setup: str = "") -> None:
    if os.name != "nt":
        raise HTTPException(400, "从界面安装目前只支持 Windows，其他系统请手动运行 setup 脚本。")
    cur = _installs.get(name)
    if cur is not None and cur["proc"].poll() is None:
        return                                   # 已经在装了，别开第二个
    script = ROOT / f"{setup or WORKERS[name]['setup']}.bat"
    if not script.exists():
        raise HTTPException(404, f"找不到 {script.name}")
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{name}_setup.log"
    log = open(path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(["cmd", "/c", str(script)], cwd=str(ROOT),
                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                            creationflags=NO_WINDOW,
                            env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                                     PYTHONUNBUFFERED="1"))
    _installs[name] = {"proc": proc, "path": path, "log": log, "started": time.time()}


# 在 RTX 5060 Laptop（8 GB）上实测（2026-12，v0.3.1；Irodori 是 v0.3.2 的 v5 INT8）：硬盘 = 环境 + 模型；显存 = 生成一句时的峰值。
# 显存是加载后相对空闲时的增量，别的程序占的不算。没实测过的引擎不写，别凭估计填。
ENGINE_FACTS = {
    "qwen": {"disk_gb": 9.1, "disk_all_gb": 17.5, "vram_gb": 4.7},
    "irodori": {"disk_gb": 6.8, "vram_gb": 3.6},
    "chatterbox": {"disk_gb": 8.0, "vram_gb": 3.4},
    "cosyvoice": {"disk_gb": 11.0, "vram_gb": 3.5},
    "align": {"disk_gb": 8.8, "vram_gb": 3.6},
}
ENGINE_FACTS_GPU = "RTX 5060 Laptop 8 GB"


@app.get("/api/engine/{name}/status")
def engine_status(name: str):
    if name not in WORKERS:
        raise HTTPException(404, "没有这个引擎")
    facts = ENGINE_FACTS.get(name)
    return {**worker_status(name), "key": name, "setup": WORKERS[name]["setup"],
            "note": SETUP_NOTES.get(name, ""), "install": install_state(name),
            "facts": {**facts, "gpu": ENGINE_FACTS_GPU} if facts else None}


@app.get("/api/engines")
def engines_all():
    return [engine_status(n) for n in WORKERS]


@app.post("/api/engine/{name}/install")
def engine_install(name: str):
    if name not in WORKERS:
        raise HTTPException(404, "没有这个引擎")
    if worker_installed(name):
        return engine_status(name)
    install_start(name)
    return engine_status(name)


@app.post("/api/engine/{name}/start")
def engine_start(name: str):
    if name not in WORKERS:
        raise HTTPException(404, "没有这个引擎")
    # 显存里只留一个引擎，所以加载它等于把正在用的那个停掉：正在合成的那一句会断在半路。
    doing = busy_what()
    if doing:
        raise HTTPException(409, f"{doing}，等它跑完再换引擎")
    st = worker_status(name)
    if not st["installed"]:
        raise HTTPException(400, st["error"])
    worker_start(name)
    return worker_status(name)


@app.post("/api/engine/{name}/stop")
def engine_stop(name: str):
    """引擎页的「释放显存」：显存紧的时候手动把不用的引擎关掉。"""
    if name not in WORKERS:
        raise HTTPException(404, "没有这个引擎")
    if _job["running"]:
        raise HTTPException(409, "台词库正在生成，等它跑完再释放显存")
    doing = busy_what()                 # 试音、身份音频、导出也在用引擎，别把它们停在半路
    if doing:
        raise HTTPException(409, f"{doing}，等它跑完再释放显存")
    worker_stop(name)
    return worker_status(name)


@app.post("/api/sfx")
def sfx(req: SFXRequest):
    # 音效引擎（Sony Woosh）已移除：它的权重是 CC-BY-NC，产出不能用于商业项目，
    # 而这个工具是要开源、也要能用在要卖的作品里的。
    # 提示词库放在 presets.json 里（仓库里没有这个文件，它属于各人自己的
    # 创作内容）。将来接一个许可宽松的模型，照 {"sfx": [...], "music": [...]}
    # 的格式放一个进去，/api/presets 就能读到；没有这个文件也照常运行。
    raise HTTPException(501, "音效生成已移除（原引擎的许可不允许商业使用）。"
                             "音乐生成同样已移除；语音不受影响。")


class CloneClip(BaseModel):
    audio_b64: str
    filename: str = "ref.wav"


class CloneRequest(BaseModel):
    name: str
    engine: str
    clips: list[CloneClip] = []
    ref_text: str = ""


@app.get("/api/clone")
def clone_list():
    return load_clones()


@app.post("/api/clone")
def clone_add(req: CloneRequest):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "请给这个音色起个名字")
    if req.engine not in ("irodori", "qwen", "chatterbox", "cosyvoice"):
        raise HTTPException(400, "这个引擎不支持克隆")
    if not req.clips:
        raise HTTPException(400, "请先选择录音文件")
    if len(req.clips) > 12:
        raise HTTPException(400, "一次最多 12 段录音")

    item_id = uuid.uuid4().hex[:10]
    REFS.mkdir(exist_ok=True)
    files, total, raw_bytes = [], 0.0, 0
    for n, clip in enumerate(req.clips, 1):
        try:
            raw = base64.b64decode(clip.audio_b64, validate=True)
        except Exception:
            raise HTTPException(400, f"第 {n} 个文件的数据有问题，请重新选择")
        if len(raw) > 60 * 1024 * 1024:
            raise HTTPException(400, f"第 {n} 个文件太大，请用 60 MB 以内的音频")
        raw_bytes += len(raw)
        if raw_bytes > MAX_CLONE_BYTES:      # 12 段 × 60 MB 会一次全躺在内存里
            raise HTTPException(400, "这些录音合计太大，请控制在 %d MB 以内"
                                     % (MAX_CLONE_BYTES // 1024 // 1024))
        try:
            audio, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
        except Exception:
            raise HTTPException(400, f"读不出第 {n} 个文件（{clip.filename}）。请改用 WAV、FLAC 或 OGG（MP3 可能不支持）")
        audio = audio.mean(axis=1)                        # 转单声道
        if len(audio) < sr * 1:
            continue                                      # 不到 1 秒的跳过
        room = MAX_REF_SECONDS - total
        if room <= 0.5:
            break                                         # 合计已经够长，后面的不要了
        audio = audio[: int(sr * room)]
        peak = float(np.abs(audio).max())
        if peak < 1e-4:
            continue                                      # 静音段跳过
        audio = audio / peak * 0.95                       # 各段音量对齐
        fname = f"{item_id}-{n}.wav"
        sf.write(str(REFS / fname), audio, sr)
        files.append(fname)
        total += len(audio) / sr
    if not files:
        raise HTTPException(400, "这些文件里没有可用的录音（太短或者是静音）")
    if total < 3:
        for f in files:
            (REFS / f).unlink(missing_ok=True)
        raise HTTPException(400, "录音合计太短，建议合计 10 秒以上")

    item = {"id": item_id, "name": name[:30], "engine": req.engine, "files": files,
            "ref_text": req.ref_text.strip(), "seconds": round(total, 1),
            "created": time.strftime("%Y-%m-%d %H:%M")}
    with _lock:
        save_clones(load_clones() + [item])
    return item


@app.delete("/api/clone")
def clone_delete_api(id: str):
    if _identity_in_use(id):          # 台词库的身份音频：删了其他语言就全都生成不了、已有的版本也对不上
        raise HTTPException(409, "这个克隆音色是台词库里某个角色的身份音频，不能在这里删")
    return clone_delete(id)


def clone_delete(id: str):
    with _lock:
        items = load_clones()
        for c in items:
            if c["id"] == id:
                for f in clone_files(c):
                    (REFS / f).unlink(missing_ok=True)
        save_clones([c for c in items if c["id"] != id])
    return {"ok": True}


class MixRequest(BaseModel):
    lang: str
    name: str
    a: str
    b: str
    ratio: float = Field(0.5, ge=0.0, le=1.0)


@app.post("/api/mix")
def mix_add(req: MixRequest):
    name = req.name.strip()
    names = kokoro().get_voices()
    if req.lang not in LANGS or req.a not in names or req.b not in names:
        raise HTTPException(400, "音色不存在")
    if not name:
        raise HTTPException(400, "请给这个混合音色起个名字")
    item = {"id": mix_id(req.a, req.b, req.ratio), "name": name[:30], "lang": req.lang, "sex": req.a[1]}
    with _lock:
        items = [m for m in load_mixes() if not (m["id"] == item["id"] and m["lang"] == item["lang"])] + [item]
        write_json(MIXES, items)
    return item


@app.delete("/api/mix")
def mix_delete(id: str, lang: str):
    with _lock:
        items = [m for m in load_mixes() if not (m["id"] == id and m["lang"] == lang)]
        write_json(MIXES, items)
    return {"ok": True}


@app.post("/api/reading")
def reading(req: TextRequest):
    if len(req.text) > MAX_CHARS:
        raise HTTPException(400, f"文本太长，最多 {MAX_CHARS} 字")
    with _lock:
        return {"reading": ja_reading(req.text)}


@app.get("/api/dict")
def dict_list():
    return load_dict()


@app.post("/api/dict")
def dict_add(entry: DictEntry):
    word, rd = entry.word.strip(), entry.reading.strip()
    if not word:
        raise HTTPException(400, "请填写要纠正的词")
    if not KANA.match(rd):
        raise HTTPException(400, "读音只能用平假名或片假名")
    with _lock:
        items = [e for e in load_dict() if e["word"] != word] + [{"word": word, "reading": rd}]
        write_json(DICT, items)
    return items


@app.delete("/api/dict")
def dict_delete(word: str):
    with _lock:
        items = [e for e in load_dict() if e["word"] != word]
        write_json(DICT, items)
    return items


@app.get("/api/history")
def history():
    return load_history()


@app.get("/api/script-takes")
def script_takes():
    """各台词库里选定的版本，给对轨的素材列表和「导出片段」用。
    台词库生成时不进「记录」（太多了会把试音的记录淹掉），但对轨和导出片段要能用到它们。"""
    out = []
    for f in sorted(SCRIPTS.glob("*.json")):
        try:
            lib = load_script(f.stem)
        except HTTPException:
            continue
        name = "草稿" if f.stem == SCRIPT_DRAFT else lib.get("name") or f.stem
        for ln in lib["lines"]:
            if ln.get("removed"):
                continue
            for L in lib.get("languages") or []:
                v = slib.view(lib, ln, L)
                pk = v["pick"]
                if not v["text"] or not isinstance(pk, int) or not 0 <= pk < len(v["takes"]):
                    continue
                t = v["takes"][pk]
                if not out_path(t.get("file", "")):
                    continue
                out.append({"id": f"{f.stem}|{ln['id']}|{L}", "kind": "line", "file": t["file"],
                            "text": check_text(v["text"]),          # [0.5s] 是给生成用的，不进素材名和文件名
                            "character": ln.get("speaker", ""), "lang": L, "duration": t.get("duration") or 0,
                            "script": name, "line_id": ln["id"]})
                if len(out) >= 3000:
                    return out
    return out


@app.delete("/api/history/{item_id}")
def delete(item_id: str):
    with _lock:
        items = load_history()
        for i in items:
            if i["id"] == item_id:
                (OUT / i["file"]).unlink(missing_ok=True)
        write_json(HISTORY, [i for i in items if i["id"] != item_id])
    return {"ok": True}


# ---------- 对轨：视频 + 时间轴 ----------
# 做这块是为了「给视频配音」：把生成好的语音、音效、音乐摆到正确的时间点上，
# 预览时跟画面同步，最后导出一条混好的音轨，有 ffmpeg 的话顺带封回视频里。

VIDEO = ROOT / "video"
# 文件名里留下任何文字的字母和数字（假名、韩文、拉丁扩展都算，\w 在 Python 里认 Unicode），
# 只把路径符号、空格和 Windows 不认的 <>:"/\|?* 之类换成下划线。
# 之前只认英文和汉字：「オープニング」「오프닝」整个被吃掉，成了「名字不能为空」，
# 「第1話 オープニング」和「第1話 エンディング」落到同一个文件，后存的静默覆盖先存的。
_BADNAME = re.compile(r"[^\w.\-]")


def safe_name(name: str) -> str:
    stem = _BADNAME.sub("_", os.path.basename(name or "video.mp4")).strip("._") or "video.mp4"
    return stem[-120:]


def video_path(name: str):
    path = (VIDEO / os.path.basename(name)).resolve()
    if path.parent != VIDEO.resolve() or not path.exists():
        raise HTTPException(404, "找不到这个视频")
    return path


@app.post("/api/video")
async def upload_video(request: Request, name: str = "video.mp4"):
    """把视频复制进工程里。边收边写，不整个读进内存——视频可能有好几个 G。"""
    VIDEO.mkdir(exist_ok=True)
    # 前面加时间和随机数：两个工程用了同名的视频文件，不会互相把对方的视频换掉
    stem = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2) + "-" + safe_name(name)
    dest = (VIDEO / stem).resolve()
    # 净化之后仍然可能是 "." ".." 这种落不成文件的名字，
    # 直接写会抛 IsADirectoryError/PermissionError 变成 500。
    if dest.parent != VIDEO.resolve() or dest.is_dir() or not dest.name or dest.name in (".", ".."):
        raise HTTPException(400, "这个文件名存不了，换一个")
    size = 0
    try:
        with open(dest, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(413, "视频太大，最多 %d GB" % (MAX_VIDEO_BYTES // 1024 ** 3))
    except BaseException:                 # 超限、断线、写不动：别留下半个文件占着硬盘
        dest.unlink(missing_ok=True)
        raise
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "收到的是个空文件")
    return {"name": dest.name, "bytes": size, "url": f"/api/video/{dest.name}"}


@app.get("/api/video/{name}")
def serve_video(name: str, request: Request):
    """带 Range 支持。少了它，视频的进度条就拖不动。"""
    path = video_path(name)
    total = path.stat().st_size
    mime = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
            ".mkv": "video/x-matroska", ".m4v": "video/mp4"}.get(path.suffix.lower(), "video/mp4")
    # Range 按 RFC 7233 处理。之前这里一律回 206，连 bytes=abc-def、
    # bytes=5-1、bytes=99999999999- 都是，而且把 bytes=-1（最后 1 字节）
    # 当成了前 2 字节，播放器拖进度条会拿到错的数据。
    rng = request.headers.get("range")
    start, end = 0, total - 1
    status = 200
    if rng and rng.startswith("bytes=") and "," not in rng:   # 多段 Range 不支持，按没有处理
        spec = rng[6:].strip()
        a, sep, b = spec.partition("-")
        a, b = a.strip(), b.strip()
        bad = not sep or not (a + b) or not (a + b).isdigit()
        if not bad:
            try:
                if not a:                      # bytes=-N：最后 N 个字节
                    n = int(b)
                    if n <= 0:
                        bad = True
                    else:
                        start, end = max(0, total - n), total - 1
                else:
                    start = int(a)
                    end = int(b) if b else total - 1
            except ValueError:
                bad = True
        if bad:
            start, end = 0, total - 1          # 畸形：当作没带 Range，整体返回
        elif start >= total or start > end:
            # 要不到的范围：回 416，并告诉对方实际有多长
            return Response(status_code=416, headers={
                "Accept-Ranges": "bytes", "Content-Range": "bytes */%d" % total})
        else:
            end = min(end, total - 1)
            status = 206

    def body():
        left = end - start + 1
        with open(path, "rb") as f:
            f.seek(start)
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(end - start + 1)}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{total}"
    return StreamingResponse(body(), status_code=status, media_type=mime, headers=headers)


def resample_linear(a, src: int, dst: int):
    """线性插值重采样。各引擎采样率不一样，混之前得对齐；
    升采样到 48k 这个场景下线性插值够用，不值得为它拖进 scipy。"""
    if src == dst:
        return a
    n = max(1, int(round(len(a) * dst / src)))
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("float32")


class Clip(BaseModel):                 # 范围限死：NaN / 无穷会让混音报 500 或写出几百 MB 的文件
    file: str
    start: float = Field(0.0, ge=0.0, le=7200.0, allow_inf_nan=False)
    gain: float = Field(1.0, ge=0.0, le=4.0, allow_inf_nan=False)


class TimelineRequest(BaseModel):
    clips: list[Clip] = Field(..., max_length=500)
    duration: float | None = Field(None, gt=0.0, le=7200.0, allow_inf_nan=False)
    video: str | None = None
    title: str = "对轨"


@app.post("/api/timeline/mix")
@busy_route("正在混音")
def timeline_mix(req: TimelineRequest):
    if not req.clips:
        raise HTTPException(400, "时间轴上还没有素材")
    if len(req.clips) > 500:
        raise HTTPException(400, "一次最多混 500 段")
    loaded, sr_max = [], 0
    for c in req.clips:
        path = (OUT / os.path.basename(c.file)).resolve()
        if path.parent != OUT.resolve() or path.suffix != ".wav" or not path.exists():
            raise HTTPException(400, f"找不到音频 {c.file}")
        a, sr = sf.read(str(path), dtype="float32", always_2d=True)
        loaded.append((c, a.mean(axis=1), sr))
        sr_max = max(sr_max, sr)
    total = req.duration or max(c.start + len(a) / sr for c, a, sr in loaded)
    total = max(0.1, min(float(total), 3 * 3600))
    out = np.zeros(int(total * sr_max) + 1, dtype="float32")
    for c, a, sr in loaded:
        a = resample_linear(a, sr, sr_max) * float(c.gain)
        i = max(0, int(c.start * sr_max))
        j = min(i + len(a), len(out))
        if j > i:
            out[i:j] += a[: j - i]
    peak = float(np.abs(out).max())
    if peak > 1.0:                      # 只在削顶时压一下，别动相对响度
        out /= peak / 0.98
    item_id = uuid.uuid4().hex[:10]
    wav = f"{time.strftime('%Y%m%d-%H%M%S')}-stage-{item_id}.wav"
    sf.write(str(OUT / wav), out, sr_max)
    item = {"id": item_id, "kind": "stage", "file": wav, "text": req.title, "lang": "stage",
            "voice": f"{len(req.clips)} 段", "speed": 1.0,
            "duration": round(len(out) / sr_max, 1), "took": 0.0,
            "created": time.strftime("%Y-%m-%d %H:%M")}
    add_history([item])
    video_out, note = None, None
    if req.video:
        video_out, note = mux_video(req.video, wav)
    return {"item": item, "audio": wav, "video": video_out, "note": note}


def mux_video(video_name: str, wav_name: str):
    """把混好的音轨封回视频。没有 ffmpeg 就只给音频，不算失败。"""
    ff = shutil.which("ffmpeg")
    if not ff:
        return None, "没找到 ffmpeg，所以只导出了音轨。装上 ffmpeg（并加进 PATH）之后就能直接导出带声音的视频。"
    src = video_path(video_name)
    out_name = f"{src.stem}-配音-{uuid.uuid4().hex[:6]}.mp4"
    base = [ff, "-y", "-i", str(src), "-i", str(OUT / wav_name)]
    tail = ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(VIDEO / out_name)]
    # 视频自带声音（环境音、音乐）时和配音混在一起，别把原声丢掉；没有原声就只放配音
    mixed = base + ["-filter_complex", "[0:a:0][1:a:0]amix=inputs=2:duration=longest:normalize=0[a]",
                    "-map", "0:v:0", "-map", "[a]"] + tail
    dub_only = base + ["-map", "0:v:0", "-map", "1:a:0"] + tail
    run = lambda c: subprocess.run(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8", errors="replace", timeout=3600)
    p = run(mixed)
    if p.returncode != 0:            # 多半是视频本身没有声音轨
        p = run(dub_only)
    if p.returncode != 0:
        return None, "ffmpeg 封装失败：" + (p.stdout or "")[-400:]
    return out_name, None


@app.get("/api/ffmpeg")
def has_ffmpeg():
    return {"available": shutil.which("ffmpeg") is not None}


# ---------- 工程存档 ----------
# 关掉软件之后时间轴上的东西不该消失。一个工程就是一个 json：
# 视频、片段、时长。另外有个 _autosave，每次改动都悄悄写一份，下次打开自动接上。

PROJECTS = ROOT / "projects"
AUTOSAVE = "_autosave"


def project_file(name: str):
    """工程名 -> 文件路径。自动存档走一条用户够不到的路径。

    之前这里对自动存档也套用户那套净化，而 .strip("._") 会吃掉开头的
    下划线，于是 "_autosave" 和用户建的 "autosave" 落到同一个文件，
    自动存档把用户的工程静默覆盖掉。现在自动存档直接用字面量，
    不经过净化；用户名字净化后若撞上它，加后缀让开。
    """
    if name == AUTOSAVE:
        return PROJECTS / (AUTOSAVE + ".json")
    stem = _BADNAME.sub("_", (name or "").strip())[:60].strip("._")
    if not stem:
        raise HTTPException(400, "工程名不能为空")
    if stem == AUTOSAVE.lstrip("._"):      # 用户起名叫 autosave，别和自动存档混
        stem += "-mine"
    if slib.is_reserved(stem):        # CON、NUL 这类在 Windows 上是设备名
        stem = "_" + stem
    return PROJECTS / (stem + ".json")


class ProjectRequest(BaseModel):
    name: str = Field(..., max_length=200)
    file: str | None = None      # 自动存档用：文件名固定，显示名仍然是用户起的那个
    clips: list = Field([], max_length=2000)
    video: str | None = None
    duration: float | None = Field(None, ge=0.0, le=7200.0, allow_inf_nan=False)


@app.get("/api/projects")
def list_projects():
    PROJECTS.mkdir(exist_ok=True)
    out = []
    for f in sorted(PROJECTS.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"name": d.get("name") or f.stem, "file": f.stem,
                    "clips": len(d.get("clips") or []), "video": d.get("video"),
                    "saved": d.get("saved"), "auto": f.stem == AUTOSAVE})  # 文件名现在确实是 _autosave
    return out


@app.get("/api/project/{name}")
def load_project(name: str):
    f = project_file(name)
    if not f.exists():
        if name == AUTOSAVE:      # 第一次打开还没有自动存档，这不是错误
            return {"name": "", "clips": [], "video": None, "duration": None, "saved": None}
        raise HTTPException(404, "没有这个工程")
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise HTTPException(500, "工程文件坏了，读不出来")


@app.post("/api/project")
def save_project(req: ProjectRequest):
    PROJECTS.mkdir(exist_ok=True)
    f = project_file(req.file or req.name)
    if not req.file:
        # 两个不同的名字净化后撞成同一个文件名（「a/b」和「a?b」）：后来的那个换个文件，不覆盖
        n = 2
        while f.exists() and _stored_name(f) not in (None, req.name):
            f = f.with_name(f"{f.stem.rsplit('-', 1)[0] if n > 2 else f.stem}-{n}.json")
            n += 1
    data = {"name": req.name, "clips": req.clips, "video": req.video,
            "duration": req.duration, "saved": time.strftime("%Y-%m-%d %H:%M")}
    tmp = f.with_suffix(".tmp")
    tmp.write_text(dump_json(data), encoding="utf-8")   # clips 是前端给的原样 JSON：NaN 要挡在这里
    os.replace(tmp, f)      # 原子写：存到一半断电也不会留下半个工程
    return {"ok": True, "file": f.stem, "saved": data["saved"]}


def _stored_name(f) -> str | None:
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("name")
    except (OSError, ValueError):
        return None


@app.delete("/api/project/{name}")
def delete_project(name: str):
    f = project_file(name)
    if f.exists():
        f.unlink()
    return {"ok": True}


FONTS = ROOT / "assets" / "fonts"


@app.get("/fonts/{name}")
def font_file(name: str):
    """界面字体（IBM Plex，SIL OFL 1.1）。只认这个文件夹里的 .woff2，名字里不能带路径。"""
    f = FONTS / name
    if not re.fullmatch(r"[a-z0-9-]+\.woff2", name) or not f.is_file():
        raise HTTPException(404, "没有这个字体")
    return FileResponse(f, media_type="font/woff2", headers={"Cache-Control": "max-age=31536000"})


@app.get("/favicon.ico")
def favicon():
    f = ROOT / "assets" / "shengfang.ico"
    if not f.is_file():
        raise HTTPException(404, "没有图标")
    return FileResponse(f, media_type="image/x-icon")


@app.get("/i18n.js")
def i18n_js():
    """界面语言包。单独一个文件，不塞进 index.html——词典三十多 KB，
    混在一起会让那个本来就不小的单文件更难读。"""
    f = ROOT / "i18n.js"
    if not f.exists():
        raise HTTPException(404, "找不到 i18n.js")
    return Response(f.read_text(encoding="utf-8"),
                    media_type="application/javascript; charset=utf-8")


@app.get("/audio/{filename}")
def audio(filename: str, download: int = 0):
    path = (OUT / filename).resolve()
    if path.parent != OUT.resolve() or path.suffix != ".wav" or not path.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(path, media_type="audio/wav", filename=filename if download else None)


@app.get("/api/clone/{cid}/audio")
def clone_audio(cid: str):
    """试听克隆音色的参考音频（台词库里听角色的身份音频用）。只给克隆条目里登记过的文件。"""
    c = find_clone("ref:" + cid)
    if not c:
        raise HTTPException(404, "没有这个克隆音色")
    path = (REFS / clone_files(c)[0]).resolve()
    if path.parent != REFS.resolve() or not path.exists():
        raise HTTPException(404, "参考音频找不到了")
    return FileResponse(path, media_type="audio/wav")


# ---------------------------------------------------------------- 后处理与导出

import audio_post as apx

# 各引擎的导入要求。单声道是 UE5/Unity 做 3D 衰减的前提：立体声素材不会被空间化。
EXPORT_PRESETS = {
    "ue5": {"rate": 48000, "bits": 16, "mono": True, "lufs": -16.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
            "label": "Unreal Engine 5",
            "note": "48 kHz / 16-bit PCM / 单声道。要做 3D 衰减就必须单声道，立体声素材 UE 不会空间化。"},
    "unity": {"rate": 48000, "bits": 16, "mono": True, "lufs": -16.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
              "label": "Unity",
              "note": "48 kHz / 16-bit PCM / 单声道。"},
    "wwise": {"rate": 48000, "bits": 24, "mono": False, "lufs": -16.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
              "label": "Wwise",
              "note": "48 kHz / 24-bit，声道保持原样。压缩交给 Wwise 自己做，所以源文件给足精度。"},
    "fmod": {"rate": 48000, "bits": 24, "mono": False, "lufs": -16.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
             "label": "FMOD",
             "note": "48 kHz / 24-bit，声道保持原样。"},
    # Ren'Py：Ogg Vorbis，按它的语音目录放（game/voice/、game/tl/<语言>/voice/），附带打开自动配音的 .rpy
    "renpy": {"rate": 48000, "bits": 0, "mono": True, "lufs": -16.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
              "label": "Ren'Py", "format": "ogg",
              "note": "Ogg Vorbis / 48 kHz / 单声道，直接放进 game 文件夹：第一种语言在 voice/，其他语言在 tl/<语言>/voice/。"
                      "附带的 shengfang_voice.rpy 打开自动配音，renpy_add_ids.py 给剧本里的台词加上对应的 id。"},
    # Style-Bert-VITS2 的学习数据：Data/<模型名>/raw/<风格>/<id>.wav + esd.list，
    # 学出来的模型转成 AIVMX 后可以装进 AivisSpeech（VOICEVOX 兼容）
    "sbv2": {"rate": 44100, "bits": 16, "mono": True, "lufs": -20.0, "peak": -1.0, "trim": True, "fade_in": 0, "fade_out": 10,
             "label": "Style-Bert-VITS2 学习数据",
             "note": "44.1 kHz / 16-bit / 单声道。分组名就是风格名（每个分组一个文件夹，名字用英文字母），没有分组的放进 Plain；分组叫 Neutral 的也改名 Plain，因为 Neutral 是 Style-Bert-VITS2 自带的平均风格。"
                     "把 Data 文件夹放进 Style-Bert-VITS2，模型名就是 Data 下面的文件夹名。"},
    # 原样：真的什么都不动（首尾静音、淡出也不做）
    "raw": {"rate": 0, "bits": 0, "mono": False, "lufs": None, "peak": -1.0, "trim": False, "fade_in": 0, "fade_out": 0,
            "label": "原样",
            "note": "不改采样率、不改位深、不动响度，只按命名规则打包。"},
}

SUBTYPE = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}
SBV2_LANG = {"ja": "JP", "en": "EN", "zh": "ZH"}   # esd.list 的语言代码
SBV2_SECONDS = (0.6, 15.0)                         # 学习数据要的句子长度（秒）

# zip 里的说明文件：按界面语言写（文件名也是）。拿到 zip 的人不一定看得懂中文。
NOTE_FILE = {"zh": "导出说明.txt", "en": "export-notes.txt", "ja": "書き出し説明.txt"}
NOTE = {
    "en": {
           "导入 UE5：在编辑器里用「工具 > 执行 Python 脚本」运行 unreal_import.py。它会导入音频，为每个角色建 DialogueVoice、每句建 DialogueWave，其他语言放进 L10N 文件夹作为本地化资源。重新导出后再运行一次就会更新。": "Importing into UE5: in the editor, run unreal_import.py with Tools > Execute Python Script. It imports the audio, creates a DialogueVoice per speaker and a DialogueWave per line, and puts the other languages in L10N folders as localized assets. Run it again after re-exporting to update.",
           "放进 Ren'Py：把 game 文件夹的内容合并进你游戏的 game 文件夹。shengfang_voice.rpy 打开自动配音：Ren'Py 播放一句台词时会找以它的 id 命名的语音。": "Into Ren'Py: merge the game folder into your game's game folder. shengfang_voice.rpy turns on automatic voice: when Ren'Py shows a line it plays the voice file named after the line's id.",
           "剧本里的台词要带上 id（例如  e \"おはよう。\" id hero_001）。用 renpy_add_ids.py 自动加：python renpy_add_ids.py <你的 game 文件夹>，确认后加 --write。": "Lines in your script need an id (for example  e \"Good morning.\" id hero_001). renpy_add_ids.py adds them: python renpy_add_ids.py <your game folder>, then again with --write once the preview looks right.",
           "其他语言的文件夹名（{names}）要和你的 translate 语言名一致，不一致就改文件夹名。": "The folder names for the other languages ({names}) must match your translate language names; rename the folders if they differ.",
"声坊台词库导出：": "Shengfang line library export: ", "声坊导出：": "Shengfang export: ",
           "共 {n} 个音频。文件名就是台词 ID。": "{n} audio files. File names are the line IDs.",
           "没有导出的句子：": "Lines not exported:",
           "这些句子导出了，但听写校对标了「可能念错」，建议再听一下：": "Exported, but the listening check flagged these as possibly misread; give them another listen:",
           "每句旁边有同名的 .srt、.vtt（字幕）和 .json（时间表：逐字时间和口型 A I U E O N）。":
               "Each line has .srt and .vtt subtitles and a .json timing file (per-character timing and mouth shapes A I U E O N) next to it.",
           "没装「对齐与校对」组件，字幕是整句一条，时间表里没有逐字时间和口型。":
               "The Align and check component isn't installed, so subtitles are one cue per line and the timing file has no per-character timing or mouth shapes.",
           "这些句子没对齐上，退回整句字幕：": "These lines couldn't be aligned and fell back to whole-line subtitles:",
           "（参数手动改过，以下面为准）": " (settings changed by hand; the values below apply)",
           "采样率": "Sample rate", "位深": "Bit depth", "声道": "Channels", "响度": "Loudness",
           "淡入/淡出": "Fade in/out", "首尾静音": "Leading/trailing silence", "保持原样": "unchanged",
           "单声道": "mono", "不处理": "not adjusted", "上限": "ceiling", "掐掉": "trimmed", "保留": "kept",
           "共 {n} 个文件。": "{n} files.", "逐个文件做了什么：": "What was done to each file:",
           "响度按 ITU-R BS.1770-4 测量（K 加权 + 门限），真峰值按 4 倍过采样估计。":
               "Loudness measured per ITU-R BS.1770-4 (K-weighted, gated); true peak estimated with 4x oversampling.",
           "音频文件找不到了": "audio file is missing", "听写出来是": "heard as",
           "待生成": "not generated", "需重做": "needs redo", "未选定": "no take picked", "已选定": "picked",
           "已从剧本删除": "removed from script", "没有译文": "no translation", "找不到，跳过": "not found, skipped",
           "没导出": "not exported",
           "学习：把 Data 文件夹放进 Style-Bert-VITS2 的文件夹，在它的学习页面选模型 {m}，跳过切分和转写（esd.list 已经写好），风格按子文件夹分。": "Training: put the Data folder into your Style-Bert-VITS2 folder, choose model {m} on its training page, and skip slicing and transcription (esd.list is already written). Split styles by subfolder.",
           "装进 AivisSpeech / VOICEVOX：学好的模型先转成 ONNX，再用 AIVM Generator 做成 .aivmx。AivisSpeech Engine 只说日语。": "Into AivisSpeech / VOICEVOX: convert the trained model to ONNX, then make an .aivmx with AIVM Generator. AivisSpeech Engine speaks Japanese only."},
    "ja": {
           "导入 UE5：在编辑器里用「工具 > 执行 Python 脚本」运行 unreal_import.py。它会导入音频，为每个角色建 DialogueVoice、每句建 DialogueWave，其他语言放进 L10N 文件夹作为本地化资源。重新导出后再运行一次就会更新。": "UE5 への取り込み：エディタの「ツール > Python スクリプトを実行」で unreal_import.py を実行します。音声を取り込み、キャラごとに DialogueVoice、台詞ごとに DialogueWave を作り、他の言語は L10N フォルダにローカライズ素材として置きます。書き出し直したらもう一度実行すれば更新されます。",
           "放进 Ren'Py：把 game 文件夹的内容合并进你游戏的 game 文件夹。shengfang_voice.rpy 打开自动配音：Ren'Py 播放一句台词时会找以它的 id 命名的语音。": "Ren'Py への組み込み：game フォルダの中身をゲームの game フォルダにまとめます。shengfang_voice.rpy で自動ボイスが有効になり、台詞を表示するときにその id の名前のボイスを再生します。",
           "剧本里的台词要带上 id（例如  e \"おはよう。\" id hero_001）。用 renpy_add_ids.py 自动加：python renpy_add_ids.py <你的 game 文件夹>，确认后加 --write。": "台本の台詞には id が必要です（例：  e \"おはよう。\" id hero_001）。renpy_add_ids.py で自動で付けられます：python renpy_add_ids.py <game フォルダ>、確認してから --write を付けて実行。",
           "其他语言的文件夹名（{names}）要和你的 translate 语言名一致，不一致就改文件夹名。": "他の言語のフォルダ名（{names}）は translate の言語名と同じにしてください。違う場合はフォルダ名を変えてください。",
"声坊台词库导出：": "声坊 セリフ帳の書き出し：", "声坊导出：": "声坊 書き出し：",
           "共 {n} 个音频。文件名就是台词 ID。": "音声 {n} 件。ファイル名はセリフ ID です。",
           "没有导出的句子：": "書き出していない行：",
           "这些句子导出了，但听写校对标了「可能念错」，建议再听一下：": "書き出しましたが、聞き取り校正で読み間違いの疑いがある行です。もう一度聞いてください：",
           "每句旁边有同名的 .srt、.vtt（字幕）和 .json（时间表：逐字时间和口型 A I U E O N）。":
               "各行の横に同じ名前の .srt・.vtt（字幕）と .json（タイミング表：文字ごとの時間と口の形 A I U E O N）があります。",
           "没装「对齐与校对」组件，字幕是整句一条，时间表里没有逐字时间和口型。":
               "「アラインと校正」コンポーネントが入っていないため、字幕は 1 行 1 つで、タイミング表に文字ごとの時間と口の形はありません。",
           "这些句子没对齐上，退回整句字幕：": "アラインできず、1 行まとめての字幕にした行：",
           "（参数手动改过，以下面为准）": "（設定を手動で変更。下の値が実際の設定です）",
           "采样率": "サンプリングレート", "位深": "ビット深度", "声道": "チャンネル", "响度": "ラウドネス",
           "淡入/淡出": "フェードイン/アウト", "首尾静音": "前後の無音", "保持原样": "そのまま",
           "单声道": "モノラル", "不处理": "調整なし", "上限": "上限", "掐掉": "カット", "保留": "そのまま",
           "共 {n} 个文件。": "全 {n} ファイル。", "逐个文件做了什么：": "ファイルごとの処理：",
           "响度按 ITU-R BS.1770-4 测量（K 加权 + 门限），真峰值按 4 倍过采样估计。":
               "ラウドネスは ITU-R BS.1770-4（K 特性・ゲート付き）で測定、トゥルーピークは 4 倍オーバーサンプリングで推定しています。",
           "音频文件找不到了": "音声ファイルが見つかりません", "听写出来是": "聞き取り結果",
           "待生成": "未生成", "需重做": "要再生成", "未选定": "未決定", "已选定": "決定済み",
           "已从剧本删除": "台本から削除", "没有译文": "訳文なし", "找不到，跳过": "見つからないためスキップ",
           "没导出": "書き出していません",
           "学习：把 Data 文件夹放进 Style-Bert-VITS2 的文件夹，在它的学习页面选模型 {m}，跳过切分和转写（esd.list 已经写好），风格按子文件夹分。": "学習：Data フォルダを Style-Bert-VITS2 のフォルダに置き、学習ページでモデル {m} を選んで、スライスと書き起こしは飛ばします（esd.list は作成済み）。スタイルはサブフォルダごとに分けます。",
           "装进 AivisSpeech / VOICEVOX：学好的模型先转成 ONNX，再用 AIVM Generator 做成 .aivmx。AivisSpeech Engine 只说日语。": "AivisSpeech / VOICEVOX へ：学習したモデルを ONNX に変換し、AIVM Generator で .aivmx にします。AivisSpeech Engine は日本語のみ対応です。"},
}
PRESET_TEXT = {   # 预设的名字和说明（界面那边由 i18n.js 翻，zip 说明在这里翻）
    "en": {
           "Ogg Vorbis / 48 kHz / 单声道，直接放进 game 文件夹：第一种语言在 voice/，其他语言在 tl/<语言>/voice/。附带的 shengfang_voice.rpy 打开自动配音，renpy_add_ids.py 给剧本里的台词加上对应的 id。": "Ogg Vorbis / 48 kHz / mono, laid out for the game folder: the first language in voice/, the others in tl/<language>/voice/. shengfang_voice.rpy turns on automatic voice and renpy_add_ids.py adds the matching ids to your script.",
"原样": "As is",
           "Style-Bert-VITS2 学习数据": "Style-Bert-VITS2 training data",
           "44.1 kHz / 16-bit / 单声道。分组名就是风格名（每个分组一个文件夹，名字用英文字母），没有分组的放进 Plain；分组叫 Neutral 的也改名 Plain，因为 Neutral 是 Style-Bert-VITS2 自带的平均风格。把 Data 文件夹放进 Style-Bert-VITS2，模型名就是 Data 下面的文件夹名。": "44.1 kHz / 16-bit / mono. Each group becomes a style (one folder per group; name groups with ASCII letters); lines without a group go into Plain, and a group named Neutral is renamed Plain, because Neutral is Style-Bert-VITS2's own average style. Put the Data folder into Style-Bert-VITS2; the model name is the folder under Data.",
           "48 kHz / 16-bit PCM / 单声道。要做 3D 衰减就必须单声道，立体声素材 UE 不会空间化。":
               "48 kHz / 16-bit PCM / mono. 3D attenuation needs mono; UE won't spatialise stereo assets.",
           "48 kHz / 16-bit PCM / 单声道。": "48 kHz / 16-bit PCM / mono.",
           "48 kHz / 24-bit，声道保持原样。压缩交给 Wwise 自己做，所以源文件给足精度。":
               "48 kHz / 24-bit, channels unchanged. Wwise does its own compression, so the sources keep full precision.",
           "48 kHz / 24-bit，声道保持原样。": "48 kHz / 24-bit, channels unchanged.",
           "不改采样率、不改位深、不动响度，只按命名规则打包。": "Sample rate, bit depth and loudness untouched; files are only renamed and packed."},
    "ja": {
           "Ogg Vorbis / 48 kHz / 单声道，直接放进 game 文件夹：第一种语言在 voice/，其他语言在 tl/<语言>/voice/。附带的 shengfang_voice.rpy 打开自动配音，renpy_add_ids.py 给剧本里的台词加上对应的 id。": "Ogg Vorbis / 48 kHz / モノラル。game フォルダにそのまま置ける構成です：最初の言語は voice/、他の言語は tl/<言語>/voice/。shengfang_voice.rpy で自動ボイスを有効にし、renpy_add_ids.py で台本の台詞に対応する id を付けます。",
"原样": "そのまま",
           "Style-Bert-VITS2 学习数据": "Style-Bert-VITS2 学習データ",
           "44.1 kHz / 16-bit / 单声道。分组名就是风格名（每个分组一个文件夹，名字用英文字母），没有分组的放进 Plain；分组叫 Neutral 的也改名 Plain，因为 Neutral 是 Style-Bert-VITS2 自带的平均风格。把 Data 文件夹放进 Style-Bert-VITS2，模型名就是 Data 下面的文件夹名。": "44.1 kHz / 16-bit / モノラル。グループ名がそのままスタイル名になります（グループごとに 1 フォルダ、名前は英字で）。グループのない行は Plain に入ります。Neutral は Style-Bert-VITS2 が自分で作る平均スタイルなので、Neutral という名前のグループも Plain に改名します。Data フォルダを Style-Bert-VITS2 に置けば、Data の下のフォルダ名がモデル名です。",
           "48 kHz / 16-bit PCM / 单声道。要做 3D 衰减就必须单声道，立体声素材 UE 不会空间化。":
               "48 kHz / 16-bit PCM / モノラル。3D の距離減衰にはモノラルが必要で、ステレオ素材は UE で立体化されません。",
           "48 kHz / 16-bit PCM / 单声道。": "48 kHz / 16-bit PCM / モノラル。",
           "48 kHz / 24-bit，声道保持原样。压缩交给 Wwise 自己做，所以源文件给足精度。":
               "48 kHz / 24-bit、チャンネルはそのまま。圧縮は Wwise に任せるので、元ファイルは精度を落としません。",
           "48 kHz / 24-bit，声道保持原样。": "48 kHz / 24-bit、チャンネルはそのまま。",
           "不改采样率、不改位深、不动响度，只按命名规则打包。": "サンプリングレート・ビット深度・ラウドネスは変えず、命名ルールどおりにまとめるだけです。"},
}


RENPY_LANG = {"en": "english", "ja": "japanese", "zh": "schinese", "ko": "korean",
              "fr": "french", "es": "spanish", "it": "italian"}


def renpy_id(stem: str) -> str:
    """Ren'Py 的台词 id 只能是字母、数字、下划线，不能数字开头。"""
    s = re.sub(r"[^A-Za-z0-9_]", "_", stem)
    return s if re.match(r"[A-Za-z_]", s) else "v_" + s


def write_audio(audio, sr, sub, fmt="wav") -> bytes:
    tmp = io.BytesIO()
    if fmt == "ogg":
        sf.write(tmp, audio, sr, format="OGG", subtype="VORBIS")
    else:
        sf.write(tmp, audio, sr, subtype=sub, format="WAV")
    return tmp.getvalue()


def note_lang(lang: str) -> str:
    return lang if lang in NOTE_FILE else "zh"


def nt(lang: str, key: str, **kw) -> str:
    """说明文件的一句话。中文是原文；别的语言查表，查不到就用中文。"""
    s = (NOTE.get(lang) or {}).get(key) or (PRESET_TEXT.get(lang) or {}).get(key) or key
    return s.format(**kw) if kw else s


def nt_reason(lang: str, text: str) -> str:
    """跳过原因里的固定短语（状态名、「音频文件找不到了」……）换成对应语言。"""
    for k, v in sorted((NOTE.get(lang) or {}).items(), key=lambda kv: -len(kv[0])):
        if len(k) >= 2 and "{" not in k:
            text = text.replace(k, v)
    return text.replace("：", ": ").replace("「", "“").replace("」", "”") if lang == "en" else text


def out_path(name: str):
    """把 outputs 下的文件名解析成路径，顺便挡掉跑到目录外面的写法。"""
    p = (OUT / name).resolve()
    if p.parent != OUT.resolve() or p.suffix != ".wav" or not p.exists():
        return None
    return p


# 命名规则里允许出现的占位符，整段 {...} 必须正好是其中之一
_PLACEHOLDER = re.compile(r"\{([^}]*)\}")


def export_name(s: str, fallback: str = "voice") -> str:
    """导出用的文件名净化。

    注意不要再起名叫 safe_name：视频上传那边已经有一个同名函数，
    而且那个是白名单（只留字母数字点横杠和中文）。重名的话后定义的
    会把前面的覆盖掉，视频上传就会悄悄换成这个更宽松的黑名单版本。
    这里沿用白名单，口径和那边保持一致。
    """
    s = _BADNAME.sub("_", (s or "").strip())
    s = s.strip("._")
    return s[:60] or fallback


class PostRequest(BaseModel):
    file: str
    lufs: float | None = Field(-16.0, ge=-40.0, le=0.0)   # None 就是不动响度
    peak: float = Field(-1.0, ge=-12.0, le=0.0)
    fade_in: float = Field(0.0, ge=0.0, le=5000.0)        # 毫秒
    fade_out: float = Field(0.0, ge=0.0, le=5000.0)
    trim: bool = False
    shape: str = "equal_power"


@app.post("/api/loudness")
def measure_loudness(req: TextRequest):
    """量一下某个输出的响度和真峰值，给界面显示用。"""
    p = out_path(req.text)
    if not p:
        raise HTTPException(404, "文件不存在")
    audio, sr = sf.read(str(p), dtype="float64")
    return {"lufs": apx.loudness_lufs(audio, sr), "peak": apx.true_peak_db(audio, sr),
            "seconds": round(len(audio) / sr, 2), "rate": sr}


@app.post("/api/post")
@busy_route("正在做后处理")
def post_process(req: PostRequest):
    """对一个输出做响度归一 / 淡入淡出 / 掐静音，结果存成新文件。"""
    p = out_path(req.file)
    if not p:
        raise HTTPException(404, "文件不存在")
    audio, sr = sf.read(str(p), dtype="float64")
    steps = []

    if req.trim:
        audio, (a, b) = apx.trim_silence(audio, sr)
        if a or b:
            steps.append(f"掐掉首 {a:.0f}ms、尾 {b:.0f}ms 的静音")
    info = {}
    if req.lufs is not None:
        audio, info = apx.normalize(audio, sr, target_lufs=req.lufs, ceiling_db=req.peak)
        steps.append(f"响度 {info['响度前']:.1f} → {info['响度后']:.1f} LUFS"
                     + ("（被峰值上限挡住）" if info.get("削顶保护") else ""))
    if req.fade_in or req.fade_out:
        audio = apx.fade(audio, sr, req.fade_in, req.fade_out, req.shape)
        steps.append(f"淡入 {req.fade_in:.0f}ms / 淡出 {req.fade_out:.0f}ms")
    if not steps:
        raise HTTPException(400, "没有勾选任何处理")

    item_id = uuid.uuid4().hex[:8]
    filename = f"{time.strftime('%Y%m%d-%H%M%S')}-post-{item_id}.wav"
    sf.write(str(OUT / filename), audio, sr)
    item = {"id": item_id, "kind": "post", "file": filename,
            "text": "后处理：" + "；".join(steps), "from": req.file,
            "lang": "", "voice": "", "seed": None, "character": "",
            "duration": round(len(audio) / sr, 1), "took": 0.0,
            "created": time.strftime("%Y-%m-%d %H:%M")}
    add_history([item])
    item["说明"] = steps
    item["响度"] = info
    return item


class ExportEntry(BaseModel):
    file: str
    name: str = ""
    character: str = ""
    lang: str = ""


class ExportRequest(BaseModel):
    entries: list[ExportEntry] = Field(..., max_length=MAX_ZIP_ENTRIES)
    preset: str = "ue5"
    rate: int | None = None            # 不填就用 preset 的
    bits: int | None = None
    mono: bool | None = None
    lufs: float | None = Field(-16.0, ge=-40.0, le=0.0)   # -99 这种会导出一堆近乎静音的文件
    peak: float = Field(-1.0, ge=-12.0, le=0.0)
    fade_in: float = Field(0.0, ge=0.0, le=5000.0)
    fade_out: float = Field(10.0, ge=0.0, le=5000.0)   # 默认给 10ms，掐掉结尾的爆音
    trim: bool = True
    pattern: str = Field("{index}_{character}_{name}", max_length=200)
    start: int = Field(1, ge=0, le=99999)
    ui_lang: str = "zh"                # zip 里的说明文件用哪种语言写


def prepare_export(p, *, mono, trim, rate, lufs, peak, fade_in, fade_out, bits, info=None):
    """按引擎规格处理一个文件：混单声道、掐静音、重采样、响度、淡入淡出、位深。
    「导出」页和台词库导出共用，保证两边出来的东西一模一样。
    info 给了就记下开头掐掉了多少秒（trim_start），字幕时间要跟着往前挪。"""
    audio, sr = sf.read(str(p), dtype="float64")
    notes = []
    if info is not None:
        info["trim_start"] = 0.0

    if mono and audio.ndim == 2:
        audio = audio.mean(axis=1)
        notes.append("混成单声道")
    if trim:
        audio, (a, b) = apx.trim_silence(audio, sr)
        if a or b:
            notes.append(f"掐静音 {a:.0f}/{b:.0f}ms")
        if info is not None:
            info["trim_start"] = a / 1000.0
    if rate and rate != sr:
        audio = apx.resample(audio, sr, rate)
        notes.append(f"{sr}→{rate} Hz")
        sr = rate
    if lufs is not None:
        audio, info = apx.normalize(audio, sr, target_lufs=lufs, ceiling_db=peak)
        notes.append(f"{info['响度前']:.1f}→{info['响度后']:.1f} LUFS")
        if info.get("削顶保护"):
            notes.append("增益被峰值上限挡住")
    if fade_in or fade_out:
        audio = apx.fade(audio, sr, fade_in, fade_out)

    # 位深：0 = 保持源文件的位深（以前一律写成 16-bit，24/32-bit 的源会被降精度）
    if bits:
        sub = SUBTYPE.get(bits) or SUBTYPE[16]
    else:
        try:
            src = sf.info(str(p)).subtype
        except RuntimeError:
            src = ""
        sub = src if src in SUBTYPE.values() else SUBTYPE[16]
    # PCM 要先夹住，否则溢出会绕回去变成爆音
    if sub.startswith("PCM"):
        over = float(np.max(np.abs(audio))) if audio.size else 0.0
        if over > 1.0:
            audio = np.clip(audio, -1.0, 1.0)
            notes.append(f"超出满刻度 {20 * math.log10(over):.1f} dB，已夹住")

    return audio, sr, sub, notes


@app.get("/api/export/presets")
def export_presets():
    return EXPORT_PRESETS


@app.post("/api/export")
@busy_route("正在导出音频")
def export_for_engine(req: ExportRequest):
    """按游戏引擎的要求批量转换 + 统一响度 + 命名，打成一个 zip。"""
    if not req.entries:
        raise HTTPException(400, "没有要导出的音频")
    pre = EXPORT_PRESETS.get(req.preset)
    if not pre:
        raise HTTPException(400, f"不认识的预设：{req.preset}")

    rate = pre["rate"] if req.rate is None else req.rate
    bits = pre["bits"] if req.bits is None else req.bits
    mono = pre["mono"] if req.mono is None else req.mono
    lufs = req.lufs
    # 和预设不一样就是「手动改过」：说明文件和下载名都照实写，别还写着 UE5 48k/16-bit
    custom = any(v != pre.get(k) for k, v in (("rate", rate), ("bits", bits), ("mono", mono), ("lufs", lufs),
                                              ("trim", req.trim), ("fade_in", req.fade_in),
                                              ("fade_out", req.fade_out))) or (lufs is not None and req.peak != pre["peak"])

    buf = new_zip_file()
    used, report = set(), []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, e in enumerate(req.entries, req.start):
            p = out_path(e.file)
            if not p:
                report.append({"文件": e.file, "结果": "找不到，跳过"})
                continue
            audio, sr, sub, notes = prepare_export(p, mono=mono, trim=req.trim, rate=rate, lufs=lufs,
                                                   peak=req.peak, fade_in=req.fade_in,
                                                   fade_out=req.fade_out, bits=bits)

            fields = {"index": f"{n:03d}", "name": export_name(e.name or p.stem, p.stem),
                      "character": export_name(e.character, "") or "voice",
                      "lang": export_name(e.lang, "") or "xx"}
            # 只做占位符替换，不走 str.format：format 的格式说明符和属性访问
            # 都能被用户利用——{index:>200000000} 会让 Python 去分配两亿字符
            # 的串（实测 1.3 秒、几百 MB），而 MemoryError 还不在捕获范围里；
            # {index.__class__} 则会把对象内部信息写进文件名。
            unknown = [m.group(1) for m in _PLACEHOLDER.finditer(req.pattern)
                       if m.group(1) not in fields]
            if unknown:
                raise HTTPException(400, "命名规则里有认不出的占位符：%s。可用的是 "
                                         "{index} {name} {character} {lang}"
                                         % "、".join("{%s}" % u for u in unknown[:4]))
            arc = _PLACEHOLDER.sub(lambda m: fields[m.group(1)], req.pattern)
            if "{" in arc or "}" in arc:            # {index:>5}、{ } 这种：别悄悄变成怪文件名
                raise HTTPException(400, "命名规则里有认不出的占位符：%s。可用的是 "
                                         "{index} {name} {character} {lang}" % re.findall(r"\{[^{}]*\}?|\}", arc)[0])
            arc = export_name(arc, p.stem).strip("_-") or p.stem
            if slib.is_reserved(arc):               # CON、NUL：Windows 上打不开也删不掉
                arc = "_" + arc
            # 重名加固定的序号（-2、-3…），不用随机串：每次导出名字一样，重新导进引擎不会变成一批新资源
            ext = pre.get("format", "wav")
            stem, k = arc, 2
            while f"{arc}.{ext}".lower() in used:
                arc, k = f"{stem}-{k}", k + 1
            arc = f"{arc}.{ext}"
            used.add(arc.lower())

            z.writestr(arc, write_audio(audio, sr, sub, ext))
            report.append({"文件": e.file, "导出为": arc, "处理": notes})

        ul = note_lang(req.ui_lang)
        T = lambda k, **kw: nt(ul, k, **kw)                                  # noqa: E731
        sep = ": " if ul == "en" else "："
        readme = [T("声坊导出：") + T(pre["label"]) + (T("（参数手动改过，以下面为准）") if custom else ""), "",
                  T(pre["note"]), "",
                  T("采样率") + sep + (f"{rate} Hz" if rate else T("保持原样")),
                  T("位深") + sep + (f"{bits} bit" if bits else T("保持原样")),
                  T("声道") + sep + (T("单声道") if mono else T("保持原样")),
                  T("响度") + sep + (T("不处理") if lufs is None else f"{lufs} LUFS ({T('上限')} {req.peak} dBTP)"),
                  T("淡入/淡出") + sep + f"{req.fade_in:.0f} / {req.fade_out:.0f} ms",
                  T("首尾静音") + sep + (T("掐掉") if req.trim else T("保留")), "",
                  T("共 {n} 个文件。", n=len(used)), "",
                  T("响度按 ITU-R BS.1770-4 测量（K 加权 + 门限），真峰值按 4 倍过采样估计。"),
                  "", T("逐个文件做了什么："),
                  ]
        for x in report:
            if x.get("导出为"):
                readme.append("  %s  <-  %s%s" % (x["导出为"], x["文件"],
                              ("   [" + "，".join(x.get("处理") or []) + "]")
                              if x.get("处理") else ""))
            else:
                readme.append("  %s  —  %s" % (x["文件"], nt_reason(ul, x.get("结果", "没导出"))))
        z.writestr(NOTE_FILE[ul], "\n".join(readme))

    if not used:
        raise HTTPException(400, "这些音频都找不到了")
    name = f"shengfang-{req.preset}{'-custom' if custom else ''}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return zip_response(buf, {"Content-Disposition": f'attachment; filename="{name}"',
                              # HTTP 头只能装 latin-1，报告里有中文，所以先百分号编码；
                              # 前端用 decodeURIComponent 解回来
                              "X-Export-Report": report_header(report)})


def report_header(report) -> str:
    """HTTP 头只能装 latin-1，先百分号编码，前端 decodeURIComponent 解回来。
    太长就把列表换成条数（详情在 zip 的导出说明里）——不能截断，截在半个 %E5 上前端就解不开了。"""
    enc = lambda x: urllib.parse.quote(json.dumps(x, ensure_ascii=False), safe="")
    h = enc(report)
    if len(h) > 7000 and isinstance(report, dict):
        h = enc({k: len(v) if isinstance(v, list) else v for k, v in report.items()})
    while len(h) > 7000 and isinstance(report, list) and report:
        report = report[:len(report) // 2]      # 片段导出的逐个说明：只带前面一部分
        h = enc(report)
    return h if len(h) <= 7000 else enc({})


class RegenRequest(BaseModel):
    ids: list[str] = []
    character: str                      # 改完设置的角色 id


@app.post("/api/regen")
@busy_route("正在重做台词")
def regenerate(req: RegenRequest):
    """角色的声线改过之后，把它之前生成的那些行用新设置重做一遍。"""
    ch = find_character(req.character)
    if not ch:
        raise HTTPException(404, "没有这个角色")
    hist = load_history()
    picked = [h for h in hist
              if h.get("kind") == "tts" and h.get("text")
              and (h["id"] in req.ids if req.ids else h.get("character_id") == req.character)]
    if not picked:
        raise HTTPException(400, "没找到这个角色生成过的台词")

    done, failed = [], []
    for h in picked:
        try:
            done.append(generate_one(TTSRequest(
                text=h["text"], lang=h.get("lang") or ch.get("lang", "ja"),
                voice=ch.get("voice", ""), character=req.character)))
        except HTTPException as e:
            failed.append({"id": h["id"], "原因": str(e.detail)})
        except Exception as e:
            failed.append({"id": h["id"], "原因": f"{type(e).__name__}: {e}"})
    return {"角色": ch["name"], "重做": len(done), "失败": failed, "结果": done}


# ---------- 台词库（v0.2 起；v0.3 起可装多种语言） ----------
# 以台词为单位：每句有 ID、角色、各语言的文本、状态和历次版本。
# 纯逻辑在 script_lib.py，这里是读写、生成和导出。

import script_lib as slib
import subs  # noqa: E402
import voice_check  # noqa: E402

SCRIPTS = ROOT / "scripts"
SCRIPT_DRAFT = "_draft"
MAX_IMPORT_BYTES = 5 * 1024 * 1024
_script_lock = threading.Lock()
_job = {"file": None, "running": False, "total": 0, "done": 0, "failed": [], "current": "",
        "phase": "", "cancel": False, "started": None, "finished": None,
        "made": [], "checked": 0, "suspect": 0, "check_note": "", "held": ""}


def script_file(name: str) -> Path:
    """台词库名 -> 文件。草稿走固定路径；用户起的名字净化后撞上草稿就加后缀（同工程存档的教训）。"""
    if name == SCRIPT_DRAFT:
        return SCRIPTS / (SCRIPT_DRAFT + ".json")
    stem = _BADNAME.sub("_", (name or "").strip())[:60].strip("._")
    if not stem:
        raise HTTPException(400, "台词库名不能为空")
    if stem == SCRIPT_DRAFT.lstrip("._"):
        stem += "-mine"
    if slib.is_reserved(stem):
        stem = "_" + stem
    return SCRIPTS / (stem + ".json")


def load_script(name: str) -> dict:
    f = script_file(name)
    if not f.exists():
        raise HTTPException(404, "没有这个台词库")
    try:
        lib = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise HTTPException(500, f"{f.name} 坏了，读不出来")
    if not isinstance(lib, dict) or not isinstance(lib.get("lines"), list):
        raise HTTPException(500, f"{f.name} 的格式不对")
    slib.upgrade(lib)                       # v0.2 的单语言台词库：原地升级，指纹不变
    lib["file"] = f.stem
    return lib


def save_script(lib: dict) -> None:
    lib = dict(lib)
    f = script_file(lib.pop("file"))
    lib["saved"] = time.strftime("%Y-%m-%d %H:%M")
    write_json(f, lib)


# 其他语言用哪个引擎克隆身份音频（v0.3），按顺序取第一个装好了的。
# 2026-12-12 实测（tests/pc_crosslingual.py，4 个日语源声音 × 各引擎念日英中，说话人向量比较）：
#   日语 Irodori 0.86（认对 7/8）、Qwen3 0.83（8/8）；
#   英语 Chatterbox 0.84（8/8，最低 0.79）、Qwen3 0.82（7/8，有一句只有 0.56）；
#   中文 Qwen3 0.86（8/8，和别人差 0.17）、CosyVoice 0.87（8/8，但和别人只差 0.12，大家都更像）。
# 英语 2026-12-15 改成 Qwen3 优先：相似度两者差不多，但盲听（同 6 句，Qwen3 对 Chatterbox）12 组里
# Qwen3 赢 11 组，生成也快 3–4 倍；Chatterbox 的开发方 8 月起停止维护。
# 再用两个角色的三语 6 句剧本（tests/pc_multilang_flow.py）比中文：
#   Qwen3 和身份音频 0.77（最低 0.61，6 句认错 2 句）；CosyVoice 0.87（最低 0.74，6/6）。所以中文用 CosyVoice。
XLANG_CANDIDATES = {"ja": ["ja-irodori", "ja-qwen"], "en": ["en-qwen", "en-chatterbox"],
                    "zh": ["zh-cosyvoice", "zh-qwen"], "ko": ["ko-qwen"], "fr": ["fr-qwen"],
                    "es": ["es-qwen"], "it": ["it-qwen"]}


def xlang_default(lang: str) -> str:
    cands = [t for t in XLANG_CANDIDATES.get(lang, []) if t in ENGINE_LANGS]
    for t in cands:
        if worker_installed(ENGINE_LANGS[t][0]):
            return t
    return cands[0] if cands else ""


def identity_of(lib: dict, speaker: str) -> str:
    """角色的身份音频（克隆音色 id）。原文本来就用克隆音色的，那段参考音频就是身份。"""
    entry = (lib.get("cast") or {}).get(speaker) or {}
    if entry.get("identity") and find_clone("ref:" + entry["identity"]):
        return entry["identity"]
    s = speaker_settings(lib, speaker)
    if s and s.get("voice", "").startswith("ref:") and find_clone(s["voice"]):
        return s["voice"][4:]
    return ""


def identity_stale(lib: dict, speaker: str) -> bool:
    """身份音频是按原文当时的声音做的：原文换了声音，身份音频就过期了，各语言不再是同一个人。
    v0.3.0 之前做的身份音频没有记指纹，当作没过期。"""
    entry = (lib.get("cast") or {}).get(speaker) or {}
    if not entry.get("identity") or not entry.get("identity_fp"):
        return False
    return entry["identity_fp"] != voice_fp(speaker_settings(lib, speaker))


def xlang_engine(lib: dict, speaker: str, lang: str) -> str:
    """这个角色在某种（非原文）语言里用哪个引擎：角色自己选的，否则默认值。"""
    entry = (lib.get("cast") or {}).get(speaker) or {}
    tag = ((entry.get("langs") or {}).get(lang) or {}).get("lang") or xlang_default(lang)
    if tag in ENGINE_LANGS and not worker_installed(ENGINE_LANGS[tag][0]):
        tag = xlang_default(lang)            # 选过的引擎卸掉了（比如 Chatterbox）：换成装着的默认引擎
    return tag if tag in ENGINE_LANGS and slib.lang_code(tag) == lang else ""


def speaker_settings(lib: dict, speaker: str, lang: str | None = None):
    """这个角色名在某种语言里实际用什么设置生成。没分配音色（或其他语言还没有身份音频）就返回 None。

    原文：角色原来的设置。其他语言：用那种语言的引擎克隆身份音频，种子沿用角色的。"""
    if lang and lang != slib.primary(lib):
        base = speaker_settings(lib, speaker)
        ident = identity_of(lib, speaker)
        tag = xlang_engine(lib, speaker, lang)
        if not base or not ident or not tag or identity_stale(lib, speaker):
            return None
        return {"lang": tag, "voice": "ref:" + ident, "instruct": "", "speed": base.get("speed", 1.0),
                "cfg_speaker": 5.0, "cfg_caption": 3.0, "pitch": 0.0, "seed": base.get("seed") or 1}
    entry = (lib.get("cast") or {}).get(speaker) or {}
    if entry.get("character"):
        ch = find_character(entry["character"])
        if not ch:
            return None
        s = {k: ch.get(k) for k in ("lang", "voice", "instruct", "speed", "cfg_speaker", "cfg_caption",
                                    "pitch", "seed")}
    elif entry.get("voice"):
        s = {"lang": entry.get("lang") or lib.get("lang"), "voice": entry["voice"], "instruct": "",
             "speed": 1.0, "cfg_speaker": 5.0, "cfg_caption": 3.0, "pitch": 0.0, "seed": entry.get("seed")}
    else:
        return None
    s = {k: v for k, v in s.items() if v is not None}
    s.setdefault("seed", entry.get("seed") or 1)
    return s


def voice_fp(settings) -> str | None:
    """声线指纹：设置 + 克隆参考音频的文件。参考音频换了，声音就变了。"""
    if settings is None:
        return None
    clone = find_clone(settings.get("voice", ""))
    refs = []
    if clone:
        for f in clone_files(clone):
            try:
                refs.append([f, (REFS / f).stat().st_size])
            except OSError:
                refs.append([f, None])
    return slib.fp([settings, refs])


def voice_drifts(settings) -> bool:
    """换种子会不会换成另一个人。

    2026-12-11 在真实引擎上测过（同一句台词换 3 个种子，用说话人向量比较）：
    Qwen3 用文字描述设计的声音会换人（相似度 0.74–0.77，比克隆音色的最低值 0.84 还低）；
    Irodori 的预置描述、克隆、Qwen3 内置说话人、Chatterbox、CosyVoice 都不会（0.84–0.95）。
    同一个种子念不同的台词时，所有声音都还是同一个人——所以台词库每句用角色自己的种子没问题，
    只有「多出几版」（换种子）对 Qwen3 描述音色会出事。
    """
    if not settings:
        return False
    engine = ENGINE_LANGS.get(settings.get("lang", ""), (None,))[0]
    return engine == "qwen" and settings.get("voice", "").split(":")[0] == "design"


def with_cached_reads(fn):
    @functools.wraps(fn)
    def inner(*a, **kw):
        with cached_reads():
            return fn(*a, **kw)
    return inner


@with_cached_reads
def annotate(lib: dict) -> dict:
    """给前端：每句按语言算好状态，外加各语言各状态的句数。

    顶层的 text / takes / pick / status / counts 是原文语言的（和 v0.2 的形状一样），
    每句的 langs[语言] 里是各语言的 text、takes、pick、status。"""
    langs = lib.get("languages") or [slib.primary(lib)]
    p = langs[0]
    cast_names = list(lib.get("cast") or {})
    fps = {(sp, L): voice_fp(speaker_settings(lib, sp, L)) for sp in cast_names for L in langs}
    for sp in cast_names:                     # 身份音频过期：各语言已有的版本都算需重做
        if identity_stale(lib, sp):
            fps.update({(sp, L): "identity-stale" for L in langs[1:]})
    counts = {L: {k: 0 for k in slib.STATUS_LABEL} for L in langs}
    suspects = {L: 0 for L in langs}
    out = dict(lib)
    lines = []
    for ln in lib["lines"]:
        per = {}
        for L in langs:
            st = slib.line_status(lib, ln, L, fps.get((ln.get("speaker"), L)))
            counts[L][st] += 1
            v = slib.view(lib, ln, L)
            sus = [take_suspect(t, v["text"]) for t in v["takes"]]
            pk = v["pick"]
            # 「可能念错」：选中的那版被标了；还没选的话，所有版本都被标了
            suspect = (bool(sus) and st not in ("removed", "stale", "notext")   # 要重做 / 已删的不算
                       and (sus[pk] if pk is not None and pk < len(sus) else all(sus)))
            suspects[L] += suspect
            per[L] = {"text": v["text"], "takes": v["takes"], "pick": v["pick"], "status": st,
                      "assigned": fps.get((ln.get("speaker"), L)) not in (None, "identity-stale"),
                      "suspect": suspect, "suspect_takes": sus,
                      # 听写结果是不是按现在的台词做的：改过台词以后，旧的「一致」不再算数
                      "checked_takes": [(t.get("check") or {}).get("text") == check_text(v["text"]) for t in v["takes"]]}
        lines.append({**slib.view(lib, ln, p), "texts": ln.get("texts") or {}, "langs": per,
                      "perf": slib.norm_perf(ln.get("perf")),
                      "status": per[p]["status"], "assigned": per[p]["assigned"],
                      "suspect": per[p]["suspect"]})
    out["lines"] = lines
    out["suspects"] = suspects
    out["counts"] = counts[p]
    out["counts_by_lang"] = counts
    cast = {}
    for sp, e in (lib.get("cast") or {}).items():
        s = speaker_settings(lib, sp)
        cast[sp] = {**e, "assigned": s is not None, "drifts": voice_drifts(s),
                    "identity": identity_of(lib, sp), "identity_stale": identity_stale(lib, sp),
                    "engines": {L: xlang_engine(lib, sp, L) for L in langs[1:]},
                    "perf": {L: perf_support(speaker_settings(lib, sp, L)) for L in langs}}
    out["cast"] = cast
    return out


@app.get("/api/scripts")
@with_cached_reads
def list_scripts():
    SCRIPTS.mkdir(exist_ok=True)
    out = []
    for f in sorted(SCRIPTS.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            lib = annotate({**json.loads(f.read_text(encoding="utf-8")), "file": f.stem})
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.append({"file": f.stem, "name": lib.get("name") or f.stem, "draft": f.stem == SCRIPT_DRAFT,
                    "lines": len(lib["lines"]), "counts": lib["counts"], "saved": lib.get("saved")})
    return out


# ---------- 连接到 Claude（MCP 连接器）----------
# 把 shengfang_mcp.py 写进 Claude 桌面版的 claude_desktop_config.json（mcpServers.shengfang），
# Claude 就能通过它调用声坊的接口。只改自己那一项，别的连接器原样保留，改之前留一份备份。

def claude_config_paths() -> list[Path]:
    """Claude 桌面版可能读的设置文件，按可能性排。

    Windows 商店版（MSIX）把 AppData\\Roaming 重定向到自己的包目录
    （%LOCALAPPDATA%\\Packages\\Claude_*\\LocalCache\\Roaming\\Claude），普通安装版用 %APPDATA%\\Claude。
    两种都可能有，所以两边都找；APPDATA 没设置时按用户目录推出来。"""
    override = os.environ.get("SHENGFANG_CLAUDE_CONFIG")
    if override:
        return [Path(override)]
    name = "claude_desktop_config.json"
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Application Support" / "Claude" / name]
    if os.name != "nt":
        return []
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    out = sorted((local / "Packages").glob("Claude_*/LocalCache/Roaming/Claude"), key=lambda d: d.as_posix())
    return [d / name for d in out] + [roaming / "Claude" / name]


def claude_config_path() -> Path | None:
    found = [p for p in claude_config_paths() if p.parent.is_dir()]
    return found[0] if found else None


def mcp_python() -> str:
    """用声坊自己的 Python 跑连接器（只用标准库）；pythonw 没有控制台输入输出，换成同目录的 python。
    打包成 Shengfang.exe 时 sys.executable 是 exe 本身，那就找声坊自带环境里的 python。"""
    exe = Path(sys.executable)
    if exe.suffix.lower() == ".exe" and not exe.name.lower().startswith("python"):
        for cand in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv-align" / "Scripts" / "python.exe"):
            if cand.exists():
                return str(cand)
        found = shutil.which("python") or shutil.which("py")
        if found:
            return found
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        exe = exe.parent / "python.exe"
    return str(exe)


def _read_cfg(p: Path):
    if not p.is_file():
        return {}, ""
    raw = p.read_text(encoding="utf-8")
    try:
        cfg = json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise HTTPException(400, f"{p} 不是有效的 JSON，没敢改它。修好或删掉它再试。")
    if not isinstance(cfg, dict):
        raise HTTPException(400, f"{p} 的格式不对，没敢改它")
    return cfg, raw


def claude_state() -> dict:
    dirs = [p for p in claude_config_paths() if p.parent.is_dir()]
    connected = []
    for p in dirs:
        try:
            if ((json.loads(p.read_text(encoding="utf-8")).get("mcpServers") or {}).get("shengfang")):
                connected.append(str(p))
        except (OSError, ValueError, AttributeError):
            pass
    return {"found": bool(dirs), "connected": bool(connected),
            "config": "；".join(connected or [str(p) for p in dirs]),
            "checked": [str(p.parent) for p in claude_config_paths()]}


@app.get("/api/claude")
def claude_get():
    return claude_state()


@app.post("/api/claude/connect")
def claude_connect():
    """写进每一份找得到的 Claude 设置（商店版和普通版可能同时在）：只改 shengfang 这一项，先留 .bak。"""
    dirs = [p for p in claude_config_paths() if p.parent.is_dir()]
    if not dirs:
        raise HTTPException(400, "没找到 Claude 桌面版的设置文件夹（查了："
                            + "、".join(str(p.parent) for p in claude_config_paths()) + "）。先打开一次 Claude 桌面版再来连接")
    loaded = [(p, *_read_cfg(p)) for p in dirs]          # 先全读一遍：有一份是坏的就一份都不改
    entry = {"command": mcp_python(), "args": [str(ROOT / "shengfang_mcp.py")]}
    for p, cfg, raw in loaded:
        if raw:
            p.with_name(p.name + ".bak").write_text(raw, encoding="utf-8")
        servers = cfg.get("mcpServers") if isinstance(cfg.get("mcpServers"), dict) else {}
        servers["shengfang"] = entry
        cfg["mcpServers"] = servers
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
    return claude_state()


# ---------- 训练声音模型（Style-Bert-VITS2 -> AivisSpeech 的 .aivmx）----------
# 台词库导出成学习数据，放进 sbv2/Data/<模型名>，再用 sbv2 自己的 Python 在后台跑 sbv2_runner.py。
# 进度写在 outputs/train_status.json，日志在 outputs/train.log。训练时显卡给它独占：引擎先全停。
TRAIN_STATUS = OUT / "train_status.json"
TRAIN_LOG = OUT / "train.log"
_train: dict = {"proc": None, "log": None}


def training_running() -> bool:
    p = _train.get("proc")
    return p is not None and p.poll() is None


def sbv2_installed() -> bool:
    # setup_sbv2.bat 最后一步才写这个标记：装到一半失败的环境不算装好
    return bool(venv_python(SBV2_DIR / ".venv")) and (SBV2_DIR / ".shengfang-setup-ok").is_file()


def train_state() -> dict:
    try:
        job = json.loads(TRAIN_STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        job = {}
    tail = ""
    try:
        tail = "\n".join(TRAIN_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-30:])
    except OSError:
        pass
    running = training_running()
    if job and not running and not job.get("done"):     # 进程没了却没写完：被关掉或崩了
        job["error"] = job.get("error") or "训练进程意外退出了，详情见日志"
    return {"installed": sbv2_installed(), "install": install_state("sbv2"), "running": running,
            "job": job, "log": tail}


class TrainRequest(BaseModel):
    library: str = Field(..., max_length=200)
    epochs: int = Field(100, ge=1, le=1000)
    batch: int = Field(2, ge=1, le=16)


@app.get("/api/train")
def train_get():
    """训练声音模型：环境装没装、正在训练到哪一步、最后的结果在哪。"""
    return train_state()


@app.post("/api/train/install")
def train_install():
    """装 Style-Bert-VITS2（只支持 NVIDIA 显卡），在后台跑 setup_sbv2.bat。"""
    if not sbv2_installed():
        install_start("sbv2", "setup_sbv2")
    return train_state()


@app.post("/api/train")
async def train_start(req: TrainRequest):
    """把台词库导出成学习数据，然后开始训练。只学原文语言（AivisSpeech 只说日语）。"""
    from starlette.concurrency import run_in_threadpool

    if training_running():
        raise HTTPException(409, "已经在训练了")
    if not sbv2_installed():
        raise HTTPException(400, "还没装训练环境：先点「安装训练环境」（需要 NVIDIA 显卡）")
    if _job["running"] or busy_what():
        raise HTTPException(409, "台词库正在生成或导出，等它跑完再训练")
    lib = load_script(req.library)
    native = lib.get("languages", [slib.primary(lib)])[0]
    resp = await run_in_threadpool(export_script, req.library,
                                   ScriptExportRequest(preset="sbv2", langs=[native]))
    data = b"".join([c async for c in resp.body_iterator])
    model = re.sub(r"[^A-Za-z0-9_-]+", "_", lib.get("file") or "").strip("_") or "shengfang_voice"
    dest = SBV2_DIR / "Data" / model
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = [n for n in z.namelist() if n.startswith(f"Data/{model}/")]
        wavs = sum(n.endswith(".wav") for n in files)
        if wavs < 20:
            raise HTTPException(400, f"能用来学习的句子只有 {wavs} 句，至少要 20 句（最好 150 句以上）。"
                                     "先把台词库生成完、选定版本，再查一遍声线。")
        if dest.exists():                      # 上次的预处理结果和这次的数据混在一起会出错
            shutil.rmtree(dest)
        for n in files:
            target = SBV2_DIR / n
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(n))
    for name in list(WORKERS):                 # 显卡让给训练
        worker_stop(name)
    OUT.mkdir(exist_ok=True)
    TRAIN_STATUS.unlink(missing_ok=True)
    if _train.get("log"):
        _train["log"].close()
    log = open(TRAIN_LOG, "w", encoding="utf-8", errors="replace")
    cmd = [str(venv_python(SBV2_DIR / ".venv")), str(ROOT / "sbv2_runner.py"), "--model", model,
           "--epochs", str(req.epochs), "--batch", str(req.batch),
           "--status", str(TRAIN_STATUS), "--out", str(OUT / "voice_models")]
    _train["proc"] = subprocess.Popen(cmd, cwd=str(SBV2_DIR), stdin=subprocess.DEVNULL, stdout=log,
                                      stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                                      env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                                               PYTHONUNBUFFERED="1"))
    _train["log"] = log
    return {**train_state(), "model": model, "lines": wavs}


@app.post("/api/train/cancel")
def train_cancel():
    p = _train.get("proc")
    if p is not None and p.poll() is None:
        if os.name == "nt":                    # 训练是子进程的子进程：整棵树一起停
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
        else:
            p.terminate()
    return train_state()


# ---------- 声线一致性 ----------
_vfeat: dict = {}           # (文件名, 修改时间) -> 特征；同一版本不用每次重算


def take_features(fname: str):
    p = out_path(fname)
    if not p:
        return None
    key = (fname, p.stat().st_mtime_ns)
    if key not in _vfeat:
        audio, sr = sf.read(str(p), dtype="float32")
        _vfeat[key] = voice_check.features(audio, sr)
    return _vfeat[key]


def consistency(lib: dict, lang: str) -> dict:
    """选定的版本里，哪些句子的音高、音色和同一风格（分组）的其他句子对不上。"""
    items = []
    for ln in annotate(lib)["lines"]:
        v = (ln.get("langs") or {}).get(lang)
        if not v or v["status"] != "picked" or v["pick"] is None:
            continue
        f = take_features(v["takes"][v["pick"]]["file"])
        if f:
            items.append({"id": ln["id"], "group": ln.get("group") or "", **f})
    return {"lang": lang, "checked": len(items), "outliers": voice_check.outliers(items)}


@app.get("/api/script/{name}/consistency")
def script_consistency(name: str, lang: str = ""):
    """声线一致性检查：返回跑偏的句子（音高差几个半音、音色离同组多远）。重新生成它们再查一遍。"""
    lib = load_script(name)
    return consistency(lib, slib.lang_code(lang) or slib.primary(lib))


@app.get("/api/script/{name}")
def get_script(name: str):
    return annotate(load_script(name))


class ScriptMeta(BaseModel):
    file: str | None = None          # 已有的台词库；不填就新建
    name: str = Field("", max_length=80)
    lang: str | None = None
    takes: int | None = Field(None, ge=1, le=5)
    cast: dict | None = None         # {剧本角色名: {"character"?, "voice"?, "lang"?, "code"?, "langs"?}}
    save_as: str | None = None       # 草稿另存为
    add_languages: list[str] = []    # 加几种语言（v0.3），如 ["en", "zh"]


@app.post("/api/script")
def put_script(req: ScriptMeta):
    with _script_lock:
        if req.file:
            lib = load_script(req.file)
        else:
            if not req.name.strip():
                raise HTTPException(400, "台词库得有名字")
            lib = slib.new_library(req.name.strip(), req.lang or "ja-irodori")
            lib["file"] = script_file(req.name).stem
            if script_file(lib["file"]).exists():
                raise HTTPException(409, "已经有同名的台词库了")
        if req.name.strip():
            lib["name"] = req.name.strip()
        if req.lang:
            lib["lang"] = req.lang
            if not lib["lines"]:             # 还没有台词时可以换原文语言
                lib["languages"] = [slib.lang_code(req.lang) or "ja"] + \
                    [x for x in lib.get("languages", [])[1:] if x != slib.lang_code(req.lang)]
        for code in req.add_languages[:12]:
            try:
                slib.add_language(lib, code)
            except slib.ScriptError as ex:
                raise HTTPException(400, str(ex))
        if req.takes:
            lib["takes"] = req.takes
        for sp, v in (req.cast or {}).items():
            if sp not in lib.get("cast", {}) or not isinstance(v, dict):
                continue
            e = lib["cast"][sp]
            if "code" in v and v["code"] != e.get("code"):
                try:
                    slib.set_code(lib, sp, v["code"])
                except slib.ScriptError as ex:
                    raise HTTPException(400, str(ex))
            for k in ("character", "voice", "lang"):
                if k in v:
                    e[k] = str(v[k] or "")[:80]
            if "identity" in v:                  # 直接拿一个已有的克隆音色当身份音频
                ident = str(v["identity"] or "")[:40]
                if ident and not find_clone("ref:" + ident):
                    raise HTTPException(400, "没有这个克隆音色")
                e["identity"] = ident
                e["identity_fp"] = None          # 用户自己指定的：不跟原文声音比
            for L, tag in (v.get("langs") or {}).items() if isinstance(v.get("langs"), dict) else []:
                tag = str(tag or "")
                if tag and (tag not in ENGINE_LANGS or slib.lang_code(tag) != L):
                    raise HTTPException(400, f"{tag} 不能用来说 {L}")
                e.setdefault("langs", {})[L] = {"lang": tag} if tag else {}
            if e.get("character") and not find_character(e["character"]):
                raise HTTPException(400, "没有这个角色")
        if req.save_as:
            new = script_file(req.save_as)
            if new.exists():
                raise HTTPException(409, "已经有同名的台词库了")
            lib["file"], lib["name"] = new.stem, req.save_as.strip()
        save_script(lib)
    return annotate(load_script(lib["file"]))


@app.delete("/api/script/{name}")
def delete_script(name: str):
    if _job["running"] and _job["file"] == script_file(name).stem:
        raise HTTPException(409, "这个台词库正在生成，先停止")
    f = script_file(name)
    if f.exists():
        f.unlink()
    return {"ok": True}


def _has_takes(lib: dict) -> bool:
    return any(any((ln.get("takes") or {}).values()) for ln in lib["lines"])


@app.post("/api/script/{name}/import")
async def import_script(name: str, request: Request):
    """请求体就是文件内容（或粘贴的文本）；文件名放在 X-Filename 头里。
    台词库不存在就新建；name 为 _draft 时清空草稿重来（粘贴即生成的用法）。"""
    data = await request.body()
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(413, f"文件太大，最多 {MAX_IMPORT_BYTES // 1024 // 1024} MB")
    filename = urllib.parse.unquote(request.headers.get("x-filename", ""))[:200]
    lang = request.headers.get("x-lang") or ""                  # 新建台词库时原文用的引擎，如 ja-irodori
    text_lang = slib.lang_code(request.headers.get("x-text-lang"))   # 这份文件是哪种语言（没写就是原文）
    try:
        fmt, rows = slib.parse_any(data, filename)
    except slib.ScriptError as e:
        raise HTTPException(400, str(e))
    with _script_lock:
        f = script_file(name)
        cur = None
        if f.exists():
            try:
                cur = load_script(name)
            except HTTPException:
                if name != SCRIPT_DRAFT:        # 草稿坏了就重来；正式台词库坏了要报出来
                    raise
        # 草稿里已经生成过版本：按剧本合并（只重做改过的句子），不能整份换掉把版本都丢了
        if cur is not None and (name != SCRIPT_DRAFT or _has_takes(cur)):
            lib = cur
        else:
            old_cast = {}
            if cur is not None:                 # 草稿重来时保留角色对应，省得每次重选音色
                old_cast = cur.get("cast") or {}
            lib = slib.new_library("草稿" if name == SCRIPT_DRAFT else name, lang or "ja-irodori")
            if text_lang:
                lib["languages"] = [text_lang]
            lib["file"] = f.stem
            lib["cast"] = old_cast
        if lang and not lib["lines"]:
            lib["lang"] = lang
        try:
            rep = slib.merge(lib, rows, fmt, filename, text_lang=text_lang)
        except slib.ScriptError as e:
            raise HTTPException(400, str(e))
        save_script(lib)
    return {"格式": fmt, "报告": rep, "script": annotate(load_script(lib["file"]))}


class LineEdit(BaseModel):
    id: str
    text: str | None = Field(None, max_length=slib.MAX_TEXT)
    direction: str | None = Field(None, max_length=500)
    speaker: str | None = Field(None, max_length=40)
    keep: bool | None = None
    delete: bool = False
    insert_after: str | None = None   # 新建一句：插在这个 ID 后面（id 填 "" 由声坊分配）
    lang: str | None = None           # 改哪种语言的文本；不填就是原文
    perf: dict | None = None          # 表演（v0.3）：{"emotion", "intensity", "speed"}；{} = 清掉


@app.post("/api/script/{name}/line")
def edit_line(name: str, req: LineEdit):
    with _script_lock:
        lib = load_script(name)
        lines = lib["lines"]
        if req.insert_after is not None:
            speaker = (req.speaker or "").strip()
            text = (req.text or "").strip()
            if not text:
                raise HTTPException(400, "台词不能为空")
            ln = {"id": slib.next_id(lib, speaker), "speaker": speaker,
                  "texts": {slib.primary(lib): text},
                  "direction": (req.direction or "").strip(), "group": "",
                  "takes": {}, "pick": {}, "keep": False, "removed": False}
            pos = next((i + 1 for i, x in enumerate(lines) if x["id"] == req.insert_after), len(lines))
            lines.insert(pos, ln)
        else:
            ln = next((x for x in lines if x["id"] == req.id), None)
            if not ln:
                raise HTTPException(404, "没有这句台词")
            if req.delete:
                lines.remove(ln)
            else:
                if req.text is not None:
                    L = slib.lang_code(req.lang) or slib.primary(lib)
                    if L not in lib["languages"]:
                        raise HTTPException(400, f"这个台词库没有 {L}")
                    if req.text.strip():
                        ln.setdefault("texts", {})[L] = req.text.strip()
                    elif L == slib.primary(lib):
                        raise HTTPException(400, "台词不能为空")
                    else:
                        ln.get("texts", {}).pop(L, None)   # 清空译文 = 回到「没有译文」
                if req.direction is not None:
                    ln["direction"] = req.direction.strip()
                if req.speaker is not None:
                    ln["speaker"] = req.speaker.strip()
                    slib.ensure_cast(lib, ln["speaker"])
                if req.keep is not None:
                    ln["keep"] = req.keep
                if req.perf is not None:
                    slib._set_perf(ln, req.perf)
        save_script(lib)
    return annotate(load_script(name))


class PickRequest(BaseModel):
    id: str
    take: int | None = None          # None = 取消选定
    prune: bool = False              # 清掉没选中的版本
    lang: str | None = None          # 哪种语言；不填就是原文


@app.post("/api/script/{name}/pick")
def pick_take(name: str, req: PickRequest):
    with _script_lock:
        lib = load_script(name)
        ln = next((x for x in lib["lines"] if x["id"] == req.id), None)
        if not ln:
            raise HTTPException(404, "没有这句台词")
        L = slib.lang_code(req.lang) or slib.primary(lib)
        takes = ln["takes"].get(L) or []
        if req.take is not None and not 0 <= req.take < len(takes):
            raise HTTPException(400, "没有这个版本")
        ln["pick"][L] = req.take
        if req.prune and req.take is not None:
            for t in takes[:req.take] + takes[req.take + 1:]:
                gone = out_path(t.get("file", ""))      # 不然这些 wav 永远留在 outputs 里
                if gone:
                    gone.unlink(missing_ok=True)
            ln["takes"][L] = [takes[req.take]]
            ln["pick"][L] = 0
        save_script(lib)
    return annotate(load_script(name))


class GenerateRequest(BaseModel):
    ids: list[str] = []              # 不填 = 所有「待生成」和「需重做」的
    more: int = Field(0, ge=0, le=5)  # >0：给 ids 里的句子再加几个版本
    langs: list[str] = []            # 生成哪几种语言；不填 = 全部


@app.post("/api/script/{name}/generate")
def generate_script(name: str, req: GenerateRequest):
    lib = annotate(load_script(name))
    if req.more and not req.ids:
        raise HTTPException(400, "要加版本就得指定句子")
    langs = [x for x in (slib.lang_code(c) for c in req.langs) if x in lib["languages"]] or lib["languages"]
    p = lib["languages"][0]
    want = set(req.ids)
    targets = []                                     # (台词, 语言)
    for ln in lib["lines"]:
        for L in langs:
            st = ln["langs"][L]["status"]
            if st in ("removed", "notext"):
                continue
            if (ln["id"] in want) if req.ids else st in ("todo", "stale"):
                targets.append((ln, L))
    if not targets:
        raise HTTPException(400, "没有需要生成的句子")
    missing = sorted({ln["speaker"] or "（没写角色名）" for ln, L in targets
                      if L == p and not ln["langs"][L]["assigned"]})
    if missing:
        raise HTTPException(400, "这些角色还没选声音：" + "、".join(missing))
    no_id = sorted({(ln["speaker"] or "（没写角色名）") for ln, L in targets
                    if L != p and not ln["langs"][L]["assigned"]})
    held = ""
    if no_id:
        blocked = lambda ln, L: L != p and not ln["langs"][L]["assigned"]
        if all(blocked(ln, L) for ln, L in targets):
            raise HTTPException(400, "这些角色还没有身份音频（或原文换了声音、身份音频过期了），不能生成原文以外的语言："
                                     + "、".join(no_id) + "。先在角色那里点「生成身份音频」。")
        # 各语言一起生成时：能做的先做（至少原文），缺身份音频的那几句留着，别整批都拒掉
        targets = [t for t in targets if not blocked(*t)]
        held = "、".join(no_id) + " 还没有身份音频，原文以外的语言这次先跳过了"
    if req.more:
        drift = sorted({ln["speaker"] or "（没写角色名）" for ln, L in targets
                        if L == p and lib["cast"].get(ln["speaker"], {}).get("drifts")})
        if drift:
            raise HTTPException(400, "「%s」的声音是 Qwen3 按文字描述设计的，多出的版本会变成另一个人。"
                                     "先点角色旁边的「定声」，再出多个版本。" % "、".join(drift))
    targets.sort(key=lambda t: (langs.index(t[1])))   # 按语言分批，少切换引擎
    with _script_lock:
        if _job["running"]:
            raise HTTPException(409, "已经有台词库在生成了")
        _job.update(file=lib["file"], running=True, total=len(targets), done=0, failed=[], current="",
                    phase="准备中", cancel=False, started=time.strftime("%H:%M:%S"), finished=None,
                    made=[], checked=0, suspect=0, check_note="", held=held)
    plan = [(ln["id"], L, req.more) for ln, L in targets]
    threading.Thread(target=_run_script_job, args=(lib["file"], plan), daemon=True).start()
    return dict(_job)


class CheckRequest(BaseModel):
    langs: list[str] = []            # 不填 = 全部
    redo: bool = False               # 已经听写过的也重来


@app.post("/api/script/{name}/check")
def check_script(name: str, req: CheckRequest):
    """给已有的版本补做听写校对（比如装组件之前生成的）。"""
    lib = load_script(name)
    if not worker_installed("align"):
        raise HTTPException(400, "要先在「引擎」页装「对齐与校对」组件")
    langs = [x for x in (slib.lang_code(c) for c in req.langs) if x in lib["languages"]] or lib["languages"]
    items = []
    for ln in lib["lines"]:
        if ln.get("removed"):
            continue
        for L in langs:
            text = check_text((ln.get("texts") or {}).get(L, ""))
            for t in (ln.get("takes") or {}).get(L, []):
                if text and (req.redo or (t.get("check") or {}).get("text") != text):
                    items.append((ln["id"], L, t["file"]))
    if not items:
        anything = any((ln.get("takes") or {}).get(L) for ln in lib["lines"] if not ln.get("removed") for L in langs)
        raise HTTPException(400, "没有要听写的版本：都校对过了" if anything else "还没有生成好的版本，先生成再校对")
    with _script_lock:
        if _job["running"]:
            raise HTTPException(409, "已经有台词库在生成了")
        _job.update(file=lib["file"], running=True, total=len(items), done=0, failed=[], current="",
                    phase="准备中", cancel=False, started=time.strftime("%H:%M:%S"), finished=None,
                    made=[], checked=0, suspect=0, check_note="", held="")

    def run():
        try:
            with busy("听写校对中"):
                _check_takes(lib["file"], items, count_done=True)
        except Exception as e:
            _job["failed"].append({"id": "", "lang": "", "原因": f"{type(e).__name__}: {e}"})
        finally:
            _job.update(running=False, current="", phase="已停止" if _job["cancel"] else "完成",
                        finished=time.strftime("%H:%M:%S"))
    threading.Thread(target=run, daemon=True).start()
    return dict(_job)


@app.get("/api/script/{name}/job")
def script_job(name: str):
    if _job["file"] == script_file(name).stem:
        return dict(_job)
    # 别的台词库在生成：一次只能跑一个，告诉前端是哪个，别让人以为能点「生成」
    return {"running": False, "other": _job["file"] if _job["running"] else ""}


@app.post("/api/script/{name}/job/cancel")
def cancel_script_job(name: str):
    if _job["running"] and _job["file"] == script_file(name).stem:
        _job["cancel"] = True
    return dict(_job)


def _wait_engine(engine: str, in_job: bool = True) -> None:
    """引擎没开就开，等到能用为止。第一次可能要下模型，所以等得久。
    in_job=False（导出、身份音频这种不在生成任务里的）：不看任务的「停止」，
    否则上一次点过停止留下的标记会让这里一开始就放弃。"""
    st = worker_status(engine)
    if st["ready"]:
        return
    if not st["installed"]:
        raise RuntimeError(st["error"])
    if not st["running"]:
        worker_start(engine)
    if in_job:
        _job["phase"] = f"正在加载 {WORKERS[engine]['title']}"
    end = time.time() + 3600
    while time.time() < end:
        if in_job and _job["cancel"]:
            raise RuntimeError("已停止")
        st = worker_status(engine)
        if st["ready"]:
            return
        if st.get("error") and not st["running"]:
            raise RuntimeError(st["error"])
        time.sleep(2)
    raise RuntimeError(f"{WORKERS[engine]['title']} 一小时还没加载好")


def _run_script_job(file: str, plan: list) -> None:
    try:
        with busy("台词库生成中"):
            for line_id, lang, more in plan:
                if _job["cancel"]:
                    break
                _job["current"] = f"{line_id} · {lang}"
                try:
                    _generate_line(file, line_id, lang, more)
                except HTTPException as e:
                    _job["failed"].append({"id": line_id, "lang": lang, "原因": str(e.detail)})
                except Exception as e:      # 一句失败不该拖垮整场
                    if _job["cancel"]:          # 是用户点了停止，不算失败
                        break
                    _job["failed"].append({"id": line_id, "lang": lang, "原因": f"{type(e).__name__}: {e}"})
                _job["done"] += 1
            if _job["made"] and not _job["cancel"]:
                if worker_installed("align"):
                    try:
                        _check_takes(file, _job["made"])  # 全部生成完再统一听写，免得来回切引擎
                    except Exception as e:
                        _job["check_note"] = f"听写校对没做成：{e}"
                else:
                    _job["check_note"] = "没装「对齐与校对」组件，没做听写校对"
    finally:
        _job.update(running=False, current="", phase="已停止" if _job["cancel"] else "完成",
                    finished=time.strftime("%H:%M:%S"))


# ---------- 表演控制（v0.3） ----------
# 同一套设定翻译成各引擎听得懂的形式：Irodori 用日语描述，Qwen3 用中文或英文指示，
# CosyVoice 用中文指示，Chatterbox 只有「夸张度」。Qwen3 克隆模型不收文字指示。
PERF_WORDS = {   # 情绪: (日语, 中文, 英文)
    "calm": ("落ち着いて", "平静", "calm"), "happy": ("嬉しそうに", "开心", "happy"),
    "sad": ("悲しそうに", "难过", "sad"), "angry": ("怒った様子で", "生气", "angry"),
    "scared": ("怯えた様子で", "害怕", "scared"), "surprised": ("驚いた様子で", "吃惊", "surprised"),
    "tender": ("優しく", "温柔", "tender"), "tired": ("疲れた様子で", "疲惫", "tired"),
    "whisper": ("ささやくように小声で", "小声", "whispering"), "shout": ("大声で叫ぶように", "大声", "shouting"),
}
PERF_ADV = {1: ("少し", "有点", "slightly "), 2: ("", "", ""), 3: ("とても", "非常", "very ")}
CHATTERBOX_EXAG = {1: 0.7, 2: 0.9, 3: 1.2}
CHATTERBOX_QUIET = {"calm", "tender", "tired", "whisper"}


def perf_support(settings) -> str:
    """这个声音能演多少：yes = 情绪和强度都行；intensity = 只有强度；no = 不收情绪。"""
    if not settings:
        return "no"
    engine = ENGINE_LANGS.get(settings.get("lang", ""), (None,))[0]
    if engine == "chatterbox":
        return "intensity"
    if engine == "qwen" and settings.get("voice", "").startswith("ref:"):
        return "no"
    return "yes" if engine in ("irodori", "qwen", "cosyvoice") else "no"


def perf_phrase(emotion: str, intensity: int, lang: str) -> str:
    ja, zh, en = PERF_WORDS[emotion]
    a_ja, a_zh, a_en = PERF_ADV.get(intensity, PERF_ADV[2])
    if lang == "ja":
        return f"{a_ja}{ja}話す。"
    if lang == "zh":                                   # CosyVoice3 官方示例的句式：请用…说一句话。
        if emotion in ("whisper", "shout"):
            return f"请{a_zh}{zh}地说一句话。"
        return f"请用{a_zh}{zh}的语气说一句话。"
    if emotion == "whisper":
        return {1: "Speak softly, almost whispering.", 3: "Speak in a very quiet whisper."}.get(intensity, "Speak in a whisper.")
    if emotion == "shout":
        return {1: "Speak loudly, almost shouting.", 3: "Shout at the top of your voice."}.get(intensity, "Shout loudly.")
    return f"Speak in a {a_en}{en} tone."


def apply_perf(settings: dict, perf: dict) -> dict:
    """返回生成参数的改动：instruct_extra、cfg_caption、speed、exaggeration。"""
    out = {"instruct_extra": "", "cfg_caption": settings.get("cfg_caption", 3.0),
           "speed": round(float(settings.get("speed", 1.0)) * float(perf.get("speed", 1.0)), 3),
           "exaggeration": None}
    emo = perf.get("emotion")
    if not emo:
        return out
    k = perf.get("intensity", 2)
    engine = ENGINE_LANGS.get(settings.get("lang", ""), (None,))[0]
    support = perf_support(settings)
    if engine == "chatterbox":
        out["exaggeration"] = 0.35 if emo in CHATTERBOX_QUIET else CHATTERBOX_EXAG.get(k, 0.9)
    elif support == "yes":
        lang = slib.lang_code(settings.get("lang"))
        phrase_lang = "ja" if engine == "irodori" else ("zh" if engine == "cosyvoice" or lang == "zh" else "en")
        out["instruct_extra"] = perf_phrase(emo, k, phrase_lang)
        if engine == "irodori":
            out["cfg_caption"] = min(10.0, max(1.0, out["cfg_caption"] + {1: -0.5, 2: 0.0, 3: 1.5}.get(k, 0)))
    return out


def _synth_with_pauses(kw: dict, text: str) -> dict:
    """按 [0.5s] 分段生成（同一个种子，所以是同一个人），中间补静音再拼成一个文件。"""
    parts = slib.split_pauses(text)
    if len(parts) == 1 and not parts[0][1]:
        return generate_one(TTSRequest(text=parts[0][0], **kw))
    chunks, sr, temp = [], None, []
    for seg, pause in parts:
        if seg:
            item = generate_one(TTSRequest(text=seg, **kw))
            p = out_path(item["file"])
            temp.append(p)
            audio, rate = sf.read(str(p), dtype="float32", always_2d=False)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            if sr is None:
                sr = rate
            elif rate != sr:
                audio = apx.resample(audio, rate, sr)
            chunks.append(audio)
        if pause:
            chunks.append(np.zeros(int(round(pause * (sr or 24000))), dtype="float32"))
    sr = sr or 24000
    audio = np.concatenate(chunks) if chunks else np.zeros(1, dtype="float32")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-line-{uuid.uuid4().hex[:10]}.wav"
    sf.write(str(OUT / name), audio, sr)
    for p in temp:                                   # 分段的中间文件没用了
        try:
            p.unlink()
        except OSError:
            pass
    return {"file": name, "duration": round(len(audio) / sr, 2)}


def _generate_line(file: str, line_id: str, lang: str, more: int) -> None:
    with _script_lock:
        lib = load_script(file)
    ln = next((x for x in lib["lines"] if x["id"] == line_id), None)
    if not ln or not (ln.get("texts") or {}).get(lang):
        return                                       # 生成途中被删掉了，或译文被清空了
    settings = speaker_settings(lib, ln["speaker"], lang)
    if settings is None:
        raise RuntimeError("这个角色还没选音色" if lang == slib.primary(lib) else "这个角色还没有身份音频")
    vfp, tfp = voice_fp(settings), slib.line_text_fp(lib, ln, lang)
    v = slib.view(lib, ln, lang)
    st = slib.status(v, tfp, vfp)
    if more:
        start, count, reset = len(v["takes"]), more, False
    else:
        start, count, reset = 0, int(lib.get("takes") or 1), st == "stale"
        if voice_drifts(settings):
            count = 1                                # 多出的版本会换人（见 voice_drifts），定声前只出 1 版
    tag = settings.get("lang") or lib.get("lang")
    if tag in ENGINE_LANGS:
        _wait_engine(ENGINE_LANGS[tag][0])
    _job["phase"] = "生成中"
    new = []
    for k in range(start, start + count):
        if _job["cancel"]:
            break
        perf = apply_perf(settings, slib.norm_perf(ln.get("perf")))
        style = " ".join(x for x in (perf["instruct_extra"], ln.get("direction", "")) if x).strip()
        seed = slib.take_seed(settings.get("seed") or 1, k)
        item = _synth_with_pauses(dict(
            lang=tag, voice=settings.get("voice", ""), instruct=settings.get("instruct", ""), style=style,
            speed=perf["speed"], cfg_speaker=settings.get("cfg_speaker", 5.0),
            cfg_caption=perf["cfg_caption"], pitch=settings.get("pitch", 0.0),
            exaggeration=perf["exaggeration"], seed=seed, no_history=True), v["text"])
        new.append({"file": item["file"], "seed": seed, "duration": item.get("duration"),
                    "text_fp": tfp, "voice_fp": vfp, "created": time.strftime("%Y-%m-%d %H:%M")})
    if not new:
        return
    with _script_lock:                               # 生成期间用户可能改过别的句子：重新读再写
        lib = load_script(file)
        ln = next((x for x in lib["lines"] if x["id"] == line_id), None)
        if not ln:
            return
        if reset:
            ln["takes"][lang], ln["pick"][lang] = [], None
        ln["takes"].setdefault(lang, []).extend(new)
        if ln["pick"].get(lang) is None and len(ln["takes"][lang]) == 1:
            ln["pick"][lang] = 0                     # 只有一版就直接选它
        save_script(lib)
    _job["made"].extend((line_id, lang, t["file"]) for t in new)


# ---------- 听写校对（v0.3） ----------
# 生成完让 Qwen3-ASR 听一遍，和台词比读音。差得多的版本标「可能念错」：漏字、多念、
# 念成别的词、把情绪指示念出来，这些听感上一下就能发现，但几百句没人能一句句听。

def check_text(text: str) -> str:
    """字幕、对齐、校对用的台词：去掉 [0.5s] 停顿记号和 [soft giggle] 这类演技标签（给生成用的，不是要念的字）。"""
    return re.sub(r"\s{2,}", " ", slib.strip_tags(slib.PAUSE_RE.sub("", text or ""))).strip()


# 笑声拟声词：引擎会把「ふふ」「heh」演成真的笑声，听写写不出这些字，不该因此算「可能念错」
LAUGH_RE = re.compile(r"(?i)(?<![\w])(?:う?ふふ+っ?|あ?はは+っ?|え?へへ+っ?|くすくす|ha(?:ha)+|he(?:he)+|heh|呵呵+|哈哈+|嘿嘿+|嘻嘻+)(?![\w-])[、，,。.!！?？…]*\s*")


def check_ref(text: str) -> str:
    """听写比对用的原文：在 check_text 的基础上再去掉笑声拟声词。去完是空的就用原样。"""
    t = check_text(text)
    return LAUGH_RE.sub("", t).strip() or t


def take_suspect(take: dict, text: str) -> bool:
    c = take.get("check") or {}
    return c.get("text") == check_text(text) and (c.get("score") or 0) >= subs.MISREAD


def _check_takes(file: str, items: list, count_done: bool = False) -> None:
    """items = [(台词 id, 语言, 文件名)]；结果记在版本上：check = {text, heard, score}。"""
    _wait_engine("align")
    _job["phase"] = "听写校对"
    for i, (line_id, lang, fname) in enumerate(items):
        if _job["cancel"]:
            break
        _job["current"] = f"听写 {i + 1}/{len(items)} · {line_id} · {lang}"
        with _script_lock:
            lib = load_script(file)
        ln = next((x for x in lib["lines"] if x["id"] == line_id), None)
        text = check_text(((ln or {}).get("texts") or {}).get(lang, ""))
        if not text:
            continue
        try:
            r = http_json(worker_url("align") + "/transcribe", {"file": fname, "lang": lang, "text": check_ref(text)},
                          timeout=900)
        except Exception as e:
            _job["failed"].append({"id": line_id, "lang": lang, "原因": f"听写失败：{e}"})
            continue
        heard = (r.get("text") or "").strip()
        # 读音比对要 pyopenjtalk / pypinyin，它们装在组件自己的环境里，所以分数由组件算；
        # 声坊主程序没装，自己算只能逐字比（同音字、假名和汉字会被当成念错）
        score = r["score"] if isinstance(r.get("score"), (int, float)) else subs.check_score(check_ref(text), heard, lang)
        _job["checked"] += 1
        if count_done:                      # 单独跑听写时，进度条的分母就是要听的条数
            _job["done"] += 1
        _job["suspect"] += score >= subs.MISREAD
        with _script_lock:
            lib = load_script(file)
            ln = next((x for x in lib["lines"] if x["id"] == line_id), None)
            for t in (ln or {}).get("takes", {}).get(lang, []):
                if t.get("file") == fname:
                    t["check"] = {"text": text, "heard": heard, "score": score}
            if ln:
                save_script(lib)


def _align_take(file: str, line_id: str, lang: str, take: dict, text: str):
    """某个版本的逐字时间（相对原始音频）。算过就用记下的，没算过就请对齐组件算，并记到版本上。"""
    cached = take.get("align") or {}
    if cached.get("text") == text and cached.get("units") is not None:
        return cached["units"]
    if _job["running"]:
        raise RuntimeError("台词库正在生成，等它跑完再导出字幕时间")
    _wait_engine("align", in_job=False)
    r = http_json(worker_url("align") + "/align", {"file": take["file"], "text": text, "lang": lang}, timeout=300)
    units = r.get("units") or []
    with _script_lock:
        cur = load_script(file)
        ln = next((x for x in cur["lines"] if x["id"] == line_id), None)
        for t in (ln or {}).get("takes", {}).get(lang, []):
            if t.get("file") == take["file"]:
                t["align"] = {"text": text, "units": units}
        if ln:
            save_script(cur)
    return units


class ScriptExportRequest(BaseModel):
    preset: str = "ue5"
    lufs: float | None = Field(-16.0, ge=-40.0, le=0.0)
    peak: float = Field(-1.0, ge=-12.0, le=0.0)
    trim: bool = True
    fade_in: float = Field(0.0, ge=0.0, le=5000.0)
    fade_out: float = Field(10.0, ge=0.0, le=5000.0)
    strip_prefix: bool = True       # 'line:1a64a5' -> '1a64a5.wav'
    by_lang: bool = True            # ja/1a64a5.wav
    langs: list[str] = []           # 导出哪几种语言；不填 = 全部
    subtitles: bool = False         # 每句再出 srt / vtt / 时间表 json（v0.3）
    ui_lang: str = "zh"             # zip 里的说明文件用哪种语言写


@app.post("/api/script/{name}/export")
@busy_route("正在导出台词库")
def export_script(name: str, req: ScriptExportRequest):
    """只导出选定的版本，文件名就是台词 ID。没选定的、需重做的都写进报告，不悄悄漏掉。"""
    lib = annotate(load_script(name))
    pre = EXPORT_PRESETS.get(req.preset)
    if not pre:
        raise HTTPException(400, f"不认识的预设：{req.preset}")
    rate, bits, mono = pre["rate"], pre["bits"], pre["mono"]
    lufs = req.lufs if req.preset != "raw" else None
    if req.preset == "raw":                   # 原样：首尾静音、淡入淡出也不动
        req = req.model_copy(update={"trim": False, "fade_in": 0.0, "fade_out": 0.0})
    want = [slib.lang_code(c) or c for c in req.langs]
    bad = [c for c in want if c not in lib["languages"]]
    if bad:                                   # 拼错（jp）或台词库没有的语言：报出来，别悄悄导出全部
        raise HTTPException(400, f"这个台词库没有 {'、'.join(bad)}。有的是：{'、'.join(lib['languages'])}")
    langs = want or lib["languages"]
    multi = len(langs) > 1
    fmt = pre.get("format", "wav")
    renpy = req.preset == "renpy"
    sbv2 = req.preset == "sbv2"
    # Style-Bert-VITS2 的模型名和风格名会变成文件夹名和 Python 字典的键：只用 ASCII 最稳
    sbv2_model = re.sub(r"[^A-Za-z0-9_-]+", "_", lib.get("file") or "").strip("_") or "shengfang_voice"
    esd = []
    drift = {}
    if sbv2:
        # 学习数据必须是同一个人：每个角色都得先「定声」（用参考音频克隆），
        # 不然描述型音色换个种子就换个人，学出来的模型会忽男忽女、忽高忽低。
        raw = load_script(name)
        for spk in sorted({ln.get("speaker") or "" for ln in raw["lines"]}):
            st = speaker_settings(raw, spk) or {}
            if st and not str(st.get("voice", "")).startswith("ref:"):
                raise HTTPException(400, f"角色「{spk}」还没定声。学习数据要求每句都是同一个声音："
                                         "先在角色上点「定声」，再生成、再导出。")
        for L in langs:
            drift.update({(o["id"], L): o["reason"] for o in consistency(raw, L)["outliers"]})
    native = lib["languages"][0] if lib["languages"][0] in langs else langs[0]   # UE 的原语言 / Ren'Py 的 voice/
    ids = {}                                   # Ren'Py：台词 ID -> (renpy id, 原语言原文)
    align_installed = bool(req.subtitles and worker_installed("align"))
    align_ok = align_installed
    align_fail, suspect = [], []
    buf = new_zip_file()
    used, skipped, rows = {}, [], []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for L, ln in ((L, ln) for L in langs for ln in lib["lines"]):
            per = ln["langs"][L]
            tag = f"{ln['id']}（{L}）" if multi else ln["id"]
            if per["status"] == "removed":
                continue
            if per["status"] != "picked":
                skipped.append(f"{tag}：{slib.STATUS_LABEL[per['status']]}")
                continue
            take = per["takes"][per["pick"]]
            if sbv2 and (ln["id"], L) in drift:
                skipped.append(f"{tag}：声线跑偏（{drift[(ln['id'], L)]}），不放进学习数据")
                continue
            if sbv2 and per.get("suspect"):
                # 念错的句子写进 esd.list 等于教模型念错：学习数据宁可少一句
                skipped.append(f"{tag}：听写校对标了「可能念错」，不放进学习数据")
                continue
            if per.get("suspect"):
                suspect.append(f"{tag}：听写出来是「{(take.get('check') or {}).get('heard', '')}」")
            p = out_path(take["file"])
            if not p:
                skipped.append(f"{tag}：音频文件找不到了")
                continue
            settings = speaker_settings(lib, ln["speaker"], L) or {}
            folder = L if (req.by_lang or multi) else ""
            stem = slib.export_stem(ln["id"], req.strip_prefix)
            if renpy:
                stem = renpy_id(stem)
                folder = "game/voice" if L == native else f"game/tl/{RENPY_LANG.get(L, L)}/voice"
                ids[ln["id"]] = (stem, check_text(ln["langs"].get(lib["languages"][0], per)["text"]))
            if sbv2:
                style = re.sub(r"[^A-Za-z0-9_-]+", "_", ln.get("group") or "").strip("_") or "Plain"
                # Style-Bert-VITS2 自己会加一个叫 Neutral 的平均风格（style_vectors 第 0 个）。
                # 再有一个叫 Neutral 的文件夹，名字就撞了：风格数比名字多一个，模型转换和加载都会失败。
                if style.lower() == "neutral":
                    style = "Plain"
                if multi:
                    style = f"{style}_{L}"
                folder = f"Data/{sbv2_model}/raw/{style}"
                esd_line = (f"{style}/{stem}.{fmt}|{sbv2_model}|{SBV2_LANG.get(L, L.upper())}|"
                            + check_text(per["text"]).replace("|", " "))
            arc = f"{folder}/{stem}.{fmt}" if folder else f"{stem}.{fmt}"
            if arc.lower() in used:           # Windows 不分大小写：Hero_001 和 hero_001 解压会互相覆盖
                skipped.append(f"{ln['id']}：导出名 {arc} 和 {used[arc.lower()]} 撞了（Windows 不分大小写）")
                continue
            used[arc.lower()] = ln["id"]
            pinfo = {}
            audio, sr, sub, _ = prepare_export(p, mono=mono, trim=req.trim, rate=rate, lufs=lufs, peak=req.peak,
                                               fade_in=req.fade_in, fade_out=req.fade_out, bits=bits, info=pinfo)
            if sbv2 and not SBV2_SECONDS[0] <= len(audio) / sr <= SBV2_SECONDS[1]:
                # 太短的学不到东西，太长的会占满显存：Style-Bert-VITS2 的学习数据只要 1～15 秒左右的句子
                skipped.append(f"{tag}：{len(audio) / sr:.1f} 秒，不在学习数据要的长度里")
                used.pop(arc.lower(), None)
                continue
            if sbv2:
                esd.append(esd_line)
            z.writestr(arc, write_audio(audio, sr, sub, fmt))
            bounds = subs.speech_bounds(audio, sr)
            if req.subtitles:
                units, said = None, check_text(per["text"])
                if align_ok:
                    try:
                        units = _align_take(lib["file"], ln["id"], L, take, said)
                    except Exception as e:           # 对齐失败不拖垮导出：这一句退回整句字幕
                        align_fail.append(f"{tag}：{e}")
                        if not worker_status("align").get("ready"):
                            align_ok = False         # 组件起不来：后面的句子别再每句等一遍
                dur = len(audio) / sr
                shifted = [{**u, "start": max(0.0, min(dur, u["start"] - pinfo.get("trim_start", 0.0))),
                            "end": max(0.0, min(dur, u["end"] - pinfo.get("trim_start", 0.0)))}
                           for u in units] if units else None
                base = arc.rsplit(".", 1)[0]
                items = subs.cues(said, shifted, bounds)
                z.writestr(base + ".srt", subs.to_srt(items))
                z.writestr(base + ".vtt", subs.to_vtt(items))
                z.writestr(base + ".json", json.dumps(subs.timing_json(ln["id"], L, said, dur, bounds, shifted),
                                                      ensure_ascii=False, indent=1))
            ws = WORKERS.get(ENGINE_LANGS.get(settings.get("lang", ""), ("",))[0], {})
            rows.append([ln["id"], ln["speaker"], check_text(per["text"]), arc, round(len(audio) / sr, 2),
                         ws.get("title", settings.get("lang", "")), take.get("seed"), L, bounds[0], bounds[1]])
        if not used:
            raise HTTPException(400, "没有可导出的句子：先生成并选定版本。" + ("；".join(skipped[:5])))
        mbuf = io.StringIO()
        w = csv.writer(mbuf, lineterminator="\n")
        w.writerow(["id", "speaker", "text", "file", "seconds", "engine", "seed", "lang",
                    "speech_start", "speech_end"])
        w.writerows(rows)
        z.writestr("manifest.csv", "﻿" + mbuf.getvalue())
        ul = note_lang(req.ui_lang)
        extra = []
        if req.preset == "ue5":
            if (ROOT / "unreal_import.py").is_file():      # 发布包里漏了也别让导出整个失败
                z.write(ROOT / "unreal_import.py", "unreal_import.py")
            z.writestr("shengfang_unreal.json", json.dumps({"library": lib.get("name") or lib["file"], "native": native},
                                                           ensure_ascii=False, indent=1))
            extra = [nt(ul, "导入 UE5：在编辑器里用「工具 > 执行 Python 脚本」运行 unreal_import.py。"
                                                    "它会导入音频，为每个角色建 DialogueVoice、每句建 DialogueWave，"
                                                    "其他语言放进 L10N 文件夹作为本地化资源。重新导出后再运行一次就会更新。")]
        if sbv2:
            z.writestr(f"Data/{sbv2_model}/esd.list", "\n".join(esd) + "\n")
            extra = [nt(ul, "学习：把 Data 文件夹放进 Style-Bert-VITS2 的文件夹，在它的学习页面选模型 {m}，"
                            "跳过切分和转写（esd.list 已经写好），风格按子文件夹分。", m=sbv2_model),
                     nt(ul, "装进 AivisSpeech / VOICEVOX：学好的模型先转成 ONNX，再用 AIVM Generator 做成 .aivmx。"
                            "AivisSpeech Engine 只说日语。")]
        if renpy:
            ib = io.StringIO()
            iw = csv.writer(ib, lineterminator="\n")
            iw.writerow(["id", "text", "line"])
            iw.writerows([v[0], v[1], k] for k, v in ids.items())
            z.writestr("voice_ids.csv", "﻿" + ib.getvalue())
            if (ROOT / "renpy_add_ids.py").is_file():
                z.write(ROOT / "renpy_add_ids.py", "renpy_add_ids.py")
            z.writestr("game/shengfang_voice.rpy",
                       "# Shengfang: play game/voice/<id>.ogg automatically for every line that has an id.\n"
                       "# Other languages: game/tl/<language>/voice/<id>.ogg (the folder name must match your\n"
                       "# translate <language> name; rename the folder if yours differs).\n"
                       "define config.auto_voice = \"voice/{id}.ogg\"\n")
            tl = sorted({RENPY_LANG.get(L, L) for L in langs if L != native})
            extra = [nt(ul, "放进 Ren'Py：把 game 文件夹的内容合并进你游戏的 game 文件夹。"
                                                    "shengfang_voice.rpy 打开自动配音：Ren'Py 播放一句台词时会找以它的 id 命名的语音。"),
                     nt(ul, "剧本里的台词要带上 id（例如  e \"おはよう。\" id hero_001）。"
                            "用 renpy_add_ids.py 自动加：python renpy_add_ids.py <你的 game 文件夹>，确认后加 --write。")]
            if tl:
                extra.append(nt(ul, "其他语言的文件夹名（{names}）要和你的 translate 语言名一致，不一致就改文件夹名。",
                                names="、".join(tl)))
        ul = note_lang(req.ui_lang)
        note = [f"{nt(ul, '声坊台词库导出：')}{lib.get('name')} ({nt(ul, pre['label'])})", "", nt(ul, pre["note"]), "",
                nt(ul, "共 {n} 个音频。文件名就是台词 ID。", n=len(used)), ""]
        if skipped:
            note += [nt(ul, "没有导出的句子："), *("  " + nt_reason(ul, s) for s in skipped)]
        if suspect:
            note += ["", nt(ul, "这些句子导出了，但听写校对标了「可能念错」，建议再听一下："),
                     *("  " + nt_reason(ul, s) for s in suspect)]
        if extra:
            note += ["", *extra]
        if req.subtitles:
            note += ["", nt(ul, "每句旁边有同名的 .srt、.vtt（字幕）和 .json（时间表：逐字时间和口型 A I U E O N）。")]
            if not align_installed:
                note += [nt(ul, "没装「对齐与校对」组件，字幕是整句一条，时间表里没有逐字时间和口型。")]
            if align_fail:
                note += [nt(ul, "这些句子没对齐上，退回整句字幕："), *("  " + s for s in align_fail)]
        z.writestr(NOTE_FILE[ul], "\n".join(note))
    fname = f"shengfang-{export_name(lib['file'], 'script')}-{req.preset}.zip"
    return zip_response(buf, {"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(fname)}",
                              "X-Export-Report": report_header({"导出": len(used), "没导出": skipped})})


@app.get("/api/script/{name}/csv")
def script_csv(name: str):
    lib = load_script(name)
    fname = f"{export_name(lib['file'], 'script')}.csv"
    return Response(slib.to_csv(lib), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(fname)}"})


class FixVoiceRequest(BaseModel):
    file: str                         # outputs 里的一条生成结果
    text: str = Field("", max_length=500)   # 这条说的是什么（克隆时当参考文本）


def _make_fixed_clone(p, name: str, engine: str, text: str, tag: str, kind: str = "") -> dict:
    """把一条生成结果存成克隆音色，返回克隆条目。

    kind="identity" 是台词库的身份音频。以前只靠名字结尾认它，而名字被截到 30 字，
    角色名一长后缀就没了，换掉的旧身份音频再也清不掉。"""
    REFS.mkdir(exist_ok=True)
    ref_name = f"fixed-{tag}-{uuid.uuid4().hex[:6]}.wav"
    shutil.copyfile(p, REFS / ref_name)
    clone = {"id": uuid.uuid4().hex[:10], "name": f"{name}（定声）"[:30], "engine": engine,
             "files": [ref_name], "ref_text": text.strip(), "kind": kind,
             "seconds": round(sf.info(str(p)).duration, 1), "created": time.strftime("%Y-%m-%d %H:%M")}
    with _lock:                 # 读—改—写：不上锁会和 /api/clone 的增删互相覆盖
        clones = load_clones()
        clones.insert(0, clone)
        save_clones(clones)
    return clone


def _check_fix_source(p, engine):
    if not p:
        raise HTTPException(404, "找不到这条音频")
    if sf.info(str(p)).duration < 3:
        raise HTTPException(400, "这条太短了，选一条 3 秒以上的做参考")
    if engine not in ("irodori", "qwen", "chatterbox", "cosyvoice"):
        raise HTTPException(400, "这个声音用的引擎不能克隆，没法定声")


@app.post("/api/characters/{cid}/fix-voice")
@busy_route("正在定声")
def fix_voice(cid: str, req: FixVoiceRequest):
    """定声：用一条满意的生成结果做这个角色的参考音频，角色改为克隆。
    之后「谁在说」由这段音频决定，换种子只换说法，所以能放心出多个版本。"""
    p = out_path(req.file)
    with _lock:
        chars = load_characters()
        ch = next((c for c in chars if c["id"] == cid), None)
        if not ch:
            raise HTTPException(404, "没有这个角色")
        engine = ENGINE_LANGS.get(ch.get("lang", ""), (None,))[0]
        _check_fix_source(p, engine)
        if (ch.get("voice") or "").startswith("ref:"):
            raise HTTPException(400, "这个角色已经是克隆音色了，本来就不会因为换种子而换人")
        clone = _make_fixed_clone(p, ch["name"], engine, req.text, cid)
        ch["voice_before_fix"] = ch.get("voice")
        ch["voice"] = "ref:" + clone["id"]
        ch["instruct"] = ""
        save_characters(chars)
    return ch


# 身份句：约 10 秒、语气平稳、音素覆盖广，克隆起来比游戏里短促的台词稳
IDENTITY_TEXT = {
    "ja": "今日はいい天気ですね。駅前の小さなパン屋さんで、焼きたてのパンを買ってから、"
          "川沿いの道をゆっくり歩いて帰ろうと思います。",
    "en": "It's a lovely day today. I think I'll stop by the little bakery near the station, "
          "pick up some fresh bread, and take the long way home along the river.",
    "zh": "今天天气真好。我打算先去车站旁边那家小面包店，买些刚出炉的面包，"
          "然后沿着河边慢慢走回家。",
}


class IdentityRequest(BaseModel):
    speaker: str = Field("", max_length=40)


def _identity_in_use(cid: str) -> bool:
    for f in SCRIPTS.glob("*.json"):
        try:
            lib = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if any(isinstance(e, dict) and e.get("identity") == cid for e in (lib.get("cast") or {}).values()):
            return True
    return False


@app.post("/api/script/{name}/identity")
@busy_route("正在生成身份音频")
def make_identity(name: str, req: IdentityRequest):
    """生成角色的身份音频（v0.3）：用原文的设置念一段身份句，存成克隆音色。
    其他语言都克隆这一段，所以几种语言是同一个人。原文本来就是克隆音色的，直接用它。"""
    lib = load_script(name)
    if req.speaker not in (lib.get("cast") or {}):
        raise HTTPException(404, "台词库里没有这个角色名")
    base = speaker_settings(lib, req.speaker)
    if not base:
        raise HTTPException(400, "先给这个角色选好原文的音色")
    if base.get("voice", "").startswith("ref:") and find_clone(base["voice"]):
        with _script_lock:
            cur = load_script(name)
            cur["cast"][req.speaker]["identity"] = base["voice"][4:]
            cur["cast"][req.speaker]["identity_fp"] = voice_fp(base)
            save_script(cur)
        return {"identity": base["voice"][4:], "file": None, "script": annotate(load_script(name))}
    if _job["running"]:
        raise HTTPException(409, "台词库正在生成，等它跑完再生成身份音频")
    tag = base.get("lang") or lib.get("lang")
    if tag not in ENGINE_LANGS:
        raise HTTPException(400, "这个引擎不能克隆，没法做身份音频")
    engine = ENGINE_LANGS[tag][0]
    text = IDENTITY_TEXT.get(slib.lang_code(tag), IDENTITY_TEXT["en"])
    try:
        _wait_engine(engine, in_job=False)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    item = generate_one(TTSRequest(
        text=text, lang=tag, voice=base.get("voice", ""), instruct=base.get("instruct", ""),
        speed=base.get("speed", 1.0), cfg_speaker=base.get("cfg_speaker", 5.0),
        cfg_caption=base.get("cfg_caption", 3.0), pitch=base.get("pitch", 0.0),
        seed=base.get("seed") or 1, no_history=True))
    p = out_path(item["file"])
    _check_fix_source(p, engine)
    entry = lib["cast"][req.speaker]
    clone = _make_fixed_clone(p, f"{req.speaker or '旁白'}·身份", engine, text,
                              entry.get("code") or "id", kind="identity")
    with _script_lock:
        cur = load_script(name)
        old = cur["cast"][req.speaker].get("identity")
        cur["cast"][req.speaker]["identity"] = clone["id"]
        cur["cast"][req.speaker]["identity_fp"] = voice_fp(base)
        save_script(cur)
    if old and old != clone["id"] and not _identity_in_use(old):
        # 换掉的旧身份音频是声坊自己做的、而且别的台词库（比如另存为的副本）没在用，才一起删掉
        oc = find_clone("ref:" + old)
        if oc and (oc.get("kind") == "identity"            # 老条目没有 kind，退回看名字
                   or oc.get("name", "").endswith("·身份（定声）")):
            clone_delete(old)
    return {"identity": clone["id"], "file": item["file"], "script": annotate(load_script(name))}


class ScriptFixRequest(BaseModel):
    speaker: str = Field("", max_length=40)


@app.post("/api/script/{name}/fix-voice")
@busy_route("正在定声")
def fix_script_voice(name: str, req: ScriptFixRequest):
    """台词库里的定声：自动挑这个角色已选定的最长一条（至少 3 秒）做参考音频。
    角色用的是「角色」就改那个角色；直接选的音色就只改这个台词库里的分配。"""
    lib = annotate(load_script(name))
    if req.speaker not in lib["cast"]:
        raise HTTPException(404, "台词库里没有这个角色名")
    picked = []
    for ln in lib["lines"]:
        if ln["speaker"] == req.speaker and ln["status"] == "picked":
            t = ln["takes"][ln["pick"]]
            picked.append(((t.get("duration") or 0), t["file"], ln["text"]))
    picked.sort(reverse=True)
    if not picked or picked[0][0] < 3:
        raise HTTPException(400, "先给「%s」生成并选定至少一句 3 秒以上的台词，再定声。" % (req.speaker or "旁白"))
    _, file, text = picked[0]
    entry = lib["cast"][req.speaker]
    if entry.get("character"):
        fix_voice(entry["character"], FixVoiceRequest(file=file, text=text))
    else:
        s = speaker_settings(lib, req.speaker)
        if not s or s.get("voice", "").startswith("ref:"):
            raise HTTPException(400, "这个声音已经是克隆音色了，本来就不会因为换种子而换人")
        engine = ENGINE_LANGS.get(s.get("lang", ""), (None,))[0]
        p = out_path(file)
        _check_fix_source(p, engine)
        clone = _make_fixed_clone(p, req.speaker or "旁白", engine, text, entry.get("code") or "cast")
        with _script_lock:
            cur = load_script(name)
            cur["cast"][req.speaker].update(voice="ref:" + clone["id"], lang=s.get("lang"))
            save_script(cur)
    return {"text": text, "script": annotate(load_script(name))}


# /v1 也覆盖界面能做的其他事：直接复用窗口用的那些函数，参数和返回都一样，只是路径统一、
# 不用 X-Shengfang（规则见 _local_program）。导入台词库时请求体就是文件本身，
# 文件名、语言放在 X-Filename、X-Lang、X-Text-Lang 头里，Content-Type 写 text/csv 之类即可。
class LibrarySettings(BaseModel):
    cast: dict | None = None
    takes: int | None = Field(None, ge=1, le=5)
    add_languages: list[str] = []
    title: str = Field("", max_length=80)       # 显示的名字；路径里的 {name} 不变


def api_library_settings(name: str, req: LibrarySettings):
    """配角色、改每句版本数、加语言、改显示名，一次说清要改的那几项。
    窗口里只能从下拉框选剧本里的角色；接口调用方可能拼错名字，所以不认识的角色直接报错，不悄悄跳过。"""
    lib = load_script(name)                 # 不存在就 404
    unknown = [sp for sp in (req.cast or {}) if sp not in (lib.get("cast") or {})]
    if unknown:
        raise HTTPException(400, f"台词库里没有这些角色：{'、'.join(unknown[:10])}。"
                                 f"现有角色：{'、'.join(list(lib.get('cast') or {})[:20])}")
    return put_script(ScriptMeta(file=name, name=req.title, cast=req.cast, takes=req.takes,
                                 add_languages=req.add_languages))


for _m, _path, _fn, _tag in (
        ("GET", "/v1/engines", engines_all, "engines"),
        ("POST", "/v1/engines/{name}/start", engine_start, "engines"),
        ("POST", "/v1/engines/{name}/stop", engine_stop, "engines"),
        ("GET", "/v1/libraries", list_scripts, "libraries"),
        ("GET", "/v1/libraries/{name}", get_script, "libraries"),
        ("POST", "/v1/libraries/{name}/import", import_script, "libraries"),
        ("POST", "/v1/libraries/{name}/settings", api_library_settings, "libraries"),
        ("POST", "/v1/libraries/{name}/identity", make_identity, "libraries"),
        ("POST", "/v1/libraries/{name}/generate", generate_script, "libraries"),
        ("GET", "/v1/libraries/{name}/job", script_job, "libraries"),
        ("POST", "/v1/libraries/{name}/job/cancel", cancel_script_job, "libraries"),
        ("POST", "/v1/libraries/{name}/export", export_script, "libraries"),
        ("GET", "/v1/libraries/{name}/csv", script_csv, "libraries"),
        ("GET", "/v1/export-presets", export_presets, "libraries"),
        ("GET", "/v1/characters", list_characters, "speech")):
    app.add_api_route(_path, _fn, methods=[_m], tags=[_tag])


if __name__ == "__main__":
    stale = reap_stale_workers()
    if stale:
        print("收掉了上次留下的引擎进程：%s" % "、".join(stale))
    # 主力日语引擎在后台先加载，省去第一次生成时的等待
    if worker_installed("irodori"):
        worker_start("irodori")
        print("正在后台预加载 Irodori…")
    print("声坊已启动：在浏览器打开 http://127.0.0.1:7860   （关闭本窗口即退出）")
    uvicorn.run(app, host="127.0.0.1", port=7860, log_level="warning")
