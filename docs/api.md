# Local API

Other programs on the same PC can ask Shengfang for speech: a voice assistant, a script, a game-engine editor plugin. Shengfang has to be running. It listens on `127.0.0.1:7860` (if that port is taken it uses the next free one, up to 7879).

## `POST /v1/tts`

Request, as JSON:

| Field | Meaning |
|---|---|
| `text` | What to say. Up to 5000 characters. Japanese text may contain Irodori tags such as `[soft giggle]`. |
| `lang` | `ja`, `en`, `zh`, `ko`, `fr`, `es` or `it`. Region codes like `zh-CN` are fine. If empty, Shengfang guesses from the text. |
| `voice` | The name (or id) of a character saved in Shengfang. Also accepted: a Qwen3-TTS preset such as `Ryan`, a cloned voice `ref:…`, or a voice description `cap:…`. |

Response: a WAV file (`audio/wav`). The header `X-Shengfang-Seconds` gives its length. Nothing is added to Shengfang's history, and the file is deleted once sent.

```
curl -s -X POST http://127.0.0.1:7860/v1/tts -H "Content-Type: application/json" \
     -d '{"text":"你好，我在。","lang":"zh","voice":"ultron"}' -o reply.wav
```

**One voice, seven languages.** A character speaks its own language with the engine it was made with. For any other language Shengfang uses Qwen3-TTS with the same voice, seed and pitch, so the timbre stays the same. If you want the fastest replies in every language, make the character with Qwen3-TTS: then one engine serves all of them and nothing has to be swapped.

**When the engine isn't loaded** the reply is `503` with `Retry-After: 60`, and Shengfang starts loading it in the background. Use another voice for this sentence and try again later; loading takes 40 to 110 seconds the first time. If Shengfang is busy with something else, such as generating a line library, it answers `503` without switching engines, so your work isn't interrupted.

Other errors: `400` for an unknown voice or language (the message lists your characters), `403` when the request doesn't meet the rules below.

## `GET /v1/voices`

Lists the characters you can use, with each one's own language, plus the Qwen3-TTS presets and the supported languages.

## Who can call it

Only programs on this PC. The request must be sent to `127.0.0.1` or `localhost`, have `Content-Type: application/json`, and carry no `Origin` header. Web pages always send `Origin`, so no website you have open can use it, including pages on other local ports. To turn the API off completely, start Shengfang with the environment variable `SHENGFANG_API=0`.

## Example: Ultron

In Ultron's `.env`:

```
ULTRON_TTS_URL=http://127.0.0.1:7860/v1/tts
ULTRON_TTS_VOICE=ultron
ULTRON_TTS_TIMEOUT=20
```

Then save the voice you want as a character named `ultron` in Shengfang. `ULTRON_TTS_TIMEOUT` is raised from Ultron's default of 8 seconds because a long sentence can take longer than that. If Shengfang isn't open, or is still loading, Ultron falls back to its next voice by itself.

---

**中文简述：** 声坊开着的时候，本机的其他程序可以 POST `http://127.0.0.1:7860/v1/tts`，发送 JSON `{"text","lang","voice"}`，直接拿到 wav。`voice` 写声坊里的角色名。角色说自己的语言时用原来的引擎，说其他语言时用 Qwen3-TTS 和同一个声音，音色不变。引擎没加载好时会回 503，同时在后台开始加载。只接受本机程序的请求，网页调用不了；设置 `SHENGFANG_API=0` 可以关掉。

**日本語の要約：** 声坊を起動している間、同じ PC の他のプログラムから `http://127.0.0.1:7860/v1/tts` に JSON `{"text","lang","voice"}` を POST すると wav が返ります。`voice` には声坊で保存したキャラクター名を指定します。そのキャラ本来の言語は元のエンジンで、ほかの言語は同じ声のまま Qwen3-TTS で話します。Web ページからは呼べません。`SHENGFANG_API=0` で無効にできます。
