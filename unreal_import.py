# -*- coding: utf-8 -*-
"""Shengfang -> Unreal Engine 5: import the exported line library in one step.

Run inside the Unreal Editor (Python Editor Script Plugin enabled, which it is by default):
    Tools > Execute Python Script... > pick this file in the unzipped export folder.

What it creates, under /Game/Shengfang/<library>/ (change ROOT below if you like):
  Audio/SW_<line id>          SoundWave per line, first language of the library
  Voices/DV_<speaker>         DialogueVoice per speaker
  Dialogue/DW_<line id>       DialogueWave per line: spoken text = the line,
                              context = its speaker's DialogueVoice -> its SoundWave
  /Game/L10N/<culture>/Shengfang/<library>/Audio/SW_<line id>
                              the other languages as localized assets of the same SoundWave
                              (UE swaps them in when the game runs in that culture)

Running it again updates the same assets (re-imports audio, rewrites text), so it is safe to run
after every export. If this engine version won't let Python fill in a DialogueWave, the SoundWaves
are still imported and the log says what was skipped.

Reads manifest.csv and shengfang_unreal.json from the folder this script is in.
"""
import csv
import json
import os
import re

import unreal

ROOT = "/Game/Shengfang"
CULTURE = {"zh": "zh-Hans"}          # Shengfang language code -> UE culture; the rest are the same


def asset_name(prefix, raw, fallback):
    s = re.sub(r"[^A-Za-z0-9_]", "_", raw or "").strip("_")
    return prefix + (s if s else fallback)


def log(msg):
    unreal.log("[Shengfang] " + msg)


def warn(msg):
    unreal.log_warning("[Shengfang] " + msg)


def here():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:                                   # some editor versions run the file without __file__
        return os.getcwd()


def import_wav(path, dest, name):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", path)
    task.set_editor_property("destination_path", dest)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", True)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    paths = list(task.get_editor_property("imported_object_paths") or [])
    return unreal.load_asset(paths[0]) if paths else None


def get_or_create(name, folder, cls, factory):
    path = folder + "/" + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.load_asset(path)
    return unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, cls, factory)


def fill_dialogue_wave(dw, text, voice, wave):
    ctx = unreal.DialogueContext()
    ctx.set_editor_property("speaker", voice)
    mapping = unreal.DialogueContextMapping()
    mapping.set_editor_property("context", ctx)
    mapping.set_editor_property("sound_wave", wave)
    dw.set_editor_property("spoken_text", text)
    dw.set_editor_property("context_mappings", [mapping])


def main():
    base = here()
    with open(os.path.join(base, "shengfang_unreal.json"), encoding="utf-8") as f:
        info = json.load(f)
    with open(os.path.join(base, "manifest.csv"), encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    lib = asset_name("", info.get("library", ""), "Library")
    native = info["native"]
    folder = ROOT + "/" + lib
    voices, made, localized, skipped, dw_failed = {}, 0, 0, [], None

    for r in rows:                                       # the file name (without extension) is the asset name
        r["asset"] = os.path.splitext(os.path.basename(r["file"]))[0]
    for r in rows:
        if r["lang"] != native:
            continue
        sw = import_wav(os.path.join(base, r["file"]), folder + "/Audio", asset_name("SW_", r["asset"], "Line"))
        if not sw:
            skipped.append("%s: import failed" % r["id"])
            continue
        made += 1
        if dw_failed:
            continue
        try:
            spk = r["speaker"] or "Narrator"
            if spk not in voices:
                voices[spk] = get_or_create(asset_name("DV_", spk, "Speaker%02d" % (len(voices) + 1)),
                                            folder + "/Voices", unreal.DialogueVoice, unreal.DialogueVoiceFactory())
            dw = get_or_create(asset_name("DW_", r["asset"], "Line"), folder + "/Dialogue",
                               unreal.DialogueWave, unreal.DialogueWaveFactory())
            fill_dialogue_wave(dw, r["text"], voices[spk], sw)
            unreal.EditorAssetLibrary.save_loaded_asset(dw)
        except Exception as e:                          # noqa: BLE001 - keep importing audio either way
            dw_failed = "%s: %s" % (type(e).__name__, e)
            warn("DialogueWaves skipped (%s). SoundWaves are still imported." % dw_failed)
    for v in voices.values():
        if v:
            unreal.EditorAssetLibrary.save_loaded_asset(v)

    for r in rows:
        if r["lang"] == native:
            continue
        culture = CULTURE.get(r["lang"], r["lang"])
        dest = "/Game/L10N/%s/Shengfang/%s/Audio" % (culture, lib)
        if import_wav(os.path.join(base, r["file"]), dest, asset_name("SW_", r["asset"], "Line")):
            localized += 1
        else:
            skipped.append("%s (%s): import failed" % (r["id"], r["lang"]))

    log("%d lines imported to %s, %d localized SoundWaves, %d speakers%s."
        % (made, folder, localized, len(voices), "" if not dw_failed else ", DialogueWaves skipped"))
    for s in skipped:
        warn(s)


main()
