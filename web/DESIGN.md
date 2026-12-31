---
name: "Pilo 个人助手"
description: "云上的 Pilo 陪你说话，也告诉你对话存在哪里。"
colors:
  accent: "#7062d6"
  highlight: "#6254c7"
  tint: "#eeebff"
  soft: "#f5f3ff"
  warm: "#eda742"
  green: "#429b83"
  danger: "#c54961"
  ink: "#292b42"
  muted: "#646780"
  quiet: "#6e7189"
  panel: "#fff"
  raised: "rgba(255, 255, 255, 0.83)"
  field: "#f7f8fc"
  subtle: "rgba(86, 81, 155, 0.05)"
  edge: "#e5e6ef"
  edge-light: "rgba(72, 78, 132, 0.105)"
  sidebar: "#fafafe"
  sky: "#f8f9ff"
  cloud: "#fff"
  glint: "#c1b9ef"
  wash-top: "#fdfcff"
  wash-left: "#fcfaff"
  wash-right: "#eff4ff"
  wash-bottom: "#e1e7ff"
  action: "#7061d2"
  action-hover: "#6254c7"
  on-action: "#fff"
  delete: "#ca435d"
  delete-hover: "#b1334a"
  dusk-accent: "#a15c89"
  dusk-highlight: "#8c4d79"
  dusk-tint: "#f8e8f2"
  dusk-ink: "#402f42"
  dusk-sky: "#fff8f7"
  dusk-sidebar: "#fffaf8"
  night-accent: "#b2a7ff"
  night-highlight: "#c6bcff"
  night-tint: "#37355c"
  night-ink: "#eeeef9"
  night-sky: "#1d2037"
  night-panel: "#252842"
  night-sidebar: "#1b1d32"
typography:
  wordmark:
    fontFamily: "Nunito, system-ui, sans-serif"
    fontSize: "29px"
    fontWeight: 900
    lineHeight: 1
    letterSpacing: "-1.4px"
  signature:
    fontFamily: "Nunito, sans-serif"
    fontSize: "17px"
    fontWeight: 800
    letterSpacing: "-0.5px"
  greeting:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "clamp(30px, 2.4vw, 37px)"
    fontWeight: 600
    lineHeight: 1.45
    letterSpacing: "0.5px"
  headline:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "30px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "0.7px"
  title:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  message:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.9
  composer:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.65
  button:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 500
    lineHeight: 1.4
  nav:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 500
    lineHeight: 1.55
  label:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.6
  caption:
    fontFamily: "'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.6
  code:
    fontFamily: "ui-monospace, SFMono-Regular, monospace"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.7
rounded:
  tag: "8px"
  compact: "10px"
  control: "11px"
  nav: "12px"
  outfit: "15px"
  menu: "16px"
  suggestion: "17px"
  sheet: "19px"
  scene: "20px"
  modal: "24px"
  composer: "25px"
  pill: "50px"
  circle: "50%"
  composer-mobile: "21px"
  composer-chat: "22px"
spacing:
  space-4: "4px"
  space-6: "6px"
  space-7: "7px"
  space-8: "8px"
  space-10: "10px"
  space-12: "12px"
  space-14: "14px"
  space-16: "16px"
  space-18: "18px"
  space-20: "20px"
  space-24: "24px"
  space-28: "28px"
  space-32: "32px"
  space-36: "36px"
