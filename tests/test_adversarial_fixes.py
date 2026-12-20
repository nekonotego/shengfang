"""对抗性评审找出来的那些洞，各留一个回归测试：python -m pytest tests/test_adversarial_fixes.py

和别的测试一样，在临时目录里复制一份程序跑，不碰真实的 outputs、scripts、characters.json。
"""
import importlib
import io
import os
import shutil
import sys
import zipfile

import numpy as np
import pytest
import soundfile as sf

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = {"X-Shengfang": "1"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for f in ("app.py", "script_lib.py", "audio_post.py", "subs.py", "voice_check.py", "index.html", "i18n.js"):
        shutil.copy(os.path.join(HERE, f), tmp_path / f)
    (tmp_path / "outputs").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    for m in ("app", "script_lib", "audio_post", "subs"):
        sys.modules.pop(m, None)
    app = importlib.import_module("app")
    from fastapi.testclient import TestClient
    return app, TestClient(app.app, base_url="http://127.0.0.1")


def a_wav(app, name="take.wav", seconds=0.5, sr=24000):
    t = np.arange(int(sr * seconds)) / sr
    sf.write(str(app.OUT / name), (0.2 * np.sin(2 * np.pi * 220 * t)).astype("float32"), sr)
    return name


# ---------------------------------------------------------------- 角色的参数范围

@pytest.mark.parametrize("bad", [{"pitch": 99999.0}, {"speed": 1e9}, {"cfg_speaker": 1e9},
                                 {"seed": 10 ** 24}, {"seed": -1}])
def test_character_settings_cannot_leave_the_engines_range(env, bad):
    """角色是用 model_copy 套到 TTSRequest 上的，而 model_copy 不校验：
    这里漏掉的上下界等于整条生成路径都没有上下界（pitch=99999 实测让引擎抛 OverflowError）。"""
    app, c = env
    body = {"name": "坏值", "lang": "ja-qwen", "voice": "design", "seed": 1}
    body.update(bad)
    assert c.post("/api/characters", headers=H, json=body).status_code == 422


def test_nan_never_reaches_a_data_file(env):
    """speed=NaN 以前会被原样写进 characters.json。那不是合法 JSON：Python 还读得回来，
    但 GET /api/characters 从此每次都 500，只能手工改文件才救得回来。"""
    app, c = env
    r = c.post("/api/characters", headers={**H, "Content-Type": "application/json"},
               content='{"name":"NaN","lang":"ja-qwen","voice":"design","seed":1,"speed":NaN}')
    assert r.status_code == 422
    assert not app.CHARACTERS.exists() or "NaN" not in app.CHARACTERS.read_text(encoding="utf-8")
    assert c.get("/api/characters", headers=H).status_code == 200


def test_dump_json_refuses_nan_so_the_file_stays_loadable(env):
    app, _ = env
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        app.write_json(app.CHARACTERS, [{"speed": float("inf")}])
    assert e.value.status_code == 400
    assert not app.CHARACTERS.exists()


def test_project_clips_with_nan_are_rejected_not_stored(env):
    app, c = env
    r = c.post("/api/project", headers={**H, "Content-Type": "application/json"},
               content='{"name":"p","clips":[{"start":NaN}]}')
    assert r.status_code == 400
    assert c.get("/api/projects", headers=H).status_code == 200


# ---------------------------------------------------------------- 导出的规模

def test_zip_and_export_cap_the_entry_count(env):
    """三处导出以前都把整个 zip 拼在内存里：/api/zip 给 5000 条实测 166 MB，
    还要再复制一份给回应。现在条数有上限，zip 本身也落在临时文件里。"""
    app, c = env
    name = a_wav(app)
    many = [{"file": name} for _ in range(app.MAX_ZIP_ENTRIES + 1)]
    assert c.post("/api/zip", headers=H, json={"entries": many}).status_code == 422
    assert c.post("/api/export", headers=H, json={"entries": many, "preset": "raw"}).status_code == 422


def test_zip_still_comes_back_whole(env):
    app, c = env
    name = a_wav(app)
    r = c.post("/api/zip", headers=H, json={"entries": [{"file": name, "name": "a"},
                                                        {"file": name, "name": "b"}]})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert len(z.namelist()) == 2
    assert r.headers["content-length"] == str(len(r.content))


# ---------------------------------------------------------------- 上传与克隆的大小

def test_video_upload_is_capped_and_leaves_nothing_behind(env, monkeypatch):
    app, c = env
    monkeypatch.setattr(app, "MAX_VIDEO_BYTES", 1024)
    r = c.post("/api/video?name=big.mp4", headers=H, content=b"\0" * 4096)
    assert r.status_code == 413
    assert list(app.VIDEO.glob("*big*")) == []      # 半个文件也不许留下


def test_clone_rejects_too_much_audio_in_one_go(env, monkeypatch):
    app, c = env
    monkeypatch.setattr(app, "MAX_CLONE_BYTES", 1024)
    import base64
    blob = base64.b64encode(b"\0" * 2048).decode()
    r = c.post("/api/clone", headers=H, json={"name": "x", "engine": "irodori",
                                              "clips": [{"audio_b64": blob, "filename": "a.wav"}]})
    assert r.status_code == 400 and "合计太大" in r.text


# ---------------------------------------------------------------- 忙碌状态

def test_long_jobs_report_busy_so_closing_the_window_asks_first(env):
    app, c = env
    seen = []
    with app.busy("正在导出音频"):
        seen.append(c.get("/api/busy", headers=H).json())
    assert seen[0] == {"busy": True, "what": "正在导出音频"}
    assert c.get("/api/busy", headers=H).json()["busy"] is False


def test_engine_start_and_stop_refuse_while_something_is_generating(env):
    """换引擎会把正在用的引擎停掉。以前只看台词库任务，试音、身份音频、导出都不算。"""
    app, c = env
    with app.busy("正在合成语音"):
        for path in ("/api/engine/qwen/start", "/api/engine/qwen/stop"):
            r = c.post(path, headers=H)
            assert r.status_code == 409, (path, r.text)
            assert "正在合成语音" in r.text


# ---------------------------------------------------------------- 身份音频与版本清理

def test_identity_clone_is_marked_so_long_speaker_names_still_get_cleaned(env):
    """以前只靠名字结尾「·身份（定声）」认身份音频，而名字被截到 30 字：
    角色名一长后缀就没了，换掉的旧身份音频再也清不掉。"""
    app, _ = env
    p = app.OUT / a_wav(app, "src.wav", seconds=3.5)
    long_name = "ものすごく長い名前のキャラクター" * 2 + "·身份"
    clone = app._make_fixed_clone(p, long_name, "irodori", "text", "code", kind="identity")
    assert len(clone["name"]) == 30 and not clone["name"].endswith("·身份（定声）")
    assert clone["kind"] == "identity"


def test_pruning_takes_deletes_their_audio(env):
    app, c = env
    assert c.post("/api/script", headers=H, json={"name": "lib", "lang": "ja-irodori"}).status_code == 200
    r = c.post("/api/script/lib/import", headers={**H, "X-Filename": "s.txt"},
               content="アンナ：テスト。\n".encode("utf-8"))
    assert r.status_code == 200
    line_id = r.json()["script"]["lines"][0]["id"]
    kept, dropped = a_wav(app, "kept.wav"), a_wav(app, "dropped.wav")
    lib = app.load_script("lib")
    lib["lines"][0]["takes"] = {"ja": [{"file": dropped}, {"file": kept}]}
    lib["lines"][0]["pick"] = {"ja": 1}
    app.save_script(lib)
    r = c.post("/api/script/lib/pick", headers=H, json={"id": line_id, "take": 1, "prune": True})
    assert r.status_code == 200
    assert (app.OUT / kept).exists()
    assert not (app.OUT / dropped).exists()


# ---------------------------------------------------------------- 读盘次数

def test_annotate_reads_each_list_once(env, monkeypatch):
    """annotate 对每个角色 × 每种语言都要查克隆音色和角色清单，以前每查一次读一遍文件。"""
    app, c = env
    assert c.post("/api/script", headers=H, json={"name": "lib", "lang": "ja-irodori",
                                                  "add_languages": ["en", "zh"]}).status_code == 200
    rows = "".join("人物%d：テスト。\n" % i for i in range(8))
    assert c.post("/api/script/lib/import", headers={**H, "X-Filename": "s.txt"},
                  content=rows.encode("utf-8")).status_code == 200
    reads = []
    real = app.read_json_list
    monkeypatch.setattr(app, "read_json_list", lambda path: (reads.append(path.name), real(path))[1])
    assert c.get("/api/script/lib", headers=H).status_code == 200
    assert reads.count("voices_cloned.json") <= 1, reads
    assert reads.count("characters.json") <= 1, reads
