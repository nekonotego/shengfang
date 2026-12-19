# 声坊 Shengfang

**Free, offline voice acting for games and other projects with a lot of lines.** Import your
script, give each character a voice, and get speech that sounds like a person talking, in seven
languages, from your own GPU. Every model it uses allows commercial use, so you can ship what
you make.

[![Latest release](https://img.shields.io/github/v/release/nekonotego/shengfang)](https://github.com/nekonotego/shengfang/releases/latest)
[![Tests](https://github.com/nekonotego/shengfang/actions/workflows/tests.yml/badge.svg)](https://github.com/nekonotego/shengfang/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/github/license/nekonotego/shengfang)](LICENSE)
![Windows 10/11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4)

**[Download for Windows](https://github.com/nekonotego/shengfang/releases/latest)** · **[Listen to samples](https://nekonotego.github.io/shengfang/)** ·
[Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) ·
[中文](README.zh-CN.md) · [日本語](README.ja.md)

https://github.com/user-attachments/assets/859c7307-3a40-4efe-8aa5-1f0fb283cf99

*Unedited output from 0.3.3 on a laptop RTX 5060: the same characters in Japanese, English and Chinese. With sound; more on the [listening page](https://nekonotego.github.io/shengfang/).*

Japanese and Chinese each get a dedicated engine (Irodori-TTS, with laughs and sighs, and
CosyVoice 3); English, Korean, French, Spanish and Italian use Qwen3-TTS. It was built for game
dialogue: hundreds of lines, many characters, several languages, rewritten again and again. The
same workflow fits anything where one voice has to stay the same person across many lines:
video and animation dubbing, audiobooks and audio drama, e-learning, YouTube narration.
Everything runs on your own machine: no API keys, no cloud, no per-character billing, and
nothing you type or record leaves the computer.

![The line library: a script with two characters in three languages, every line with its status, takes and delivery](assets/screenshots/line-library.png)

## Why use it

- **Rewrite as often as you like.** Scripts change constantly, and cloud services
  bill every regeneration. Here it runs on your GPU: no per-character cost, no quota.
- **Your script and your voice stay private.** Unreleased dialogue, lore and your own
  recordings never leave the machine; after the one-time model download it works offline.
- **It sounds like a person.** Each language gets the engine that does it best —
  Irodori-TTS for Japanese (laughs and sighs included), CosyVoice 3 for Chinese, and Qwen3-TTS
  for English, Korean, French, Spanish and Italian.
- **The same character keeps the same voice.** Save a voice you like as a character and
  every later line is that same speaker, not a new random one.
- **It goes all the way to where the audio is used.** Import a script into a line library where
  every line has an ID and the exported file is named after it; re-import an edited script and
  only the changed lines need redoing. For games: export at the sample rate, bit depth,
  channels and loudness UE5, Unity, Wwise or FMOD expect, or straight into Unreal or Ren'Py.
  For video: subtitles (`.srt`, `.vtt`) per line, a timeline to place lines against your
  footage, and a mixed track or the video with the voice muxed in.
- **Safe to ship.** Only models whose licences allow commercial use are included, so what
  you generate can go into a game, video or book you sell.
- **The hard part of installing is done.** Each engine lives in its own environment with
  the versions that work on recent NVIDIA cards and Windows 11; one click on the Engines
  page installs it.

## How it compares

There are other free, local voice tools. The largest is
[VoiceStudio](https://github.com/debpalash/VoiceStudio), which covers far more ground than
Shengfang: macOS and Linux as well as Windows, dozens of engines and hundreds of languages,
dictation and transcription, and a full pipeline that takes a finished video, translates it and
dubs it. If that is what you need, use it.

Shengfang does less, and is built for a different job:

| | Shengfang | VoiceStudio (December 2026) |
|---|---|---|
| Starting point | a script: every line has an ID, status and takes | a video, a text box or an audio file |
| Commercial use | every model it installs by default allows it | the default engine (OmniVoice) is non-commercial; its own model inventory clears no model for commercial use yet; a paid Pro build includes a licence for client work |
| App licence | MIT | AGPL-3.0 |
| Game engines | exports for UE5 (with an import script), Unity, Wwise, FMOD and Ren'Py | none mentioned in its docs |
| Japanese / Chinese / English | a dedicated engine each, with laughs and sighs in Japanese | one default multilingual engine, others optional |
| Platforms | Windows only | macOS, Windows, Linux, mobile preview, Docker |
| Video | per-line subtitles, a timeline, a mixed track or muxed video | automatic transcription, translation and timing fit from the original video |

In short: if you have a script with many characters and plan to sell the result, Shengfang is
the safer fit. If you start from a video, or need a Mac, VoiceStudio does more. The VoiceStudio
column comes from its README and
[model inventory](https://github.com/debpalash/VoiceStudio/blob/main/docs/licensing/model-inventory.md)
as of December 2026; check them for changes.

## What you need

| | |
|---|---|
| OS | **Windows 10 / 11 only** (no macOS, no Linux) |
| GPU | **NVIDIA** with a driver that supports CUDA 12.8 (tested; **8 GB VRAM is enough**). **AMD** Radeon and **Intel** Arc: experimental, see [GPU support](#gpu-support). No GPU: every engine still runs on the CPU, slowly |
| Disk | about 18 GB for the three standard engines, plus about 4.5 GB the first time Qwen3-TTS clones a voice (it does for English lines of a three-language character). The optional Chatterbox adds about 3.3 GB. Each engine is optional — install only the languages you need |
| Network | only for the first launch and for downloading engines; after that it works offline |
| Python | not needed for the release download. Only on PCs with Smart App Control turned on, install a signed Python from python.org (see [Install notes](#install-notes-or-why-the-setup-scripts-look-the-way-they-do)) |

Without a supported GPU the engines run on the CPU. They still sound like a person, but each
line takes one to two minutes instead of seconds. Details are under [Requirements](#requirements).

**Sound effects and music: coming soon.** Earlier versions generated both, and both were
removed: the sound-effect model is licensed for non-commercial use only, and the music model
pinned an old torch on Windows and took about 17 GB on its own
([THIRD_PARTY.md](THIRD_PARTY.md) has the details). They'll come back once there are models
whose licences allow commercial use; the timeline already has tracks waiting for them.

> **Status:** works, used daily by its author, rough around the edges. **Windows only** —
> macOS and Linux are not supported — and the engines are tested on NVIDIA GPUs (AMD and Intel are experimental). All four engines are under licences that permit commercial use; read
> [THIRD_PARTY.md](THIRD_PARTY.md) for the watermark and voice-cloning conditions they carry.

## What it does

- **Speech** — Japanese and Chinese each have a dedicated engine; English, Korean, French,
  Spanish and Italian use Qwen3-TTS. English moved from Chatterbox to Qwen3-TTS in v0.3.3:
  in a blind test of six lines Qwen3 won 11 of 12 comparisons and generates 3–4× faster, and
  Resemble AI stopped maintaining Chatterbox in August 2026. Chatterbox stays available as an
  optional engine. Per-voice control over speed, emotion, tempo and pitch.
  Japanese gets a reading preview and a user dictionary, so you can fix names the model
  mispronounces.
- **Characters** — every generation records its seed, so a voice you like can be saved as a
  named character and reused. Without this, description-based voices invent a new speaker on
  every run: the same line twice gives two different people.
- **Voice cloning** — from a handful of your own short clips. (Your voice, or one you have
  permission to use. See the ethics note in THIRD_PARTY.md.)
- **Voice mixing** — blend built-in voices into a new one.
- **Line library** — import a script (paste "Name: line" text, a CSV, or a Yarn Spinner
  strings table). Every line gets a stable ID (`anna_001`, or the ID already in your CSV), and
  exported files are named after it, so a dialogue system can find them. Each line shows its
  state: to generate, needs redo (the text, the delivery note or the character's voice changed),
  not picked, picked. Generate only what is needed, ask for extra takes of one line, play a line
  between its neighbours, and export the picked takes as a zip with a `manifest.csv`. Lines
  that are not ready are listed in the zip rather than silently left out. Every line of a
  character uses the character's seed, so the voice stays the same person from line to line.
  Extra takes change the seed; with a Qwen3 voice designed from a text description that gives a
  different person, so those characters get one take until you press **Lock voice**, which turns
  their longest picked line into a reference clip. `sfbuild.py` does the export from the
  command line (see below).
  - **Several languages, one voice.** Add English or Chinese next to the original Japanese
    (or any other order). Each character reads a ten-second *identity clip* once; every other
    language clones it, so the same character sounds like the same person in each language.
  - **Performance per line.** Emotion, intensity and speed for a line, and pauses written into
    the text as `[0.5s]`. Each engine gets the cue in the form it understands.
  - **Subtitles and timing.** Exports can carry a `.srt`, `.vtt` and `.json` per line, with
    per-character timing and 2D mouth shapes (A I U E O and closed), for subtitle systems and
    lip flaps. Needs the optional *Align & check* component (about 3.5 GB of models); without it you get
    one subtitle per line.
  - **Listening check.** With the same component installed, every new take is transcribed and
    compared with the script by pronunciation. Takes that drop words, repeat themselves or read
    the stage direction aloud are flagged *may be misread* before you export them.
  - **Keyboard.** ↑ ↓ move between lines, Space plays, 1–9 picks a take, Enter edits the line,
    Ctrl+Enter saves.
- **Export for a game engine** — convert to what UE5, Unity, Wwise or FMOD expect (sample
  rate, bit depth, mono) and align every clip to one loudness target measured per
  ITU-R BS.1770-4, the same standard those engines use, so nothing needs re-levelling after
  import. Files are named from a pattern you control.
- **Straight into Unreal or Ren'Py** (line library export). The UE5 export includes
  `unreal_import.py`: run it in the editor (Tools > Execute Python Script) and it imports the
  audio, creates a DialogueVoice per speaker and a DialogueWave per line, and puts the other
  languages in `L10N` folders as localized assets; run it again after re-exporting to update.
  The Ren'Py export is Ogg Vorbis laid out for the `game` folder (`voice/<id>.ogg`, other
  languages in `tl/<language>/voice/`) with a `.rpy` that turns on automatic voice, and
  `renpy_add_ids.py` adds the matching `id` to each line of your script (preview first, then
  `--write`; every changed file keeps a `.bak`). The Unreal script has been tested against a stand-in for
  the editor API, not yet inside Unreal itself.
- **Timeline** — import a video, drop clips onto the track, drag them
  into position and preview against the picture. Clips draw their own waveform, so you can
  see where the sound actually is instead of guessing. Generate new speech from a panel
  beside the timeline — what you make lands on the playhead without leaving the page. Projects save and reopen, and an autosave restores
  whatever you had when you last closed the app. Export a mixed WAV, or — if `ffmpeg` is on
  PATH — a copy of the video with the audio muxed in.
- **Engines tab** — install each engine with a button; the installer log streams into the page.

Four tabs, opening on the line library: 台词库 (line library) / 试音 (voice lab) /
对轨 (timeline) / 引擎 (engines). Everything you have generated is in the History drawer at the
bottom of the sidebar, which is also where clips are exported for a game engine. The interface
switches between Chinese, English and Japanese from the language menu under it; this README and
the getting-started notes come in the same three languages.

### Exporting from the command line

With Shengfang running, `sfbuild.py` exports a line library into a folder — handy in a build
script. It uses only the Python standard library.

```
python sfbuild.py chapter1                          # export the library named chapter1 (UE5 preset)
python sfbuild.py dialogue.csv --generate           # import or update the script, generate what is missing, export
python sfbuild.py chapter1 --preset unity --out D:\Game\Assets\VO
python sfbuild.py chapter1 --langs en,zh --subtitles  # only English and Chinese, with subtitles and timing
```

It exits with 2 if some lines were not exported (the reasons are in `导出说明.txt` in the output
folder); pass `--allow-missing` to accept that.

## Requirements

| | |
|---|---|
| OS | Windows 10 / 11 only (AMD needs Windows 11). macOS and Linux are not supported: the setup and launch scripts are Windows-specific. `start.command` is an old macOS launcher kept for reference; it has never been tested with the current engines. |
| GPU | NVIDIA with CUDA 12.8 support (AMD and Intel: see [GPU support](#gpu-support)). 8 GB VRAM is enough: only one engine stays
        resident at a time, and the heaviest (Qwen3-TTS) peaks around 4.7 GB while generating.
        Developed on an RTX 5060 Laptop (sm_120, 7.9 GB). |
| Disk | about 18 GB with the three standard engines installed, models included. Qwen3-TTS voice cloning downloads one more model (the Base model, about 4.5 GB) the first time it is used |
| Python | Not needed for the release: `Shengfang.exe` fetches its own on first launch. On a PC with Smart App Control enforcing, install the signed Python 3.10 and 3.12 from python.org and use `start.bat` instead (see the install notes below). From source: 3.10+; the setup scripts build their own isolated environments |

Without a GPU the four engines run on the CPU. On the development laptop one test line took
about one to two minutes on the CPU, loading included (Chatterbox 66 s, CosyVoice 99 s,
Qwen3-TTS 114 s, Irodori-TTS 126 s). Kokoro is the fast CPU option for checking timing.

## GPU support

The setup scripts look at the graphics card and install the matching PyTorch (`_gpusel.bat`
decides, `_torch.bat` installs).

| GPU | Status | What gets installed | Notes |
|---|---|---|---|
| NVIDIA | Supported, tested | PyTorch 2.10 (CUDA 12.8), Python 3.10 | Qwen3-TTS gets CUDA Graphs (about 11x faster) only here |
| AMD Radeon | **Experimental** | AMD's PyTorch for Windows (ROCm 7.2.1): PyTorch 2.9.1, Python 3.12 | Windows 11 and AMD driver 26.2.2 or newer. AMD lists RX 9070 / 9070 XT / 9060 XT, Radeon AI PRO R9700, RX 7700, RX 7900 XTX, Radeon PRO W7900 and Ryzen AI Max |
| Intel Arc | **Experimental** | PyTorch 2.10 (XPU), Python 3.10 | Arc A/B series and Core Ultra with Arc graphics. CosyVoice 3 runs on the CPU here: its GPU code is CUDA-only |
| None | Works, slow | PyTorch 2.10 (CPU) | About one to two minutes per line |

"Experimental" means the code paths are written from AMD's and Intel's install guides but have
never run on a real AMD or Intel card. What was checked on the NVIDIA development machine:

- the card detection, against nine real card names (integrated Radeon and Intel UHD graphics
  correctly fall back to the CPU);
- installing AMD's and Intel's PyTorch through the scripts;
- all four engines on Python 3.12 with PyTorch 2.9.1, the versions AMD ships, running on the CPU.
  CosyVoice 3 and Irodori-TTS pin a few packages that have no Python 3.12 build for Windows;
  `py312-overrides.txt` swaps in newer versions that do;
- all four engines on the CPU, and on the NVIDIA GPU as before.

AMD's PyTorch crashes on import on a PC without a supported Radeon, which is why the detection
only picks AMD for the cards above. **If you have an AMD or Intel card, please try it and open
an issue with what happened** — that is the missing step.

To override the detection, set `SHENGFANG_GPU` to `nvidia`, `amd`, `intel` or `cpu` before
running a setup script. To run the engines on the CPU even with a GPU present, set
`SHENGFANG_DEVICE=cpu`. To switch an engine to another GPU type, delete its environment folder
(`.venv-qwen`, `.venv-chatterbox`, `cosyvoice\.venv` or `irodori\.venv`) and run its setup again.

## Install

**From a release:** on the [Releases page](https://github.com/nekonotego/shengfang/releases),
download the folder (or the installer, below) attached to a release, unzip it anywhere you like,
and double-click `Shengfang.exe`. Releases without an attached build are source snapshots: use
the "From source" steps for those. Nothing else is required — not even Python. On first launch a small window
walks through preparing the environment: it installs `uv` if the machine does not have it,
fetches its own Python, and installs the dependencies, then the app opens. That first run
needs a network connection and takes a few minutes; every launch after that is immediate and
works offline.

The folder is about 11 MB because it ships no models. Speech engines are downloaded later,
from the app's own 引擎 (Engines) tab — take only the ones you need.

**From source:**

```
git clone https://github.com/nekonotego/shengfang.git
cd shengfang
start.bat            # finds any Python, hands off to launcher.py
```

There is also an installer, `Shengfang-Setup-<version>.exe`: double-click, next, done. It
goes to `%LOCALAPPDATA%\Programs\Shengfang`, so it never asks for admin rights, adds a Start
menu entry, and uninstalls cleanly — including the multi-gigabyte engine folders, while
leaving your generated audio and cloned voices alone.

To produce either one yourself: `python build_exe.py` makes `Shengfang.exe` with PyInstaller,
and the release folder is that exe plus the application's own source files (`app.py`,
`index.html`, `i18n.js`, `tts_worker.py`, `audio_post.py`, the setup scripts and the docs) — the
launcher reads `app.py`, `index.html` and the rest from beside the exe rather than bundling
them, so they have to travel together. `installer.iss` then builds the installer with
[Inno Setup 6](https://jrsoftware.org/isdl.php) (`winget install JRSoftware.InnoSetup`,
then `ISCC.exe installer.iss`); it takes the whole release folder with a wildcard, so the
file list is maintained in one place and cannot drift out of sync again.

Then open the **引擎 (Engines)** tab and click Install on the ones you want. Each engine is a
separate multi-gigabyte download, so take only what you need — the tab shows what each one is
for, how big it is, and streams the installer log while it runs. You can keep using the rest of
the app while an engine downloads.

| | |
|---|---|
| Irodori-TTS | Japanese — the one worth having |
| CosyVoice 3 | Chinese — Alibaba reports 0.81% CER for the RL weights Shengfang uses; 18 dialects |
| Qwen3-TTS | English, Korean, French, Spanish, Italian — and a fallback for zh/ja |
| Chatterbox | optional English engine — MIT; no longer maintained upstream since August 2026 |

The equivalent scripts (`setup_irodori.bat`, `setup_chatterbox.bat`,
`setup_cosyvoice.bat`, `setup_qwen.bat`) still work if you prefer a console.

```
setup_desktop.bat    # desktop shortcut, no console window
```

`setup_desktop.bat` installs `pywebview` and puts a shortcut on the desktop. After that the
app opens in its own window with its own icon — no browser, no address bar. If pywebview or
the WebView2 runtime is missing it falls back to opening a browser tab, so it always starts.

## Install notes, or: why the setup scripts look the way they do

Every oddity below is there because the plain approach failed on a real machine. If you are
porting this or debugging an install, read this first — it will save you an evening.

**The engines need a Python installed from python.org, not uv's own download.** On Windows 11
with Smart App Control enforcing, an unsigned interpreter is refused outright: the engine
process dies at `CreateProcess` with `WinError 4551, An Application Control policy has blocked
this file`, and nothing in the app's own log explains why. uv's managed CPython builds are
unsigned; the python.org installers are Authenticode-signed by the Python Software Foundation.
So `_pysel.bat` checks `VerifiedAndReputablePolicyState` under
`HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy` and, when the value is 1, tells uv to use
only a system Python and never to download one; `_pyneed.bat` then fails with a link to the
python.org installer instead of silently building an environment that cannot start.

`Shengfang.exe` and the Inno Setup installer are not code-signed, and Smart App Control
refuses to run either of them: both die at `CreateProcess` with the same `WinError 4551`.
Verified on the development machine — the installer never creates its target directory, and
the exe never opens a port. So on a PC with Smart App Control enforcing, the supported route
is a signed Python from python.org plus `start.bat`, not the exe and not the installer.
Signing them would need a code-signing certificate, which this project does not have.

Smart App Control cannot allow a single program, and turning it off is irreversible — Windows
only lets you re-enable it by reinstalling. Installing a signed Python is the cheaper fix, and
it is the one the scripts push you towards.

Expect the first generation after an install to be slower, or to fail once and work on retry.
Smart App Control also screens the unsigned `.pyd` and `.dll` files inside the wheels, and a
freshly written file is blocked until Windows resolves its reputation. Observed on this
machine: `_kaldifst.cp310-win_amd64.pyd` blocked at 07:09:44, the same file loading fine 45
seconds later.

**Chatterbox's own torch pin is overridden too.** `chatterbox-tts` pins `torch==2.6.0`, and
installing it quietly replaces a CUDA build with that version — whose CUDA builds stop at
sm_90, so on a Blackwell card the engine ran on the CPU without saying so. The setup installs
`chatterbox-tts` first and then puts `torch 2.10.0+cu128` back on top. It also pins
`setuptools<81`: the PerTh watermarker imports `pkg_resources`, and without it
`perth.PerthImplicitWatermarker` is silently `None` and the model refuses to load.

**Qwen3-TTS pins `transformers==5.15.1`.** faster-qwen3-tts brings `qwen-tts-hf`, a build of
Qwen3-TTS patched for Transformers 5, and declares `transformers>=5.15.1,<6`. Transformers 5.20
removed `rope_theta` from the config objects that patch reads, and loading dies with
`AttributeError: 'MimiConfig' object has no attribute 'rope_theta'`. It also replaces the
upstream `qwen-tts` package (both provide `qwen_tts`), so the setup uninstalls that first.
The engine warms up once right after loading: the first generation captures the CUDA graphs
and consumes random numbers, so without it the same seed would give a different voice on the
first line than on every later one — which would break characters.

**CosyVoice 3 runs on Python 3.10, not 3.12.** `pyworld` ships no cp312 wheel for Windows, so
pip tries to compile it and stops with *"Microsoft Visual C++ 14.0 or greater is required"*.
Rather than make everyone install several gigabytes of build tools, the script uses 3.10,
which is what CosyVoice targets anyway and which has prebuilt wheels.

**`setuptools` is pinned below 81.** `pkg_resources` was removed after that, and
`cosyvoice.flow.flow_matching` still imports it while loading the model. Without the pin you
get `ModuleNotFoundError: No module named 'pkg_resources'` after a twelve-minute install.

**Build isolation is off, and the environment is seeded first.** `openai-whisper` needs
`pkg_resources` at build time and `pyworld` needs `numpy`, and neither declares it. So the
script installs `setuptools wheel numpy Cython` before `-r requirements.txt` and passes
`--no-build-isolation`.

**CosyVoice's pinned `torch==2.3.1+cu121` is overridden with `2.10.0+cu128`.** cu121 builds
contain kernels up to sm_90. On a Blackwell card (sm_120) every CUDA call dies with
*"no kernel image is available for execution on the device"*. The model itself is fine on
torch 2.10. Check your own card with `torch.cuda.get_arch_list()` before assuming a pin is safe.

**`torchaudio.load` is replaced with a soundfile shim** (in `tts_worker.py`, not in the
CosyVoice checkout, so re-cloning does not undo it). torchaudio 2.10 removed the old backends
and routes `load()` through TorchCodec — `backend="soundfile"` is silently ignored — and
TorchCodec wants separately installed FFmpeg libraries on Windows.

**`<|endofprompt|>` is mandatory for CosyVoice 3.** Its LLM asserts that token 151646 appears
in the text or the prompt text. Omit it and a worker thread dies, after which the vocoder
reports the thoroughly unhelpful *"Kernel size can't be greater than actual input size"*.
Everything before the token is treated as system context; the reference transcript goes after it.

**CosyVoice uses the RL weights, and three files of its download are skipped.** CosyVoice's
code only loads `llm.pt`, so `fetch_cosyvoice.py` downloads the RL version `llm.rl.pt` (Alibaba
reports 0.81% CER against 1.21% for the base LLM; speaker similarity 77.4 against 78.0) and
renames it to `llm.pt`; the base LLM is not downloaded, so the swap costs no extra space.
`llm.variant.txt` records which one is in place. Also skipped: `speech_tokenizer_v3.batch.onnx`
(only used when the `onnx_path` environment variable is set) and
`flow.decoder.estimator.fp32.onnx` (only needed to build a TensorRT engine). Set
`SF_COSY_FULL=1` before running the setup if you want the complete set (the base LLM is then
kept as `llm.base.pt`).

**Irodori-TTS v5 runs on Python 3.10.** Its code asks for 3.12 because of one line (a PEP 695
generic function). Every other engine is on 3.10, and environments on the same Python share one
copy of PyTorch through hardlinks; a 3.12 environment would store a second copy (about 4 GB).
`irodori_compat.py` rewrites that line with `TypeVar` and relaxes `requires-python` right after
the pinned checkout. On NVIDIA the worker loads the author's INT8 weights
(`Irodori-TTS-v5-Small-Quantized/int8-weight-only`, 1.4 GB instead of 4.7 GB): on 12 test lines
it used 2.9 GB of VRAM against 3.8 GB, loaded in 42 s against 108 s, ran at the same speed, and
the speech recogniser heard the same words apart from homophones. Other GPUs and the CPU load the
full weights, which the author has not validated INT8 on. `SF_IRODORI_MODEL` overrides the choice.

**Irodori v5 tags.** Text may carry `[soft giggle]`-style English tags and the seven scoped tags
(`<soft>…</soft>` and so on). The worker keeps tags whole when it splits long text and re-opens a
scoped tag in the next chunk; subtitles, alignment, the misreading check and every other engine
get the text with the tags removed. Emoji inserted by v0.3.1 and earlier are mapped to tags.

**The `.bat` files are ASCII-only on purpose.** Non-ASCII bytes in a batch file are read
through the OEM code page, and on a machine where that is not 936 the mis-decoding can break
quoting and caret continuations — one earlier script failed with `'ller' is not recognized`.
Anything that needs non-ASCII text, including the Chinese desktop-shortcut name, lives in a
`.py` file instead (`make_shortcut.py`, `fetch_cosyvoice.py`, `build_exe.py`).

**Engines do not share a torch copy unless they match exactly.** `uv` hardlinks wheels out of
its cache, but only an identical Python minor version *and* identical torch build hit the same
cache entry — cp310 and cp312 wheels are different files. Clearing the uv cache also breaks
sharing for environments that were already built, because their files stop pointing at any
cache entry and cannot be re-linked after the fact.

## How it is put together

```
launcher.py      first-run bootstrap with a progress window; becomes Shengfang.exe
projects/        saved timelines (JSON) — gitignored, they are yours
main.py          desktop entry — serves the backend in a thread, opens a native window
app.py           FastAPI backend: routing, voices, history, engine supervision
index.html       the whole interface, one file, no build step
i18n.js          interface translations (Chinese is the source text; English and Japanese)
tts_worker.py    speech engines (Irodori / Chatterbox / CosyVoice 3 / Qwen3), each in its own
                 process + venv
audio_post.py    loudness (ITU-R BS.1770-4), fades and game-engine export
```

Keyboard, on the timeline: space plays and pauses, Home rewinds, Delete removes the selected
clip, arrow keys nudge it by 0.1 s (1 s with Shift).

Each engine lives in its own virtual environment and its own process, talking to the backend
over localhost HTTP. They have incompatible dependency trees, and this way one engine
crashing cannot take the app down. Because 8 GB of VRAM only fits one of them at a time,
starting an engine stops the others.

## Speed

Measured on an RTX 5060 Laptop (8 GB), November–December 2026:

| | first load | per generation |
|---|---|---|
| Japanese (Irodori v5-Small, INT8) | about 45 s | about 2.5× the length of the audio (40 sampling steps) |
| English (Qwen3-TTS) | about 45–80 s | about 0.5–0.7× the length of the audio |
| Chinese (CosyVoice 3) | about 3.5 min | first line about 7× the audio length (warm-up included; later lines not measured yet) |
| Korean / French / Spanish / Italian (Qwen3-TTS) | about 30 s | about 1.3× real-time |
| English (Chatterbox, optional) | about 2 min | about 2–5× the length of the audio |

Memory and disk, measured on the same machine in December 2026 (v0.3.1; Irodori in v0.3.2). VRAM is the peak while
generating one line, on top of what other programs use; disk is the engine's environment plus its
models if you install only that engine (engines installed together share some files). The Engines
page shows the same numbers.

| | VRAM | disk |
|---|---|---|
| Irodori-TTS | about 3.6 GB | about 6.8 GB |
| CosyVoice 3 | about 3.5 GB | about 11 GB |
| Qwen3-TTS | about 4.7 GB | about 9.1 GB (17.5 GB once preset, description and cloning have all been used) |
| Align & check | about 3.6 GB | about 8.8 GB |
| Chatterbox (optional) | about 3.4 GB | about 8.0 GB |

Qwen3-TTS runs through [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts),
which replays each decoding step as a captured CUDA graph. Same weights, same output quality;
on this machine it went from 0.11× to 1.3× real-time — a five-second French line dropped from
42 seconds to 3.8. The first line after loading an engine is slower while it warms up. That is fine for a handful
of lines and tedious for a long script.

## Privacy

Nothing is uploaded. Models are downloaded once from Hugging Face during setup and then run
offline. Your reference recordings (`refs/`), cloned voices and user dictionary stay on disk
and are excluded from git by `.gitignore` — check it before you push a fork.

**Other web pages cannot drive it.** The backend listens on 127.0.0.1 only, but that alone does
not stop a page you have open in your browser from sending requests to it. So the backend also
rejects any request whose `Host` is not a local name (which defeats DNS rebinding), any request
from another site's `Origin`, and any state-changing request without the `X-Shengfang` header
that only its own page sends. The engine processes behind it accept work only from the backend,
with a per-machine token kept in `.worker_token`. `attack_test.py` checks all of this, along with
path traversal and malformed input — run it after changing anything that handles requests.

## Use it from other programs

Everything Shengfang does is also available to other programs on the same PC through one local
HTTP API under `http://127.0.0.1:7860/v1/`: speaking a line, in its own format or OpenAI's
(`/v1/audio/speech`, so tools that support OpenAI text-to-speech work by changing the base URL),
listing voices, loading engines, and the whole line-library workflow from import to export.
Voice assistants, editor plugins and build scripts all use the same calls. Web pages can't use
it. The reference is [docs/api.md](docs/api.md); `GET /v1/openapi.json` gives a machine-readable
spec.

## Contributing

Shengfang is a one-person project so far, and help is welcome in English, Chinese or Japanese.
The most useful things right now need someone with hardware or a language the author doesn't have:

- **Native speakers of Korean, French, Spanish or Italian**: listen to a few generated lines and
  say what sounds wrong. Nobody has checked these four yet.
- **An AMD Radeon or Intel Arc card**: run the setup and report what happened. Both paths are
  written from the vendors' guides but have never run on real hardware.
- **Unreal Engine users**: try `unreal_import.py` in the editor. It has only been tested
  against a stand-in for the editor's API.
- **Code**: see [ROADMAP.md](ROADMAP.md) and issues labelled
  [good first issue](https://github.com/nekonotego/shengfang/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
  [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the tests without a GPU.

## Licence

The application code is MIT — see [LICENSE](LICENSE).

The four speech engines are MIT (Irodori-TTS, Chatterbox) or Apache-2.0 (CosyVoice 3,
Qwen3-TTS), and all of them permit commercial use of what they generate. Two conditions come
with them: Chatterbox (PerTh) and Irodori-TTS (Sony's SilentCipher) embed an inaudible watermark
that marks their output as AI-generated, and Irodori-TTS forbids impersonating someone without their consent — clone only
your own voice, or one you have permission to use. The details, and why some stronger
non-commercial models were left out, are in [THIRD_PARTY.md](THIRD_PARTY.md).
