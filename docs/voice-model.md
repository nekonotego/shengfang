# Training a voice model, and connecting Claude

Shengfang can turn one of its characters into a standalone voice model for **AivisSpeech**
(a VOICEVOX-compatible Japanese TTS app). The model speaks in one consistent voice every time,
runs fast on the CPU, and can be used by any program that talks to AivisSpeech Engine.

## 1. A voice that never changes

Description-based voices (Irodori "describe the voice", Qwen3 "design") invent a new speaker for every
seed, so a library generated from them can change speaker from line to line. Before training:

1. Design the voice and save the take you like as a character.
2. **Fix the voice** (定声) on that character: the take becomes its reference audio, so every later
   line is the same person. Exporting training data refuses characters that are not fixed.
3. Generate the line library, then run **Voice check** (声线检查). It compares each picked take's
   pitch and timbre with the other lines of the same style (group) and lists the ones that drifted.
   Regenerate those (2 more takes each), pick the take that matches, and check again until none are left.

Lines that drifted, that the listening check flagged as misread, or that are shorter than 0.6 s or
longer than 15 s are left out of the training data automatically and listed in the export notes.

## 2. Training

In the line library, **Train a voice model** (训练声音模型):

- **Install training tools** once (NVIDIA GPU only; about 6 GB: Style-Bert-VITS2 2.7.0 with the same
  PyTorch build as Shengfang's engines, and its pretrained JP-Extra model). It installs in the background.
- **Start training**. Shengfang exports the library as Style-Bert-VITS2 training data (each group is a
  style), stops its engines to free the GPU, and runs preprocessing, training, ONNX conversion and
  `.aivmx` packaging in the background. Batch size 2 fits 8 GB of VRAM.
- The result is `outputs/voice_models/<library>.aivmx`. If AivisSpeech is installed it is also copied
  into `%APPDATA%\AivisSpeech-Engine\Models`; restart AivisSpeech to use it.

Only the original language (Japanese) is trained: AivisSpeech Engine speaks Japanese only.
Aim for 150 or more lines; at least 20 are required.

## 3. Connecting Claude

On the Engines page, **Connect to Claude** adds a `shengfang` connector to the Claude desktop app's
settings (`claude_desktop_config.json`, other connectors are kept and a `.bak` copy is written).
Restart the Claude desktop app. Claude can then, through `shengfang_mcp.py`:

- check status, list voices and characters;
- try lines (`speak`), save characters, fix voices;
- import, cast, generate, pick, run the voice and listening checks, export;
- install the training tools, start, watch and stop training.

The connector only calls Shengfang's own interface on this PC and needs Shengfang to be running.
It uses Python's standard library only.
