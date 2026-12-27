# 内置指令面板

> ⚠️ **注意：本插件未经过任何测试，请谨慎使用！**
>
> 插件 ID：`astrbot_plugin_intro_card`
>
> 说明：本插件内容（代码、文案与文档）全由 AI 模型 DeepSeek 生成；内容可自由修改、二创与分发。

一个独立于 AstrBot 内置插件的指令面板插件：通过 QQ 官方 Markdown 卡片展示 AstrBot 内置指令、权限信息与版本信息，支持简体中文、英文界面，不修改 AstrBot 内置插件。

> 从 v2.0.0 起已移除 AstrBot 更新管理功能（`/更新astrbot`、自动更新、定时更新等），更新 AstrBot 请使用 AstrBot 自带功能。

## 功能特性

- 提供 `/内置指令` 打开卡片式指令面板，支持中英双语指令别名。
- 按「常用 / 对话 / 会话变量 / 管理」分类展示当前启用的内置指令。
- 实时读取 AstrBot 指令列表、介绍、权限与重命名状态，AstrBot 升级后自动同步。
- 指令项使用 QQ 官方 `<qqbot-cmd-input>`，点击后把 `/指令` 填入输入框，确认发送后生效。
- 指令列表自动显示权限标记：`🔒` 仅管理员、`👥` 仅群聊管理员、`🔀` 跟随对话隔离。
- 显示当前 AstrBot 版本与 WebUI 版本及版本分类。
- 底部一排按钮：刷新面板、官方文档、GitHub。
- 支持简体中文、英文界面，界面与操作回复均随语言切换，语言包拆分在 `locales/` 目录。
- 支持调整卡片宽度，适配手机端阅读。

## 安装

- 在 AstrBot WebUI 的「插件市场」搜索安装，或通过仓库链接 / ZIP 安装
- 也可将插件目录放入 AstrBot 的 `data/plugins/` 后重载插件

## 环境要求

- AstrBot >= 4.30，< 5
- 无额外 Python 依赖（使用 AstrBot 自带的 botpy 等依赖）
- 支持平台：QQ 官方机器人（`qq_official`、`qq_official_webhook`）
- 其他平台暂未完整适配（卡片点击指令依赖 QQ 官方的 `<qqbot-cmd-input>` 语法）

## 指令

| 指令 | 权限 | 说明 |
| --- | --- | --- |
| `/内置指令` | 所有人 | 打开内置指令面板；别名 `/介绍`、`/指令面板`、`/intro`、`/about`、`/commands`、`/panel` |
| `/指令语言开关` | 管理员 | 切换是否根据发送指令的语言显示对应界面；别名 `/toggle_locale_by_command` |

## 面板按钮

- 一排：`刷新面板`、`官方文档`、`GitHub`

`刷新面板` 为回调按钮；`官方文档` / `GitHub` 为跳转按钮。

## 配置项

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `title` | string | `内置指令面板` | 面板标题；留空或保持默认时按界面语言显示 |
| `description` | text | `AstrBot 内置指令速查` | 面板简介；留空或保持默认时按界面语言显示 |
| `show_commands` | bool | `true` | 是否展示指令列表 |
| `max_commands` | int | `20` | 最多展示指令数 |
| `locale_by_command` | bool | `true` | 是否按指令语言切换界面 |
| `panel_width` | int | `520` | 面板宽度（像素），填 `0` 关闭 |
| `docs_url` | string | `https://docs.astrbot.app` | 官方文档按钮链接 |
| `github_url` | string | `https://github.com/AstrBotDevs/AstrBot` | GitHub 按钮链接 |

## 权限说明

- 卡片里的输入框指令项在 QQ 端无法设置「仅发送者可点」，因此全部显示；发送后由 AstrBot 服务端按指令权限校验。
- 群聊 / 频道底部按钮通过 QQ 键盘权限限制仅发送者可点击。
- 单聊因 QQ 平台对 `specify_user_ids` 支持不稳定，改为按钮可点击 + 服务端权限校验兜底。
- `/指令语言开关` 使用 `ADMIN` 权限过滤器。

## 界面语言

- 发送 `/内置指令`、`/介绍` 或 `/指令面板`：简体中文界面
- 发送 `/intro`、`/about`、`/commands`、`/panel`：英文界面
- 关闭 `/指令语言开关` 后跟随 AstrBot 系统语言
- 其他语言（如 `zh-TW`）会回退到简体中文界面

## 目录结构

```
astrbot_plugin_intro_card/
├── main.py                 # 插件逻辑
├── _conf_schema.json       # 配置项定义
├── metadata.yaml           # 插件元数据
├── locales/
│   ├── zh-CN.json          # 简体中文语言包
│   └── en-US.json          # 英文语言包
└── .astrbot-plugin/i18n/   # 插件市场元数据本地化
```

- 界面文案、回复文案、内置指令介绍、面板图标与短标签都放在 `locales/<locale>.json`
- 语言包缺失的键会自动回退到 `zh-CN`
- 新增语言：复制 `locales/zh-CN.json` 翻译后保存为 `locales/<locale>.json`，再把 locale 加入 `main.py` 的 `_SUPPORTED_LOCALES` 与 `_norm_locale`

## 修改与分发

本插件内容可自由修改、二创与分发，详见 [LICENSE](./LICENSE)。

## 更新日志

见 [CHANGELOG.md](./CHANGELOG.md)。
