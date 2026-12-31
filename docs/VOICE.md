# 听听 Pilo，顺便练一句英语

首页默认安静。点问候语旁边的三道金色短线，Pilo 会说一句和当前形象有关的话。换成「小摄影师」，你会听到“咔嚓！这朵云，送给你。”再点一次就停。打开衣橱后，预览旁边的小喇叭也能试听，不必先换装。

![声音设置和中英试听](previews/studio.png)

## 找到喜欢的声音

泡泡默认用「中性」音色。打开[音色设置](previews/bubble-tone.png)，可以试听同一句「嘿，你回来啦！我是 Pilo。How was your day?」的[清亮版](../pilo/voices/bubble-light/hello.wav)、[中性版](../pilo/voices/lines/hello.wav)和[温润版](../pilo/voices/bubble-warm/hello.wav)。三档保留同一次配音的节奏与停顿，改变音区和共鸣。选择会用于聊天、形象问候和英语练习。

打开「设置 → 声音」，在播放按钮旁选「好奇」或「安慰」，依次点泡泡、糯米、叮咚，就能听三种角色说同一句话。再点正在播放的声线就会停。选中边框表示正在比较的声音，对勾标出日常使用的声音。点「用这个声音」才会保存。直接关掉面板会保留原来的声音。也可以选择中文、英文或中英问候。试听台词和对话语言可以分开调。无论用哪种语言，名字都写作 Pilo，按英文读作 **PIE-loh**。

| 声线 | 听感设计 | 适合先试的一句 |
| --- | --- | --- |
| 泡泡 | 云朵精灵。清脆、好奇，问句末尾轻轻跳起来。默认角色。 | [咦？云朵怎么会打喷嚏呀？嘿嘿，好痒！](../pilo/voices/lines/tap.wav) |
| 糯米 | 毛绒小兽。带一点鼻音，元音圆润，收尾软一些。 | [嗯，我在呢。咱们先歇一会儿，好不好？](../pilo/voices/mochi/rest.wav) |
| 叮咚 | 发条玩具。短促、明亮，带一点电子颤音。 | [Hi, I'm Pilo. How was your day?](../pilo/voices/pip/english.wav) |
| 初声 | 2.1 版的泡泡，语气更接近日常说话。 | [嘿，你回来啦！我是 Pilo。How was your day?](../pilo/voices/original/hello.wav) |
| 星星 | 清亮、轻快，节奏紧一些。 | 试一遍日常问候 |
| 云朵 | 声音更轻，适合放慢一点。 | 试一遍中文问候 |
| 松木 | 音区更低，语气平缓。 | 试一遍英文问候 |

[手机上的角色选择](previews/voice-try-mobile.png)中，正在试听糯米，对勾还留在泡泡上。想用旧版的泡泡时，选「经典声线 → 初声 → 用这个声音」。

文字聊天默认不自动朗读。打开「自动朗读回答」后，文字回复也会出声。语音会话默认朗读。可以暂停、打断或挂断，隐藏窗口时会停止收音和播放。只想听示范或用键盘接话时无需打开麦克风。

## 从点咖啡开始

1. 如果不想留练习记录，先打开右上角的「临时对话」。
2. 在空输入框右下角点波形，再选「练英语」。点「换一句」可以切换场景。
3. 在「点咖啡」中，点小喇叭慢听 [What would you like to drink?](../pilo/voices/lines/ask01.wav)。
4. 需要帮助时，点「看中文和示范回答」。听一遍 [A small latte, please.](../pilo/voices/lines/reply01.wav)，再打字或点「开始说话」接一句。接下来 Pilo 会根据你的回答继续聊。
5. 点「换个场景」试试散步、问路或买面包。也可以随时回到「日常聊天」。

[手机宽度下的练习面板](previews/english-mobile.png)显示展开提示后的样子。共有 14 个场景，问题和示范回答都能单独听。场景练习专注于日常表达，不评估真实发音。普通对话中的练习文字会进入本机历史，处理方式见[隐私说明](PRIVACY.md#语音文件和第三方)。

## 声音从哪里来

泡泡、糯米、叮咚和初声分别用 [Qwen3-TTS VoiceDesign](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) 生成原创角色样本，没有采集真人的声音。每种角色保留独立的声线描述、参考音校验值和生成参数，见[泡泡](../pilo/voices/bubble.json)、[糯米](../pilo/voices/mochi.json)、[叮咚](../pilo/voices/pip.json)和[初声](../pilo/voices/original.json)。三个新角色还会用[同一套实时处理](../pilo/character.py)分别调整共鸣，叮咚有轻微的颤音。即时台词通过 [MLX Audio](https://github.com/Blaizzy/mlx-audio) 运行[本机合成模型](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit)，版本和文件校验值在[模型清单](../pilo/voices/model.json)中。星星、云朵、松木采用 [Kokoro 中英双语模型](https://k2-fsa.github.io/sherpa/onnx/tts/all/Chinese-English/kokoro-multi-lang-v1_1.html)，具体混合参数见[准备脚本](../scripts/prepare_voice.py)。

每套配音都有 59 条[固定台词](../pilo/voices/lines.json)，包括 24 条形象问候、14 个英语问题、14 个示范回答和 7 条示范。泡泡三档音色各有一套，糯米、叮咚和初声各一套，共 354 段。它们可以直接播放。自由回答在本机即时生成，语调和停顿有时会与固定台词不同。标准语速下，简短的即时回答可以边生成边播放。调整语速后会先生成一段再播放。

首次即时配音需要加载模型。在本机 M2 上，模型已经加载时，测试短句通常约 1 秒开始出声。第一次会慢一些，同时运行其他模型时曾等到约 23 秒。这里只计语音合成，不含聊天模型的回答时间。约五分钟未使用时，配音进程会释放模型。

## 从源码准备或修复

GitHub 轻量包使用固定角色台词和系统朗读。需要两套完整配音模型时，请从源码构建。开发版先完成[源码环境准备](../README.md#从源码启动)，在 Apple 芯片 Mac 上执行以下命令。

```sh
.venv/bin/python scripts/prepare_actor.py
.venv/bin/python scripts/prepare_voice.py
.venv/bin/python scripts/prepare_actor.py --verify
```

首次准备会联网下载运行环境和指定版本的模型。本机两个配音目录合计约 2.6 GiB。重启 Pilo 后，选中「泡泡」时声音设置顶部应显示「动画配音 · 本机」。若只显示「仅示范」，固定台词仍能听，即时回答会回退到星星或系统声音。听写另需本机 Whisper 组件和 ffmpeg，详见[运行设置](SETUP.md#本机声音屏幕与桌角伙伴)。

如需从源码生成单独的试听文件、[离线试音间](previews/voicebook.png)和离线画册，运行以下命令。试音间和画册构建会启动无头 Chrome 验证声音切换与离线加载。

```sh
.venv/bin/python scripts/voice_samples.py --live
node web/scripts/voicebook.mjs
node web/scripts/lookbook.mjs
```

在 `artifacts/voice/Pilo-动画试音.html` 里可以听到 7 组共 28 段音频。点「连播 A B C」会按泡泡、糯米、叮咚的顺序播放，初声可单独对照。「出发」「悄悄话」「点茶」是用实时对话引擎合成后保存的测试短句，其他四组来自固定台词。页面不连接服务，也不会更改 Pilo 的声音偏好。`artifacts/looks/Pilo-16.html` 只含选定的 16 款新形象及其问候。