components:
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.on-action}"
    rounded: "{rounded.control}"
    typography: "{typography.button}"
    padding: "0 16px"
  button-primary-hover:
    backgroundColor: "{colors.action-hover}"
    textColor: "{colors.on-action}"
  button-primary-small:
    backgroundColor: "{colors.action}"
    textColor: "{colors.on-action}"
    rounded: "{rounded.compact}"
    padding: "0 14px"
  button-secondary:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    typography: "{typography.button}"
    padding: "0 16px"
  button-secondary-hover:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.highlight}"
  button-ghost:
    textColor: "{colors.muted}"
    rounded: "{rounded.control}"
    typography: "{typography.button}"
    padding: "0 11px"
  button-ghost-hover:
    backgroundColor: "{colors.subtle}"
    textColor: "{colors.ink}"
  button-danger:
    backgroundColor: "{colors.delete}"
    textColor: "{colors.on-action}"
    rounded: "{rounded.control}"
    typography: "{typography.button}"
    padding: "0 16px"
  button-danger-hover:
    backgroundColor: "{colors.delete-hover}"
  button-text:
    textColor: "{colors.highlight}"
    rounded: "{rounded.control}"
    padding: "0 2px"
  button-delete-link:
    textColor: "{colors.danger}"
    rounded: "{rounded.control}"
    padding: "0 2px"
  button-icon:
    textColor: "{colors.muted}"
    rounded: "{rounded.compact}"
    size: "35px"
  button-icon-open:
    backgroundColor: "{colors.tint}"
    textColor: "{colors.highlight}"
  button-send:
    textColor: "{colors.on-action}"
    rounded: "{rounded.circle}"
    size: "40px"
  button-send-hover:
    backgroundColor: "{colors.action-hover}"
    textColor: "{colors.on-action}"
  input-field:
    backgroundColor: "{colors.field}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 13px"
  input-field-focus:
    backgroundColor: "{colors.panel}"
  composer:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.composer}"
    typography: "{typography.composer}"
    padding: "20px 18px 15px 20px"
  composer-chat:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.composer-chat}"
    typography: "{typography.composer}"
    padding: "14px 18px 12px 20px"
  composer-mobile:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.composer-mobile}"
    typography: "{typography.composer}"
    padding: "15px 13px 12px"
  mode-picker:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.highlight}"
    rounded: "{rounded.control}"
    padding: "0 10px"
    height: "34px"
  starter:
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "38px"
  starter-hover:
    backgroundColor: "{colors.panel}"
  nav-item:
    rounded: "{rounded.nav}"
    typography: "{typography.nav}"
    padding: "0 14px"
    height: "44px"
  nav-item-current:
    backgroundColor: "{colors.tint}"
    textColor: "{colors.highlight}"
    rounded: "{rounded.nav}"
    padding: "0 14px"
    height: "44px"
  category:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.highlight}"
    rounded: "{rounded.tag}"
    padding: "4px 10px"
  workspace-row:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
    padding: "20px 23px"
  suggestion:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.suggestion}"
    padding: "17px 19px"
  popup:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.menu}"
    padding: "7px"
  dialog:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.modal}"
  outfit:
    backgroundColor: "{colors.field}"
    textColor: "{colors.muted}"
    rounded: "{rounded.outfit}"
    padding: "8px 3px 9px"
  outfit-chosen:
    backgroundColor: "{colors.soft}"
    textColor: "{colors.highlight}"
---

# Design System: Pilo 个人助手

## Overview

**Creative North Star: "坐在云上的 Pilo"**

Pilo 戴着黑框眼镜，坐在云上。柔软的绒面、弯下来的帽尖和招手的动作让人认出它。换上耳机或翻开书时，眼镜和衣服依然熟悉。用户也可以挑一身自己喜欢的装扮。

界面把空间留给说话的人。问候简短，输入区比周围的控件更显眼。聊起来以后，Pilo 缩成署名旁的头像，云朵与星芒退场，长回答有足够的行距。需要确认的记忆和提醒就近放在回答下面。

**Key Characteristics:**

- 黑框眼镜、紫色尖帽和云朵构成默认形象。
- 天空铺到底，交互控件用清晰的轮廓和少量紫色。
- 输入区保留文字、资料和语音入口，临时对话另有虚线和文字提示。
- 预览、等待确认和已经完成各有明确标记。

## Colors

晴空用带紫调的雾蓝衬托白色面板。暮色偏暖，月夜将纸面压暗，三种光线下操作的位置保持一致。

### Primary

- **紫罗兰**（accent）用于图标、边框与焦点。**深紫罗兰**（highlight）用于链接和选中文字，配**浅紫藤**（tint）或更淡的**薄藤白**（soft）底色。
- **按钮紫**（action）配白字，悬停时加深（action-hover）。这组实色和语音圆钮的紫色渐变在三套主题中保持不变。

### Secondary

- **琥珀**（warm）用于待处理状态的浅色背景。问候旁的小短线与角色身边的星星呼应。
- **薄荷绿**（green）用于完成标志和回执。**莓红**（danger）用于错误和删除文字，最终删除按钮另用实色（delete）。

### Neutral

