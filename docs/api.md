# Shengfang local API

Everything Shengfang can do is available to other programs on the same PC through one HTTP interface under `/v1/`: speaking a line (in Shengfang's own format or OpenAI's), listing voices, managing engines, and the whole line-library workflow from import to export. Voice assistants, game-engine editor plugins, build scripts and other apps all use the same rules.

- **Address:** `http://127.0.0.1:7860/v1/`. Shengfang has to be running. If port 7860 is taken it uses the next free one, up to 7879.
- **Format:** requests and responses are JSON unless noted. Errors are `{"detail": "..."}` with a normal HTTP status. Messages are in English; send `Accept-Language: zh` or `ja` to get them in Chinese or Japanese.
- **Machine-readable spec:** `GET /v1/openapi.json` (OpenAPI 3), for generating a client in any language.

## Rules for callers

Only programs on this PC can call it, never web pages:

- send requests to `127.0.0.1` or `localhost`;
- send no `Origin` header (programs don't, browsers always do);
- every `POST` needs a `Content-Type` other than `text/plain`, `application/x-www-form-urlencoded` or `multipart/form-data`. Use `application/json`, even with an empty body (`{}`).

Any program on this PC can call it, including programs run by other Windows users on the same machine. On a shared PC, turn it off.

**Turning it on and off:** the **Local API** switch on Shengfang's Engines page (on by default, remembered between runs). Starting Shengfang with the environment variable `SHENGFANG_API=0` forces it off, and the switch can't turn it back on.

## Speech

### `POST /v1/tts`

Say one line and get the audio back.

| Field | Meaning |
|---|---|
| `text` | What to say, up to 5000 characters. Japanese may contain Irodori tags such as `[soft giggle]`. |
| `lang` | `ja`, `en`, `zh`, `ko`, `fr`, `es` or `it`. Region codes like `zh-CN` work. Empty: guessed from the text (Spanish, French and Italian are told apart from English by their letters and common words; for short or mixed text, say it explicitly). |
| `voice` | A character's name or id (recommended). Also: a Qwen3-TTS preset (`Ryan`), a cloned voice (`ref:…`) or a voice description (`cap:…`). `GET /v1/voices` lists them all. |
| `style` | Optional delivery note, e.g. `"whispering, scared"`. |
| `speed`, `seed` | Optional, for voices that aren't characters (a character keeps its own). |
| `format` | `wav` (default), `flac`, `mp3`, `ogg`, `opus`, or `pcm` (raw 16-bit mono at 24 kHz, no header). |

The header `X-Shengfang-Seconds` gives the length. Nothing goes into Shengfang's history, and the file is deleted once sent.

```
curl -s -X POST http://127.0.0.1:7860/v1/tts -H "Content-Type: application/json" \
     -d '{"text":"你好，我在。","lang":"zh","voice":"ultron"}' -o reply.wav
```

**One voice in every language.** A character speaks its own language with the engine it was made with. For any other language Shengfang uses Qwen3-TTS with the same voice, seed and pitch, so it still sounds like the same person. For the fastest replies in all languages, make the character with Qwen3-TTS: one engine then serves everything and nothing is swapped.

**Engine not loaded yet:** the answer is `503` with `Retry-After`, and Shengfang starts loading it in the background (40–110 s the first time). Use another voice for now and try again. If Shengfang is busy with other work, such as generating a line library, it answers `503` without switching engines.

**Runaway audio:** if a model produces far more audio than the text needs (it happens now and then), the result is discarded. Without a fixed seed Shengfang tries once more; otherwise it answers `502`, so the caller can fall back.

### `POST /v1/audio/speech`

The same thing in OpenAI's format, so software that already supports OpenAI text-to-speech works by changing its base URL to `http://127.0.0.1:7860/v1`. Fields: `input`, `voice`, `response_format` (default `mp3`; `wav`, `flac`, `opus` and `pcm` also work, `pcm` as 24 kHz 16-bit like OpenAI's), `speed`, `instructions` (used as the delivery note). `model` is ignored. One addition: `language`, if you don't want it guessed from the text.

Programs that only offer OpenAI's voice names work too: `alloy`, `echo`, `fable`, `onyx`, `ash` and similar get the Qwen3-TTS preset `Ryan`, and `nova`, `shimmer`, `coral`, `sage` get `Serena`. To use your own voice instead, save a character under that name (for example `alloy`); a character always wins.

### `GET /v1/voices`

