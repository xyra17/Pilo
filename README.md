# Pilo 独立版

Pilo 是一款在 Mac 上运行的中文个人助手。你可以和它聊天、读文件、练习英语，也可以把一句话设成提醒，或把一件想慢慢做成的事记进长期目标。普通对话和确认过的记忆保存在本机。

**[下载 Pilo 2.3.0 · Apple 芯片 Mac](https://github.com/xyra17/Pilo/releases/latest)**　·　[安装与迁移](docs/SETUP.md)　·　[隐私与备份](docs/PRIVACY.md)　·　[语音配置](docs/VOICE.md)

![Pilo 独立版首页，最近对话右侧可以搜索历史](docs/previews/pilo-home.png)

## 快速开始

1. 在 Apple 芯片 Mac 上解压发布包，将 `Pilo Standalone.app` 拖进「应用程序」。应用采用本机临时签名，未经 Apple 公证。如果系统阻止运行，可以按下方步骤从源码构建。
2. 启动 [Ollama](https://ollama.com/)，选择已有的聊天模型。首次使用可在终端执行 `ollama pull qwen3:14b`，请按本机内存选择合适的模型。
3. 打开 Pilo，点左上角切换模型。可以先试试“明早九点提醒我去取快递”，确认时间后再保存。日常功能无须启动 PlanPilot。

GitHub 下载包包含桌面应用、本机服务、24 款形象、角色示范和英语练习音频。即时朗读使用 macOS 系统声音。需要完整的七种本机声线时，可按下方步骤构建带配音模型的版本。聊天模型和听写组件均需另行准备。

## 2.3.0 更新

| 入口 | 用法 |
| --- | --- |
| 最近对话 | 点右侧放大镜或按 ⌘F 查标题和聊天正文。列表收起时仍可搜索。 |
| 记忆 | 在陪伴、画册、手写信之间切换。换样式时保留草稿，点「确认记住」才会写入。 |
| 今日 | 从月历选日期，按时间查看提醒。可快速选时间、安排周期整理、按状态筛选目标。 |
| 成长 | 按日、周、月或年翻看已有回顾，切换到其他时间段查看记录。 |
| 衣橱 | 点右上角头像或按 ⇧⌘P 换装。首页、记忆、成长、今日和桌面伙伴沿用你的选择。 |

[记忆](docs/previews/pilo-memory.png) · [手写信](docs/previews/pilo-letter.png) · [今日](docs/previews/pilo-today.png) · [全部提醒](docs/previews/pilo-reminders.png) · [长期目标](docs/previews/pilo-goals.png) · [成长](docs/previews/pilo-growth.png)

![手写信模式下的记忆草稿和 Pilo 邮票](docs/previews/pilo-letter.png)

独立版使用专属的应用标识、端口和数据目录，可以和合并版并存。它不会自动读取旧版记录。迁移前请先阅读[备份和恢复说明](docs/PRIVACY.md#加密备份和恢复)，恢复操作会替换目标端的记录。

## 第一次见面

| 想做的事 | 入口和效果 |
| --- | --- |
| 换一副模样 | 点 Pilo 或右上角的头像，在「云上日常」「奇妙冒险」「经典」里试穿。「帮我挑」会轮换推荐。点小喇叭听台词，点「换成这个形象」才保存。 |
| 听一句问候 | 点首页问候语旁边的三道金色短线。每款 Pilo 都有自己的一句话，再点一次即可停止。首页默认安静。 |
| 试听声音 | 到「设置 → 声音」选择「好奇」或「安慰」，点泡泡、糯米、叮咚对比同一句话。泡泡默认中性，也能选清亮或温润。点「用这个声音」才会保存。原版泡泡在「经典声线 → 初声」。 |
| 练一句英语 | 空输入框右下角点波形，再点「练英语」。14 个生活场景可以慢听、看中文、听示范回答或打字接话。只想临时练习时，先开「临时对话」。 |
| 安静聊聊 | 点「聊聊心情」切到「倾听」，开场白由你决定是否发送。经典黑框版选「随场景」时会戴上耳机，其他形象保持原样。 |
| 共同读一份资料 | 在输入框点加号，选择文件或截图。核对提取的文字后再发送。也可以直接拖入文件。 |
| 留下一条偏好 | 说“请记住，以后给领导看的汇报先说结论。这次不用列风险。”检查候选卡，只确认下次还会用到的部分。 |
| 只聊这一次 | 点右上角「临时对话」。临时对话只用本机模型，退出后消失。普通对话可从左侧「最近对话 → …」改名、置顶、导出或删除。 |
| 找回几年前的一句话 | 按 ⌘ F，输入当时说过的几个字。点搜索结果会直接定位到最近一次匹配的问答，左侧也会显示这段旧对话的管理入口。 |
| 安排明天 | 说“明早九点提醒我核对汇报”。核对时间并确认，之后可以在「今日」调整。 |
| 让它待在桌角 | 打开「设置 → 设备 → 桌面伙伴 → 放到桌面」。单击桌角的 Pilo 回到 Mac 工作台，原窗口和草稿会保留。拖动换位置，右键可收起。 |

[亲选的 16 款](docs/previews/selected.png) · [衣橱](docs/previews/wardrobe-desktop.png) · [月夜](docs/previews/night.png) · [声音](docs/previews/studio.png) · [离线试音间](docs/previews/voicebook.png) · [英语陪练](docs/previews/english-mobile.png) · [窄屏首页](docs/previews/mobile.png) · [倾听](docs/previews/listen-mobile.png) · [阅读](docs/previews/read-mobile.png) · [临时对话](docs/previews/private-mobile.png)

`⌘ K` 新对话，`⌘ F` 搜索对话，`⌘ ,` 设置。回车发送，Shift 加回车换行。普通对话默认保存在这台 Mac。**这个数据库没有单独加密**。删除对话会保留你另外确认的长期记忆，可在「记忆」中单独移除。请把导出的文件和备份也当作私人资料保管。

## 从源码启动

需要 Python 3.11 以上、uv、Node.js 20 以上和 npm。Mac 窗口、桌面伙伴、日历和图片文字识别需要 Xcode 命令行工具。大模型通过本机 Ollama 的 `127.0.0.1:11434` 提供。已安装其他本地模型时，可直接在界面切换。

```sh
uv sync --frozen
(cd web && npm ci && npm run build)
zsh scripts/build-mac.sh
open Pilo.app
```

保留 `Pilo.app` 和 `scripts/`、`web/`、`pilo/` 在同一个项目目录。它是本机签名的 Mac 启动器，找不到服务时会准备环境并启动。日常可把它拖到 Dock。红色关闭按钮隐藏窗口并结束录音，临时对话会先询问是否清空。`⌘ Q` 会结束应用自己启动的服务。若先从终端单独启动服务，可在对应终端按 Control+C 退出。

**构建完整版**时，在 Apple 芯片 Mac 上从根目录运行以下命令。首次下载两套语音引擎需要联网。

```sh
.venv/bin/python scripts/prepare_actor.py
.venv/bin/python scripts/prepare_voice.py
```

运行 `uv run --frozen --group bundle python scripts/bundle_mac.py` 可重新打包。打包脚本把副本解压到临时目录，验证程序启动、配音、备份迁移和六类文档往返。它不会覆盖「应用程序」中的日用版。

完整版位于 `artifacts/Pilo Standalone.app`。需要重建 GitHub 轻量包时，在完整版构建完成后运行 `uv run --frozen --group bundle python scripts/compact_mac.py`。两个打包脚本都在临时目录中解压并测试产物。

只需要浏览器时，在项目目录执行 `zsh scripts/start-service.sh --browser`。首次准备依赖可能需要联网。默认使用 `qwen3:14b`，语义检索使用 `qwen3-embedding:0.6b`。缺少模型时，在 Ollama 里准备所需模型，或指定已安装的型号。语义检索不可用时仍可按关键词查找。Pilo 不会在本地模型不可用时自行切到云端。

## 使用与维护

- [12 个阶段和实际边界](docs/ROADMAP.md) 说明每项能力的入口、触发方式和实现位置，以及与 PlanPilot 的分工。
- [连接和运行设置](docs/SETUP.md) 包含模型、Mac 权限、手机、微信、PlanPilot、MCP 和常见故障。
- [声音与英语练习](docs/VOICE.md) 说明如何试听、练习、准备语音模型和排查延迟。
- [隐私、删除与恢复](docs/PRIVACY.md) 解释数据去向、哪些操作能撤销、如何迁移。
- [验收记录与复验命令](docs/VALIDATION.md) 区分真实本机模型、隔离服务、浏览器模拟与本人授权后才能验证的项目。
- [界面设计](web/DESIGN.md) 和 [形象来源](web/ARTWORK.md) 记录视觉规范及可复用的素材。

## 素材和依赖

部分角色和场景沿用 [PlanPilot](https://github.com/xyra17/planpilot) 的原创素材，详见[素材来源](web/ARTWORK.md)和[原项目商用限制](https://github.com/xyra17/planpilot/blob/main/LICENSE.md)。第三方依赖、字体和模型沿用各自许可。