- **午夜蓝**（ink）用于正文，**蓝灰**（muted）用于解释，**雾灰**（quiet）用于次要提示。控件边缘用细灰线（edge），组间分隔线更淡（edge-light）。
- **云白**（panel）承托输入和弹窗，半透明白（raised）承托列表与建议。表单底色（field）、悬停底色（subtle）和侧栏底色（sidebar）各有用途。
- **雾蓝天空**（sky）叠加左右两处径向晕染和纵向渐变。底部云带（cloud）与星芒（glint）只作装饰，不接收指针事件，也不进入无障碍树。
- 暮色和月夜的关键色分别以 dusk、night 为前缀。组件读取当前主题的同名 CSS 变量，完整覆盖值见 [styles.css](src/styles.css)。「跟随系统」根据系统深浅色切换晴空和月夜。

### Named Rules

**The Visible State Rule.** 用文字或形状补充颜色传达的状态。临时对话有虚线和退出文字，已应用的形象有对勾，删除按钮直接写出动作。

## Typography

Pilo 字标用本地 Nunito，圆润的字形也用于回答署名。中文依次使用苹方、冬青黑体、微软雅黑和系统无衬线。代码使用系统等宽字体。字号随阅读任务变化，没有固定的等比级数。

### Hierarchy

- **字标与署名**分别使用 Nunito（29px、900）和（17px、800），字距略收紧。
- **问候**随视口调整（30–37px、600、行高 1.45），短句居中，可自然换行。工作区页标题（30px、600）左对齐，分区标题（18px、600）承接内容。
- **正文**以常规字重为主（15px、行高 1.55）。用户消息行高为 1.8，Pilo 长回答为 1.9，手机回答为 1.85。输入文本保持较大字号（16px、行高 1.65）。
- **操作与注释**按用途区分。常用按钮和导航用中等字重（14px、500），表单标签（13px、500）和辅助说明（12px、400）退后一级。代码（13px、行高 1.7）遇到长行可以横向滚动。

## Layout

桌面在窄侧栏（244px）右侧居中放置对话列（上限 720px）。侧栏可以收起，历史独立滚动。工作区在宽屏上限宽（890px），标题与操作并排，分区之间留出空间（33px）。图标和文字常隔 7–10px，相关控件间隔 12–16px，容器内边距多为 16–24px。

- 宽度不超过 1120px 时，侧栏和对话列上限收至 216px 和 670px。宽度不超过 1100px 时，工作区两侧各留 31px。
- 宽度不超过 780px 时，侧栏变为抽屉（268px），设置导航横向滚动。欢迎页左右各留 21px，聊天中的输入区左右各留 15px。顶部和底部为系统安全区留位。
- 宽度不超过 520px 时，常规弹窗从底部展开，确认框保持居中。宽度不超过 460px 时，欢迎页两侧各留 17px，开场建议可换行。窄至 372px 时，长草稿计数独占一行。
- 高度不超过 640px 时，存储提示回到文档流。高度不超过 490px 时，空对话隐藏欢迎画面、开场建议和页脚，输入区靠下，给键盘和草稿留位置。

## Elevation & Depth

天空和侧栏靠明度与分隔线区分。工作区列表只有很浅的投影，输入区的阴影更宽。弹出菜单、语音面板和对话框在内容上方形成独立层。

### Shadow Vocabulary

- **轻浮层**（small-shadow）用于开场建议的悬停和回到底部按钮。**弹出层**（shadow）用于菜单与语音面板。两者在月夜使用更深的阴影。
- **输入区**叠加三层低透明度阴影，获取焦点后加一圈淡紫光。**模态框**使用两层投影，背景蒙上半透明深蓝并模糊（5px）。各层精确参数见[配套设计数据](.impeccable/design.json)。

### Named Rules

**The Quiet Background Rule.** 进入正式对话或工作区后隐藏云带与星芒，天空渐变降至 55% 不透明度，让正文和操作保持清晰。

## Shapes

常用线性图标为 Lucide（19px、描边 1.8）。按钮、导航和表单采用小圆角（10–12px），列表与建议采用中圆角（17–19px），输入区和弹窗采用大圆角（21–25px）。圆形留给头像及独立操作，开场建议用两端全圆的短按钮。用户消息靠右，右下角收紧（5px），其余三个角为 20px。Pilo 的回答直接排在背景上。

## Components

### Pilo 与外观

