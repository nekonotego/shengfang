# 第三方模型与许可证 / Third-party models and licenses

声坊本身只是一个外壳：界面、调度、预置词和工程化。真正发声的是下面这些别人训练的模型。
**本项目只收许可允许商业使用的模型**——非商业授权的一律不接，哪怕它更强。

Shengfang itself is only a shell — UI, orchestration, presets, plumbing. The audio comes from
the third-party models below. **This project only ships models whose licences permit commercial
use**; non-commercial weights are excluded even when they score better.

The MIT licence in `LICENSE` covers Shengfang's own code only; the models it downloads and runs
are third-party works under the licences below.
`LICENSE` 里的 MIT 许可只覆盖声坊自己的代码；它下载、运行的模型是第三方作品，许可见下表。

| 引擎 Engine | 用途 Use | 权重许可 Weights | 代码 Code |
|---|---|---|---|
| [Irodori-TTS v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)（N 卡用 [INT8 版](https://huggingface.co/Aratako/Irodori-TTS-v5-Small-Quantized)） | **日语主力**：表情、叹气、笑声，文本里写标签控制演法 | MIT（另有伦理限制，见下） | MIT |
| [Chatterbox](https://huggingface.co/ResembleAI/chatterbox) (Resemble AI) | **英语主力**：官方盲测胜过 ElevenLabs | MIT | MIT |
| [Fun-CosyVoice3-0.5B](https://github.com/FunAudioLLM/CosyVoice) (阿里通义，RL 版权重) | **中文主力**：官方公布字错率 0.81%，18 种方言 | Apache-2.0 | Apache-2.0 |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | 多语言通用：韩/法/西/意等 | Apache-2.0 | Apache-2.0 |
| [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts) | 给 Qwen3-TTS 提速（CUDA Graphs，约 11 倍） | — | MIT |
| [Kokoro v1.0 (ONNX)](https://huggingface.co/hexgrad/Kokoro-82M) | 快速预览（82M，CPU 也能跑） | Apache-2.0 | Apache-2.0 |
| [AivisSpeech](https://aivis-project.com/) | 日语（需单独安装该应用） | 见其官网 | — |
| [pywebview](https://pywebview.flowrl.com/) | 桌面窗口 | BSD-3-Clause | BSD-3-Clause |

## 界面字体和设计规范 / UI fonts and design rules

- 界面字体 IBM Plex Sans / IBM Plex Mono（只带拉丁字母部分，中日文用系统字体），放在 `assets/fonts/`，
  许可证 SIL Open Font License 1.1，全文见 `assets/fonts/OFL.txt`。
  UI fonts: IBM Plex Sans / Mono (Latin subset), SIL OFL 1.1, see `assets/fonts/OFL.txt`.
- 配色、字号、间距按 [KumiUI](https://github.com/nekonotego/KumiUI)（MIT）的设计系统（nightdesk 配色），
  并用它的页面检查做上线前检查。Colours, type scale and spacing follow KumiUI's design system (MIT).

## 为什么没有音效和音乐

早期版本接过 Sony 的 Woosh（音效）和 ACE-Step（音乐），后来都移除了：

- **Woosh** 的开放权重是 CC-BY-NC 4.0，**生成的音频继承这个限制**，不能用于商业产品、付费发行
  或客户委托。这个工具的定位是「做出来的东西能卖」，所以它不合适。
- **ACE-Step** 在 Windows 上硬锁 `torch==2.7.1`，没法和别的引擎共用同一份 torch，
  环境加模型独占约 17 GB，而且在开发期间从未成功生成过一次。

仓库里不带 `presets.json`——提示词库属于各人自己的创作内容。将来接上许可宽松的替代模型时，
按 `{"sfx": [...], "music": [...]}` 的格式放一个进去，`/api/presets` 就能读到；没有这个文件程序也照常运行。

同理，**Fish Speech 虽然更强，但权重是 CC-BY-NC-SA**（下载页要求勾选「仅用于非商业用途」），
所以没有收录。

## 水印 / Watermarks

**Irodori-TTS** 用 Sony 的 [SilentCipher](https://github.com/sony/silentcipher) 给输出加听不见的水印
（MIT。模型卡只写了代码按 MIT 发布，没单独写权重；放权重的 Hugging Face 仓库里带着同一份 MIT LICENSE 文件。Irodori v4.1 起就在用它）。**Chatterbox** 用 Resemble AI 的 PerTh，见下。
Irodori-TTS marks its output with Sony's SilentCipher (MIT: the model card states it for the code, and the Hugging Face repository that holds the weights ships the same MIT LICENSE file; Irodori has used it since v4.1);
Chatterbox uses Resemble AI's PerTh, below.

### Chatterbox 的 PerTh 水印

Chatterbox 的每条输出都带 Resemble AI 的 **PerTh 水印**：用心理声学把数据嵌进人耳听不见的
频段，能扛住 MP3 压缩和剪辑。它**不限制商业使用**，听不出来，作用是让人事后能验证
「这段音频是 AI 生成的」。

本项目保留这个水印。抹掉合成语音的来源标记只会让深度伪造检测更难做。

## 声音克隆的伦理限制

Irodori-TTS 在 MIT 之外另行声明了伦理限制，其中包括**禁止未经本人同意的声音冒充**，
以及禁止任何违法用途。克隆功能请只用在你自己的声音，或者你拿到了明确授权的声音上。

Irodori-TTS states ethical restrictions beyond MIT, including a prohibition on impersonation
without consent. Only clone your own voice, or one you have explicit permission to use.