Everything you can put in `voice`: `characters` (with each one's own language), `clones`, `designs` (preset voice descriptions), `presets` (Qwen3-TTS), and the supported `langs`.

### `GET /v1/characters`

The saved characters with all their settings.

## System and engines

| Call | What it does |
|---|---|
| `GET /v1/health` | Name, version, API version, whether Shengfang is busy, and each engine's state (installed, running, ready). |
| `GET /v1/engines` | Engine details: disk and memory use, load time, errors. |
| `POST /v1/engines/{name}/start` | Load an engine (`irodori`, `qwen`, `cosyvoice`, `chatterbox`, `align`). Only one fits in memory at a time, so this stops the others. |
| `POST /v1/engines/{name}/stop` | Unload it and free the GPU memory. |

## Line libraries

The same workflow as the Line library page, for scripts and pipelines. `{name}` is the library's name.

| Call | What it does |
|---|---|
| `GET /v1/libraries` | All libraries with their counts. |
| `GET /v1/libraries/{name}` | One library: lines, languages, cast, and every take with its status and listening-check result. |
| `POST /v1/libraries/{name}/import` | The request body is the script file itself (CSV, TSV, Yarn Spinner strings, plain text). Headers: `Content-Type` such as `text/csv`; `X-Filename` (its name, used to tell the format); `X-Lang` (the engine for a new library's original language, e.g. `ja-irodori`); `X-Text-Lang` (if the file is a translation, its language). Re-importing an edited script only marks the changed lines for redoing. |
| `POST /v1/libraries/{name}/settings` | Any of: `cast` (who speaks with which voice; names must match the speakers in the script, otherwise `400` lists the right ones), `takes` (takes per line, 1–5), `add_languages` (e.g. `["en","zh"]`), `title` (the display name; `{name}` in the paths stays the same). |
| `POST /v1/libraries/{name}/identity` | `{"speaker": "Anna"}`: make the identity clip that keeps a character's voice the same across languages. |
| `POST /v1/libraries/{name}/generate` | Start generating. Optional: `ids` (only these lines), `langs`, `more` (extra takes for `ids`). Returns at once. |
| `GET /v1/libraries/{name}/job` | Progress of the running job. |
| `POST /v1/libraries/{name}/job/cancel` | Stop it after the current line. |
| `POST /v1/libraries/{name}/export` | A ZIP of the picked takes. `preset` (`ue5`, `unity`, `wwise`, `fmod`, `renpy`, …, see `GET /v1/export-presets`), `langs`, `subtitles`, loudness options. |
| `GET /v1/libraries/{name}/csv` | The script with line IDs and statuses, as CSV. |

A minimal pipeline in Python:

```python
import time, requests
B = "http://127.0.0.1:7860/v1"
J = {"Content-Type": "application/json"}
requests.post(f"{B}/libraries/ch1/import", data=open("ch1.csv", "rb"),
              headers={"Content-Type": "text/csv", "X-Filename": "ch1.csv", "X-Lang": "ja-irodori"})
requests.post(f"{B}/libraries/ch1/settings", headers=J,
              json={"cast": {"Anna": {"character": "<character id>"}}, "add_languages": ["en"]})
requests.post(f"{B}/libraries/ch1/generate", headers=J, json={})
while requests.get(f"{B}/libraries/ch1/job").json().get("running"):
    time.sleep(5)
open("ch1.zip", "wb").write(requests.post(f"{B}/libraries/ch1/export", headers=J, json={"preset": "ue5"}).content)
```

## Example: a voice assistant (Ultron)

In Ultron's `.env`:

```
ULTRON_TTS_URL=http://127.0.0.1:7860/v1/tts
ULTRON_TTS_VOICE=ultron
ULTRON_TTS_TIMEOUT=20
```

Then save the voice you want as a character named `ultron` in Shengfang. The timeout is raised from Ultron's default of 8 seconds because a long sentence can take longer. If Shengfang isn't open or is still loading, Ultron falls back to its next voice by itself.

---

**中文简述：** 声坊能做的事，都可以由本机其他程序通过 `http://127.0.0.1:7860/v1/` 这一套接口调用，包括说一句话（声坊格式 `/v1/tts` 和 OpenAI 格式 `/v1/audio/speech`）、查声音、加载和释放引擎，以及台词库的整套流程：导入、配角色、加语言、生成、看进度、导出。机器可读的说明在 `/v1/openapi.json`。网页调用不了；在「引擎」页的「本机接口」开关可以关掉；电脑多人共用时建议关掉。错误信息默认是英文，请求头带 `Accept-Language: zh` 就返回中文。

**日本語の要約：** 声坊でできることは、同じ PC の他のプログラムから `http://127.0.0.1:7860/v1/` の共通 API で呼び出せます。1 行の読み上げ（声坊形式 `/v1/tts`、OpenAI 互換 `/v1/audio/speech`）、声の一覧、エンジンの読み込み・解放、セリフ帳の取り込みから書き出しまでの一連の流れに対応しています。仕様は `/v1/openapi.json` にあります。Web ページからは呼べず、「エンジン」タブの「ローカル API」スイッチでオフにできます。共用 PC ではオフを推奨します。エラーメッセージは既定で英語で、`Accept-Language: ja` を付けると日本語になります。