默认黑框版用透明立绘，欢迎画面按比例完整展示，回复头像采用圆形近景。点击角色或顶部衣服图标打开「外观」。衣橱按「云上日常」「奇妙冒险」「经典」分成三组，各有八款。大图与衣服卡片共用浅色背景，脚底一律保留素面。预览有描边和对勾，已生效的形象显示「正在使用」。点「帮我挑」轮换尚未试过的形象，只有确认「换成这个形象」或「换成这个姿态」才保存。

问候语旁的三道金色短线是独立的「听 Pilo 说一句」按钮，和背景星芒分开。播放时，副标题显示这套形象的台词，再点一次可以停止。暂停动效时仍可看见字幕、当前选择和播放状态。声音设置以一句中英问候为试听入口。「动画角色」和「经典声线」分别有三种、四种选择。切换分组保持静音。点击角色播放当前台词，选中边框跟随试听对象，对勾保留在已保存的声线上。点「用这个声音」后才会更新偏好。波形只表示播放状态。选中泡泡时才显示「清亮 / 中性 / 温润」音色选项，默认中性。切换音色使用同一句台词，保存前不会改变日常配音。

黑框版可选「随场景」「招手」「阅读」「倾听」。随场景时，倾听或语音活动让 Pilo 戴上耳机，资料、专注或参谋模式让它翻开书。其他形象保持用户的选择。欢迎立绘缓缓上浮再落回（6.5 秒、5px）。素材来源、透明图和使用范围见 [ARTWORK.md](ARTWORK.md)。

桌角伙伴的主操作与右键菜单中的「打开 Pilo 工作台」一致。它唤回对应的 Mac 应用，保留窗口内容。移动超过 4 点之后，即使回到起点松手也按拖动处理。

### 输入区和对话

晴空下的空对话输入区为白色圆角面板（25px），进入聊天后收紧（22px），手机用 21px。多行输入在上，资料与模式在左下，听写和主操作在右下。圆钮随状态显示语音波形、发送箭头或停止方块。开场建议只填入草稿并切换模式，保留发送前的编辑机会。

普通对话显示「对话保存在这台 Mac 上」。选择云端模型时另行说明本轮使用云端。临时对话改用虚线边框、专用占位文字和「退出临时对话」，隐藏开场建议。管理对话的删除确认说明哪些内容会移除，以及已确认的记忆会保留。

### 按钮与表单

实色按钮表示确认，白底描边用于次要动作，取消和暂缓使用透明底。普通按钮最小高度 39px，小号确认按钮最小高度 34px。悬停时主按钮加深并上移 1px，按下时通用按钮轻微缩小。常规禁用态降至 48% 不透明度，已应用形象的「正在使用」仍清晰可读。

表单文本框有淡底、细边与内边距（10px 13px），聚焦时切换到面板色，边框加深并出现柔和外圈。分段选择器用浅底托住选项，选中项以面板色、阴影和按下状态标明。

### 导航、列表与确认

桌面导航项宽度铺满侧栏内容区，常规高度 44px。当前工作区使用浅紫底、加重文字及图标。手机保留历史操作入口，触屏无需悬停。工作区列表行使用半透明底和细边框，标题下方容纳说明。记忆建议贴近对应回复，保留「查看并确认」和「先不用」两个动作。

### 键盘与辅助功能

按钮、链接和折叠项的可见焦点使用强调色外框（3px、偏移 2px）。输入区内任一控件聚焦时，整体边框同步变化。图标按钮有操作名称，导航和分段控件分别标记当前页和按下状态。弹窗以标题命名，菜单按 Esc 后把焦点还给触发按钮。错误用警报语义，短通知用状态语义。

回车发送，Shift + 回车换行，中文输入法选字时保留回车。系统要求减少动态效果时，过渡和动画缩至 0.001ms，动画只运行一次，滚动恢复即时行为。

## Do's and Don'ts

### Do:

- **Do** 保留用户选中的形象。黑框版随场景变化时，眼镜、帽子和衣服保持一致。
- **Do** 用清楚的文字区分本机保存、云端处理和临时对话。
- **Do** 为图标按钮提供操作名称，给键盘焦点留出轮廓空间。

### Don't:

- **Don't** 用角色姿态代替录音、发送或执行状态的文字和控件。
- **Don't** 把待确认的建议显示成已经保存的记忆或已执行的任务。
- **Don't** 让云朵和星芒遮盖消息、截获点击或进入读屏顺序。
