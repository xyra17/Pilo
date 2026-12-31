# Pilo 2.3.0 独立版验收

在 Apple 芯片 Mac 上用隔离数据库执行。31 项浏览器测试使用真实前端和本机 API，聊天模型使用固定测试回复。手机场景通过回环网络和第二个浏览器上下文模拟。

- 193 项 Python 测试覆盖对话、记忆、提醒、成长、工具、权限、备份及设备连接。
- 31 项 Chrome 测试覆盖折叠对话列表后搜索、三种记忆样式及草稿保护、回顾时间段、跨月选日、快捷提醒、目标筛选、窄窗口、语音和手机续聊。
- Mac 应用在新目录解压后执行签名检查、冷启动、桌面伙伴唤回、文件往返和加密备份恢复。轻量包检查固定角色台词及系统语音，完整版检查离线双语合成和角色流式配音。
- 界面截图来自隔离测试库。未对真实账户执行写操作，未做 Apple 公证、跨网段手机或多机型兼容性测试。

## 复验

在项目根目录执行。浏览器测试依赖本机 Chrome，默认使用测试端口 8779。测试数据库与日常数据库分离。

```sh
uv sync --frozen
(cd web && npm ci && npm run build)
zsh scripts/build-mac.sh
.venv/bin/ruff check pilo tests scripts evaluation/planpilot_contract.py
.venv/bin/ruff format --check pilo tests scripts evaluation/planpilot_contract.py
.venv/bin/python -m pytest -q
.venv/bin/python scripts/archive_smoke.py
(cd web && npx prettier --check src tests scripts index.html vite.config.ts playwright.config.ts && npm run check && npm test)
.venv/bin/python scripts/mac_smoke.py
```

本机扩展检查需要 Ollama、两个模型、Mac 视听组件和相应的 PlanPilot 测试环境。从全新源码开始时先按[配音说明](VOICE.md#从源码准备或修复)准备两个本机语音包。以下脚本不会登录你的实际账号。合约检查仅将必要的后端程序和内存夹具复制到临时目录，默认使用该后端自己的 `.venv/bin/python`。可以用 `PLANPILOT_TEST_PYTHON` 指定其他测试解释器。

```sh
.venv/bin/python scripts/live_acceptance.py
(cd web && npm run test:voice)
zsh scripts/planpilot-contract.sh "$HOME/Desktop/PlanPilot/backend"
```

构建独立程序时，请先保证 `web/dist` 是本次前端构建的结果。脚本在 `artifacts/` 生成可移动的应用、压缩包和对应的 SHA-256 文件。还可单独复验现有应用。

```sh
.venv/bin/python scripts/prepare_actor.py --verify
.venv/bin/python scripts/voice_samples.py --live
node web/scripts/voicebook.mjs
node web/scripts/lookbook.mjs
uv run --frozen --group bundle python scripts/bundle_mac.py
.venv/bin/python scripts/mac_smoke.py "artifacts/Pilo Standalone.app"
(cd web && npm run test:voice -- --bundle)
(cd artifacts && shasum -a 256 -c Pilo-2.3.0-macOS-arm64.zip.sha256)
```
