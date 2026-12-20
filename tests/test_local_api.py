"""本机程序调用的接口（/v1/tts、/v1/voices）：python -m pytest tests/test_local_api.py

在临时目录里复制一份程序跑，引擎换成假的：不碰真实的 outputs 和 characters.json。
"""
import importlib
import json
import os
import shutil
import sys

import numpy as np
import pytest
import soundfile as sf

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
J = {"Content-Type": "application/json"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for f in ("app.py", "script_lib.py", "audio_post.py", "subs.py", "voice_check.py", "index.html", "i18n.js"):
        shutil.copy(os.path.join(HERE, f), tmp_path / f)
    (tmp_path / "outputs").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    for m in ("app", "script_lib", "audio_post", "subs"):
        sys.modules.pop(m, None)
    app = importlib.import_module("app")
    calls = []

    def fake_generate(req):
        calls.append(req)
        name = "%d.wav" % len(calls)
        sf.write(str(app.OUT / name), np.zeros(2400, dtype="float32"), 24000)
        return {"file": name, "duration": 0.1}

    monkeypatch.setattr(app, "generate_one", fake_generate)
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": True, "running": True,
                                                         "error": None, "title": e})
    app.save_characters([{"id": "c1", "name": "Ultron", "lang": "ja-irodori", "voice": "cap:m_deep40",
                          "seed": 42, "speed": 1.0, "pitch": -1.0, "instruct": ""}])
    from fastapi.testclient import TestClient
    return app, TestClient(app.app, base_url="http://127.0.0.1"), calls


def post(c, body, **headers):
    return c.post("/v1/tts", content=json.dumps(body), headers={**J, **headers})


def test_a_local_program_gets_wav_without_the_window_header(env):
    app, c, calls = env
    r = post(c, {"text": "こんにちは", "lang": "ja", "voice": "ultron"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
    assert calls[-1].character == "c1" and calls[-1].lang == "ja-irodori"
    assert calls[-1].no_history


def test_other_languages_keep_the_same_voice_on_qwen(env):
    """角色是日语 Irodori 的：说中文、英文、西班牙语时用 Qwen3-TTS，但声音、种子、音高照旧。"""
    app, c, calls = env
    for code in ("zh", "en", "es"):
        assert post(c, {"text": "hola", "lang": code, "voice": "Ultron"}).status_code == 200
        req = calls[-1]
        assert req.lang == f"{code}-qwen"
        assert (req.voice, req.seed, req.pitch, req.character) == ("cap:m_deep40", 42, -1.0, "")


def test_lang_accepts_region_codes_and_guesses_when_missing(env):
    app, c, calls = env
    assert post(c, {"text": "你好", "lang": "zh-CN", "voice": "ultron"}).status_code == 200
    assert calls[-1].lang == "zh-qwen"
    assert post(c, {"text": "你好", "voice": "ultron"}).status_code == 200
    assert calls[-1].lang == "zh-qwen"
    assert post(c, {"text": "hi", "lang": "xx", "voice": "ultron"}).status_code == 400


def test_qwen_preset_names_work_and_unknown_voices_explain_themselves(env):
    app, c, calls = env
    assert post(c, {"text": "hi", "lang": "en", "voice": "ryan"}).status_code == 200
    assert (calls[-1].lang, calls[-1].voice) == ("en-qwen", "Ryan")
    r = post(c, {"text": "hi", "lang": "en", "voice": "nobody"})
    assert r.status_code == 400 and "Ultron" in r.json()["detail"]


def test_the_file_is_deleted_after_sending(env):
    app, c, calls = env
    post(c, {"text": "hi", "lang": "en", "voice": "ultron"})
    assert not any(app.OUT.glob("*.wav"))


def test_engine_not_ready_starts_it_and_says_when_to_retry(env, monkeypatch):
    app, c, calls = env
    started = []
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": False, "running": False,
                                                         "error": None, "title": e})
    monkeypatch.setattr(app, "worker_start", lambda e: started.append(e))
    r = post(c, {"text": "hi", "lang": "en", "voice": "ultron"})
    assert r.status_code == 503 and r.headers["retry-after"] == "60"
    import time
    time.sleep(0.2)
    assert started == ["qwen"] and not calls


def test_does_not_swap_engines_while_shengfang_is_busy(env, monkeypatch):
    app, c, calls = env
    started = []
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": False, "running": False,
                                                         "error": None, "title": e})
    monkeypatch.setattr(app, "worker_start", lambda e: started.append(e))
    with app.busy("台词库生成中"):
        r = post(c, {"text": "hi", "lang": "en", "voice": "ultron"})
    assert r.status_code == 503 and "generating a line library" in r.json()["detail"]
    assert not started


