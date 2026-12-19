# Roadmap

What is planned, roughly in order. Nothing here has a date. If you want to work on one of these,
open an issue first so two people don't build the same thing.

想参与哪一项，请先开个 Issue 说一声，避免重复劳动。
どれかに取り組みたい場合は、重複を避けるため先に Issue を立ててください。

## Needs someone with hardware or a language the author doesn't have

- **Korean, French, Spanish and Italian checked by native speakers.** These four use Qwen3-TTS
  and have never been listened to by a native speaker. A short report of what sounds wrong is
  enough to start.
- **AMD Radeon and Intel Arc on real hardware.** The setup paths follow AMD's and Intel's
  install guides but have only been tested on an NVIDIA machine.
- **`unreal_import.py` inside the Unreal Editor.** It builds SoundWave, DialogueVoice and
  DialogueWave assets from the UE5 export, but has only run against a stand-in for the editor's
  Python API.

## Next

- **A local HTTP API, documented.** The app already talks to its engines over HTTP on
  `127.0.0.1`; documenting a stable subset (generate a line, export a library) would let other
  tools and scripts drive Shengfang. An OpenAI-compatible `/v1/audio/speech` endpoint is a
  likely first step.
- **Dub from a subtitle file.** Import an `.srt` or `.vtt`, generate each cue in a chosen voice,
  and fit it to the cue's timing. Today the timeline does this by hand.
- **Installer tested end to end.** Install, first launch, engine setup and uninstall on a clean
  Windows machine, as an automated check.
- **A signed Windows build**, so SmartScreen stops warning on first launch.

## Later

- **macOS (Apple Silicon) and Linux.** The engines run on PyTorch, so this is mostly setup
  scripts, a launcher and testing. It is the largest gap compared with similar tools.
- **More engines**, as long as the weights allow commercial use of the output (see
  [THIRD_PARTY.md](THIRD_PARTY.md) and [CONTRIBUTING.md](CONTRIBUTING.md)).

## Not planned

- Models whose licences forbid commercial use of the output, however good they sound.
- A cloud service or accounts. Shengfang stays local.
