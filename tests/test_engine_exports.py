"""UE5 和 Ren'Py 导出：zip 里的东西、Ren'Py 的 id 工具、UE 导入脚本（用假的 unreal 模块跑一遍）。"""
import csv
import importlib
import io
import json
import os
import sys
import types
import zipfile

import soundfile as sf

from test_script_api import H, LOC, _fake_long, env, wait_job  # noqa: F401  (env 是 fixture)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import renpy_add_ids as rai  # noqa: E402


def _loc_library(c, app, monkeypatch, calls):
    """两句日语都生成、选定；英文那句用身份音频生成。"""
    _fake_long(app, monkeypatch, calls)
    c.post("/api/script/loc/import", headers={**H, "X-Filename": "loc.csv", "X-Lang": "ja-irodori"}, content=LOC.encode())
    c.post("/api/script", headers=H, json={"file": "loc", "cast": {"アンナ": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/loc/generate", headers=H, json={})
    wait_job(c, "loc")
    assert c.post("/api/script/loc/identity", headers=H, json={"speaker": "アンナ"}).status_code == 200
    c.post("/api/script/loc/generate", headers=H, json={})
    wait_job(c, "loc")


def test_renpy_export_layout_ogg_and_helpers(env, monkeypatch):
    app, c, calls = env
    _loc_library(c, app, monkeypatch, calls)
    r = c.post("/api/script/loc/export", headers=H, json={"preset": "renpy", "ui_lang": "en"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"game/voice/anna_001.ogg", "game/voice/anna_002.ogg", "game/tl/english/voice/anna_001.ogg",
            "game/shengfang_voice.rpy", "voice_ids.csv", "renpy_add_ids.py", "manifest.csv"} <= names
    info = sf.info(io.BytesIO(z.read("game/voice/anna_001.ogg")))
    assert info.format == "OGG" and info.channels == 1 and info.samplerate == 48000
    assert 'config.auto_voice = "voice/{id}.ogg"' in z.read("game/shengfang_voice.rpy").decode()
    ids = list(csv.DictReader(io.StringIO(z.read("voice_ids.csv").decode("utf-8-sig"))))
    assert [(r["id"], r["text"]) for r in ids] == [("anna_001", "おはよう、今日は早いね。"), ("anna_002", "行こう。")]
    note = z.read("export-notes.txt").decode()
    assert "renpy_add_ids.py" in note and "english" in note


def test_ue5_export_ships_import_script_and_native_language(env, monkeypatch):
    app, c, calls = env
    _loc_library(c, app, monkeypatch, calls)
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/loc/export", headers=H, json={"preset": "ue5"}).content))
    assert {"unreal_import.py", "shengfang_unreal.json", "ja/anna_001.wav", "en/anna_001.wav"} <= set(z.namelist())
    assert json.loads(z.read("shengfang_unreal.json"))["native"] == "ja"
    assert "unreal_import.py" in z.read("导出说明.txt").decode()
    # 其他预设不带这些
    z2 = zipfile.ZipFile(io.BytesIO(c.post("/api/script/loc/export", headers=H, json={"preset": "wwise"}).content))
    assert not {"unreal_import.py", "renpy_add_ids.py"} & set(z2.namelist())


def test_renpy_add_ids_matches_text_and_keeps_everything_else():
    pool = {rai.norm("おはよう、今日は早いね。"): ["anna_001"], rai.norm("はい。"): ["a_1", "a_2"]}
    src = ('label start:\n'
           '    scene bg room\n'
           '    a "{b}おはよう{/b}、今日は 早いね。"  # 挨拶\n'
           '    a happy "はい。" with dissolve\n'
           '    "はい。"\n'
           '    a "はい。"\n'
           '    a "もう id ある。" id keep_me\n'
           '    menu:\n'
           '        "はい。":\n'
           '            jump x\n'
           '    $ a = "はい。"\n')
    new, added, missing = rai.add_ids(src, pool)
    lines = new.splitlines()
    assert lines[2] == '    a "{b}おはよう{/b}、今日は 早いね。" id anna_001  # 挨拶'
    assert lines[3] == '    a happy "はい。" with dissolve id a_1'
    assert lines[4] == '    "はい。" id a_2'
    assert lines[5] == '    a "はい。"' and missing == ["はい。", "もう id ある。"][:1]
    assert lines[6].endswith("id keep_me") and lines[8] == '        "はい。":' and lines[10] == '    $ a = "はい。"'
    assert added == 3


def _fake_unreal(log):
    u = types.ModuleType("unreal")
    assets = {}

    class Obj:
        def __init__(self, path, cls=None):
            self.path, self.cls, self.props = path, cls, {}

        def set_editor_property(self, k, v):
            self.props[k] = v

        def get_editor_property(self, k):
            return self.props.get(k)

    class AssetImportTask(Obj):
        def __init__(self):
            super().__init__("")

    class Tools:
        def import_asset_tasks(self, tasks):
            for t in tasks:
                assert os.path.isfile(t.props["filename"])
                p = t.props["destination_path"] + "/" + t.props["destination_name"]
                assets[p] = Obj(p, "SoundWave")
                t.props["imported_object_paths"] = [p]

        def create_asset(self, name, folder, cls, factory):
            p = folder + "/" + name
            assets[p] = Obj(p, cls)
            return assets[p]

    u.AssetImportTask = AssetImportTask
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=lambda: Tools())
    u.EditorAssetLibrary = types.SimpleNamespace(does_asset_exist=lambda p: p in assets,
                                                 save_loaded_asset=lambda a: True)
    u.load_asset = lambda p: assets.get(p)
    u.DialogueVoice, u.DialogueWave = "DialogueVoice", "DialogueWave"
    u.DialogueVoiceFactory = u.DialogueWaveFactory = lambda: None
    u.DialogueContext = u.DialogueContextMapping = lambda: Obj("")
    u.log = u.log_warning = log.append
    return u, assets


def test_unreal_import_script_with_fake_unreal(env, monkeypatch, tmp_path):
    app, c, calls = env
    _loc_library(c, app, monkeypatch, calls)
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/loc/export", headers=H, json={"preset": "ue5"}).content))
    out = tmp_path / "ue"
    z.extractall(out)
    log = []
    fake, assets = _fake_unreal(log)
    monkeypatch.setitem(sys.modules, "unreal", fake)
    code = compile((out / "unreal_import.py").read_text(encoding="utf-8"), str(out / "unreal_import.py"), "exec")
    exec(code, {"__file__": str(out / "unreal_import.py"), "__name__": "__main__"})
    lib = "loc"
    assert f"/Game/Shengfang/{lib}/Audio/SW_anna_001" in assets
    assert f"/Game/L10N/en/Shengfang/{lib}/Audio/SW_anna_001" in assets
    dw = assets[f"/Game/Shengfang/{lib}/Dialogue/DW_anna_002"]
    assert dw.props["spoken_text"] == "行こう。"
    m = dw.props["context_mappings"][0]
    assert m.props["sound_wave"] is assets[f"/Game/Shengfang/{lib}/Audio/SW_anna_002"]
    assert m.props["context"].props["speaker"].path == f"/Game/Shengfang/{lib}/Voices/DV_Speaker01"   # アンナ 不是 ASCII
    assert "2 lines imported" in log[-1] and "1 localized" in log[-1]