@pytest.mark.parametrize("headers, status", [
    ({"Origin": "http://evil.example"}, 403),        # 跨站网页
    ({"Origin": "http://127.0.0.1:3000"}, 403),       # 本机别的网页：也不放行
    ({"Content-Type": "text/plain"}, 403),            # 不用预检就能发的「简单请求」
])
def test_web_pages_cannot_use_it(env, headers, status):
    app, c, calls = env
    r = post(c, {"text": "hi", "lang": "en", "voice": "ultron"}, **headers)
    assert r.status_code == status and not calls


def test_dns_rebinding_is_still_blocked(env):
    app, c, calls = env
    r = c.post("http://attacker.example/v1/tts", content=json.dumps({"text": "hi", "voice": "ultron"}), headers=J)
    assert r.status_code == 403 and not calls


def test_the_window_only_api_still_needs_its_header(env):
    app, c, calls = env
    assert c.post("/api/tts", content=json.dumps({"text": "hi"}), headers=J).status_code == 403


def test_it_can_be_switched_off_in_the_window(env):
    """引擎页的「本机接口」开关：关掉以后 /v1 全部 404，再打开就恢复；开关状态存在文件里。"""
    app, c, calls = env
    W = {"X-Shengfang": "1", **J}
    assert c.get("/api/local-api", headers=W).json()["enabled"] is True
    assert c.post("/api/local-api", content=json.dumps({"enabled": False}), headers=W).json()["enabled"] is False
    assert post(c, {"text": "hi", "lang": "en", "voice": "ultron"}).status_code == 404
    assert c.get("/v1/voices").status_code == 404
    assert app.API_SETTINGS.exists()
    c.post("/api/local-api", content=json.dumps({"enabled": True}), headers=W)
    assert post(c, {"text": "hi", "lang": "en", "voice": "ultron"}).status_code == 200


def test_the_switch_needs_the_window_header(env):
    """别的程序不能自己把接口打开或关掉：开关在 /api 下，要 X-Shengfang。"""
    app, c, calls = env
    assert c.post("/api/local-api", content=json.dumps({"enabled": False}), headers=J).status_code == 403
    assert c.post("/v1/local-api", content=json.dumps({"enabled": False}), headers=J).status_code in (404, 405)


def test_environment_variable_forces_it_off(env, monkeypatch):
    app, c, calls = env
    monkeypatch.setattr(app, "API_ON", False)
    W = {"X-Shengfang": "1", **J}
    assert post(c, {"text": "hi", "lang": "en", "voice": "ultron"}).status_code == 404
    d = c.get("/api/local-api", headers=W).json()
    assert d["forced_off"] and not d["enabled"]
    assert c.post("/api/local-api", content=json.dumps({"enabled": True}), headers=W).status_code == 409


def test_voices_lists_characters_and_presets(env):
    app, c, calls = env
    d = c.get("/v1/voices").json()
    assert d["characters"] == [{"name": "Ultron", "id": "c1", "lang": "ja"}]
    assert "Ryan" in d["presets"] and "es" in d["langs"]


def test_runaway_audio_is_dropped(env, monkeypatch):
    """实测：一句 40 个字母的西语，Qwen3 偶尔会出 29 秒。没有固定种子时重来一次，还不行就报错。"""
    app, c, calls = env
    lengths = iter([29.1, 3.0])

    def gen(req):
        calls.append(req)
        name = "%d.wav" % len(calls)
        sf.write(str(app.OUT / name), np.zeros(2400, dtype="float32"), 24000)
        return {"file": name, "duration": next(lengths)}

    monkeypatch.setattr(app, "generate_one", gen)
    text = "Sistemas en línea. ¿En qué puedo ayudar?"
    assert post(c, {"text": text, "lang": "es", "voice": "ryan"}).status_code == 200
    assert len(calls) == 2 and not any(app.OUT.glob("*.wav"))
    lengths = iter([29.1])
    r = post(c, {"text": text, "lang": "es", "voice": "ultron"})      # 角色：种子固定，不重来
    assert r.status_code == 502 and not any(app.OUT.glob("*.wav"))


def test_normal_lengths_pass(env):
    app, c, calls = env
    assert not app.api_runaway("Sistemas en línea. ¿En qué puedo ayudar?", 6.6)
    assert not app.api_runaway("系统已就绪，有什么可以帮你？", 4.0)
    assert app.api_runaway("系统已就绪。", 15.0)


# ---------------------------------------------------------------- 统一接口：格式、OpenAI 兼容

@pytest.mark.parametrize("fmt, magic", [("wav", b"RIFF"), ("flac", b"fLaC"), ("ogg", b"OggS"), ("opus", b"OggS")])
def test_audio_formats(env, fmt, magic):
    app, c, calls = env
    r = post(c, {"text": "hi", "lang": "en", "voice": "ultron", "format": fmt})
    assert r.status_code == 200 and r.content[:4] == magic


