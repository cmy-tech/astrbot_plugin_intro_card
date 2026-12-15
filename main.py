"""内置指令面板插件。

提供一个内置指令 `/内置指令`：
- 以 QQ 官方机器人 Markdown 卡片消息展示内置指令面板；
- 使用 `<qqbot-cmd-input>` 让每个指令项可点击，点击后把 `/指令` 填入输入框；
- 底部保留可点击按钮行（刷新面板 / 官方文档 / GitHub）。
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from datetime import datetime
from urllib.parse import quote

import aiohttp

import astrbot.api.message_components as Comp
from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, MessageChain, MessageEventResult, filter
from astrbot.core.config.default import VERSION
from astrbot.core.dashboard_assets import get_dashboard_version

try:
    import botpy.message
    from botpy.http import Route
    from botpy.interaction import Interaction
except Exception:  # pragma: no cover - 非 QQ 官方环境
    botpy = None  # type: ignore[assignment]
    Route = None  # type: ignore[assignment,misc]
    Interaction = None  # type: ignore[assignment,misc]

_LATEST_RELEASE_API = "https://api.github.com/repos/AstrBotDevs/AstrBot/releases/latest"
_RELEASES_API = "https://api.github.com/repos/AstrBotDevs/AstrBot/releases?per_page=20"
_CHANNEL_LABELS: dict[str, str] = {"stable": "正式版", "beta": "测试版"}

_PANEL_I18N: dict[str, dict] = {
    "zh-CN": {
        "default_title": "内置指令面板",
        "default_description": "AstrBot 内置指令速查",
        "current_version": "**当前版本**",
        "latest_stable": "最新正式版",
        "latest_beta": "最新测试版",
        "perm_legend": "🔒 管理员 · 👥 群聊管理员 · 🔀 跟随对话隔离",
        "click_tip": "点击指令名填入输入框，发送后生效",
        "btn_update": "🔒更新AstrBot",
        "btn_auto": "🔒自动更新:{state}",
        "btn_channel": "🔒分类:{channel}",
        "btn_scheduled": "🔒定时:{state}{time}",
        "btn_refresh": "刷新面板",
        "btn_docs": "官方文档",
        "state_on": "开",
        "state_off": "关",
        "stable": "正式版",
        "beta": "测试版",
        "cmd_update": "/更新astrbot",
        "cmd_auto": "/自动更新",
        "cmd_channel": "/更新分类",
        "cmd_scheduled": "/定时更新",
        "categories": {
            "常用": "常用",
            "对话": "对话",
            "会话变量": "会话变量",
            "管理": "管理",
            "更新": "更新",
            "其他": "其他",
        },
    },
    "zh-TW": {
        "default_title": "內建指令面板",
        "default_description": "AstrBot 內建指令速查",
        "current_version": "**目前版本**",
        "latest_stable": "最新正式版",
        "latest_beta": "最新測試版",
        "perm_legend": "🔒 管理員 · 👥 群聊管理員 · 🔀 跟隨對話隔離",
        "click_tip": "點擊指令名填入輸入框，發送後生效",
        "btn_update": "🔒更新AstrBot",
        "btn_auto": "🔒自動更新:{state}",
        "btn_channel": "🔒分類:{channel}",
        "btn_scheduled": "🔒定時:{state}{time}",
        "btn_refresh": "重新整理",
        "btn_docs": "官方文件",
        "state_on": "開",
        "state_off": "關",
        "stable": "正式版",
        "beta": "測試版",
        "cmd_update": "/更新astrbot",
        "cmd_auto": "/自動更新",
        "cmd_channel": "/更新分類",
        "cmd_scheduled": "/定時更新",
        "categories": {
            "常用": "常用",
            "对话": "對話",
            "会话变量": "會話變數",
            "管理": "管理",
            "更新": "更新",
            "其他": "其他",
        },
    },
    "en-US": {
        "default_title": "Built-in Command Panel",
        "default_description": "AstrBot built-in commands quick reference",
        "current_version": "**Current Version**",
        "latest_stable": "Latest Stable",
        "latest_beta": "Latest Beta",
        "perm_legend": "🔒 Admin · 👥 Group Admin · 🔀 Follow Isolation",
        "click_tip": "Click a command name to insert it into the input box",
        "btn_update": "🔒Update",
        "btn_auto": "🔒Auto:{state}",
        "btn_channel": "🔒{channel}",
        "btn_scheduled": "🔒Daily:{state}",
        "btn_refresh": "Refresh",
        "btn_docs": "Docs",
        "state_on": "On",
        "state_off": "Off",
        "stable": "Stable",
        "beta": "Beta",
        "cmd_update": "/update_astrbot",
        "cmd_auto": "/auto_update",
        "cmd_channel": "/update_channel",
        "cmd_scheduled": "/scheduled_update",
        "categories": {
            "常用": "Common",
            "对话": "Chat",
            "会话变量": "Variables",
            "管理": "Admin",
            "更新": "Update",
            "其他": "Other",
        },
    },
}


_REPLY_I18N: dict[str, dict[str, str]] = {
    "zh-CN": {
        "on": "开启",
        "off": "关闭",
        "locale_switch": "按指令语言切换界面已{state}。",
        "stable_show": "最新正式版显示已{state}。",
        "beta_show": "最新测试版显示已{state}。",
        "updating_check": "正在检查并更新 AstrBot...",
        "update_check_failed": "检查更新失败：无法获取最新{channel}信息。",
        "update_up_to_date": "已是最新{channel}：v{version}",
        "update_found": "发现新{channel} v{version}，正在更新 AstrBot，请稍候...",
        "update_failed": "更新失败：{error}",
        "update_done_restart": "已更新到 v{version}，正在重启 AstrBot...",
        "update_restart_failed": "更新完成，但自动重启失败，请手动重启：{error}",
        "channel_switched": "✅ 更新分类已切换为：{channel}。",
        "auto_state": "✅ 自动更新已{state}（版本分类：{channel}）。",
        "auto_state_plain": "✅ 自动更新已{state}。",
        "scheduled_state": "✅ 定时更新已{state}（每天 {time} 更新）。",
        "scheduled_usage": "用法：/定时更新 [开|关|HH:MM]",
        "admin_only": "🔒 该操作仅管理员可用。",
    },
    "zh-TW": {
        "on": "開啟",
        "off": "關閉",
        "locale_switch": "依指令語言切換介面已{state}。",
        "stable_show": "最新正式版顯示已{state}。",
        "beta_show": "最新測試版顯示已{state}。",
        "updating_check": "正在檢查並更新 AstrBot...",
        "update_check_failed": "檢查更新失敗：無法取得最新{channel}資訊。",
        "update_up_to_date": "已是最新{channel}：v{version}",
        "update_found": "發現新{channel} v{version}，正在更新 AstrBot，請稍候...",
        "update_failed": "更新失敗：{error}",
        "update_done_restart": "已更新到 v{version}，正在重新啟動 AstrBot...",
        "update_restart_failed": "更新完成，但自動重新啟動失敗，請手動重新啟動：{error}",
        "channel_switched": "✅ 更新分類已切換為：{channel}。",
        "auto_state": "✅ 自動更新已{state}（版本分類：{channel}）。",
        "auto_state_plain": "✅ 自動更新已{state}。",
        "scheduled_state": "✅ 定時更新已{state}（每天 {time} 更新）。",
        "scheduled_usage": "用法：/定時更新 [開|關|HH:MM]",
        "admin_only": "🔒 此操作僅管理員可用。",
    },
    "en-US": {
        "on": "on",
        "off": "off",
        "locale_switch": "Command-language interface switching is now {state}.",
        "stable_show": "Latest stable version display is now {state}.",
        "beta_show": "Latest beta version display is now {state}.",
        "updating_check": "Checking and updating AstrBot...",
        "update_check_failed": "Update check failed: unable to get latest {channel} info.",
        "update_up_to_date": "Already on the latest {channel}: v{version}",
        "update_found": "New {channel} v{version} found, updating AstrBot...",
        "update_failed": "Update failed: {error}",
        "update_done_restart": "Updated to v{version}, restarting AstrBot...",
        "update_restart_failed": "Update complete, but auto-restart failed: {error}",
        "channel_switched": "✅ Update channel switched to: {channel}.",
        "auto_state": "✅ Auto update is {state} (channel: {channel}).",
        "auto_state_plain": "✅ Auto update is {state}.",
        "scheduled_state": "✅ Scheduled update is {state} (daily at {time}).",
        "scheduled_usage": "Usage: /scheduled_update [on|off|HH:MM]",
        "admin_only": "🔒 This action is for administrators only.",
    },
}


def _reply_text(locale: str | None, key: str, **kwargs) -> str:
    loc = _norm_locale(locale)
    template = _REPLY_I18N[loc].get(key) or _REPLY_I18N["zh-CN"].get(key, key)
    try:
        return template.format(**kwargs)
    except Exception:
        return template


def _norm_locale(locale: str | None) -> str:
    value = str(locale or "").lower().replace("_", "-")
    if value.startswith("en"):
        return "en-US"
    if value.startswith(("zh-tw", "zh-hk", "zh-hant")):
        return "zh-TW"
    return "zh-CN"

# 内置指令的中文介绍（优先使用 AstrBot 内置 i18n 的实时翻译）。
_BUILTIN_DESCRIPTIONS: dict[str, str] = {
    "help": "显示帮助信息",
    "sid": "获取会话 ID 及相关信息",
    "name": "设置当前 UMO 的显示名称",
    "reset": "清空当前对话的上下文",
    "stop": "停止 Agent 执行",
    "new_conv": "创建新对话",
    "stats": "显示当前对话的 Token 用量统计",
    "provider": "查看或切换模型提供商",
    "update_dashboard": "更新 AstrBot 管理面板",
    "set_variable": "设置会话变量",
    "unset_variable": "移除会话变量",
}

# 繁体中文指令介绍。
_BUILTIN_DESCRIPTIONS_TW: dict[str, str] = {
    "help": "顯示說明",
    "sid": "取得會話 ID 及相關資訊",
    "name": "設定目前 UMO 的顯示名稱",
    "reset": "清除目前對話的上下文",
    "stop": "停止 Agent 執行",
    "new_conv": "建立新對話",
    "stats": "顯示目前對話的 Token 用量統計",
    "provider": "檢視或切換模型供應商",
    "update_dashboard": "更新 AstrBot 管理面板",
    "set_variable": "設定會話變數",
    "unset_variable": "移除會話變數",
}

# 面板中每个指令的图标与短标签（按 handler 方法名索引）。
_BUILTIN_PANEL_ITEMS: dict[str, tuple[str, str]] = {
    "help": ("📖", "帮助"),
    "sid": ("🪪", "会话信息"),
    "name": ("🏷️", "会话别名"),
    "reset": ("🧹", "重置对话"),
    "stop": ("⏹️", "停止任务"),
    "new_conv": ("✨", "新对话"),
    "stats": ("📊", "用量统计"),
    "provider": ("🔄", "切换模型"),
    "update_dashboard": ("⬆️", "更新面板"),
    "set_variable": ("📝", "设置变量"),
    "unset_variable": ("🗑️", "移除变量"),
}

# 无法读取指令列表时使用的兜底清单：(handler 方法名, 指令名)。
_FALLBACK_COMMANDS: list[tuple[str, str]] = [
    ("help", "help"),
    ("sid", "sid"),
    ("name", "name"),
    ("reset", "reset"),
    ("stop", "stop"),
    ("new_conv", "new"),
    ("stats", "stats"),
    ("provider", "provider"),
    ("update_dashboard", "dashboard_update"),
    ("set_variable", "set"),
    ("unset_variable", "unset"),
]

# 指令分类（按 handler 方法名索引）。
_CATEGORY_ORDER: list[str] = ["常用", "对话", "会话变量", "管理", "更新", "其他"]
_COMMAND_CATEGORIES: dict[str, str] = {
    "help": "常用",
    "sid": "常用",
    "new_conv": "对话",
    "reset": "对话",
    "stop": "对话",
    "stats": "对话",
    "set_variable": "会话变量",
    "unset_variable": "会话变量",
    "name": "管理",
    "provider": "管理",
    "update_dashboard": "管理",
}

# 权限标记：只在非公开指令后显示，保持面板紧凑。
_PERMISSION_MARKS: dict[str, str] = {
    "everyone": "",
    "member": "",
    "admin": " 🔒",
    "group_admin": " 👥",
    "shared_group_admin": " 🔀",
}

# 兜底清单中的默认权限。
_FALLBACK_PERMISSIONS: dict[str, str] = {
    "name": "admin",
    "provider": "admin",
    "update_dashboard": "admin",
    "reset": "shared_group_admin",
    "new_conv": "shared_group_admin",
}

_CATEGORY_ICONS: dict[str, str] = {
    "常用": "📌",
    "对话": "💬",
    "会话变量": "⚙️",
    "管理": "🛡️",
    "更新": "🆙",
    "其他": "📎",
}

_DEFAULT_TITLE = "内置指令面板"
_DEFAULT_DESCRIPTION = "AstrBot 内置指令速查"


class IntroCard(star.Star):
    """以可点击的卡片面板展示 AstrBot 内置指令。"""

    def __init__(self, context: star.Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        config = config or {}
        self.title = str(config.get("title") or _DEFAULT_TITLE)
        self.description = str(config.get("description") or _DEFAULT_DESCRIPTION)
        self.show_commands = bool(config.get("show_commands", True))
        try:
            self.max_commands = max(1, int(config.get("max_commands", 20)))
        except (TypeError, ValueError):
            self.max_commands = 20
        self.docs_url = str(
            config.get("docs_url", "https://docs.astrbot.app") or ""
        ).strip()
        self.github_url = str(
            config.get("github_url", "https://github.com/AstrBotDevs/AstrBot") or ""
        ).strip()
        self.check_update = bool(config.get("check_update", True))
        self.locale_by_command = bool(config.get("locale_by_command", True))
        self.show_stable_latest = bool(config.get("show_stable_latest", True))
        self.show_beta_latest = bool(config.get("show_beta_latest", True))
        try:
            self.panel_width = max(0, int(config.get("panel_width", 520)))
        except (TypeError, ValueError):
            self.panel_width = 520
        self._latest_cache: dict[str, tuple[float, str | None]] = {}
        self._releases_cache: tuple[float, list[str]] = (0.0, [])
        self.config = config
        self._update_lock = asyncio.Lock()
        self._last_auto_check = 0.0
        self._last_scheduled_date = ""
        self._notify_umo = ""
        self._locale_pref: dict[str, str] = {}
        self._update_task: asyncio.Task | None = None
        try:
            self._update_task = asyncio.get_running_loop().create_task(
                self._update_loop()
            )
        except RuntimeError:
            self._update_task = None

    async def terminate(self) -> None:
        """停止后台定时更新任务。"""
        if self._update_task is not None:
            self._update_task.cancel()

    def _ensure_update_loop(self) -> None:
        if self._update_task is not None and not self._update_task.done():
            return
        try:
            self._update_task = asyncio.get_running_loop().create_task(
                self._update_loop()
            )
        except RuntimeError:
            pass

    async def _reply_locale(self, event: AstrMessageEvent) -> str:
        return self._locale_pref.get(
            event.unified_msg_origin
        ) or await self._get_locale(event)

    async def _get_locale(self, event: AstrMessageEvent | None) -> str:
        if event is None:
            return "zh-CN"
        try:
            locale = await self.context.get_locale(event.unified_msg_origin)
            return _norm_locale(locale)
        except Exception:
            return "zh-CN"

    async def _collect_commands(
        self, locale: str = "zh-CN"
    ) -> tuple[list[dict], int]:
        """收集当前启用的内置指令。

        Returns:
            (指令列表, 可用指令总数)；每个元素包含 name/desc/icon/label。
        """
        try:
            from astrbot.core.star import command_management

            commands = await command_management.list_commands()
        except Exception as exc:  # pragma: no cover - 防御性处理
            logger.debug(f"[intro_card] 读取指令列表失败，使用内置指令: {exc}")
            commands = []

        result: list[dict] = []
        seen: set[str] = set()
        total = 0

        for item in commands:
            if not item.get("enabled") or item.get("has_conflict"):
                continue
            if item.get("type") == "sub_command" or item.get("parent_signature"):
                continue
            if not item.get("reserved"):
                continue
            name = item.get("effective_command") or item.get("original_command")
            if not name or name in seen:
                continue
            seen.add(name)
            total += 1
            if len(result) >= self.max_commands:
                continue
            handler_name = item.get("handler_name") or ""
            desc = self._get_command_description(handler_name, item, locale)
            icon, label = _BUILTIN_PANEL_ITEMS.get(
                handler_name, ("🔹", desc or name)
            )
            result.append(
                {
                    "name": name,
                    "desc": desc,
                    "icon": icon,
                    "label": label,
                    "permission": item.get("permission") or "everyone",
                    "category": _COMMAND_CATEGORIES.get(handler_name, "其他"),
                }
            )

        if not result:
            for handler_name, name in _FALLBACK_COMMANDS:
                if len(result) >= self.max_commands:
                    break
                desc = self._get_command_description(handler_name, {}, locale)
                icon, label = _BUILTIN_PANEL_ITEMS.get(
                    handler_name, ("🔹", desc or name)
                )
                result.append(
                    {
                        "name": name,
                        "desc": desc,
                        "icon": icon,
                        "label": label,
                        "permission": _FALLBACK_PERMISSIONS.get(
                            handler_name, "everyone"
                        ),
                        "category": _COMMAND_CATEGORIES.get(
                            handler_name, "其他"
                        ),
                    }
                )
            total = max(total, len(result))
        return result, total

    @staticmethod
    def _get_command_description(
        handler_name: str, item: dict, locale: str = "zh-CN"
    ) -> str:
        """实时获取指令介绍，支持中英文。"""
        locale = _norm_locale(locale)
        if handler_name:
            if locale == "zh-TW" and handler_name in _BUILTIN_DESCRIPTIONS_TW:
                return _BUILTIN_DESCRIPTIONS_TW[handler_name]
            try:
                from astrbot.builtin_stars.builtin_commands.i18n import MESSAGES

                if locale == "en-US":
                    translated = MESSAGES.get("en-US", {}).get(
                        f"command.{handler_name}"
                    )
                    if translated:
                        return str(translated)
                elif locale == "zh-CN":
                    translated = MESSAGES.get("zh-CN", {}).get(
                        f"command.{handler_name}"
                    )
                    if translated and handler_name not in _BUILTIN_DESCRIPTIONS:
                        return str(translated)
            except Exception:
                pass
            if locale == "zh-CN" and handler_name in _BUILTIN_DESCRIPTIONS:
                return _BUILTIN_DESCRIPTIONS[handler_name]
        raw_desc = (item.get("description") or "").strip().splitlines()
        return raw_desc[0].strip() if raw_desc else ""

    def _cmd_input(self, command: str, label: str) -> str:
        """生成 QQ 官方 Markdown 参数指令标签（点击后填入输入框）。"""
        text = quote(command, safe="")
        show = quote(label, safe="")
        return f'<qqbot-cmd-input text="{text}" show="{show}" />'

    def _build_action_rows(self, locale: str = "zh-CN") -> list[Comp.ActionRow]:
        """构建底部按钮行（更新 / 自动更新 / 分类 / 定时 + 原按钮行）。"""
        locale = _norm_locale(locale)
        t = _PANEL_I18N[locale]
        auto_on = bool(self.config.get("auto_update", False))
        scheduled_on = bool(self.config.get("scheduled_update", False))
        channel = self.config.get("update_channel", "stable")
        channel_label = t["beta"] if channel == "beta" else t["stable"]
        scheduled_time = str(
            self.config.get("scheduled_update_time", "04:00")
        ).strip() or "04:00"
        state = t["state_on"] if auto_on else t["state_off"]
        sched_state = t["state_on"] if scheduled_on else t["state_off"]
        update_buttons: list[Comp.Button] = [
            Comp.Button(
                id="intro_card:update_astrbot",
                label=t["btn_update"],
                action=Comp.Button.CallbackAction(data={}),
                style=Comp.Button.Style.PRIMARY,
            ),
            Comp.Button(
                id="intro_card:toggle_auto_update",
                label=t["btn_auto"].format(state=state),
                action=Comp.Button.CallbackAction(data={}),
                style=(
                    Comp.Button.Style.SUCCESS
                    if auto_on
                    else Comp.Button.Style.DEFAULT
                ),
            ),
        ]
        schedule_buttons: list[Comp.Button] = [
            Comp.Button(
                id="intro_card:toggle_update_channel",
                label=t["btn_channel"].format(channel=channel_label),
                action=Comp.Button.CallbackAction(data={}),
                style=Comp.Button.Style.DEFAULT,
            ),
            Comp.Button(
                id="intro_card:toggle_scheduled_update",
                label=t["btn_scheduled"].format(
                    state=sched_state, time=scheduled_time
                ),
                action=Comp.Button.CallbackAction(data={}),
                style=(
                    Comp.Button.Style.SUCCESS
                    if scheduled_on
                    else Comp.Button.Style.DEFAULT
                ),
            ),
        ]
        buttons: list[Comp.Button] = [
            Comp.Button(
                id="intro_card:refresh",
                label=t["btn_refresh"],
                action=Comp.Button.CallbackAction(data={}),
                style=Comp.Button.Style.DEFAULT,
            )
        ]
        if self.docs_url:
            buttons.append(
                Comp.Button(
                    id="intro_card:docs",
                    label=t["btn_docs"],
                    action=Comp.Button.UrlAction(url=self.docs_url),
                )
            )
        if self.github_url:
            buttons.append(
                Comp.Button(
                    id="intro_card:github",
                    label="GitHub",
                    action=Comp.Button.UrlAction(url=self.github_url),
                )
            )
        fallback = "发送 /内置指令 可重新打开内置指令面板。"
        return [
            Comp.ActionRow(
                buttons=update_buttons,
                action_timeout=300,
                fallback_text=fallback,
            ),
            Comp.ActionRow(
                buttons=schedule_buttons,
                action_timeout=300,
                fallback_text=fallback,
            ),
            Comp.ActionRow(
                buttons=buttons,
                action_timeout=300,
                fallback_text=fallback,
            ),
        ]

    def _save_config(self) -> None:
        save = getattr(self.config, "save_config", None)
        if callable(save):
            try:
                save()
            except Exception as exc:
                logger.warning(f"[intro_card] 保存插件配置失败: {exc}")

    async def _notify(self, umo: str, text: str) -> None:
        if not umo:
            return
        try:
            await self.context.send_message(
                umo, MessageChain().message(text).use_markdown(False)
            )
        except Exception as exc:
            logger.warning(f"[intro_card] 发送更新通知失败: {exc}")

    async def _perform_update(
        self,
        notify_umo: str = "",
        channel: str | None = None,
        locale: str | None = None,
    ) -> bool:
        """检查并执行 AstrBot 核心更新，成功后重启进程。"""
        async with self._update_lock:
            locale = _norm_locale(
                locale or self._locale_pref.get(notify_umo) or "zh-CN"
            )
            t = _PANEL_I18N[locale]
            channel = channel or self.config.get("update_channel", "stable")
            channel = "beta" if channel in ("beta", "test", "测试版", "測試版") else "stable"
            channel_label = t["beta"] if channel == "beta" else t["stable"]
            latest = await self._fetch_latest_version(channel)
            if not latest:
                await self._notify(
                    notify_umo,
                    _reply_text(locale, "update_check_failed", channel=channel_label),
                )
                return False
            if self._version_tuple(latest) <= self._version_tuple(VERSION):
                await self._notify(
                    notify_umo,
                    _reply_text(
                        locale,
                        "update_up_to_date",
                        channel=channel_label,
                        version=VERSION,
                    ),
                )
                return False
            await self._notify(
                notify_umo,
                _reply_text(
                    locale,
                    "update_found",
                    channel=channel_label,
                    version=latest,
                ),
            )
            try:
                from astrbot.core.updater import AstrBotUpdater

                await AstrBotUpdater().update(version=f"v{latest}")
            except Exception as exc:
                logger.error(f"[intro_card] 更新 AstrBot 失败: {exc}")
                await self._notify(
                    notify_umo, _reply_text(locale, "update_failed", error=exc)
                )
                return False
            await self._notify(
                notify_umo,
                _reply_text(locale, "update_done_restart", version=latest),
            )
            try:
                from astrbot.core.process_restart import restart_process

                threading.Thread(
                    target=restart_process,
                    args=(3,),
                    name="intro-card-restart",
                    daemon=True,
                ).start()
            except Exception as exc:
                logger.error(f"[intro_card] 更新后重启失败: {exc}")
                await self._notify(
                    notify_umo,
                    _reply_text(locale, "update_restart_failed", error=exc),
                )
            return True

    async def _update_loop(self) -> None:
        """后台检查自动更新 / 定时更新开关。"""
        try:
            while True:
                await asyncio.sleep(30)
                try:
                    now = datetime.now()
                    handled = False
                    if self.config.get("scheduled_update", False):
                        target = str(
                            self.config.get("scheduled_update_time", "04:00")
                        ).strip() or "04:00"
                        date_key = now.strftime("%Y-%m-%d")
                        if (
                            now.strftime("%H:%M") == target
                            and self._last_scheduled_date != date_key
                        ):
                            self._last_scheduled_date = date_key
                            handled = True
                            await self._perform_update(self._notify_umo)
                    if not handled and self.config.get("auto_update", False):
                        try:
                            interval = max(
                                60, int(self.config.get("auto_update_interval", 3600))
                            )
                        except (TypeError, ValueError):
                            interval = 3600
                        if time.monotonic() - self._last_auto_check >= interval:
                            self._last_auto_check = time.monotonic()
                            await self._perform_update(self._notify_umo)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(f"[intro_card] 后台更新检查异常: {exc}")
        except asyncio.CancelledError:
            pass

    @staticmethod
    def _version_category(version: str) -> str:
        """根据版本号后缀判断版本分类。"""
        lower = version.lower()
        if any(tag in lower for tag in ("alpha", "beta", "rc", "pre", "dev")):
            return "测试版"
        return "正式版"

    @staticmethod
    def _version_sort_key(version: str) -> tuple:
        """版本号排序键：正式版优先于同版本号的测试版。"""
        value = version.lstrip("v").strip()
        m = re.match(
            r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?(.*)$", value
        )
        if not m:
            return ((0, 0, 0, 0), 0, "")
        nums = tuple(int(part or 0) for part in m.groups()[:4])
        suffix = (m.group(5) or "").strip().lower()
        return (nums, 1 if not suffix else 0, suffix)

    @staticmethod
    def _version_tuple(version: str) -> tuple[int, ...]:
        """将版本号转换为可比较的整数元组。"""
        nums = re.findall(r"\d+", version.lstrip("v"))
        return tuple(int(n) for n in nums[:4]) if nums else (0,)

    async def _fetch_release_tags(self) -> list[str]:
        """获取最近的 Release 标签列表（60 秒缓存）。"""
        now = time.monotonic()
        cached_at, cached = self._releases_cache
        if now - cached_at < 60:
            return cached
        tags: list[str] = []
        try:
            timeout = aiohttp.ClientTimeout(total=3)
            headers = {
                "Accept": "application/vnd.github+json",
                "User-Agent": "AstrBot-intro-card-plugin",
            }
            async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
                async with session.get(_RELEASES_API, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if isinstance(data, list):
                            tags = [
                                str(item.get("tag_name") or "").strip()
                                for item in data
                                if isinstance(item, dict)
                                and item.get("tag_name")
                                and not item.get("draft")
                            ]
        except Exception as exc:
            logger.debug(f"[intro_card] 获取 Release 列表失败: {exc}")
        self._releases_cache = (now, tags)
        return tags

    async def _fetch_latest_version(self, channel: str = "stable") -> str | None:
        """获取指定版本分类的最新版本号（60 秒缓存）。"""
        channel = "beta" if channel in ("beta", "test", "测试版") else "stable"
        now = time.monotonic()
        cached_at, cached = self._latest_cache.get(channel, (0.0, None))
        if now - cached_at < 60:
            return cached
        latest: str | None = None
        try:
            tags = await self._fetch_release_tags()
            if channel == "beta":
                # 测试版分类：不区分正式/测试，取版本号最新的那个
                valid_tags = [tag for tag in tags if tag]
                if valid_tags:
                    latest_tag = max(valid_tags, key=self._version_sort_key)
                    latest = latest_tag.lstrip("v") or None
            else:
                timeout = aiohttp.ClientTimeout(total=3)
                headers = {
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "AstrBot-intro-card-plugin",
                }
                async with aiohttp.ClientSession(
                    timeout=timeout, trust_env=True
                ) as session:
                    async with session.get(
                        _LATEST_RELEASE_API, headers=headers
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            tag = str(data.get("tag_name") or "").strip()
                            latest = tag.lstrip("v") or None
                if not latest:
                    for tag in tags:
                        if self._version_category(tag) == "正式版":
                            latest = tag.lstrip("v") or None
                            break
        except Exception as exc:
            logger.debug(f"[intro_card] 检查最新版本失败: {exc}")
        self._latest_cache[channel] = (now, latest)
        return latest

    async def _build_markdown_result(
        self, locale: str = "zh-CN"
    ) -> MessageEventResult:
        """构建可点击的内置指令面板卡片（一行一条，带介绍）。"""
        text = await self._build_markdown_text(locale)
        chain = [
            Comp.Plain(text),
            *self._build_action_rows(locale),
        ]
        return MessageEventResult(chain=chain).use_markdown(True).use_t2i(False)

    async def _build_markdown_text(self, locale: str = "zh-CN") -> str:
        """生成面板 Markdown 文本。"""
        locale = _norm_locale(locale)
        t = _PANEL_I18N[locale]
        title = (
            t["default_title"]
            if self.title == _PANEL_I18N["zh-CN"]["default_title"]
            else self.title
        )
        description = (
            t["default_description"]
            if self.description == _PANEL_I18N["zh-CN"]["default_description"]
            else self.description
        )
        lines = [f"## {title}"]
        if self.panel_width > 0:
            # 用 1px 高的透明图片撑开卡片宽度（QQ Markdown 支持 #宽px #高px）
            lines.append(
                f"![· #{self.panel_width}px #1px](https://docs.astrbot.app/logo.png)"
            )
        lines.extend([f"> {description}", ""])
        try:
            dashboard_version = await get_dashboard_version()
        except Exception:
            dashboard_version = None

        def cat_label(version: str) -> str:
            return (
                t["beta"]
                if self._version_category(version) == "测试版"
                else t["stable"]
            )

        lines.append(
            f"{t['current_version']} v{VERSION}（{cat_label(VERSION)}）"
        )
        if dashboard_version:
            lines.append(
                f"**WebUI** {dashboard_version}（{cat_label(dashboard_version)}）"
            )
        if self.check_update:
            if self.config.get("show_stable_latest", True):
                stable_latest = await self._fetch_latest_version("stable")
                if stable_latest:
                    lines.append(f"{t['latest_stable']} v{stable_latest}")
            if self.config.get("show_beta_latest", True):
                beta_latest = await self._fetch_latest_beta_tag()
                if beta_latest:
                    lines.append(f"{t['latest_beta']} v{beta_latest}")

        has_permission_mark = False
        if self.show_commands:
            commands, total = await self._collect_commands(locale)
            if commands:
                grouped: dict[str, list[dict]] = {c: [] for c in _CATEGORY_ORDER}
                for cmd in commands:
                    grouped.setdefault(cmd.get("category") or "其他", []).append(cmd)
                for category in _CATEGORY_ORDER:
                    group = grouped.get(category) or []
                    if not group:
                        continue
                    icon = _CATEGORY_ICONS.get(category, "📎")
                    cat_name = t["categories"].get(category, category)
                    lines.extend(["", f"**{icon} {cat_name}**"])
                    for cmd in group:
                        item = self._cmd_input("/" + cmd["name"], "/" + cmd["name"])
                        permission_mark = _PERMISSION_MARKS.get(
                            cmd.get("permission") or "everyone", ""
                        )
                        if permission_mark:
                            has_permission_mark = True
                        desc = cmd["desc"]
                        suffix = f" — {desc}" if desc else ""
                        lines.append(
                            f"- {cmd['icon']} {item}{suffix}{permission_mark}"
                        )
        lines.append("")
        if has_permission_mark:
            lines.extend([t["perm_legend"], ""])
        lines.append(t["click_tip"])
        return "\n".join(lines)

    def _build_raw_keyboard(
        self,
        sender_id: str = "",
        is_admin: bool = False,
        locale: str = "zh-CN",
        restrict_sender: bool = False,
    ) -> dict:
        """构建 QQ 原始 keyboard：群聊/频道限制仅发送者可点。"""
        locale = _norm_locale(locale)
        t = _PANEL_I18N[locale]
        auto_on = bool(self.config.get("auto_update", False))
        scheduled_on = bool(self.config.get("scheduled_update", False))
        channel = self.config.get("update_channel", "stable")
        channel_label = t["beta"] if channel == "beta" else t["stable"]
        scheduled_time = str(
            self.config.get("scheduled_update_time", "04:00")
        ).strip() or "04:00"
        state = t["state_on"] if auto_on else t["state_off"]
        sched_state = t["state_on"] if scheduled_on else t["state_off"]

        def permission(allowed: bool = True) -> dict:
            # 单聊对 specify_user_ids 支持不稳定，改用服务端权限校验兜底；
            # 群聊和频道保留仅发送者可点的限制。
            if not restrict_sender:
                return {"type": 2}
            if not allowed:
                return {"type": 0, "specify_user_ids": ["__astrbot_no_access__"]}
            if sender_id:
                return {"type": 0, "specify_user_ids": [sender_id]}
            return {"type": 2}

        def render(label: str, style: int = 0) -> dict:
            return {
                "render_data": {
                    "label": label,
                    "visited_label": label,
                    "style": style,
                }
            }

        def cmd_button(
            button_id: str,
            label: str,
            command: str,
            style: int = 0,
            allowed: bool = True,
        ) -> dict:
            item = {"id": button_id, **render(label, style)}
            item["action"] = {
                "type": 2,
                "permission": permission(allowed),
                "data": command,
                "enter": False,
            }
            return item

        refresh_btn = {
            "id": "intro_card:refresh",
            **render(t["btn_refresh"], 0),
        }
        try:
            from astrbot.core.platform.button_interaction import (
                encode_button_callback,
            )

            refresh_data = encode_button_callback(
                "intro_card:refresh", {}, expires_at=time.time() + 300
            )
        except Exception:
            refresh_data = "intro_card:refresh"
        refresh_btn["action"] = {
            "type": 1,
            "permission": permission(True),
            "data": refresh_data,
        }

        row1 = [
            cmd_button(
                "cmd_update_astrbot",
                t["btn_update"],
                t["cmd_update"],
                3,
                allowed=is_admin,
            ),
            cmd_button(
                "cmd_auto_update",
                t["btn_auto"].format(state=state),
                t["cmd_auto"],
                1 if auto_on else 0,
                allowed=is_admin,
            ),
        ]
        row2 = [
            cmd_button(
                "cmd_update_channel",
                t["btn_channel"].format(channel=channel_label),
                t["cmd_channel"],
                0,
                allowed=is_admin,
            ),
            cmd_button(
                "cmd_scheduled_update",
                t["btn_scheduled"].format(
                    state=sched_state, time=scheduled_time
                ),
                t["cmd_scheduled"],
                1 if scheduled_on else 0,
                allowed=is_admin,
            ),
        ]
        row3 = [refresh_btn]
        if self.docs_url:
            row3.append(
                {
                    "id": "intro_card:docs",
                    **render(t["btn_docs"], 0),
                    "action": {
                        "type": 0,
                        "permission": permission(True),
                        "data": self.docs_url,
                    },
                }
            )
        if self.github_url:
            row3.append(
                {
                    "id": "intro_card:github",
                    **render("GitHub", 0),
                    "action": {
                        "type": 0,
                        "permission": permission(True),
                        "data": self.github_url,
                    },
                }
            )
        return {
            "content": {"rows": [{"buttons": row1}, {"buttons": row2}, {"buttons": row3}]}
        }

    async def _post_qq_api(self, api, route: Route, payload: dict) -> None:
        result = await api._http.request(route, json=payload)
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except json.JSONDecodeError:
                result = {"message": result}
        if isinstance(result, dict) and result.get("code") not in (None, 0):
            raise RuntimeError(f"code={result.get('code')}: {result.get('message')}")

    async def _try_send_raw_panel(
        self, event: AstrMessageEvent, locale: str = "zh-CN"
    ) -> bool:
        """QQ 官方平台：发送带指令按钮的 Markdown 面板。"""
        if (
            botpy is None
            or event.get_platform_name() != "qq_official"
        ):
            return False
        bot = getattr(event, "bot", None)
        api = getattr(bot, "api", None)
        if api is None:
            return False
        raw = getattr(event.message_obj, "raw_message", None)
        text = await self._build_markdown_text(locale)
        sender_id = str(event.get_sender_id() or "")
        restrict_sender = False
        if isinstance(raw, botpy.message.GroupMessage) or isinstance(
            raw, botpy.message.Message
        ):
            restrict_sender = True
        elif Interaction is not None and isinstance(raw, Interaction):
            restrict_sender = raw.scene in ("group", "guild")
        keyboard = self._build_raw_keyboard(
            sender_id, bool(event.is_admin()), locale, restrict_sender
        )
        payload = {
            "msg_type": 2,
            "markdown": {"content": text},
            "keyboard": keyboard,
        }
        msg_id = getattr(event.message_obj, "message_id", None)
        seq = int(time.time()) % 9000 + 1
        try:
            if isinstance(raw, botpy.message.C2CMessage):
                openid = raw.author.user_openid
                if not openid:
                    return False
                payload.update({"msg_id": msg_id, "msg_seq": seq})
                await self._post_qq_api(
                    api,
                    Route("POST", "/v2/users/{openid}/messages", openid=openid),
                    payload,
                )
            elif isinstance(raw, botpy.message.GroupMessage):
                if not raw.group_openid:
                    return False
                payload.update({"msg_id": msg_id, "msg_seq": seq})
                await self._post_qq_api(
                    api,
                    Route(
                        "POST",
                        "/v2/groups/{group_openid}/messages",
                        group_openid=raw.group_openid,
                    ),
                    payload,
                )
            elif isinstance(raw, botpy.message.Message):
                if not raw.channel_id:
                    return False
                payload["msg_id"] = msg_id
                await self._post_qq_api(
                    api,
                    Route(
                        "POST",
                        "/channels/{channel_id}/messages",
                        channel_id=raw.channel_id,
                    ),
                    payload,
                )
            elif Interaction is not None and isinstance(raw, Interaction):
                event_id = raw.event_id
                payload["event_id"] = event_id
                if raw.scene == "group":
                    if not raw.group_openid:
                        return False
                    payload["msg_seq"] = seq
                    await self._post_qq_api(
                        api,
                        Route(
                            "POST",
                            "/v2/groups/{group_openid}/messages",
                            group_openid=raw.group_openid,
                        ),
                        payload,
                    )
                elif raw.scene == "guild":
                    if not raw.channel_id:
                        return False
                    await self._post_qq_api(
                        api,
                        Route(
                            "POST",
                            "/channels/{channel_id}/messages",
                            channel_id=raw.channel_id,
                        ),
                        payload,
                    )
                else:
                    if not raw.user_openid:
                        return False
                    payload["msg_seq"] = seq
                    await self._post_qq_api(
                        api,
                        Route("POST", "/v2/users/{openid}/messages", openid=raw.user_openid),
                        payload,
                    )
            else:
                return False
        except Exception as exc:
            logger.warning(f"[intro_card] 指令按钮面板发送失败，回退普通卡片: {exc}")
            return False
        return True

    @filter.command(
        "内置指令",
        alias={"intro", "about", "介绍", "介紹", "指令面板", "內建指令", "commands", "panel"},
    )
    async def builtin_panel(self, event: AstrMessageEvent):
        """打开内置指令面板（卡片消息）"""
        self._notify_umo = event.unified_msg_origin
        self._ensure_update_loop()
        first = ""
        try:
            first = (event.message_str or "").strip().split()[0]
        except Exception:
            first = ""
        lower = first.lower()
        if self.config.get("locale_by_command", True) and first in (
            "內建指令",
            "指令面板",
            "介紹",
        ):
            locale = "zh-TW"
        elif self.config.get("locale_by_command", True) and lower in (
            "intro",
            "about",
            "commands",
            "panel",
        ):
            locale = "en-US"
        elif self.config.get("locale_by_command", True) and first in (
            "内置指令",
            "介绍",
        ):
            locale = "zh-CN"
        else:
            locale = await self._get_locale(event)
        self._locale_pref[event.unified_msg_origin] = locale
        if await self._try_send_raw_panel(event, locale):
            event.stop_event()
            return
        yield await self._build_markdown_result(locale)

    @filter.button_action("intro_card:refresh")
    async def refresh_panel(self, event: AstrMessageEvent):
        """刷新内置指令面板"""
        self._notify_umo = event.unified_msg_origin
        self._ensure_update_loop()
        locale = self._locale_pref.get(event.unified_msg_origin) or await self._get_locale(event)
        if await self._try_send_raw_panel(event, locale):
            event.stop_event()
            return
        yield await self._build_markdown_result(locale)

    @filter.button_action("intro_card:update_astrbot")
    async def button_update_astrbot(self, event: AstrMessageEvent):
        """按钮：更新 AstrBot"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        if not event.is_admin():
            yield event.plain_result(
                _reply_text(locale, "admin_only")
            ).use_t2i(False)
            return
        await event.send(
            MessageChain()
            .message(_reply_text(locale, "updating_check"))
            .use_markdown(False)
        )
        await self._perform_update(event.unified_msg_origin, None, locale)

    @filter.button_action("intro_card:toggle_auto_update")
    async def button_toggle_auto_update(self, event: AstrMessageEvent):
        """按钮：切换自动更新开关"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        if not event.is_admin():
            yield event.plain_result(
                _reply_text(locale, "admin_only")
            ).use_t2i(False)
            return
        new_value = not bool(self.config.get("auto_update", False))
        self.config["auto_update"] = new_value
        self._save_config()
        state = _reply_text(locale, "on" if new_value else "off")
        yield event.plain_result(
            _reply_text(locale, "auto_state_plain", state=state)
        ).use_t2i(False)

    @filter.button_action("intro_card:toggle_update_channel")
    async def button_toggle_update_channel(self, event: AstrMessageEvent):
        """按钮：切换更新版本分类"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        if not event.is_admin():
            yield event.plain_result(
                _reply_text(locale, "admin_only")
            ).use_t2i(False)
            return
        current = self.config.get("update_channel", "stable")
        new_value = "beta" if current != "beta" else "stable"
        self.config["update_channel"] = new_value
        self._save_config()
        t = _PANEL_I18N[_norm_locale(locale)]
        channel_label = t["beta"] if new_value == "beta" else t["stable"]
        yield event.plain_result(
            _reply_text(locale, "channel_switched", channel=channel_label)
        ).use_t2i(False)

    @filter.button_action("intro_card:toggle_scheduled_update")
    async def button_toggle_scheduled_update(self, event: AstrMessageEvent):
        """按钮：切换定时更新开关"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        if not event.is_admin():
            yield event.plain_result(
                _reply_text(locale, "admin_only")
            ).use_t2i(False)
            return
        new_value = not bool(self.config.get("scheduled_update", False))
        self.config["scheduled_update"] = new_value
        self._save_config()
        state = _reply_text(locale, "on" if new_value else "off")
        target = self.config.get("scheduled_update_time", "04:00")
        yield event.plain_result(
            _reply_text(locale, "scheduled_state", state=state, time=target)
        ).use_t2i(False)

    async def _fetch_latest_beta_tag(self) -> str | None:
        """获取最新的测试版标签版本号（含 beta/rc 等后缀）。"""
        now = time.monotonic()
        cached_at, cached = self._latest_cache.get("beta_tag", (0.0, None))
        if now - cached_at < 60:
            return cached
        latest: str | None = None
        try:
            tags = await self._fetch_release_tags()
            valid = [
                tag
                for tag in tags
                if tag and self._version_category(tag) == "测试版"
            ]
            if valid:
                latest = max(valid, key=self._version_sort_key).lstrip("v") or None
        except Exception as exc:
            logger.debug(f"[intro_card] 获取最新测试版失败: {exc}")
        self._latest_cache["beta_tag"] = (now, latest)
        return latest

    @staticmethod
    def _parse_channel(arg: str) -> str | None:
        value = arg.strip().lower()
        if value in ("stable", "正式版", "稳定版", "正式", "穩定版", "1"):
            return "stable"
        if value in ("beta", "test", "测试版", "測試版", "测试", "測試", "2"):
            return "beta"
        return None

    @staticmethod
    def _parse_switch(arg: str) -> bool | None:
        value = arg.strip().lower()
        if value in ("on", "开", "开启", "開", "開啟", "true"):
            return True
        if value in ("off", "关", "关闭", "關", "關閉", "false"):
            return False
        return None

    @staticmethod
    def _parse_time(arg: str) -> str | None:
        value = arg.strip()
        m = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", value)
        if not m:
            return None
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
        return None

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command(
        "更新astrbot", alias={"update_astrbot", "更新AstrBot"}
    )
    async def update_astrbot(
        self, event: AstrMessageEvent, arg: str | None = None
    ):
        """检查并更新 AstrBot 到最新版本"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        channel = self._parse_channel(arg or "")
        await event.send(
            MessageChain()
            .message(_reply_text(locale, "updating_check"))
            .use_markdown(False)
        )
        await self._perform_update(event.unified_msg_origin, channel, locale)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command(
        "指令语言开关", alias={"toggle_locale_by_command", "指令語言開關"}
    )
    async def toggle_locale_by_command(self, event: AstrMessageEvent):
        """切换是否根据指令语言显示界面"""
        locale = await self._reply_locale(event)
        new_value = not bool(self.config.get("locale_by_command", True))
        self.config["locale_by_command"] = new_value
        self._save_config()
        state = _reply_text(locale, "on" if new_value else "off")
        yield event.plain_result(
            _reply_text(locale, "locale_switch", state=state)
        ).use_t2i(False)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command(
        "正式版开关", alias={"toggle_stable_latest", "正式版開關"}
    )
    async def toggle_stable_latest(self, event: AstrMessageEvent):
        """切换面板是否显示最新正式版"""
        locale = await self._reply_locale(event)
        new_value = not bool(self.config.get("show_stable_latest", True))
        self.config["show_stable_latest"] = new_value
        self._save_config()
        self.show_stable_latest = new_value
        state = _reply_text(locale, "on" if new_value else "off")
        yield event.plain_result(
            _reply_text(locale, "stable_show", state=state)
        ).use_t2i(False)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command(
        "测试版开关", alias={"toggle_beta_latest", "測試版開關"}
    )
    async def toggle_beta_latest(self, event: AstrMessageEvent):
        """切换面板是否显示最新测试版"""
        locale = await self._reply_locale(event)
        new_value = not bool(self.config.get("show_beta_latest", True))
        self.config["show_beta_latest"] = new_value
        self._save_config()
        self.show_beta_latest = new_value
        state = _reply_text(locale, "on" if new_value else "off")
        yield event.plain_result(
            _reply_text(locale, "beta_show", state=state)
        ).use_t2i(False)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("更新分类", alias={"update_channel", "更新分類"})
    async def toggle_update_channel(
        self, event: AstrMessageEvent, arg: str | None = None
    ):
        """切换更新版本分类（正式版 / 测试版）"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        current = self.config.get("update_channel", "stable")
        parsed = self._parse_channel(arg or "") if arg else None
        new_value = parsed or ("beta" if current != "beta" else "stable")
        self.config["update_channel"] = new_value
        self._save_config()
        t = _PANEL_I18N[_norm_locale(locale)]
        channel_label = t["beta"] if new_value == "beta" else t["stable"]
        yield event.plain_result(
            _reply_text(locale, "channel_switched", channel=channel_label)
        ).use_t2i(False)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("自动更新", alias={"auto_update", "自動更新"})
    async def toggle_auto_update(
        self, event: AstrMessageEvent, arg: str | None = None
    ):
        """切换自动更新开关"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        text = (arg or "").strip()
        new_value = self._parse_switch(text) if text else None
        channel = self._parse_channel(text) if text else None
        if channel is not None:
            self.config["update_channel"] = channel
            new_value = True
        if new_value is None:
            new_value = not bool(self.config.get("auto_update", False))
        self.config["auto_update"] = new_value
        self._save_config()
        state = _reply_text(locale, "on" if new_value else "off")
        t = _PANEL_I18N[_norm_locale(locale)]
        channel_label = (
            t["beta"]
            if self.config.get("update_channel", "stable") == "beta"
            else t["stable"]
        )
        yield event.plain_result(
            _reply_text(
                locale, "auto_state", state=state, channel=channel_label
            )
        ).use_t2i(False)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("定时更新", alias={"scheduled_update", "定時更新"})
    async def toggle_scheduled_update(
        self, event: AstrMessageEvent, arg: str | None = None
    ):
        """切换定时更新开关或设置定时时间"""
        self._notify_umo = event.unified_msg_origin
        locale = await self._reply_locale(event)
        text = (arg or "").strip()
        new_value: bool | None = None
        if text:
            new_value = self._parse_switch(text)
            if new_value is None:
                parsed_time = self._parse_time(text)
                if parsed_time is None:
                    yield event.plain_result(
                        _reply_text(locale, "scheduled_usage")
                    ).use_t2i(False)
                    return
                self.config["scheduled_update_time"] = parsed_time
                new_value = True
        if new_value is None:
            new_value = not bool(self.config.get("scheduled_update", False))
        self.config["scheduled_update"] = new_value
        self._save_config()
        state = _reply_text(locale, "on" if new_value else "off")
        target = self.config.get("scheduled_update_time", "04:00")
        yield event.plain_result(
            _reply_text(locale, "scheduled_state", state=state, time=target)
        ).use_t2i(False)
