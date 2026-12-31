# Pilo 形象和界面素材

所有运行时图片都放在 `public`，应用无需向外部图库请求图片。角色 WebP 旁边的 `.webp.json` 记录了生成时使用的提示词或原项目路径。图像元数据可用 Impeccable 的 `embed-prompt --scan web/public/art` 检查。

| 素材 | 来源与用途 |
| --- | --- |
| `pilo-cloud.webp` | 依据用户原有 PlanPilot 形象生成的云端毛绒版，透明背景 |
| `pilo-ink.webp` | 以云端版为参考生成的黑框眼镜招手姿态。首页默认形象，也是应用图标的主图 |
| `pilo-ink-read.webp`、`pilo-ink-listen.webp` | 以黑框版为参考分别生成的阅读、倾听姿态。眼镜和原本的配色保持一致 |
| `pilo-{cafe,cat,sprout,baker,snow,artist,fox,music}.webp` | 「云上日常」的八款立绘。用黑框版作身份参考，逐张用 ImageGen 生成透明原图 |
| `pilo-{post,berry,whale,firefly,sleuth,bamboo,photo,kite}.webp` | 「奇妙冒险」的八款立绘。沿用黑框、绒面和素面脚底，保留各自在场景中的真实姿势 |
| `pilo-{attentive,checking,glasses,greeting,listening,reading,scarf,sitting,success,thinking,working}.webp` | 用户的 PlanPilot-GitHub 仓库，版本 `1b90d73`，路径 `frontend/public/pilo/states`。用于形象选择、空状态和桌面反馈 |
| `{morning-01,focus-01,review-01,night-01}.webp` | 同一版本的 `frontend/public/pilo/scenes/v4`。保留的早期场景素材 |
| `journal-*.webp` | [记忆、成长、提醒和目标的场景来源](../docs/JOURNAL-ART.md) |
| `cloud.svg` | 独立项目早期原型的 `pilo/static/pilo.svg`，在衣橱保留为「初见」 |
| `mark.svg` 和天空 | 本项目的星芒符号与背景。天空在 `src/Sky.tsx` 中构成，星芒、云层装饰都不会接收点击 |
| Mac 应用图标 | `desktop/AppIcon.swift` 将黑框招手姿态绘入本机图标，每个尺寸用同一图源。构建时生成 ICNS |
| 字体和界面图标 | 字标使用本地打包的 Nunito，中文使用系统字体。交互图标来自 Lucide。依赖包中保留各自的许可说明 |

衣橱有三组，每组八款。新图沿用本人选定的编号 02、03、05 至 15、18 至 20。15 号小摄影师采用最初的素脚版。候选图、配色试验和未选台词不进入应用。每张图旁的同名 JSON 保存生成提示词和参考来源。透明原图按 WebP 质量 91、透明通道质量 98 编码。

名称、分组、背景和台词在 `src/wardrobe.json` 中维护。运行 `node web/scripts/lookbook.mjs` 可重建离线画册，插图和角色音频都直接嵌入本机文件。早期角色与场景来自同一作者的 [PlanPilot](https://github.com/xyra17/planpilot)，保留[原项目商用限制](https://github.com/xyra17/planpilot/blob/main/LICENSE.md)。