def test_mp3(env):
    app, c, calls = env
    r = post(c, {"text": "hi", "lang": "en", "voice": "ultron", "format": "mp3"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert r.content[:3] == b"ID3" or r.content[0] == 0xFF


def test_unknown_format_is_refused(env):
    app, c, calls = env
    assert post(c, {"text": "hi", "lang": "en", "voice": "ultron", "format": "aac"}).status_code == 400
    assert not calls


def test_openai_compatible_speech(env):
    """现成支持 OpenAI TTS 的软件：把地址换成 http://127.0.0.1:7860/v1 就能用。默认回 mp3。"""
    app, c, calls = env
    r = c.post("/v1/audio/speech", content=json.dumps({"model": "tts-1", "input": "你好", "voice": "ultron"}),
               headers=J)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert calls[-1].lang == "zh-qwen"                          # 没给语言：从文字猜
    r = c.post("/v1/audio/speech", content=json.dumps({"input": "hi", "voice": "ryan", "response_format": "wav",
                                                       "speed": 1.5, "instructions": "whispering"}), headers=J)
    assert r.content[:4] == b"RIFF"
    assert (calls[-1].speed, calls[-1].style) == (1.5, "whispering")


def test_style_reaches_a_character_but_its_seed_and_speed_stay(env):
    app, c, calls = env
    post(c, {"text": "やあ", "lang": "ja", "voice": "ultron", "style": "angry", "seed": 7, "speed": 1.8})
    req = calls[-1]
    assert req.character == "c1" and req.style == "angry" and req.seed is None   # 角色的种子由 generate_one 套上


# ---------------------------------------------------------------- 统一接口：系统、引擎、台词库

def test_health_and_spec(env):
    app, c, calls = env
    h = c.get("/v1/health").json()
    assert h["name"] == "Shengfang" and h["api"] == 1 and {e["name"] for e in h["engines"]} >= {"qwen", "irodori"}
    spec = c.get("/v1/openapi.json").json()
    assert spec["paths"] and all(k.startswith("/v1/") for k in spec["paths"])
    assert {"/v1/tts", "/v1/audio/speech", "/v1/libraries/{name}/generate"} <= set(spec["paths"])


def test_engines_can_be_driven(env, monkeypatch):
    app, c, calls = env
    seen = []
    monkeypatch.setattr(app, "worker_start", lambda n: seen.append(("start", n)))
    monkeypatch.setattr(app, "worker_stop", lambda n: seen.append(("stop", n)))
    assert c.get("/v1/engines").status_code == 200
    assert c.post("/v1/engines/qwen/start", headers=J, content="{}").status_code == 200
    assert c.post("/v1/engines/qwen/stop", headers=J, content="{}").status_code == 200
    assert ("start", "qwen") in seen and ("stop", "qwen") in seen


def test_a_whole_line_library_through_v1(env, monkeypatch):
    """导入 → 配角色 → 生成 → 看进度 → 导出，全程不带 X-Shengfang。"""
    app, c, calls = env
    monkeypatch.setattr(app, "_wait_engine", lambda e, in_job=True: None)
    csv = "id,speaker,text\nl1,Anna,おはよう。\nl2,Ken,眠れなかった。\n"
    r = c.post("/v1/libraries/demo/import", content=csv.encode("utf-8"),
               headers={"Content-Type": "text/csv", "X-Filename": "demo.csv", "X-Lang": "ja-irodori"})
    assert r.status_code == 200, r.text
    assert any(s["file"] == "demo" for s in c.get("/v1/libraries").json())
    cast = {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}, "Ken": {"voice": "cap:m_calm30", "lang": "ja-irodori"}}
    r = c.post("/v1/libraries/demo/settings", content=json.dumps({"cast": cast}), headers=J)
    assert r.status_code == 200, r.text
    assert c.post("/v1/libraries/demo/generate", content="{}", headers=J).status_code == 200
    import time
    for _ in range(100):
        if not c.get("/v1/libraries/demo/job").json().get("running"):
            break
        time.sleep(0.05)
    lib = c.get("/v1/libraries/demo").json()
    assert all(ln["langs"]["ja"]["status"] == "picked" for ln in lib["lines"]), lib["lines"]
    assert c.get("/v1/export-presets").status_code == 200
    r = c.post("/v1/libraries/demo/export", content=json.dumps({"preset": "ue5"}), headers=J)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert c.get("/v1/libraries/demo/csv").status_code == 200
    assert c.post("/v1/libraries/nope/settings", content="{}", headers=J).status_code == 404


@pytest.mark.parametrize("ctype", ["", "text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"])
def test_simple_requests_that_skip_the_browser_preflight_are_refused(env, ctype):
    app, c, calls = env
    headers = {"Content-Type": ctype} if ctype else {}
    r = c.post("/v1/engines/qwen/start", content=b"", headers=headers)
    assert r.status_code == 403


def test_csv_import_from_a_web_page_is_refused(env):
    app, c, calls = env
    r = c.post("/v1/libraries/x/import", content=b"id,speaker,text\n1,A,hi\n",
               headers={"Content-Type": "text/csv", "Origin": "http://evil.example"})
    assert r.status_code == 403


# ---------------------------------------------------------------- 敌性评审后补的（2026-12-20）

@pytest.mark.parametrize("text, code", [
    ("¿Dónde está la estación?", "es"), ("Sistemas en línea. Puedo ayudar con eso", "es"),
    ("Bonjour, je suis prêt. C'est parti", "fr"), ("Ciao, sono pronto. Che cosa facciamo", "it"),
    ("Systems online. How can I help you", "en"), ("OK", "en")])
def test_latin_languages_are_told_apart(env, text, code):
    """OpenAI 格式不带语言：以前西、法、意全被当英语念。"""
    app, c, calls = env
    assert app.api_lang("", text) == code


def test_openai_voice_names_work_and_a_character_overrides_them(env):
    app, c, calls = env
    r = c.post("/v1/audio/speech", content=json.dumps({"input": "hi", "voice": "alloy", "response_format": "wav"}),
               headers=J)
    assert r.status_code == 200 and calls[-1].voice == "Ryan"
    post(c, {"text": "hi", "lang": "en", "voice": "nova"})
    assert calls[-1].voice == "Serena"
    app.save_characters(app.load_characters() + [{"id": "c2", "name": "alloy", "lang": "en-qwen", "voice": "Aiden", "seed": 3}])
    app._cache.clear() if hasattr(app, "_cache") else None
    post(c, {"text": "hi", "lang": "en", "voice": "alloy"})
    assert calls[-1].character == "c2"


def test_pcm_is_raw_24khz_16bit(env):
    """以前回的是带文件头的 wav，采样率也不一定是 24 kHz：照 OpenAI 的 pcm 读就是噪音或变调。"""
    app, c, calls = env
    r = c.post("/v1/audio/speech", content=json.dumps({"input": "hi", "voice": "ryan", "response_format": "pcm"}),
               headers=J)
    assert r.status_code == 200 and r.content[:4] != b"RIFF"
    assert len(r.content) == 2 * 2400          # 假音频：0.1 秒 24 kHz → 2400 个 16 位样本


def test_settings_refuse_unknown_speakers_and_title_keeps_the_path(env):
    app, c, calls = env
    c.post("/v1/libraries/demo/import", content="id,speaker,text\nl1,Anna,hi\n".encode(),
           headers={"Content-Type": "text/csv", "X-Filename": "demo.csv", "X-Lang": "ja-qwen"})
    r = c.post("/v1/libraries/demo/settings", content=json.dumps({"cast": {"Ana": {"voice": "Ryan"}}}), headers=J)
    assert r.status_code == 400 and "Ana" in r.json()["detail"] and "Anna" in r.json()["detail"]
    r = c.post("/v1/libraries/demo/settings", content=json.dumps({"title": "Chapter 1"}), headers=J)
    assert r.status_code == 200
    assert c.get("/v1/libraries/demo").json()["name"] == "Chapter 1"


# ---------------------------------------------------------------- 消息语言

def test_errors_are_english_by_default_and_follow_accept_language(env):
    app, c, calls = env
    body = {"text": "hi", "lang": "en", "voice": "nobody"}
    en = post(c, body).json()["detail"]
    assert en.startswith("Can't find the voice") and "Ultron" in en and not any("\u4e00" <= ch <= "\u9fff" for ch in en)
    assert post(c, body, **{"Accept-Language": "zh-CN,zh;q=0.9"}).json()["detail"].startswith("找不到声音")
    assert post(c, body, **{"Accept-Language": "ja"}).json()["detail"].startswith("声「nobody」")


def test_refusals_explain_the_v1_rule_in_english(env):
    app, c, calls = env
    r = c.post("/v1/tts", content=b"{}", headers={"Content-Type": "text/plain"})
    assert r.status_code == 403 and "application/json" in r.json()["detail"] and "Origin" in r.json()["detail"]
    r = c.post("/v1/tts", content=b"{}", headers={**J, "Origin": "http://evil.example"})
    assert r.json()["detail"] == "Requests from other web pages are not accepted"


def test_the_window_api_keeps_chinese_messages(env):
    """界面自己会翻译；/api 的消息照旧是中文原文（界面拿它当词典的键）。"""
    app, c, calls = env
    r = c.post("/api/tts", content=b"{}", headers=J)
    assert r.json()["detail"] == "缺少 X-Shengfang 请求头"
