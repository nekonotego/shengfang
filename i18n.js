/* 界面多语言。
 *
 * 做法：以中文原文作为键，在运行时替换页面上的文字，不改动 HTML 结构。
 * 这样做的理由有两个——
 *   1. index.html 是单文件，整块改写风险很高（之前因为按行号切块删错过三次）；
 *      这个方案是纯添加，不动原有一行。
 *   2. 界面里大量文字是 JS 动态生成的。用 MutationObserver 盯住新加进来的节点，
 *      就不必在上百个字符串拼接处逐个包一层 t()。
 *
 * 原文存在 WeakMap 里，所以切回中文能还原，不会越切越残。
 * 词典里没有的条目原样保留中文，不会变成空白或 [missing]。
 */
(function () {
  "use strict";

  var ATTRS = ["placeholder", "title", "aria-label", "alt"];

  var EN = {
    /* 导航与外壳 */
    "声坊": "Shengfang",
    "本地语音合成工作台": "Local text-to-speech workbench",
    "对轨": "Timeline",
    "语音合成": "Synthesis",
    "台词库": "Line library",
    "导出": "Export",
    "引擎": "Engines",
    "功能": "Sections",

    /* 对轨页 */
    "导入一段视频，把做好的语音拖到对的时间点上，边放边对。对完导出一条混好的音轨；装了 ffmpeg 还能直接导出带声音的视频。":
      "Import a video, drag your generated speech to the right moment and preview against the picture. Export a mixed audio track when it lines up — or, with ffmpeg on PATH, the video with the audio muxed in.",
    "工程": "Project",
    "保存": "Save",
    "打开…": "Open…",
    "新建": "New",
    "把视频拖进来，或者": "Drop a video here, or",
    "选择视频文件": "choose a video file",
    "没有视频也能用：当成纯音频的多轨来摆。": "It works without a video too — treat it as plain multitrack audio.",
    "语音": "Speech",
    "生成并放到时间轴": "Generate onto the timeline",
    "素材": "Clips",
    "刷新": "Refresh",
    "全部": "All",
    "点一下就放到播放头的位置。": "Click one to drop it at the playhead.",
    "播放": "Play",
    "暂停": "Pause",
    "回到开头": "Back to start",
    "缩放": "Zoom",
    "时间轴上还没有东西。": "Nothing on the timeline yet.",
    "时间轴还空着": "The timeline is empty",
    "正在混音…": "Mixing…",
    "下载音轨": "Download audio",
    "导出好了。": "Exported.",
    "下载带声音的视频": "Download video with audio",
    "移到播放头": "Move to playhead",
    "移除": "Remove",
    "开始": "Start",
    "音量": "Volume",
    "对白": "Dialogue",
    "对白串": "Dialogue chain",
    "混音": "Mix",
    "（正在复制到工程里，导出带声音的视频需要它）": "(copying into the project — needed to export video with audio)",
    "复制失败": "Copy failed",
    "（已就绪）": "(ready)",
    "（复制失败：": "(copy failed: ",
    "，仍然可以对轨，但导不出带声音的视频）": " — you can still line things up, but not export video with audio)",
    "这一类还没有素材。": "Nothing of this kind yet.",
    "还没有素材。先去「语音合成」或「台词库」做几条，做完会自动出现在这里。":
      "No clips yet. Make a few under Synthesis or Line library and they show up here.",
    "s，拖动可改位置，上下拖可换轨）": "s — drag to move, drag up or down to change track)",

    /* 语音合成页 */
    "语言与引擎": "Language and engine",
    "想要更自然的日语：打开 AivisSpeech 应用后点": "For more natural Japanese: open the AivisSpeech app, then click",
    "重新检测": "Detect again",
    "，这里会多出“日本語 · AivisSpeech”。": " — “日本語 · AivisSpeech” will appear here.",
    "要朗读的文本": "Text to speak",
    "/ 5000 字": "/ 5000 chars",
    "填入示例文本": "Insert sample text",
    "日语读音": "Japanese reading",
    "查看读音": "Show reading",
    "生成前先看一遍假名读音，读错的词加进下面的词典。":
      "Check the kana reading before generating, and add any mispronounced word to the dictionary below.",
    "这里显示的是参考读音；AivisSpeech 有自己的读法，但下面词典里的词同样会被替换。":
      "This reading is for reference; AivisSpeech has its own, but words in the dictionary below are still substituted.",
    "读错的词": "Misread word",
    "正确读音（假名）": "Correct reading (kana)",
    "加入词典": "Add to dictionary",
    "词典还是空的。": "The dictionary is empty.",
    "音色（": "Voices (",
    "个）": ")",
    "角色（固定声线）": "Characters (fixed voice)",
    "选中之后，下面的音色和参数都听角色的——同一个角色说什么都是同一个人。":
      "Pick one and the voice and settings below follow it — the same character always sounds like the same person.",
    "克隆一个音色": "Clone a voice",
    "建议一次选 3–6 段短录音（每段 3–8 秒，合计 20–30 秒）": "Pick 3–6 short clips at once (3–8 s each, 20–30 s in total)",
    "参考录音（可多选）": "Reference clips (multiple allowed)",
    "音色名字": "Voice name",
    "保存音色": "Save voice",
    "录音里说的内容（可留空，填了更像）": "What the recording says (optional; closer with it)",
    "混合出新音色": "Blend a new voice",
    "把两个内置音色按比例混合成一个新音色。主音色决定归到男声还是女声；副音色可以选其他语言的，用来改变音色质感。":
      "Blend two built-in voices into a new one. The main voice decides whether it lands under male or female; the second can be from another language, to change the timbre.",
    "主音色": "Main voice",
    "副音色": "Second voice",
    "副音色比例": "Second voice amount",
    "名字": "Name",
    "插入表现（可选。点一下插到文本光标处；加了会明显放大演绎，想要平实的语气就别加）":
      "Insert a performance tag (optional — click to insert at the cursor; these push the delivery noticeably, so leave them out if you want it plain)",
    "语速": "Speed",
    "感情强度": "Emotion",
    "贴近录音": "Match the recording",
    "（调高更像本人）": "(higher is closer to the original)",
    "表现力": "Expressiveness",
    "（调低更平实）": "(lower is plainer)",
    "音高": "Pitch",
    "半音": "semitones",
    "语速缓急（越大越口语）": "Pacing (higher is more conversational)",
    "生成语音": "Generate speech",
    "请先输入文本。": "Type some text first.",
    "生成中…": "Generating…",
    "生成中": "Generating",
    "加载模型中…": "Loading the model…",
    "还没有可用的语音引擎，去「引擎」页装一个": "No speech engine yet — install one on the Engines page",
    "放到时间轴了。": "Added to the timeline.",
    "先写点什么。": "Write something first.",
    "说一句话，比如：行くぞ、準備はいいか？": "Say a line, for example: 行くぞ、準備はいいか？",
    "说一句话，或描述一个声音": "Say a line, or describe a voice",
    "还没有克隆的音色。": "No cloned voices yet.",
    "请先选录音文件。": "Choose the recordings first.",
    "请给这个音色起个名字。": "Give this voice a name.",
    "正在保存…": "Saving…",
    "读不出文件": "Could not read the file",
    "按来源筛选": "Filter by source",
    "例：降り": "e.g. 降り",
    "例：おり": "e.g. おり",
    "例：我的声音": "e.g. my voice",
    "例：低沉男声": "e.g. deep male voice",

    /* 音色分组与表现标签 */
    "我克隆的": "Cloned by me",
    "按描述生成": "From a description",
    "内置音色": "Built-in",
    "女声": "Female",
    "男声": "Male",
    "笑": "laugh",
    "叹气": "sigh",
    "停顿": "pause",
    "耳语": "whisper",
    "颤声": "trembling",
    "哭腔": "tearful",
    "犯困": "sleepy",
    "温柔": "gentle",
    "日语主力 · Irodori": "Japanese · Irodori",
    "多语言 · Qwen3": "Multilingual · Qwen3",
    "英语主力 · Chatterbox": "English · Chatterbox",
    "中文主力 · CosyVoice 3": "Chinese · CosyVoice 3",
    "快速预览 · Kokoro": "Quick preview · Kokoro",

    /* 角色 */
    "存成角色": "Save as character",
    "给这个声线起个名字（比如：梅、老师、旁白）": "Name this voice (for example: Mei, Teacher, Narrator)",
    "角色「": "Character “",
    "」存好了。以后选它说话都是这个声音。": "” saved. Pick it and every line uses this voice.",
    "还没有角色。在下面「已生成」里挑一条你喜欢的声音，点「存成角色」。":
      "No characters yet. Pick a voice you like under Generated below and click Save as character.",
    "不指定": "None",
    "种子": "seed",
    "删除角色": "Delete character",
    "删除角色「": "Delete character “",
    "★ 角色": "★ Character",
    "（没写角色名）": "(no character name)",

    /* 剧本批量 */
    "角色名：台词": "Name: line",
    "剧本": "Script",
    "行": "rows",
    "填入示例": "Insert a sample",
    "秒": "s",
    "出错了：": "Something went wrong: ",

    /* 导出页 */
    "按游戏引擎的导入要求统一转换采样率、位深和声道，把所有片段的响度对齐到同一个值，再按命名规则打包。响度用 ITU-R BS.1770-4 测量，和 UE5、Wwise 用的是同一套标准，所以进引擎后不用再逐个调音量。":
      "Convert sample rate, bit depth and channels to what the target engine expects, align every clip to one loudness target, then package under a naming pattern. Loudness is measured per ITU-R BS.1770-4 — the same standard UE5 and Wwise use — so nothing needs re-levelling after import.",
    "目标引擎": "Target engine",
    "采样率": "Sample rate",
    "位深": "Bit depth",
    "保持原样": "Keep as is",
    "32 bit 浮点": "32 bit float",
    "混成单声道": "Downmix to mono",
    "统一响度": "Normalise loudness",
    "目标": "Target",
    "峰值上限": "Peak ceiling",
    "淡入": "Fade in",
    "淡出": "Fade out",
    "掐掉首尾静音": "Trim leading and trailing silence",
    "文件命名": "File naming",
    "可用": "Available: ",
    "序号、": "index, ",
    "角色、": "character, ",
    "名字、": "name, ",
    "语言。会变成：": "language. Becomes: ",
    "选要导出的音频": "Choose what to export",
    "全选": "Select all",
    "清空": "Clear",
    "导出并打包": "Export and package",
    "台词": "line",
    "认不出来": "not recognised",
    "选了": "Selected ",
    "个": "",
    "还没选": "Nothing selected",
    "读不到导出预设：": "Could not read the export presets: ",
    "还没有音频。先去「语音合成」或「台词库」生成一些。":
      "No audio yet. Generate some under Synthesis or Line library.",
    "正在转换": "Converting ",
    "个文件…": " files…",
    "导出失败。": "Export failed.",
    "导出失败：": "Export failed: ",
    "导出好了，共": "Exported ",
    "个文件。": " files.",
    "导出为": "exported as",
    "文件": "file",
    "处理": "steps",
    "结果": "result",

    /* 引擎页 */
    "每个引擎都是单独下载的，按需要装就行。显存有限，同一时间只有一个引擎留在后台，切换时另一个会自动关掉。":
      "Each engine is a separate download — take only what you need. VRAM is limited, so only one engine stays resident; switching closes the other one.",
    "第一次使用会从 Hugging Face 下载模型（每个约 4.5 GB）。建议用显卡，CPU 上会很慢。":
      "First use downloads the models from Hugging Face (about 4.5 GB each). A GPU is recommended; on the CPU it is slow.",
    "第一次使用会从 Hugging Face 下载模型。建议用显卡，CPU 上会很慢。":
      "First use downloads the model from Hugging Face. A GPU is recommended; on the CPU it is slow.",
    "（实验性支持）": " (experimental)",
    "，CPU 上生成会很慢": ", generation on the CPU is slow",
    "第一次加载约 3.4 GB 的模型，可能要几分钟。":
      "The first load pulls about 3.4 GB of model and can take a few minutes.",
    "安装中": "Installing",
    "安装中…已用": "Installing… ",
    "未安装": "Not installed",
    "已安装": "Installed",
    "已就绪": "Ready",
    "加载中": "Loading",
    "安装": "Install",
    "现在加载到显存": "Load into VRAM now",
    "安装脚本已结束。": "The installer finished.",
    "安装脚本退出码": "Installer exit code ",
    "，看下面的日志。": " — see the log below.",
    "正在后台运行安装脚本。下载很大，可能要几十分钟，这期间可以继续用别的功能。":
      "The installer is running in the background. It is a large download and can take tens of minutes; you can keep using the rest of the app.",
    "无法获取引擎状态": "Could not read the engine status",
    "已就绪（运行在": "Ready (on ",
    "显卡": "the GPU",
    "本机": "the CPU",
    "上": "",
    "，加载用了": ", loaded in ",
    "正在加载": "Loading",
    "…已等待": "… waited ",
    "秒。": " s.",
    "还没加载，点生成时会先加载。": "Not loaded yet — it loads when you first generate.",
    "同一时间只保留一个后台引擎，切换时另一个会被关闭。":
      "Only one engine stays resident; switching closes the other one.",

    /* 通用 */
    "已生成": "Generated",
    "还没有内容。生成的音频会保存在 outputs 文件夹，并显示在这里。":
      "Nothing yet. Generated audio is saved to the outputs folder and listed here.",
    "下载 WAV": "Download WAV",
    "删除": "Delete",
    "耗时": "took",
    "秒 · 耗时": "s · took",
    "段": "clips",
    "未命名": "Untitled",
    "生成什么": "What to generate",
    "请求失败": "Request failed",
    "出错：": "Error: ",
    "启动失败：": "Could not start: ",
    "先给工程起个名字。": "Name the project first.",
    "已保存": "Saved",
    "（": " (",
    "）": ")",
    "声坊 · 本地语音合成": "Shengfang · local text-to-speech",
    "界面语言": "Interface language",
    "，而不是一整段长录音——Irodori 作者说模型是用拼接的短句训练的，多段短录音明显更像本人。可以按住 Ctrl 多选。要求：单人、没有背景音乐和杂音，WAV 最稳（MP3 可能读不出来）。超过 30 秒会自动截断，录音只存在你电脑的 refs 文件夹里。": " rather than one long take — Irodori's author notes the model was trained on stitched-together short utterances, and several short clips come out noticeably more like the real person. Hold Ctrl to multi-select. Requirements: one speaker, no background music or noise; WAV is safest (MP3 may not read). Anything past 30 seconds is trimmed, and the recordings stay in the refs folder on your own machine.",

    /* 下面这些是后端发过来的文字（引擎说明、导出预设、音色列表）。
       observer 不管文字来自哪里，所以加进词典就能跟着翻。 */
    "女声 · jf_gongitsune": "Female · jf_gongitsune",
    "女声 · jf_tebukuro": "Female · jf_tebukuro",
    "女声 · jf_nezumi": "Female · jf_nezumi",
    "女声 · jf_alpha": "Female · jf_alpha",
    "男声 · jm_kumo": "Male · jm_kumo",
    "女声 · bf_isabella": "Female · bf_isabella",
    "女声 · af_jessica": "Female · af_jessica",
    "女声 · af_nicole": "Female · af_nicole",
    "女声 · af_alloy": "Female · af_alloy",
    "女声 · af_aoede": "Female · af_aoede",
    "女声 · af_bella": "Female · af_bella",
    "女声 · af_heart": "Female · af_heart",
    "女声 · af_river": "Female · af_river",
    "女声 · af_sarah": "Female · af_sarah",
    "女声 · bf_alice": "Female · bf_alice",
    "女声 · af_kore": "Female · af_kore",
    "女声 · af_nova": "Female · af_nova",
    "女声 · bf_emma": "Female · bf_emma",
    "女声 · bf_lily": "Female · bf_lily",
    "女声 · af_sky": "Female · af_sky",
    "男声 · am_michael": "Male · am_michael",
    "男声 · am_fenrir": "Male · am_fenrir",
    "男声 · bm_daniel": "Male · bm_daniel",
    "男声 · bm_george": "Male · bm_george",
    "男声 · am_santa": "Male · am_santa",
    "男声 · bm_fable": "Male · bm_fable",
    "男声 · bm_lewis": "Male · bm_lewis",
    "男声 · am_adam": "Male · am_adam",
    "男声 · am_echo": "Male · am_echo",
    "男声 · am_eric": "Male · am_eric",
    "男声 · am_liam": "Male · am_liam",
    "男声 · am_onyx": "Male · am_onyx",
    "男声 · am_puck": "Male · am_puck",
    "女声 · 预置混合": "Female · preset blend",
    "男声 · 预置混合": "Male · preset blend",
    "CosyVoice 3，中文主力（阿里通义，Apache 2.0）。官方公布的中文字错率 0.81%，带 18 种方言，语气指示里可以写「用四川话」「语速稍快」这类要求。\n它和其他引擎的区别：没有内置音色，声音完全由一段参考音频决定。本程序已经接好仓库自带的一段中文女声，所以装完就能直接生成；要做自己的角色，到克隆页上传 5–10 秒干净录音，存成角色之后同一个角色每次都是同一个声音。": "CosyVoice 3, the Chinese engine (Alibaba Tongyi, Apache 2.0). Officially reported 0.81% character error rate, 18 dialects, and the instruction box takes requests like “speak Sichuanese” or “a little faster”.\nWhat sets it apart: it has no built-in voices — the voice comes entirely from a reference recording. Shengfang already wires up the Chinese female sample that ships with the model, so it works as soon as it installs. For your own character, upload 5–10 seconds of clean audio on the cloning page and save it as a character; from then on that character always sounds the same.",
    "Chatterbox，英语主力（Resemble AI，MIT）。官方盲测里胜过 ElevenLabs，5–10 秒录音就能克隆。输出带听不见的 PerTh 水印，用来标明这是 AI 生成的。": "Chatterbox, the English engine (Resemble AI, MIT). Beat ElevenLabs in Resemble AI's own blind tests and clones from 5–10 seconds of audio. Its output carries an inaudible PerTh watermark marking it as AI-generated.",
    "Qwen3-TTS（阿里，Apache 2.0）。负责韩语、法语、西班牙语、意大利语，中日英也能兜底。有预设音色，也能用文字描述声音。每个模型约 4.2 GB。": "Qwen3-TTS (Alibaba, Apache 2.0). Covers Korean, French, Spanish and Italian, and can stand in for Chinese, Japanese and English. It has preset voices and can also build one from a written description. About 4.2 GB per model.",
    "Irodori-TTS，日语主力，能做笑声叹气这类表情。下载量较大。": "Irodori-TTS, the Japanese engine. It can laugh and sigh. A fairly large download.",
    "48 kHz / 16-bit PCM / 单声道。要做 3D 衰减就必须单声道，立体声素材 UE 不会空间化。": "48 kHz / 16-bit PCM / mono. Mono is required for 3D attenuation — UE will not spatialise a stereo asset.",
    "48 kHz / 16-bit PCM / 单声道。": "48 kHz / 16-bit PCM / mono.",
    "48 kHz / 24-bit，声道保持原样。压缩交给 Wwise 自己做，所以源文件给足精度。": "48 kHz / 24-bit, channels unchanged. Wwise does its own compression, so the source keeps full precision.",
    "48 kHz / 24-bit，声道保持原样。": "48 kHz / 24-bit, channels unchanged.",
    "不改采样率、不改位深、不动响度，只按命名规则打包。": "No change to sample rate, bit depth or loudness — just packaged under the naming pattern.",
    "原样": "As is",
    "日本語 · Kokoro（快速预览）": "Japanese · Kokoro (quick preview)",
    "English US · Kokoro（快速预览）": "English US · Kokoro (quick preview)",
    "English UK · Kokoro（快速预览）": "English UK · Kokoro (quick preview)",
    "中文 · CosyVoice 3": "Chinese · CosyVoice 3",
    "中文 · Qwen3": "Chinese · Qwen3",
    "我克隆的音色": "Cloned by me",
    "自己描述声音": "Describe the voice",
    "只用下面的描述": "Uses only the description below",
    "预置描述": "Preset description",
    "自带示例音色": "Bundled sample voice",
    "中文女声 · 装好就能用": "Chinese female · works out of the box",
    "默认音色": "Default voice",
    "内置": "Built-in",
    "我的声音": "My voice",
    "语气指示（可留空）": "Instruction (optional)",
    "例：用四川话，语速稍快": "e.g. speak Sichuanese, a little faster",
    "声音描述 / 补充（用日语写；选了预置音色时可留空）": "Voice description or notes (write it in Japanese; optional when a preset voice is chosen)",
    "语气指示 / 声音描述（选“自己描述声音”时必填，其他情况可留空）": "Instruction or voice description (required when “Describe the voice” is chosen, optional otherwise)",
    "30 多岁女性 · 沉稳": "Woman in her thirties · composed",
    "20 多岁女性 · 明快": "Woman in her twenties · bright",
    "50 多岁女性 · 温和": "Woman in her fifties · gentle",
    "30 多岁男性 · 沉稳": "Man in his thirties · composed",
    "20 多岁男性 · 爽朗": "Man in his twenties · cheerful",
    "40 多岁男性 · 低沉": "Man in his forties · deep",
    "60 多岁男性 · 温和": "Man in his sixties · gentle",
    "成熟女性 · 低沉冷静": "Mature woman · low and calm",
    "年轻女性 · 慵懒": "Young woman · languid",
    "女性 · 清晰播报": "Female · clear announcer",
    "男性 · 清晰播报": "Male · clear announcer",
    "男性 · 粗声直率": "Male · gruff and blunt",
    "日语女声 · 轻快": "Japanese female · light",
    "英语男声 · 有节奏感": "English male · rhythmic",
    "美式英语男声 · 阳光": "US English male · sunny",
    "中文女声 · 明亮": "Chinese female · bright",
    "中文女声 · 温柔": "Chinese female · gentle",
    "中文男声 · 低沉": "Chinese male · deep",
    "韩语女声 · 温暖": "Korean female · warm",
    "北京话男声": "Beijing-accent male",
    "四川话男声": "Sichuanese male",

    /* 表现标签的按钮文字是 emoji + 空格 + 标签，整串才是文本节点 */
    "🤭 笑": "🤭 laugh",
    "😮‍💨 叹气": "😮‍💨 sigh",
    "⏸️ 停顿": "⏸️ pause",
    "👂 耳语": "👂 whisper",
    "🥺 颤声": "🥺 trembling",
    "😭 哭腔": "😭 tearful",
    "😪 犯困": "😪 sleepy",
    "🫶 温柔": "🫶 gentle",

    /* 轨道名和语言组标签 */
    "音效": "Sound effects",
    "音效 · 即将推出": "Sound effects · coming soon",
    "音乐 · 即将推出": "Music · coming soon",
    "音效和音乐生成：即将推出。": "Sound effects and music: coming soon.",
    "正在挑选许可允许商用的模型，接好之后会出现在这里。": "We're picking models whose licences allow commercial use; they'll show up here once they're in.",
    "音乐": "Music",
    "日本語 · Qwen3": "Japanese · Qwen3",
    "English · Qwen3": "English · Qwen3",
    "한국어 · Qwen3": "Korean · Qwen3",
    "Français · Qwen3": "French · Qwen3",
    "Español · Qwen3": "Spanish · Qwen3",
    "Italiano · Qwen3": "Italian · Qwen3",
    "日本語 · Irodori": "Japanese · Irodori",
    "English · Chatterbox": "English · Chatterbox",
    "日本語 · AivisSpeech": "Japanese · AivisSpeech",

    /* 台词库 */
    "1 版": "1 take",
    "2 版": "2 takes",
    "3 版": "3 takes",
    "停止": "Stop",
    "取消": "Cancel",
    "确定": "OK",
    "另存为": "Save as",
    "只看": "Show only",
    "导入": "Import",
    "台词库名字": "Library name",
    "当前台词库": "Current library",
    "把剧本导入成台词库：每句台词有自己的 ID，导出的文件名就是这个 ID，游戏里的台词系统能直接对上。剧本改了再导入一次，只有改过的句子需要重做。": "Import a script into a line library: every line gets its own ID, and exported files are named by that ID, so your game's dialogue system can match them directly. When the script changes, import it again and only the changed lines need redoing.",
    "导入：粘贴「角色名：台词」，一行一句；或者选一个 CSV / Yarn Spinner 的 strings 表": "Import: paste “Name: line”, one per row, or choose a CSV or a Yarn Spinner strings file",
    "或者选文件": "or choose a file",
    "角色：给剧本里的每个名字选一个声音": "Cast: pick a voice for each name in the script",
    "生成需要的句子": "Generate what is needed",
    "每句生成": "Takes per line",
    "导出给": "Export for",
    "导出音频": "Export audio",
    "导出台词表 CSV": "Export line sheet (CSV)",
    "待生成": "To generate",
    "需重做": "Needs redo",
    "未选定": "Not picked",
    "已选定": "Picked",
    "已从剧本删除": "Removed from script",
    "草稿": "Draft",
    "这个台词库默认用「": "This library defaults to “",
    "」。用角色的话，以角色自己的语言为准。": "”. Characters use their own language.",
    "新导入的台词库会用「语音合成」页当前选的语言：": "A new import uses the language selected on the Synthesis page: ",
    "先导入剧本。": "Import a script first.",
    "生成需要的": "Generate the",
    "都生成好了": "All generated",
    "— 还没选 —": "— not chosen —",
    "ID 代号": "ID prefix",
    "新句子的 ID 会用这个代号开头，比如 anna_001。只能用小写英文、数字和下划线。": "New line IDs start with this prefix, e.g. anna_001. Lowercase letters, digits and underscores only.",
    "定声": "Lock voice",
    "这个声音是 Qwen3 按文字描述设计的：各句都用同一个种子，所以是同一个人；但多出的版本会换种子，会变成另一个人。定声会把它已选定的最长一句存成参考音频，之后多出几版也是同一个人。": "This voice was designed by Qwen3 from a text description. Every line uses the same seed, so they are the same person, but extra takes change the seed and become someone else. Locking saves its longest picked line as a reference clip, so extra takes stay the same person.",
    "没有这个状态的句子。": "No lines in this state.",
    "台词库是空的。": "The library is empty.",
    "语气说明（可不填），例如：小声、有点犹豫": "Delivery note (optional), e.g. quietly, a little hesitant",
    "点一下修改": "Click to edit",
    "（旁白）": "(narration)",
    "语气：": "Delivery: ",
    "▶ 连上下句": "▶ With context",
    "按 上一句 → 这一句 → 下一句 连着播放": "Plays previous → this → next line",
    "+2 版": "+2 takes",
    "已锁定": "Locked",
    "锁定": "Lock",
    "锁定后，角色设置改了也不会把这一句标成需重做": "When locked, changing the character will not mark this line for redo",
    "从台词库删掉": "Remove from library",
    "只留选中的": "Keep picked only",
    "这一句已经不在剧本里了，把它从台词库里删掉": "This line is no longer in the script; remove it from the library",
    "删掉没选中的版本": "Delete the takes that were not picked",
    "先点数字选定一版。": "Click a number to pick a take first.",
    "再点一次确认删除": "Click again to delete",
    "先粘贴剧本，或者选一个文件。": "Paste a script or choose a file first.",
    "导入完成：新增 ": "Imported: ",
    "正在导出…": "Exporting…",
    "生成完了。": "Done.",
    "已停止。": "Stopped.",
    "失败的句子：": "Failed lines: ",
    "选声音": "Choose a voice",
    "点一下试听并选定这一版": "Click to play and pick this take",
    "导入失败": "Import failed",
    "导出失败": "Export failed",
    "草稿（空）": "Draft (empty)",
    "更新这个台词库": "Update this library",
    "把改过的剧本并进当前台词库：只有改过的句子会变成需重做。要开一份新的，先在上面选「草稿」。": "Merges the edited script into this library: only changed lines are marked for redo. To start a new one, choose “Draft” above first.",
    /* v0.3 多语言台词库 */
    "语言": "Languages",
    "加一种语言": "Add a language",
    "＋ 加一种语言": "+ Add a language",
    "这份是": "This file is",
    "原文": "Original",
    "导出哪种语言": "Which languages to export",
    "全部语言": "All languages",
    "没有译文": "No translation",
    "（原文）": " (original)",
    "各语言并排": "Side by side",
    "同一句的各种语言放在一起，连着听，判断是不是同一个人": "Shows every language of a line together so you can play them in a row and hear whether it is the same person",
    "（还没有译文，点一下填）": "(no translation yet — click to add)",
    "语气说明各语言共用；清空译文就回到「没有译文」。": "The delivery note is shared by all languages. Clearing a translation sets it back to “No translation”.",
    "▶ 连播各语言": "▶ Play all languages",
    "按语言顺序连着播放这一句的选定版本": "Plays the picked take of this line in each language, one after another",
    "试听": "Play",
    "▶ 身份音频": "▶ Identity clip",
    "其他语言都克隆这一段，所以几种语言是同一个人": "Every other language clones this clip, so all languages sound like the same person",
    "生成身份音频": "Make identity clip",
    "重做身份音频": "Remake identity clip",
    "用原文的声音念一段约 10 秒的句子，存成这个角色的身份音频。原文以外的语言都克隆它。": "Reads a sentence of about 10 seconds in the original-language voice and saves it as this character's identity clip. Every other language clones it.",
    "这种语言用哪个引擎克隆身份音频": "Which engine clones the identity clip for this language",
    "没有装能说这种语言的引擎": "No installed engine speaks this language",
    "身份音频做好了：点「▶ 身份音频」听一下。满意的话，原文以外的语言都会克隆它。": "The identity clip is ready. Click “▶ Identity clip” to listen. If you like it, every language other than the original will clone it.",
    "这个角色还没有身份音频": "This character has no identity clip yet",
    /* v0.3 表演控制 */
    "情绪": "Emotion",
    "强度": "Intensity",
    "情绪：不设": "Emotion: none",
    "平静": "Calm",
    "开心": "Happy",
    "难过": "Sad",
    "生气": "Angry",
    "害怕": "Scared",
    "吃惊": "Surprised",
    "疲惫": "Tired",
    "小声": "Whisper",
    "大喊": "Shout",
    "轻": "Light",
    "中": "Medium",
    "强": "Strong",
    "停顿：在台词里写 [0.5s]": "Pause: write [0.5s] in the line",
    "这个声音不收情绪，只会调语速和停顿。": "This voice ignores emotion; only speed and pauses apply.",
    "这个声音只能调强度，不分情绪种类。": "This voice only takes intensity, not the kind of emotion.",
    "这个声音是 Qwen3 按文字描述设计的，加情绪会改变描述，可能听起来像另一个人。": "This voice was designed by Qwen3 from a text description. Adding an emotion changes the description, so it may sound like a different person.",
    /* v0.3 字幕 */
    "字幕和时间表": "Subtitles & timing",
    "每句再出同名的 .srt、.vtt 字幕和 .json 时间表（逐字时间、2D 口型）。逐字时间要装「引擎」页的「对齐与校对」；没装就是整句字幕。": "Also writes .srt and .vtt subtitles and a .json timing sheet (per-character timing, 2D mouth shapes) next to each line. Per-character timing needs the “Align & check” component on the Engines page; without it you get one subtitle per line.",
    "正在导出…（第一次算逐字时间要加载对齐组件，会慢一些）": "Exporting… (the first per-character timing loads the align component, so it takes a little longer)",
    "对齐与校对": "Align & check",
    "对齐与校对（阿里 Qwen3-ForcedAligner 和 Qwen3-ASR，Apache 2.0）。不是语音引擎：台词库导出时给每个字算出起止时间，做字幕文件、逐字时间表和 2D 口型；也用来听写生成的台词，找出念错的版本。不装也能导出整句字幕。约 2.5 GB。": "Align & check (Alibaba's Qwen3-ForcedAligner and Qwen3-ASR, Apache 2.0). Not a voice engine: when exporting a line library it works out when each character starts and ends, for subtitle files, per-character timing sheets and 2D mouth shapes; it also transcribes generated lines to find takes that misread the text. Without it you can still export one subtitle per line. About 2.5 GB.",
    /* v0.3 听写校对 */
    "可能念错": "May be misread",
    "听写校对": "Listening check",
    "让「对齐与校对」组件把还没校对过的版本听一遍，和台词比对，标出可能念错的版本。新生成的句子会自动校对。": "Has the “Align & check” component listen to takes that haven't been checked yet, compare them with the script, and flag takes that may be misread. Newly generated lines are checked automatically.",
    "可能念错了，听写出来是：": "May be misread. Heard as: ",
    "（换一版听听，或者 +2 版）": " (try another take, or +2 takes)",
    "（点 +2 版再出几版）": " (click +2 takes for more)",
    "这一版可能念错了，听写出来是：": "This take may be misread. Heard as: ",
    "听写出来是：": "Heard as: ",
    "校对完了。": "Check finished. ",
    "都对得上。": "all match the script.",
    "没装「对齐与校对」组件，没做听写校对": "The “Align & check” component isn't installed, so no listening check was done",
    "听写校对没做成：": "Listening check failed: ",
    "听写失败：": "Transcription failed: ",
    "要先在「引擎」页装「对齐与校对」组件": "Install the “Align & check” component on the Engines page first",
    "没有要听写的版本：都校对过了": "Nothing to check: every take has already been checked",
    "听写校对中": "Checking by listening"
  };

  var JA = {
    "声坊": "声坊",
    "本地语音合成工作台": "ローカル音声合成ツール",
    "对轨": "タイムライン",
    "语音合成": "音声合成",
    "台词库": "セリフ帳",
    "导出": "書き出し",
    "引擎": "エンジン",
    "功能": "メニュー",

    "导入一段视频，把做好的语音拖到对的时间点上，边放边对。对完导出一条混好的音轨；装了 ffmpeg 还能直接导出带声音的视频。":
      "動画を読み込み、作った音声を合わせたい位置にドラッグして、再生しながら調整できます。最後にミックスした音声を書き出せます。ffmpeg があれば音声付きの動画としても書き出せます。",
    "工程": "プロジェクト",
    "保存": "保存",
    "打开…": "開く…",
    "新建": "新規",
    "把视频拖进来，或者": "ここに動画をドロップ、または",
    "选择视频文件": "ファイルを選ぶ",
    "没有视频也能用：当成纯音频的多轨来摆。": "動画がなくても、音声のマルチトラックとして使えます。",
    "语音": "音声",
    "生成并放到时间轴": "生成してタイムラインへ",
    "素材": "素材",
    "刷新": "更新",
    "全部": "すべて",
    "点一下就放到播放头的位置。": "クリックすると再生ヘッドの位置に入ります。",
    "播放": "再生",
    "暂停": "一時停止",
    "回到开头": "先頭へ",
    "缩放": "拡大率",
    "时间轴上还没有东西。": "タイムラインにはまだ何もありません。",
    "时间轴还空着": "タイムラインは空です",
    "正在混音…": "ミックス中…",
    "下载音轨": "音声を保存",
    "导出好了。": "書き出しました。",
    "下载带声音的视频": "音声付き動画を保存",
    "移到播放头": "再生ヘッドへ",
    "移除": "削除",
    "开始": "開始",
    "音量": "音量",
    "对白": "台詞",
    "对白串": "台詞の連結",
    "混音": "ミックス",
    "复制失败": "コピーに失敗",
    "（已就绪）": "（準備完了）",
    "这一类还没有素材。": "この種類の素材はまだありません。",
    "还没有素材。先去「语音合成」或「台词库」做几条，做完会自动出现在这里。":
      "素材がまだありません。「音声合成」か「セリフ帳」でいくつか作ると、ここに並びます。",

    "语言与引擎": "言語とエンジン",
    "重新检测": "再検出",
    "要朗读的文本": "読み上げる文片",
    "/ 5000 字": "/ 5000 文字",
    "填入示例文本": "例文を入れる",
    "日语读音": "読みの確認",
    "查看读音": "読みを表示",
    "生成前先看一遍假名读音，读错的词加进下面的词典。":
      "生成前に仮名の読みを確認し、読み違いは下の辞書に追加してください。",
    "读错的词": "読み違う語",
    "正确读音（假名）": "正しい読み（仮名）",
    "加入词典": "辞書に追加",
    "词典还是空的。": "辞書は空です。",
    "音色（": "音声（",
    "个）": "）",
    "角色（固定声线）": "キャラクター（固定の声）",
    "选中之后，下面的音色和参数都听角色的——同一个角色说什么都是同一个人。":
      "選んだら、下の音声と設定はそのキャラクターに従います。同じキャラクターなら、何を話しても同じ人の声になります。",
    "克隆一个音色": "声をクローン",
    "参考录音（可多选）": "参照音声（複数選択可）",
    "音色名字": "音声の名前",
    "保存音色": "音声を保存",
    "录音里说的内容（可留空，填了更像）": "録音の内容（空欄可。入れるとより似ます）",
    "混合出新音色": "音声を混ぜて作る",
    "主音色": "主の音声",
    "副音色": "副の音声",
    "副音色比例": "副の音声の割合",
    "名字": "名前",
    "语速": "速さ",
    "感情强度": "感情の強さ",
    "贴近录音": "録音への近さ",
    "表现力": "表現力",
    "音高": "音の高さ",
    "半音": "半音",
    "生成语音": "音声を生成",
    "请先输入文本。": "まず文片を入力してください。",
    "生成中…": "生成中…",
    "生成中": "生成中",
    "加载模型中…": "モデル読み込み中…",
    "还没有可用的语音引擎，去「引擎」页装一个":
      "使えるエンジンがありません。「エンジン」タブで入れてください。",
    "放到时间轴了。": "タイムラインに入れました。",
    "先写点什么。": "まず何か書いてください。",
    "还没有克隆的音色。": "クローンした音声はまだありません。",
    "请先选录音文件。": "まず録音ファイルを選んでください。",
    "请给这个音色起个名字。": "この音声に名前を付けてください。",
    "正在保存…": "保存中…",
    "读不出文件": "ファイルを読み込めません",
    "按来源筛选": "素材の経路で絞り込み",
    "例：我的声音": "例：私の声",
    "例：低沉男声": "例：低い男性の声",

    "我克隆的": "クローン済み",
    "按描述生成": "文章で指定",
    "内置音色": "内蔵",
    "女声": "女性",
    "男声": "男性",
    "笑": "笑い",
    "叹气": "ため息",
    "停顿": "間",
    "耳语": "\u3055\u3055\u3084\u304d",
    "颤声": "震え声",
    "哭腔": "泣き声",
    "犯困": "眠そう",
    "温柔": "優しく",
    "日语主力 · Irodori": "日本語 · Irodori",
    "多语言 · Qwen3": "多言語 · Qwen3",
    "英语主力 · Chatterbox": "英語 · Chatterbox",
    "中文主力 · CosyVoice 3": "中国語 · CosyVoice 3",
    "快速预览 · Kokoro": "下読み用 · Kokoro",

    "存成角色": "キャラクターとして保存",
    "不指定": "指定なし",
    "种子": "シード",
    "删除角色": "キャラクターを削除",
    "★ 角色": "★ キャラクター",

    "剧本": "台本",
    "行": "行",
    "填入示例": "例を入れる",
    "秒": "秒",
    "出错了：": "エラー：",

    "目标引擎": "書き出し先",
    "采样率": "サンプリング周波数",
    "位深": "ビット深度",
    "保持原样": "そのまま",
    "32 bit 浮点": "32 bit 浮動小数点",
    "混成单声道": "モノラルにまとめる",
    "统一响度": "ラウドナスを揃える",
    "目标": "目標",
    "峰值上限": "ピーク上限",
    "淡入": "フェードイン",
    "淡出": "フェードアウト",
    "掐掉首尾静音": "前後の無音を切る",
    "文件命名": "ファイル名",
    "选要导出的音频": "書き出す音声を選ぶ",
    "全选": "すべて選択",
    "清空": "選択を解除",
    "导出并打包": "書き出してまとめる",
    "台词": "台詞",
    "还没选": "未選択",
    "导出失败。": "書き出しに失敗しました。",

    "安装中": "インストール中",
    "未安装": "未インストール",
    "已安装": "インストール済み",
    "已就绪": "準備完了",
    "加载中": "読み込み中",
    "安装": "インストール",
    "现在加载到显存": "今すぐ VRAM に読み込む",
    "无法获取引擎状态": "エンジンの状態を取得できません",
    "显卡": "GPU",
    "本机": "CPU",
    "正在加载": "読み込み中",

    "已生成": "生成済み",
    "下载 WAV": "WAV を保存",
    "删除": "削除",
    "耗时": "所要",
    "段": "本",
    "未命名": "名称未設定",
    "请求失败": "リクエスト失敗",
    "出错：": "エラー：",
    "启动失败：": "起動できませんでした：",
    "已保存": "保存しました",
    "s，拖动可改位置，上下拖可换轨）": "s・ドラッグで位置を変更、上下にドラッグでトラック変更）",
    "…已等待": "…経過 ",
    "」存好了。以后选它说话都是这个声音。": "」を保存しました。これを選べば毎回この声になります。",
    "上": "",
    "个": "",
    "个文件…": " 件…",
    "个文件。": " 件。",
    "例：おり": "例：おり",
    "例：降り": "例：降り",
    "先给工程起个名字。": "まずプロジェクトに名前を付けてください。",
    "删除角色「": "キャラクター「",
    "可用": "使えるもの：",
    "同一时间只保留一个后台引擎，切换时另一个会被关闭。": "常駐するエンジンは一つだけで、切り替えるともう一方は終了します。",
    "名字、": "名前、",
    "处理": "処理",
    "安装中…已用": "インストール中… ",
    "安装脚本已结束。": "インストールが終了しました。",
    "安装脚本退出码": "インストールの終了コード ",
    "导出为": "書き出し名",
    "导出失败：": "書き出しに失敗しました：",
    "导出好了，共": "書き出しました。全 ",
    "已就绪（运行在": "準備完了（",
    "序号、": "連番、",
    "建议一次选 3–6 段短录音（每段 3–8 秒，合计 20–30 秒）": "短い録音を一度に 3〜6 本選んでください（各 3〜8 秒、合計 20〜30 秒）",
    "想要更自然的日语：打开 AivisSpeech 应用后点": "より自然な日本語にするには、AivisSpeech を起動してから",
    "把两个内置音色按比例混合成一个新音色。主音色决定归到男声还是女声；副音色可以选其他语言的，用来改变音色质感。": "内蔵の音声を二つ混ぜて新しい声を作ります。主の音声が男性・女性どちらに分類されるかを決め、副の音声は他言語のものも選べます。声質を変えるのに使います。",
    "按游戏引擎的导入要求统一转换采样率、位深和声道，把所有片段的响度对齐到同一个值，再按命名规则打包。响度用 ITU-R BS.1770-4 测量，和 UE5、Wwise 用的是同一套标准，所以进引擎后不用再逐个调音量。": "書き出し先のゲームエンジンが求める形式（サンプリング周波数・ビット深度・チャンネル）に変換し、すべてのクリップのラウドネスを同じ値に揃えてから、命名規則どおりにまとめます。ラウドネスは ITU-R BS.1770-4 で測ります。UE5 や Wwise と同じ規格なので、取り込んだあとに音量を一つずつ直す必要はありません。",
    "插入表现（可选。点一下插到文本光标处；加了会明显放大演绎，想要平实的语气就别加）": "演技タグを挿入（任意。クリックでカーソル位置に入ります。演技が大きく強調されるので、素直な口調にしたいときは入れないでください）",
    "文件": "ファイル",
    "正在后台运行安装脚本。下载很大，可能要几十分钟，这期间可以继续用别的功能。": "インストールをバックグラウンドで実行しています。ダウンロードが大きく数十分かかることもありますが、その間も他の機能は使えます。",
    "正在转换": "変換中 ",
    "每个引擎都是单独下载的，按需要装就行。显存有限，同一时间只有一个引擎留在后台，切换时另一个会自动关掉。": "エンジンはそれぞれ個別のダウンロードです。必要なものだけ入れてください。VRAM に限りがあるため常駐するのは一つだけで、切り替えるともう一方は自動で終了します。",
    "生成什么": "何を生成するか",
    "秒 · 耗时": "秒 ・ 所要",
    "秒。": " 秒。",
    "第一次使用会从 Hugging Face 下载模型（每个约 4.5 GB）。建议用显卡，CPU 上会很慢。": "初回は Hugging Face からモデルを取得します（各約 4.5 GB）。GPU を推奨します。CPU では遅くなります。",
    "第一次使用会从 Hugging Face 下载模型。建议用显卡，CPU 上会很慢。": "初回は Hugging Face からモデルを取得します。GPU を推奨します。CPU では遅くなります。",
    "（实验性支持）": "（実験的サポート）",
    "，CPU 上生成会很慢": "・CPU での生成は遅くなります",
    "第一次加载约 3.4 GB 的模型，可能要几分钟。": "初回は約 3.4 GB のモデルを読み込むため、数分かかることがあります。",
    "结果": "結果",
    "给这个声线起个名字（比如：梅、老师、旁白）": "この声に名前を付けてください（例：メイ、先生、ナレーション）",
    "角色、": "キャラクター、",
    "角色「": "キャラクター「",
    "角色名：台词": "名前：台詞",
    "认不出来": "は認識できません",
    "语言。会变成：": "言語。こうなります：",
    "语速缓急（越大越口语）": "緩急（大きいほど口語的）",
    "说一句话，或描述一个声音": "台詞を書く、または声を説明する",
    "说一句话，比如：行くぞ、準備はいいか？": "台詞を入れてください。例：行くぞ、準備はいいか？",
    "读不到导出预设：": "書き出しのプリセットを読めません：",
    "还没加载，点生成时会先加载。": "まだ読み込んでいません。生成すると先に読み込まれます。",
    "还没有内容。生成的音频会保存在 outputs 文件夹，并显示在这里。": "まだ何もありません。生成した音声は outputs フォルダに保存され、ここに並びます。",
    "还没有角色。在下面「已生成」里挑一条你喜欢的声音，点「存成角色」。": "キャラクターがまだありません。下の「生成済み」から気に入った声を選び、「キャラクターとして保存」を押してください。",
    "还没有音频。先去「语音合成」或「台词库」生成一些。": "音声がまだありません。「音声合成」か「セリフ帳」で作ってください。",
    "这里显示的是参考读音；AivisSpeech 有自己的读法，但下面词典里的词同样会被替换。": "ここに出るのは参考の読みです。AivisSpeech には独自の読みがありますが、下の辞書に入れた語は同じように置き換わります。",
    "选了": "選択 ",
    "（": "（",
    "（复制失败：": "（コピーに失敗：",
    "（正在复制到工程里，导出带声音的视频需要它）": "（プロジェクトにコピー中。音声付き動画の書き出しに必要です）",
    "（没写角色名）": "（名前なし）",
    "（调低更平实）": "（下げると素直になります）",
    "（调高更像本人）": "（上げるほど本人に近づきます）",
    "）": "）",
    "，仍然可以对轨，但导不出带声音的视频）": " ・音を合わせる作業はできますが、音声付き動画は書き出せません）",
    "，加载用了": "・読み込み ",
    "，看下面的日志。": " ・下のログを見てください。",
    "，这里会多出“日本語 · AivisSpeech”。": " を押すと「日本語 · AivisSpeech」が現れます。",
    "声坊 · 本地语音合成": "声坊 · ローカル音声合成",
    "界面语言": "表示言語",
    "，而不是一整段长录音——Irodori 作者说模型是用拼接的短句训练的，多段短录音明显更像本人。可以按住 Ctrl 多选。要求：单人、没有背景音乐和杂音，WAV 最稳（MP3 可能读不出来）。超过 30 秒会自动截断，录音只存在你电脑的 refs 文件夹里。": "をおすすめします。長い録音一本よりこのほうがよく似ます。Irodori の作者によると、モデルは短い発話を継ぎ合わせて学習しているそうです。Ctrl を押しながら複数選択できます。条件は、話し手が一人で、BGM や雑音がないこと。WAV が最も安全です（MP3 は読めないことがあります）。30 秒を超える分は切り詰められ、録音はご自分のパソコンの refs フォルダーにしか置かれません。",

    /* 下面这些是后端发过来的文字（引擎说明、导出预设、音色列表）。
       observer 不管文字来自哪里，所以加进词典就能跟着翻。 */
    "女声 · jf_gongitsune": "女性 · jf_gongitsune",
    "女声 · jf_tebukuro": "女性 · jf_tebukuro",
    "女声 · jf_nezumi": "女性 · jf_nezumi",
    "女声 · jf_alpha": "女性 · jf_alpha",
    "男声 · jm_kumo": "男性 · jm_kumo",
    "女声 · bf_isabella": "女性 · bf_isabella",
    "女声 · af_jessica": "女性 · af_jessica",
    "女声 · af_nicole": "女性 · af_nicole",
    "女声 · af_alloy": "女性 · af_alloy",
    "女声 · af_aoede": "女性 · af_aoede",
    "女声 · af_bella": "女性 · af_bella",
    "女声 · af_heart": "女性 · af_heart",
    "女声 · af_river": "女性 · af_river",
    "女声 · af_sarah": "女性 · af_sarah",
    "女声 · bf_alice": "女性 · bf_alice",
    "女声 · af_kore": "女性 · af_kore",
    "女声 · af_nova": "女性 · af_nova",
    "女声 · bf_emma": "女性 · bf_emma",
    "女声 · bf_lily": "女性 · bf_lily",
    "女声 · af_sky": "女性 · af_sky",
    "男声 · am_michael": "男性 · am_michael",
    "男声 · am_fenrir": "男性 · am_fenrir",
    "男声 · bm_daniel": "男性 · bm_daniel",
    "男声 · bm_george": "男性 · bm_george",
    "男声 · am_santa": "男性 · am_santa",
    "男声 · bm_fable": "男性 · bm_fable",
    "男声 · bm_lewis": "男性 · bm_lewis",
    "男声 · am_adam": "男性 · am_adam",
    "男声 · am_echo": "男性 · am_echo",
    "男声 · am_eric": "男性 · am_eric",
    "男声 · am_liam": "男性 · am_liam",
    "男声 · am_onyx": "男性 · am_onyx",
    "男声 · am_puck": "男性 · am_puck",
    "女声 · 预置混合": "女性 · 既定ブレンド",
    "男声 · 预置混合": "男性 · 既定ブレンド",
    "CosyVoice 3，中文主力（阿里通义，Apache 2.0）。官方公布的中文字错率 0.81%，带 18 种方言，语气指示里可以写「用四川话」「语速稍快」这类要求。\n它和其他引擎的区别：没有内置音色，声音完全由一段参考音频决定。本程序已经接好仓库自带的一段中文女声，所以装完就能直接生成；要做自己的角色，到克隆页上传 5–10 秒干净录音，存成角色之后同一个角色每次都是同一个声音。": "CosyVoice 3、中国語の主力エンジン（Alibaba Tongyi、Apache 2.0）。公式発表の文字誤り率 0.81%、方言 18 種。語気指示の欄には「四川方言で」「少し速く」といった指定も書けます。\n他のエンジンとの違いは、内蔵の音声を持たないことです。声は参照音声だけで決まります。本ソフトではモデルに付属する中国語女性の見本を割り当ててあるので、入れたらすぐ使えます。自分のキャラクターにしたい場合は、クローンのページで 5〜10 秒のきれいな録音を読み込み、キャラクターとして保存してください。以後その声は毎回同じになります。",
    "Chatterbox，英语主力（Resemble AI，MIT）。官方盲测里胜过 ElevenLabs，5–10 秒录音就能克隆。输出带听不见的 PerTh 水印，用来标明这是 AI 生成的。": "Chatterbox、英語の主力エンジン（Resemble AI、MIT）。開発元のブラインド評価で ElevenLabs を上回り、5〜10 秒の録音で声を複製できます。出力には AI 生成であることを示す聞こえない PerTh ウォーターマークが入ります。",
    "Qwen3-TTS（阿里，Apache 2.0）。负责韩语、法语、西班牙语、意大利语，中日英也能兜底。有预设音色，也能用文字描述声音。每个模型约 4.2 GB。": "Qwen3-TTS（Alibaba、Apache 2.0）。韓国語・フランス語・スペイン語・イタリア語を担当し、中国語・日本語・英語にも使えます。プリセット音声があり、文章で声を指定することもできます。モデル 1 つあたり約 4.2 GB。",
    "Irodori-TTS，日语主力，能做笑声叹气这类表情。下载量较大。": "Irodori-TTS、日本語の主力エンジン。笑いやため息も出せます。ダウンロードはやや大きめです。",
    "48 kHz / 16-bit PCM / 单声道。要做 3D 衰减就必须单声道，立体声素材 UE 不会空间化。": "48 kHz / 16-bit PCM / モノラル。3D 減衰を使うにはモノラルが必要です。ステレオ素材は UE では空間化されません。",
    "48 kHz / 16-bit PCM / 单声道。": "48 kHz / 16-bit PCM / モノラル。",
    "48 kHz / 24-bit，声道保持原样。压缩交给 Wwise 自己做，所以源文件给足精度。": "48 kHz / 24-bit、チャンネルはそのまま。圧縮は Wwise 側で行うため、素材は精度を保ちます。",
    "48 kHz / 24-bit，声道保持原样。": "48 kHz / 24-bit、チャンネルはそのまま。",
    "不改采样率、不改位深、不动响度，只按命名规则打包。": "サンプリング周波数・ビット深度・ラウドネスは変更せず、命名規則どおりにまとめるだけです。",
    "原样": "そのまま",
    "日本語 · Kokoro（快速预览）": "日本語 · Kokoro（下読み用）",
    "English US · Kokoro（快速预览）": "English US · Kokoro（下読み用）",
    "English UK · Kokoro（快速预览）": "English UK · Kokoro（下読み用）",
    "中文 · CosyVoice 3": "中国語 · CosyVoice 3",
    "中文 · Qwen3": "中国語 · Qwen3",
    "我克隆的音色": "クローン済み",
    "自己描述声音": "声を文章で指定",
    "只用下面的描述": "下の説明だけを使います",
    "预置描述": "既定の説明",
    "自带示例音色": "付属の見本音声",
    "中文女声 · 装好就能用": "中国語女性 · 入れてすぐ使えます",
    "默认音色": "既定の音声",
    "内置": "内蔵",
    "我的声音": "私の声",
    "语气指示（可留空）": "語気の指示（任意）",
    "例：用四川话，语速稍快": "例：四川方言で、少し速く",
    "声音描述 / 补充（用日语写；选了预置音色时可留空）": "声の説明・補足（日本語で記入。プリセット音声を選んだ場合は任意）",
    "语气指示 / 声音描述（选“自己描述声音”时必填，其他情况可留空）": "語気の指示・声の説明（「声を文章で指定」を選んだ場合は必須、それ以外は任意）",
    "30 多岁女性 · 沉稳": "30 代女性 · 落ち着いた",
    "20 多岁女性 · 明快": "20 代女性 · 明るい",
    "50 多岁女性 · 温和": "50 代女性 · 穏やか",
    "30 多岁男性 · 沉稳": "30 代男性 · 落ち着いた",
    "20 多岁男性 · 爽朗": "20 代男性 · 快活",
    "40 多岁男性 · 低沉": "40 代男性 · 低め",
    "60 多岁男性 · 温和": "60 代男性 · 穏やか",
    "成熟女性 · 低沉冷静": "成熟した女性 · 低く冷静",
    "年轻女性 · 慵懒": "若い女性 · 気だるげ",
    "女性 · 清晰播报": "女性 · 明瞭なアナウンス",
    "男性 · 清晰播报": "男性 · 明瞭なアナウンス",
    "男性 · 粗声直率": "男性 · 荒く率直",
    "日语女声 · 轻快": "日本語女性 · 軽やか",
    "英语男声 · 有节奏感": "英語男性 · リズミカル",
    "美式英语男声 · 阳光": "アメリカ英語男性 · 明るい",
    "中文女声 · 明亮": "中国語女性 · 明るい",
    "中文女声 · 温柔": "中国語女性 · 穏やか",
    "中文男声 · 低沉": "中国語男性 · 低め",
    "韩语女声 · 温暖": "韓国語女性 · 温かい",
    "北京话男声": "北京方言の男性",
    "四川话男声": "四川方言の男性",

    /* 表现标签的按钮文字是 emoji + 空格 + 标签，整串才是文本节点 */
    "🤭 笑": "🤭 笑い",
    "😮‍💨 叹气": "😮‍💨 ため息",
    "⏸️ 停顿": "⏸️ 間",
    "👂 耳语": "👂 ささやき",
    "🥺 颤声": "🥺 震え声",
    "😭 哭腔": "😭 泣き声",
    "😪 犯困": "😪 眠そう",
    "🫶 温柔": "🫶 優しく",

    /* 轨道名和语言组标签 */
    "音效": "効果音",
    "音效 · 即将推出": "効果音 · 近日公開",
    "音乐 · 即将推出": "音楽 · 近日公開",
    "音效和音乐生成：即将推出。": "効果音と音楽の生成：近日公開。",
    "正在挑选许可允许商用的模型，接好之后会出现在这里。": "商用利用が認められたモデルを選定中です。組み込みが済みしだい、ここに表示されます。",
    "音乐": "音楽",
    "日本語 · Qwen3": "日本語 · Qwen3",
    "한국어 · Qwen3": "韓国語 · Qwen3",
    "Français · Qwen3": "フランス語 · Qwen3",
    "Español · Qwen3": "スペイン語 · Qwen3",
    "Italiano · Qwen3": "イタリア語 · Qwen3",
    "日本語 · Irodori": "日本語 · Irodori",
    "English · Chatterbox": "英語 · Chatterbox",
    "English · Qwen3": "英語 · Qwen3",
    "日本語 · AivisSpeech": "日本語 · AivisSpeech",

    /* 台词库 */
    "1 版": "1 テイク",
    "2 版": "2 テイク",
    "3 版": "3 テイク",
    "停止": "停止",
    "取消": "キャンセル",
    "确定": "OK",
    "另存为": "別名で保存",
    "只看": "表示",
    "导入": "読み込む",
    "台词库名字": "セリフ帳の名前",
    "当前台词库": "現在のセリフ帳",
    "把剧本导入成台词库：每句台词有自己的 ID，导出的文件名就是这个 ID，游戏里的台词系统能直接对上。剧本改了再导入一次，只有改过的句子需要重做。": "台本をセリフ帳に読み込みます。セリフごとに ID が付き、書き出すファイル名がその ID になるので、ゲームのセリフシステムとそのまま対応します。台本を直したらもう一度読み込めば、変わった行だけが再生成の対象になります。",
    "导入：粘贴「角色名：台词」，一行一句；或者选一个 CSV / Yarn Spinner 的 strings 表": "読み込み：「名前：セリフ」を 1 行 1 つで貼り付けるか、CSV / Yarn Spinner の strings 表を選んでください",
    "或者选文件": "またはファイルを選ぶ",
    "角色：给剧本里的每个名字选一个声音": "キャスト：台本の名前ごとに声を選ぶ",
    "生成需要的句子": "必要な行を生成",
    "每句生成": "1 行あたり",
    "导出给": "書き出し先",
    "导出音频": "音声を書き出す",
    "导出台词表 CSV": "セリフ表を書き出す（CSV）",
    "待生成": "未生成",
    "需重做": "要再生成",
    "未选定": "未決定",
    "已选定": "決定済み",
    "已从剧本删除": "台本から削除済み",
    "草稿": "下書き",
    "这个台词库默认用「": "このセリフ帳の既定は「",
    "」。用角色的话，以角色自己的语言为准。": "」です。キャラクターを使う場合はキャラクター自身の言語になります。",
    "新导入的台词库会用「语音合成」页当前选的语言：": "新しく読み込むと「音声合成」ページで選んでいる言語を使います：",
    "先导入剧本。": "先に台本を読み込んでください。",
    "生成需要的": "必要な行を生成：",
    "都生成好了": "すべて生成済み",
    "— 还没选 —": "— 未選択 —",
    "ID 代号": "ID の接頭辞",
    "新句子的 ID 会用这个代号开头，比如 anna_001。只能用小写英文、数字和下划线。": "新しいセリフの ID はこの接頭辞で始まります（例：anna_001）。小文字の英字・数字・アンダースコアのみ使えます。",
    "定声": "声を固定",
    "这个声音是 Qwen3 按文字描述设计的：各句都用同一个种子，所以是同一个人；但多出的版本会换种子，会变成另一个人。定声会把它已选定的最长一句存成参考音频，之后多出几版也是同一个人。": "この声は Qwen3 が文章による説明から作ったものです。各行は同じシードを使うので同じ人の声ですが、追加テイクはシードが変わるため別人になります。声を固定すると、決定済みのいちばん長い行を参照音声として保存し、追加テイクも同じ人の声になります。",
    "没有这个状态的句子。": "この状態の行はありません。",
    "台词库是空的。": "セリフ帳は空です。",
    "语气说明（可不填），例如：小声、有点犹豫": "演技の指示（任意）例：小声で、少しためらいがちに",
    "点一下修改": "クリックで編集",
    "（旁白）": "（ナレーション）",
    "语气：": "演技：",
    "▶ 连上下句": "▶ 前後と続けて",
    "按 上一句 → 这一句 → 下一句 连着播放": "前の行 → この行 → 次の行 の順に再生",
    "+2 版": "+2 テイク",
    "已锁定": "ロック中",
    "锁定": "ロック",
    "锁定后，角色设置改了也不会把这一句标成需重做": "ロックすると、キャラクターの設定を変えてもこの行は再生成の対象になりません",
    "从台词库删掉": "セリフ帳から削除",
    "只留选中的": "決定したものだけ残す",
    "这一句已经不在剧本里了，把它从台词库里删掉": "この行はもう台本にありません。セリフ帳から削除します",
    "删掉没选中的版本": "決定していないテイクを削除",
    "先点数字选定一版。": "先に番号を押してテイクを決めてください。",
    "再点一次确认删除": "もう一度押すと削除",
    "先粘贴剧本，或者选一个文件。": "先に台本を貼り付けるか、ファイルを選んでください。",
    "导入完成：新增 ": "読み込み完了：追加 ",
    "正在导出…": "書き出し中…",
    "生成完了。": "生成が終わりました。",
    "已停止。": "停止しました。",
    "失败的句子：": "失敗した行：",
    "选声音": "声を選ぶ",
    "点一下试听并选定这一版": "クリックで試聴してこのテイクに決定",
    "导入失败": "読み込みに失敗しました",
    "导出失败": "書き出しに失敗しました",
    "草稿（空）": "下書き（空）",
    "更新这个台词库": "このセリフ帳を更新",
    "把改过的剧本并进当前台词库：只有改过的句子会变成需重做。要开一份新的，先在上面选「草稿」。": "直した台本をこのセリフ帳に取り込みます。変わった行だけが再生成の対象になります。新しく始めるときは、先に上で「下書き」を選んでください。",
    /* v0.3 多语言台词库 */
    "语言": "言語",
    "加一种语言": "言語を追加",
    "＋ 加一种语言": "＋ 言語を追加",
    "这份是": "このファイルは",
    "原文": "原文",
    "导出哪种语言": "書き出す言語",
    "全部语言": "すべての言語",
    "没有译文": "訳文なし",
    "（原文）": "（原文）",
    "各语言并排": "言語を並べて表示",
    "同一句的各种语言放在一起，连着听，判断是不是同一个人": "同じセリフの各言語を並べて、続けて聞き比べ、同じ人の声かどうか確かめます",
    "（还没有译文，点一下填）": "（訳文がまだありません。クリックで入力）",
    "语气说明各语言共用；清空译文就回到「没有译文」。": "演技の指示は全言語で共通です。訳文を消すと「訳文なし」に戻ります。",
    "▶ 连播各语言": "▶ 各言語を続けて再生",
    "按语言顺序连着播放这一句的选定版本": "このセリフの決定テイクを言語順に続けて再生",
    "试听": "試聴",
    "▶ 身份音频": "▶ 声の基準音声",
    "其他语言都克隆这一段，所以几种语言是同一个人": "ほかの言語はすべてこの音声をクローンするので、どの言語も同じ人の声になります",
    "生成身份音频": "基準音声を作る",
    "重做身份音频": "基準音声を作り直す",
    "用原文的声音念一段约 10 秒的句子，存成这个角色的身份音频。原文以外的语言都克隆它。": "原文の声で約 10 秒の文を読み上げ、このキャラクターの基準音声として保存します。原文以外の言語はすべてこれをクローンします。",
    "这种语言用哪个引擎克隆身份音频": "この言語で基準音声をクローンするエンジン",
    "没有装能说这种语言的引擎": "この言語を話せるエンジンがインストールされていません",
    "身份音频做好了：点「▶ 身份音频」听一下。满意的话，原文以外的语言都会克隆它。": "基準音声ができました。「▶ 声の基準音声」で聞いてください。よければ、原文以外の言語はすべてこれをクローンします。",
    "这个角色还没有身份音频": "このキャラクターにはまだ基準音声がありません",
    /* v0.3 表演控制 */
    "情绪": "感情",
    "强度": "強さ",
    "情绪：不设": "感情：指定なし",
    "平静": "穏やか",
    "开心": "嬉しい",
    "难过": "悲しい",
    "生气": "怒り",
    "害怕": "怖がる",
    "吃惊": "驚き",
    "疲惫": "疲れ",
    "小声": "ささやき",
    "大喊": "叫ぶ",
    "轻": "弱",
    "中": "中",
    "强": "強",
    "停顿：在台词里写 [0.5s]": "間：セリフに [0.5s] と書く",
    "这个声音不收情绪，只会调语速和停顿。": "この声は感情を受け付けません。話す速さと間だけが反映されます。",
    "这个声音只能调强度，不分情绪种类。": "この声は強さだけを反映し、感情の種類は区別しません。",
    "这个声音是 Qwen3 按文字描述设计的，加情绪会改变描述，可能听起来像另一个人。": "この声は Qwen3 が文章による説明から作ったものです。感情を加えると説明が変わるため、別人のように聞こえることがあります。",
    /* v0.3 字幕 */
    "字幕和时间表": "字幕とタイミング",
    "每句再出同名的 .srt、.vtt 字幕和 .json 时间表（逐字时间、2D 口型）。逐字时间要装「引擎」页的「对齐与校对」；没装就是整句字幕。": "各セリフの横に同名の .srt・.vtt 字幕と .json タイミング表（1 文字ごとの時間、2D の口パク）も書き出します。1 文字ごとの時間には「エンジン」ページの「アラインと校正」が必要です。入っていなければ 1 行 1 字幕になります。",
    "正在导出…（第一次算逐字时间要加载对齐组件，会慢一些）": "書き出し中…（最初の 1 文字ごとの時間計算ではアライン部品を読み込むので少し時間がかかります）",
    "对齐与校对": "アラインと校正",
    "对齐与校对（阿里 Qwen3-ForcedAligner 和 Qwen3-ASR，Apache 2.0）。不是语音引擎：台词库导出时给每个字算出起止时间，做字幕文件、逐字时间表和 2D 口型；也用来听写生成的台词，找出念错的版本。不装也能导出整句字幕。约 2.5 GB。": "アラインと校正（Alibaba の Qwen3-ForcedAligner と Qwen3-ASR、Apache 2.0）。音声エンジンではありません。セリフ帳の書き出し時に 1 文字ごとの開始・終了時刻を求め、字幕ファイル・タイミング表・2D の口パクを作ります。生成したセリフを書き起こして読み間違いのテイクを見つけるのにも使います。入れなくても 1 行 1 字幕は書き出せます。約 2.5 GB。",
    /* v0.3 听写校对 */
    "可能念错": "読み間違いの疑い",
    "听写校对": "聞き取り校正",
    "让「对齐与校对」组件把还没校对过的版本听一遍，和台词比对，标出可能念错的版本。新生成的句子会自动校对。": "「アラインと校正」部品に未校正のテイクを聞き取らせ、台本と比べて読み間違いの疑いがあるテイクに印を付けます。新しく生成した行は自動で校正されます。",
    "可能念错了，听写出来是：": "読み間違いの疑い。聞き取り結果：",
    "（换一版听听，或者 +2 版）": "（別のテイクを聞くか、+2 テイク）",
    "（点 +2 版再出几版）": "（+2 テイクで追加生成）",
    "这一版可能念错了，听写出来是：": "このテイクは読み間違いの疑いがあります。聞き取り結果：",
    "听写出来是：": "聞き取り結果：",
    "校对完了。": "校正が終わりました。",
    "都对得上。": "すべて台本と一致しました。",
    "没装「对齐与校对」组件，没做听写校对": "「アラインと校正」部品が入っていないため、聞き取り校正はしていません",
    "听写校对没做成：": "聞き取り校正に失敗しました：",
    "听写失败：": "聞き取りに失敗しました：",
    "要先在「引擎」页装「对齐与校对」组件": "先に「エンジン」ページで「アラインと校正」部品を入れてください",
    "没有要听写的版本：都校对过了": "聞き取るテイクがありません：すべて校正済みです",
    "听写校对中": "聞き取り校正中"
  };

  /* 夹着数字的拼接串没法整串当键（「语音 · 7.4s」里的秒数每次都不一样），
     所以另开一层按片段替换的规则。只在整串查不到时才用，而且会把所有
     命中的规则都跑一遍，因为一个串里可能有好几段中文。
     替换完就不再含中文，所以反复跑也不会出错。 */
  var PATTERNS = [
    [/^语音 · /,        { en: "Speech · ",      ja: "音声 · " }],
    [/^对白串 · /,      { en: "Dialogue · ",    ja: "台詞 · " }],
    [/^混音 · /,        { en: "Mix · ",         ja: "ミックス · " }],
    [/后处理：/g,       { en: "Post-processed: ", ja: "後処理：" }],
    [/未命名/g,         { en: "Untitled",       ja: "名称未設定" }],
    [/ 段 · /,          { en: " clips · ",      ja: " 本 · " }],
    [/响度 /,           { en: "loudness ",      ja: "ラウドネス " }],
    [/；淡入 /,         { en: "; fade in ",     ja: "・フェードイン " }],
    [/ \/ 淡出 /,       { en: " / fade out ",   ja: " / フェードアウト " }],
    [/掐掉首 /,         { en: "trimmed ",       ja: "先頭 " }],
    [/ms、尾 /,         { en: "ms from the start and ", ja: "ms・末尾 " }],
    [/ 的静音/,         { en: " of silence",    ja: " の無音を除去" }],
    [/（被峰值上限挡住）/, { en: " (held back by the peak ceiling)",
                            ja: "（ピーク上限で制限）" }],
    [/ · 耗时 /,        { en: " · took ",       ja: " · 所要 " }],
    [/ 秒$/,            { en: " s",             ja: " 秒" }],

    /* 台词库：带数字和名字的整句。先于下面的通用数字规则。 */
    [/^生成需要的 (\d+) 句$/, { en: "Generate needed lines ($1)", ja: "必要な $1 行を生成" }],
    [/^共 (\d+) 句/,     { en: "$1 lines",       ja: "全 $1 行" }],
    [/^草稿（(\d+) 句）$/, { en: "Draft ($1 lines)", ja: "下書き（$1 行）" }],
    [/（(\d+) 句）$/,    { en: " ($1 lines)",    ja: "（$1 行）" }],
    [/导入完成：新增 (\d+) 句，改动 (\d+) 句，不变 (\d+) 句/,
                         { en: "Imported: $1 new, $2 changed, $3 unchanged",
                           ja: "読み込み完了：追加 $1 行、変更 $2 行、変更なし $3 行" }],
    [/，(\d+) 句已不在剧本里/, { en: ", $1 no longer in the script", ja: "、$1 行は台本にありません" }],
    [/。跳过：/,          { en: ". Skipped: ",    ja: "。スキップ：" }],
    /* 上面几条换成英文后，句末还挂着中文句号 */
    [/([A-Za-z0-9)])。$/, { en: "$1.",            ja: "$1。" }],
    [/^听写校对：听写 (\d+)\/(\d+) · /, { en: "Listening check: $1/$2 · ", ja: "聞き取り校正：$1/$2 · " }],
    [/听写校对了 (\d+) 版，/, { en: " Checked $1 takes by listening: ", ja: "聞き取り校正 $1 テイク：" }],
    [/其中 (\d+) 版可能念错了（「只看」选「可能念错」）。/,
                         { en: "$1 may be misread (pick “May be misread” under Show only). ",
                           ja: "うち $1 テイクに読み間違いの疑い（「表示」で「読み間違いの疑い」を選択）。" }],
    [/^导出了 (\d+) 句。/, { en: "Exported $1 lines. ", ja: "$1 行を書き出しました。" }],
    [/没导出 (\d+) 句，原因写在 zip 里的「导出说明.txt」。/,
                         { en: "$1 not exported; the reasons are in 导出说明.txt inside the zip.",
                           ja: "$1 行は書き出していません。理由は zip 内の「导出说明.txt」にあります。" }],
    [/^只显示了前 (\d+) 句，用上面的「只看」缩小范围。$/,
                         { en: "Showing the first $1 lines. Use “Show only” above to narrow the list.",
                           ja: "最初の $1 行だけ表示しています。上の「表示」で絞り込んでください。" }],
    [/^「(.*)」的声音是 Qwen3 按文字描述设计的，多出的版本会变成另一个人。先点角色旁边的「定声」，再出多个版本。$/,
                         { en: "“$1” uses a voice Qwen3 designed from a text description, so extra takes would be someone else. Click “Lock voice” next to the character first, then make extra takes.",
                           ja: "「$1」の声は Qwen3 が文章による説明から作ったもので、追加テイクは別人になります。先にキャラクターの横の「声を固定」を押してから、追加テイクを作ってください。" }],
    [/^正在生成「(.*)」的身份音频…$/,
                         { en: "Making the identity clip for “$1”…",
                           ja: "「$1」の基準音声を作っています…" }],
    [/^这些角色还没有身份音频，不能生成原文以外的语言：(.*)。先在角色那里点「生成身份音频」。$/,
                         { en: "These characters have no identity clip yet, so languages other than the original can't be generated: $1. Click “Make identity clip” next to the character first.",
                           ja: "次のキャラクターには基準音声がないため、原文以外の言語は生成できません：$1。先にキャラクターの横の「基準音声を作る」を押してください。" }],
    [/^纯文本没有台词 ID，只能导入原文（(.*)）。译文请用带 id 列的 CSV，可以先「导出台词表 CSV」交给译者填。$/,
                         { en: "Plain text has no line IDs, so it can only be imported as the original ($1). Use a CSV with an id column for translations — export the line sheet CSV and give it to your translator.",
                           ja: "プレーンテキストにはセリフ ID がないため、原文（$1）としてのみ読み込めます。訳文は id 列のある CSV を使ってください。「セリフ表を書き出す（CSV）」で翻訳者に渡せます。" }],
    [/^已定声：用「(.*)」这一句做参考音频。这个角色之前生成的句子会变成需重做。$/,
                         { en: "Voice locked, using “$1” as the reference. This character's earlier lines now need redoing.",
                           ja: "声を固定しました。「$1」を参照音声にしています。このキャラクターの生成済みの行は要再生成になります。" }],
    [/^先给「(.*)」生成并选定至少一句 3 秒以上的台词，再定声。$/,
                         { en: "First generate and pick at least one line (3 s or longer) for “$1”, then lock the voice.",
                           ja: "先に「$1」のセリフを 1 行以上（3 秒以上）生成して決定してから、声を固定してください。" }],

    /* 下面这些带数字，是计数和时长拼出来的。只在数字旁边匹配，
       免得把正文里单独的"个""段"也改掉。 */
    [/(\d)\s*秒/g,       { en: "$1 s",           ja: "$1 秒" }],
    [/(\d)\s*个/g,       { en: "$1",             ja: "$1 個" }],
    [/(\d)\s*段/g,       { en: "$1 clips",       ja: "$1 本" }],
    [/(\d)\s*行/g,       { en: "$1 rows",        ja: "$1 行" }],
    [/^选了\s*/,          { en: "Selected ",      ja: "選択 " }],
    [/^全部(?=\s*\d)/,     { en: "All",            ja: "すべて" }],
    [/^女声(?=\s*\d)/,     { en: "Female",         ja: "女性" }],
    [/^男声(?=\s*\d)/,     { en: "Male",           ja: "男性" }],
    [/耗时\s*/g,          { en: "took ",          ja: "所要 " }],
    /* 导出文件名预览的兜底词。两个字，低于子串替换的三字门槛，
       所以单独列一条。 */
    [/台词/g,            { en: "line",           ja: "台詞" }]
  ];

  var DICTS = { zh: null, en: EN, ja: JA };
  var cur = "zh";
  var origTitle = "";
  var origText = new WeakMap();   // 文字节点 -> 原文
  var origAttr = new WeakMap();   // 元素 -> {属性: 原值}

  var SUBS = null;
  function buildSubs() {
    SUBS = {};
    for (var lang in DICTS) {
      var d = DICTS[lang];
      if (!d) { SUBS[lang] = []; continue; }
      var list = [];
      for (var k in d) {
        // 三个字以上才参与子串替换；译文和原文相同的跳过（替了也没变化）
        if (k.length >= 3 && d[k] !== k) list.push([k, d[k]]);
      }
      list.sort(function (a, b) { return b[0].length - a[0].length; });
      SUBS[lang] = list;
    }
  }

  function dict() { return DICTS[cur] || null; }

  function swapText(node) {
    var had = origText.has(node);
    var base = had ? origText.get(node) : node.nodeValue;
    if (!had) {
      if (!/[一-鿿]/.test(base)) return;   // 没中文就不记，省内存
      origText.set(node, base);
    }
    var d = dict();
    var key = base.trim();
    var hit = d && Object.prototype.hasOwnProperty.call(d, key) ? d[key] : null;
    if (hit === null && d) {
      // 整串查不到，试片段规则
      var piece = key, used = false;
      for (var pi = 0; pi < PATTERNS.length; pi++) {
        var re = PATTERNS[pi][0], rep = PATTERNS[pi][1][cur];
        if (rep === undefined) continue;
        re.lastIndex = 0;                 // 全局正则的 lastIndex 会留在上次的位置
        if (re.test(piece)) {
          re.lastIndex = 0;
          piece = piece.replace(re, rep);
          used = true;
        }
      }
      // 词典里的词出现在更长的串里也要翻。
      // 例：历史记录那行是「日本語 · Qwen3 · 名字（日语女声 · 轻快） · 7.4 秒」，
      // 整串不是键，但「日语女声 · 轻快」是。
      // 只认三个字以上的键，并且长的先替换，避免「个」「行」这种短词
      // 在词语内部乱命中。
      if (SUBS === null) buildSubs();
      var subs = SUBS[cur] || [];
      for (var si = 0; si < subs.length; si++) {
        var from = subs[si][0], to = subs[si][1];
        if (piece.indexOf(from) !== -1) {
          piece = piece.split(from).join(to);
          used = true;
        }
      }
      if (used) hit = piece;
    }
    // 保留原来的前后空白，否则相邻行会粘在一起
    var want = hit === null ? base : base.replace(key, hit);
    if (node.nodeValue !== want) node.nodeValue = want;
  }

  function swapAttrs(el) {
    var saved = origAttr.get(el);
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i];
      if (!el.hasAttribute(a)) continue;
      var base;
      if (saved && a in saved) {
        base = saved[a];
      } else {
        base = el.getAttribute(a);
        if (!/[一-鿿]/.test(base)) continue;
        if (!saved) { saved = {}; origAttr.set(el, saved); }
        saved[a] = base;
      }
      var d = dict();
      var hit = d && Object.prototype.hasOwnProperty.call(d, base.trim()) ? d[base.trim()] : null;
      var want = hit === null ? base : hit;
      // 值没变就别写：setAttribute 即使写入相同的值也会触发 observer，
      // 而 observer 又会回到这里，不加这个判断就自己把自己转起来了。
      if (el.getAttribute(a) !== want) el.setAttribute(a, want);
    }
  }

  function walk(root) {
    if (root.nodeType === 3) { swapText(root); return; }
    if (root.nodeType !== 1) return;
    var tag = root.tagName;
    if (tag === "SCRIPT" || tag === "STYLE") return;
    swapAttrs(root);
    var it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    var n;
    while ((n = it.nextNode())) {
      if (n.nodeType === 3) {
        if (n.parentNode && (n.parentNode.tagName === "SCRIPT" ||
                             n.parentNode.tagName === "STYLE")) continue;
        swapText(n);
      } else {
        swapAttrs(n);
      }
    }
  }

  function apply(lang) {
    cur = DICTS.hasOwnProperty(lang) ? lang : "zh";
    try { localStorage.setItem("sf_lang", cur); } catch (e) { /* 无痕模式下会抛，忽略 */ }
    document.documentElement.lang = cur === "zh" ? "zh-CN" : cur;
    // 标题在 <head> 里，不在 walk(document.body) 的范围内，要单独处理
    if (!origTitle) origTitle = document.title;
    var d0 = dict();
    var th = d0 && Object.prototype.hasOwnProperty.call(d0, origTitle) ? d0[origTitle] : null;
    document.title = th === null ? origTitle : th;
    walk(document.body);
  }

  // 动态生成的文字也要跟着翻。盯住新增节点，就不用在上百处拼接里包 t()。
  // 幂等：翻完之后文本已经不是中文键，再查字典查不到，不会反复改。
  var obs = new MutationObserver(function (muts) {
    if (cur === "zh") return;
    for (var i = 0; i < muts.length; i++) {
      var m = muts[i];
      if (m.type === "characterData") { swapText(m.target); continue; }
      // 属性也要盯：placeholder 这类是 JS 动态设的，只看 childList 的话
      // 那些提示会一直留在中文
      if (m.type === "attributes") { swapAttrs(m.target); continue; }
      for (var j = 0; j < m.addedNodes.length; j++) walk(m.addedNodes[j]);
    }
  });

  function start() {
    var saved = "zh";
    try { saved = localStorage.getItem("sf_lang") || "zh"; } catch (e) { /* 忽略 */ }
    apply(saved);
    obs.observe(document.body, { childList: true, subtree: true, characterData: true,
                                 attributes: true, attributeFilter: ATTRS });
  }

  window.SF_I18N = {
    apply: apply,
    current: function () { return cur; },
    langs: [["zh", "中文"], ["en", "English"], ["ja", "日本語"]],
    start: start
  };
})();
