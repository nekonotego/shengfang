# 声坊 Shengfang

**A local voice studio for projects with a lot of lines.** Speech that sounds like a person
talking, in Japanese, English and Chinese (one dedicated engine each) and in Korean, French,
Spanish and Italian (a shared multilingual engine), generated on your own GPU. Think of it as a
free, open-source, offline alternative to cloud voice services like ElevenLabs.

It was built for game dialogue: scripts with hundreds of lines, many characters and several
languages, rewritten again and again. The same workflow fits anything where a voice has to stay
the same person across many lines: video and animation dubbing, audiobooks and audio drama,
e-learning, YouTube narration.
Everything runs on your own machine: no API keys, no cloud, no per-character billing, and
nothing you type or record ever leaves the computer.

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

## Licence

The application code is MIT — see [LICENSE](LICENSE).

The four speech engines are MIT (Irodori-TTS, Chatterbox) or Apache-2.0 (CosyVoice 3,
Qwen3-TTS), and all of them permit commercial use of what they generate. Two conditions come
with them: Chatterbox (PerTh) and Irodori-TTS (Sony's SilentCipher) embed an inaudible watermark
that marks their output as AI-generated, and Irodori-TTS forbids impersonating someone without their consent — clone only
your own voice, or one you have permission to use. The details, and why some stronger
non-commercial models were left out, are in [THIRD_PARTY.md](THIRD_PARTY.md).

---

# 中文

**声坊是本地配音工作台，专为台词多、角色多的项目设计。**日语、英语、中文各有一个专门的引擎，
韩语、法语、西班牙语、意大利语由一个多语言引擎负责，全在你自己的显卡上生成，听起来像真人在说话。
可以把它看成 ElevenLabs 这类云端配音服务的开源、免费、离线替代品。
它最初为游戏台词而做：几百上千句、很多角色、好几种语言、改了又改。同一套流程也适合所有要让
同一个声音念很多句的工作：视频和动画配音、有声书和广播剧、教学课件、视频旁白。
全部在自己机器上跑：不用 API key、不连云、不按字收费，输入的文字和录的音都不会离开这台电脑。

**为什么用声坊**

- **台词随便改。**剧本总要反复改，云服务每重新生成一次都要计费。声坊在你自己的显卡上跑，不按字收费，也没有额度上限。
- **剧本和声音不外传。**没发布的台词、世界观设定、你自己的录音都留在本机；模型下载一次之后，断网也能用。
- **像真人说话。**每种语言用最擅长它的引擎：日语 Irodori-TTS（能做笑声叹气）、中文 CosyVoice 3，英语和韩法西意用 Qwen3-TTS。
- **同一个角色永远是同一个声音。**把喜欢的声线存成角色，之后每一句都是同一个人，不会每次换一个。
- **一路做到用声音的地方。**整份剧本批量出音（一行一个文件）。做游戏：按 UE5 / Unity / Wwise / FMOD 要求的采样率、位深、声道和响度导出。做视频：每句带 srt / vtt 字幕，在时间轴上对着画面摆好，导出混好的音轨或带声音的视频。UE5 的导出附带 `unreal_import.py`，在编辑器里运行一次就建好 SoundWave、DialogueVoice、DialogueWave 和其他语言的本地化资源（还没在真的 Unreal 里跑过）；Ren'Py 的导出按 `game` 文件夹的结构放好 ogg 语音，附带打开自动配音的 `.rpy` 和给剧本加 `id` 的 `renpy_add_ids.py`。
- **能放心商用。**只收许可允许商用的模型，做出来的声音可以放进要卖的游戏、视频或书里。
- **最麻烦的安装已经替你做好。**每个引擎住在自己的环境里，版本都在新的 NVIDIA 显卡和 Windows 11 上验证过；在「引擎」页点一下就能装。

**和其他工具比**

免费的本地语音工具不止声坊一个。最大的是 [VoiceStudio](https://github.com/debpalash/VoiceStudio)，
覆盖面比声坊广得多：支持 macOS、Linux 和 Windows，引擎几十个、语言几百种，能听写、转写，
还能拿一段成片视频直接转写、翻译、配音。要的是这些，就用它。

声坊做的事少，针对的是另一种活：

| | 声坊 | VoiceStudio（2026 年 12 月） |
|---|---|---|
| 起点 | 剧本：每句台词有 ID、状态和多个版本 | 视频、文本框或音频文件 |
| 商用 | 默认安装的模型全部允许商用 | 默认引擎 OmniVoice 是非商用许可；它自己的模型清单里还没有一个确认可商用；付费的 Pro 版附带接单用的商用许可 |
| 程序许可 | MIT | AGPL-3.0 |
| 游戏引擎 | 导出给 UE5（带导入脚本）、Unity、Wwise、FMOD、Ren'Py | 文档里没提到 |
| 日 / 中 / 英 | 各有专门引擎，日语能笑能叹气 | 默认一个多语言引擎，其他可选 |
| 平台 | 只有 Windows | macOS、Windows、Linux、手机预览版、Docker |
| 视频 | 每句字幕、对轨、混好的音轨或带声音的视频 | 从原视频自动转写、翻译、对齐时长 |

简单说：手上是剧本、角色多、成品要卖，声坊更稳妥；从视频出发或者要用 Mac，VoiceStudio 能做的更多。
VoiceStudio 一栏依据它 2026 年 12 月的 README 和
[模型许可清单](https://github.com/debpalash/VoiceStudio/blob/main/docs/licensing/model-inventory.md)，以后可能有变。

**所需规格**

| | |
|---|---|
| 系统 | **只支持 Windows 10 / 11**（不支持 macOS、Linux） |
| 显卡 | **NVIDIA**（驱动支持 CUDA 12.8，已测试，**8 GB 显存够用**）；**AMD** Radeon 和 **Intel** Arc 为实验性支持；没有显卡也能用 CPU 跑，只是慢 |
| 硬盘 | 三个标准引擎约 18 GB；第一次用 Qwen3-TTS 克隆声音（三语同声的英语台词会用到）时再下载约 4.5 GB；可选的 Chatterbox 另加约 3.3 GB。引擎都可以按需只装需要的语言 |
| 网络 | 只有第一次启动和下载引擎时需要，之后离线可用 |
| Python | 下载发布版不需要。只有开着「智能应用控制」的电脑，需要装 python.org 的签名版 Python（见下文） |

没有可用的显卡时，四个引擎都在 CPU 上跑，声音一样像真人，只是每句要一到两分钟。

**显卡支持**

| 显卡 | 状态 | 装的是 | 说明 |
|---|---|---|---|
| NVIDIA | 正式支持，已测试 | PyTorch 2.10（CUDA 12.8），Python 3.10 | 只有这里 Qwen3-TTS 能用 CUDA Graphs 提速（约 11 倍） |
| AMD Radeon | **实验性** | AMD 的 Windows 版 PyTorch（ROCm 7.2.1）：PyTorch 2.9.1，Python 3.12 | 需要 Windows 11 和 26.2.2 以上的 AMD 驱动。AMD 列出的型号：RX 9070 / 9070 XT / 9060 XT、Radeon AI PRO R9700、RX 7700、RX 7900 XTX、Radeon PRO W7900、Ryzen AI Max |
| Intel Arc | **实验性** | PyTorch 2.10（XPU），Python 3.10 | Arc A/B 系列和带 Arc 显卡的 Core Ultra。CosyVoice 3 在这里用 CPU：它的显卡代码只写了 CUDA |
| 没有显卡 | 能用，慢 | PyTorch 2.10（CPU） | 每句约一到两分钟 |

「实验性」是指代码照 AMD 和 Intel 的官方安装说明写好了，但还没在真的 AMD、Intel 显卡上跑过。在开发用的 NVIDIA 电脑上验证过：显卡识别（9 个显卡名，核显会正确退回 CPU）、用脚本装上 AMD 和 Intel 版 PyTorch、四个引擎在 AMD 用的 Python 3.12 + PyTorch 2.9.1 下（CPU）都能生成、四个引擎在 CPU 和 NVIDIA 上都正常。**有 AMD 或 Intel 显卡的话，欢迎试用并在 Issue 里告诉我们结果。**

安装前设 `SHENGFANG_GPU=nvidia / amd / intel / cpu` 可以手动指定显卡类型；设 `SHENGFANG_DEVICE=cpu` 可以在有显卡时也强制用 CPU。换显卡类型时，删掉对应引擎的环境文件夹再重新安装。

做它的起因很具体：要日语、英语、中文的**真人感**配音，不是 AI 念稿那种调子。
**音效和音乐生成：即将推出。**早期版本带过这两样，后来去掉了——音效那个模型是非商用许可，
音乐那个在 Windows 上硬锁旧版 torch 且独占十几 GB。详见 THIRD_PARTY.md。等找到许可允许商用的模型就接回来，
对轨页上已经给它们留好了轨道。

**四个引擎，各管一摊**

| | 引擎 | 许可 | 特点 |
|---|---|---|---|
| 日语 | Irodori-TTS v5 | MIT | 表情丰富，能做笑声叹气，文本里写标签控制演法 |
| 中文 | CosyVoice 3（RL 版） | Apache-2.0 | 官方公布字错率 0.81%，18 种方言 |
| 英/韩/法/西/意 | Qwen3-TTS | Apache-2.0 | 预设音色、文字描述声音、克隆；中日也能兜底。v0.3.3 起英语改用它：盲听 12 组赢 11 组，生成快 3–4 倍 |
| 英语（可选） | Chatterbox | MIT | 开发方 2026 年 8 月起停止维护，留作可选 |

另外带一个 Kokoro 用来快速预览时序，它不像真人——其他几个就是为这个加的。

**能做什么**：打开就是**台词库**——导入剧本、CSV 或 Yarn Spinner 的 strings 表，每句台词有固定 ID，
导出的文件名就是 ID；剧本改了重新导入，只有改过的句子需要重做；每句可以多出几版挑一版。
同一个角色可以说**几种语言还是同一个人**（先念一段约 10 秒的身份音频，其他语言都克隆它）；
每句可以设**情绪、强度、语速**，台词里写 `[0.5s]` 就停半秒；导出时可以带**字幕和时间表**
（每句的 .srt、.vtt 和带逐字时间、2D 口型的 .json）；装了「对齐与校对」组件（模型约 3.5 GB），
生成完还会自动**听写校对**，把漏字、念两遍、把语气说明念出来的版本标成「可能念错」。
键盘就能操作：↑↓ 换句、空格试听、1–9 选定、Enter 改台词。命令行 `sfbuild.py` 一条命令导出。
另外有**试音**（挑声音试一句，语速/音高可调，日语带读音预览和自定义词典）、
**角色**（把一个声线存成角色，之后同一个角色永远是同一个声音）、声音克隆、
**对轨**（导入视频，把语音摆到轨上拖着对位，导出混好的音轨或带声音的视频），
以及在「记录」里**导出片段到游戏引擎**——按 UE5 / Unity / Wwise / FMOD 的
要求统一采样率、位深、声道，把所有片段的响度按 ITU-R BS.1770-4 对齐到同一个值，
再按命名规则打包。

**硬件**：**只支持 Windows**（Windows 10/11；AMD 需要 Windows 11），不支持 macOS 和 Linux——安装和启动脚本只为 Windows 写。显卡以支持 CUDA 12.8 的 NVIDIA 为准，AMD 和 Intel 为实验性支持（见上方「显卡支持」）。8 GB 显存够用——同一时间只加载一个
引擎，最重的 Qwen3-TTS 生成时峰值约 4.7 GB。三个标准引擎约 18 GB（含模型）。
开发机是 RTX 5060 Laptop（sm_120，7.9 GB）。

**安装**：下载发布的文件夹，解压到任意位置，双击 `Shengfang.exe`。**连 Python 都不用装**——
第一次运行会弹一个小窗口自己准备环境（没有 uv 会自动装，Python 它自己下），要联网、几分钟；
之后每次双击都是直接进，离线可用。文件夹只有 11 MB，因为不含模型：进去之后在**「引擎」页**
按需安装，每个几个 G，页面上写了各自是干什么的、多大，安装过程日志实时滚动，这期间别的功能照用。
也可以手动跑 `setup_*.bat`。最后 `setup_desktop.bat` 会在桌面放一个快捷方式，从此是独立窗口，
没有浏览器地址栏。

**Windows 11 的「智能应用控制」**：如果你开着它（Windows 安全中心 →「应用和浏览器控制」），
引擎会装得上但起不来，而且界面上看不出原因——它拒绝加载没有签名的 Python 解释器，
而 uv 自己下载的那份没有签名。办法是装一份 python.org 的签名版 Python（引擎都用 3.10，
程序本身用 3.12），安装脚本会自己检测并在缺的时候给出下载链接。**不需要关掉智能应用控制**——
它没法只放行一个程序，而且关了之后只能重装 Windows 才能再开。
而且要注意:`Shengfang.exe` 和安装包都**没有代码签名**,智能应用控制连它们本身都不让跑
(同样是 `WinError 4551`,开发机上实测:安装包连目标目录都没建出来,exe 也没开端口)。
所以开着智能应用控制的机器上,走得通的是「python.org 签名版 Python + `start.bat`」,
不是双击 exe,也不是装机包。给它们签名需要代码签名证书,本项目没有。
另外装完第一次生成可能慢一点或者失败一次重试就好：轮子里没签名的 `.pyd`
在 Windows 查完文件信誉之前会被挡住，查完就放行。

**CosyVoice 要单独说一句**：它没有内置音色，声音完全由一段参考音频决定（零样本）。本程序已经
接好它自带的中文女声，装完直接能用；要做自己的角色声音就去克隆页上传 5–10 秒干净录音存成角色。

**快捷键**（对轨页）：空格播放/暂停、Home 回开头、Delete 删除选中片段、方向键微调 0.1 秒
（按住 Shift 是 1 秒）。

**安全**：后台只监听本机，而且只接受声坊自己窗口发来的请求——你浏览器里开着的其他网页，包括用 DNS 重绑定伪装成本机的网页，都没法借你的浏览器操作它、读取你的克隆音色。改过处理请求的代码之后，跑一遍 `attack_test.py`。

**商用**：本程序 MIT，四个引擎的许可都允许商用。Chatterbox 的输出带听不见的 PerTh 水印，
用来标明这是 AI 生成的。声音克隆请只用在你有权使用的声音上。

# 日本語

**声坊（Shengfang）は、セリフの多い作品のためのローカル音声収録ツールです。**日本語・英語・中国語には
それぞれ専用のエンジン、韓国語・フランス語・スペイン語・イタリア語には多言語エンジンを使い、自分の GPU で
人が話しているような音声を作ります。ElevenLabs のようなクラウド音声サービスの、オープンソース・無料・
オフラインの代替と考えてください。
もともとはゲームのセリフ（数百〜数千行、キャラクターが多く、複数言語で、何度も書き直すもの）のために
作りましたが、同じ流れは「同じ声で大量のセリフを読む」仕事すべてに使えます。映像やアニメの吹き替え、
オーディオブックやボイスドラマ、教材、動画のナレーションなどです。
すべて自分のマシンで動きます。API キーは不要、クラウドにもつながらず、文字数課金もありません。
入力した文章や録音がこのパソコンから出ることはありません。

**声坊を使う理由**

- **セリフは何度でも直せる。**台本は何度も書き直すもので、クラウドサービスは生成し直すたびに課金されます。声坊は自分の GPU で動くので、文字数課金も上限もありません。
- **台本も声も外に出ない。**未発表のセリフ、世界観の設定、自分の録音は手元に残ります。モデルを一度ダウンロードすれば、オフラインでも使えます。
- **人が喋っているように聞こえる。**言語ごとに一番得意なエンジンを使います。日本語は Irodori-TTS（笑い声やため息も出せます）、中国語は CosyVoice 3、英語と韓・仏・西・伊は Qwen3-TTS です。
- **同じキャラクターはずっと同じ声。**気に入った声をキャラクターとして保存すれば、以後のセリフはすべて同じ話者になります。
- **音声を使う場所までつながる。**台本を一括で 1 行 1 ファイルに生成します。ゲームなら UE5 / Unity / Wwise / FMOD が求めるサンプリング周波数・ビット深度・チャンネル・ラウドネスで書き出せます。映像なら 1 行ごとに srt / vtt 字幕を付け、タイムラインで映像に合わせて配置し、ミックスした音声や音声入りの動画を書き出せます。UE5 向けには `unreal_import.py` が付き、エディタで一度実行すれば SoundWave・DialogueVoice・DialogueWave と他言語のローカライズ素材ができます（実際の Unreal ではまだ未検証）。Ren'Py 向けは `game` フォルダの構成で ogg ボイスを置き、自動ボイスを有効にする `.rpy` と、台本に `id` を付ける `renpy_add_ids.py` が付きます。
- **安心して商用利用できる。**商用利用が認められたモデルだけを使っているので、生成した音声を販売するゲームや動画、書籍に入れられます。
- **一番面倒なインストールは済ませてあります。**各エンジンは専用の環境に入っており、新しい NVIDIA のカードと Windows 11 で動作を確かめたバージョンです。「エンジン」タブでクリックするだけで入ります。

**他のツールとの違い**

無料のローカル音声ツールは声坊だけではありません。最大のものは [VoiceStudio](https://github.com/debpalash/VoiceStudio) で、
声坊よりずっと幅広く対応しています。macOS・Linux・Windows で動き、エンジンは数十、言語は数百、
音声入力や文字起こしもでき、完成した動画をそのまま文字起こし・翻訳・吹き替えまでできます。
それが目的なら VoiceStudio を使ってください。

声坊はできることを絞り、別の用途向けに作っています。

| | 声坊 | VoiceStudio（2026 年 12 月時点） |
|---|---|---|
| 出発点 | 台本：セリフごとに ID・状態・テイクがある | 動画、テキスト欄、音声ファイル |
| 商用利用 | 標準で入るモデルはすべて商用可 | 標準エンジン OmniVoice は非商用ライセンス。自身のモデル一覧でも商用可と確認済みのモデルはまだない。有料の Pro 版に受託用の商用ライセンスが付く |
| アプリのライセンス | MIT | AGPL-3.0 |
| ゲームエンジン | UE5（取り込みスクリプト付き）・Unity・Wwise・FMOD・Ren'Py 向けに書き出し | ドキュメントに記載なし |
| 日・中・英 | 言語ごとに専用エンジン。日本語は笑い声やため息も出せる | 標準は多言語エンジン一つ、ほかは任意 |
| 対応 OS | Windows のみ | macOS・Windows・Linux・モバイル（プレビュー）・Docker |
| 動画 | セリフごとの字幕、タイムライン、ミックス音声や音声付き動画 | 元動画から自動で文字起こし・翻訳・尺合わせ |

まとめると、キャラの多い台本があって成果物を販売するなら声坊のほうが安心です。動画から始める場合や Mac を使う場合は、VoiceStudio のほうができることが多いです。
VoiceStudio の列は 2026 年 12 月時点の README と
[モデルライセンス一覧](https://github.com/debpalash/VoiceStudio/blob/main/docs/licensing/model-inventory.md)によるもので、今後変わる可能性があります。

**必要なスペック**

| | |
|---|---|
| OS | **Windows 10 / 11 のみ**（macOS・Linux には非対応） |
| GPU | **NVIDIA**（CUDA 12.8 対応ドライバー、動作確認済み、**VRAM 8 GB で足ります**）。**AMD** Radeon と **Intel** Arc は実験的サポート。GPU がなくても CPU で動きますが遅くなります |
| ディスク | 標準の 3 エンジンで約 18 GB。Qwen3-TTS で初めて声をクローンするとき（3 言語で同じ声にするキャラの英語セリフで使います）に、さらに約 4.5 GB をダウンロードします。任意の Chatterbox は約 3.3 GB 増えます。エンジンは必要な言語の分だけ入れれば十分です |
| ネットワーク | 初回起動とエンジンのダウンロード時だけ必要。その後はオフラインで使えます |
| Python | 配布版には不要です。スマート アプリ コントロールが有効なパソコンだけ、python.org の署名付き Python が必要です（下記参照） |

使える GPU がない場合、四つのエンジンは CPU で動きます。声の自然さは同じですが、1 行に 1〜2 分かかります。

**GPU サポート**

| GPU | 状態 | 入るもの | 備考 |
|---|---|---|---|
| NVIDIA | 正式サポート、動作確認済み | PyTorch 2.10（CUDA 12.8）、Python 3.10 | Qwen3-TTS の CUDA Graphs による高速化（約 11 倍）はここだけ |
| AMD Radeon | **実験的** | AMD の Windows 版 PyTorch（ROCm 7.2.1）：PyTorch 2.9.1、Python 3.12 | Windows 11 と AMD ドライバー 26.2.2 以降が必要。AMD の対応表：RX 9070 / 9070 XT / 9060 XT、Radeon AI PRO R9700、RX 7700、RX 7900 XTX、Radeon PRO W7900、Ryzen AI Max |
| Intel Arc | **実験的** | PyTorch 2.10（XPU）、Python 3.10 | Arc A/B シリーズと Arc グラフィックス搭載の Core Ultra。CosyVoice 3 は GPU 処理が CUDA 専用のため CPU で動きます |
| なし | 動作するが遅い | PyTorch 2.10（CPU） | 1 行あたり約 1〜2 分 |

「実験的」とは、AMD と Intel の公式インストール手順に沿ってコードを書いたものの、実際の AMD・Intel のカードではまだ動かしていない、という意味です。開発用の NVIDIA マシンでは次を確認しました：カードの判定（9 種類のカード名。内蔵 GPU は正しく CPU に切り替わる）、スクリプトによる AMD 版・Intel 版 PyTorch のインストール、AMD と同じ Python 3.12 + PyTorch 2.9.1 での四エンジンの生成（CPU）、CPU と NVIDIA での四エンジンの動作。**AMD や Intel のカードをお持ちの方は、ぜひ試して Issue で結果を教えてください。**

インストール前に `SHENGFANG_GPU=nvidia / amd / intel / cpu` を設定すると GPU の種類を指定できます。`SHENGFANG_DEVICE=cpu` を設定すると、GPU があっても CPU で動かします。GPU の種類を変えるときは、そのエンジンの環境フォルダーを削除してからインストールし直してください。

作った理由ははっきりしています。日本語・英語・中国語で、**人が喋っているように聞こえる**
音声が欲しかったからです。AI が原稿を読み上げるあの調子ではなく。
**効果音と音楽の生成：近日公開。**初期の版にはこの二つもありましたが、外しました。効果音のモデルは非商用
ライセンスで、音楽のほうは Windows で古い torch に固定され十数 GB を占有したためです（詳細は THIRD_PARTY.md）。
商用利用が認められたモデルが見つかりしだい戻します。タイムラインには専用のトラックを用意してあります。

**四つのエンジン、それぞれの担当**

| | エンジン | ライセンス | 特徴 |
|---|---|---|---|
| 日本語 | Irodori-TTS v5 | MIT | 表情豊かで、笑いやため息も出せる。テキスト内のタグで演技を指定 |
| 中国語 | CosyVoice 3（RL 版） | Apache-2.0 | 公式発表の文字誤り率 0.81%、方言 18 種 |
| 英・韓・仏・西・伊 | Qwen3-TTS | Apache-2.0 | プリセット音声・文章での声の設計・複製。中日にも使える。v0.3.3 から英語もこれに：ブラインド比較 12 組中 11 組で勝ち、生成は 3〜4 倍速い |
| 英語（任意） | Chatterbox | MIT | 開発元が 2026 年 8 月にメンテナンスを終了。任意のエンジンとして残す |

ほかにタイミング確認用の Kokoro も入っていますが、人の声には聞こえません。
だからこそ他のエンジンを用意しています。

**できること**：起動すると**セリフ帳**が開きます。台本・CSV・Yarn Spinner の strings 表を読み込むと
セリフごとに固定の ID が付き、書き出すファイル名がその ID になります。台本を直して読み込み直すと、
変わった行だけが再生成の対象になります。1 行ごとに複数テイクから選べます。
同じキャラクターが**複数の言語を話しても同じ声**になります（約 10 秒の「身分音声」を一度読ませ、
ほかの言語はそれをクローンします）。行ごとに**感情・強さ・話速**を指定でき、セリフに `[0.5s]`
と書けば半秒の間が入ります。書き出しには**字幕とタイミング表**（行ごとの .srt・.vtt と、
1 文字ごとの時間と 2D の口パクを入れた .json）を付けられます。「アラインと校正」部品（約 2.5 GB）
を入れると、生成後に**聞き取り校正**も自動で行い、言い落とし・二度読み・演技指示の読み上げなどを
「読み間違いの疑い」として印を付けます。↑↓ で行を移動、スペースで試聴、1–9 でテイク選択、
Enter でセリフ編集と、キーボードだけで進められます。コマンドラインの `sfbuild.py` でも書き出せます。
ほかに**試し録り**（声を選んで一言試す。速度・音高の調整、日本語は読みのプレビューとユーザー辞書つき）、
**キャラクター**（声をキャラクターとして保存すると以後ずっと同じ声になります）、声のクローン、
**タイムライン**（動画に合わせて音声を並べ、ミックスした音声や音声付き動画を書き出す）、
そして「履歴」からの**ゲームエンジン向け書き出し**があります。書き出しでは UE5 / Unity / Wwise / FMOD
それぞれの要求に合わせてサンプリング周波数・ビット深度・チャンネルを揃え、
全クリップのラウドネスを ITU-R BS.1770-4 で同じ値に合わせたうえで、
命名規則どおりにまとめます。

**動作環境**：**Windows 専用**（Windows 10/11。AMD は Windows 11 が必要）です。macOS と Linux には対応していません。セットアップと起動のスクリプトが Windows 向けだからです。GPU は CUDA 12.8 対応の NVIDIA が基準で、AMD と Intel は実験的サポートです（上の「GPU サポート」を参照）。同時に読み込まれる
エンジンは一つだけなので VRAM は 8 GB で足ります（最も重い Qwen3-TTS が生成時のピークで約 4.7 GB）。
標準の三つでモデルを含めて約 18 GB。開発機は RTX 5060 Laptop（sm_120、7.9 GB）です。

**インストール**：配布フォルダをダウンロードし、好きな場所に展開して `Shengfang.exe` を
ダブルクリックするだけです。**Python も必要ありません。** 初回だけ小さなウィンドウが開いて
環境を準備します（uv がなければ自動で入れ、Python 自体も取得します）。ネット接続が必要で
数分かかりますが、以後はすぐ起動し、オフラインでも動きます。フォルダが 11 MB しかないのは
モデルを同梱していないためです。起動後に「引擎（エンジン）」タブから必要なものだけ
入れてください。それぞれ数 GB で、各エンジンの用途と容量が画面に出ており、
インストール中もログが流れ、他の機能はそのまま使えます。`setup_*.bat` を手で実行しても
かまいません。最後に `setup_desktop.bat` を実行すると、デスクトップにショートカットが
作られ、ブラウザのアドレスバーのない独立したウィンドウで開くようになります。

**Windows 11 の「スマート アプリ コントロール」**：これが有効な場合、エンジンは入っても
起動せず、画面には理由が出ません。署名のない Python インタープリターの読み込みが拒否される
ためで、uv が自分でダウンロードするビルドには署名がありません。対処は python.org の署名付き
Python を入れることです（エンジンはすべて 3.10、アプリ本体は 3.12）。セットアップ
スクリプトが自動で判定し、無い場合はダウンロード先を表示します。**スマート アプリ
コントロールを切る必要はありません**。個別のアプリだけを許可することはできず、一度切ると
Windows を再インストールしないと戻せません。さらに注意点として、`Shengfang.exe` とインストーラーには**コード署名がありません**。
スマート アプリ コントロールはこの二つ自体の実行を拒否します(同じ `WinError 4551`。
開発機での実測ではインストーラーは対象フォルダを作る前に止まり、exe もポートを開きません)。
したがって有効な環境では、python.org の署名付き Python と `start.bat` という経路が
サポート対象で、exe のダブルクリックやインストーラーでは動きません。署名するには
コード署名証明書が必要で、本プロジェクトは所持していません。
なお導入直後の初回生成は遅かったり一度失敗
したりします。ホイール内の署名のない `.pyd` は Windows がファイルの評価を終えるまで
ブロックされ、終われば通ります。

**CosyVoice だけ補足**：このモデルには内蔵の音声がなく、声は参照音声だけで決まります
（ゼロショット）。本ソフトでは付属の中国語女性の見本を割り当ててあるので、入れたらすぐ
使えます。自分のキャラクターの声にしたい場合は、クローンのページで 5〜10 秒のきれいな
録音を読み込み、キャラクターとして保存してください。

**ショートカット**（タイムライン）：スペースで再生／一時停止、Home で先頭へ、
Delete で選択クリップを削除、矢印キーで 0.1 秒単位の微調整（Shift を押しながらで 1 秒）。

**安全**：バックエンドは自分のマシンからの接続だけを受け付け、さらに声坊自身の画面から送られたリクエストしか処理しません。ブラウザで開いている他のページ（DNS リバインディングでローカルを装うものも含む）から操作されたり、クローンした声を読み取られたりすることはありません。リクエスト処理を変更したら `attack_test.py` を実行してください。

**商用利用**：本ソフトは MIT ライセンスで、四つのエンジンはいずれも商用利用が
認められたライセンスです。Chatterbox の出力には AI 生成であることを示す聞こえない
PerTh ウォーターマークが入ります。声のクローンは、ご自身に権利のある声にのみ
お使いください。
