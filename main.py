"""内置指令面板插件。

提供一个内置指令 `/内置指令`：
- 以 QQ 官方机器人 Markdown 卡片消息展示内置指令面板；
- 使用 `<qqbot-cmd-input>` 让每个指令项可点击，点击后把 `/指令` 填入输入框；
- 底部保留可点击按钮行（刷新面板 / 官方文档 / GitHub）。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import quote

import astrbot.api.message_components as Comp
from astrbot.api import logger, star
from astrbot.api.event import AstrMessageEvent, MessageEventResult, filter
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

# 指令分类/权限等内部常量；面板文案与指令图标、短标签见 locales/<locale>.json。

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
_CATEGORY_ORDER: list[str] = ["常用", "对话", "会话变量", "管理", "其他"]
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
    "其他": "📎",
}

# 语言包：locales/<locale>.json，包含 panel / reply / builtin_descriptions / panel_items。
# 缺失的键会自动回退到 zh-CN，新增语言只需添加 JSON 文件并加入 _SUPPORTED_LOCALES。
_LOCALES_DIR = Path(__file__).resolve().parent / "locales"
_FALLBACK_LOCALE = "zh-CN"
_SUPPORTED_LOCALES: tuple[str, ...] = ("zh-CN", "en-US")


def _channel_label(locale: str, channel: str) -> str:
    """返回 stable / beta 在当前语言下的显示名称。"""
    t = _PANEL_I18N[_norm_locale(locale)]
    return t["beta"] if channel == "beta" else t["stable"]


def _read_locale_file(locale: str) -> dict:
    path = _LOCALES_DIR / f"{locale}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.warning(f"[intro_card] 缺少语言文件: {path}")
        return {}
    except Exception as exc:
        logger.warning(f"[intro_card] 读取语言文件失败 {path}: {exc}")
        return {}
    return data if isinstance(data, dict) else {}


def _deep_merge(base: dict, override: dict) -> dict:
    """递归合并字典：override 中缺失的键沿用 base 的值。"""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_locales() -> dict[str, dict]:
    base = _read_locale_file(_FALLBACK_LOCALE)
    locales: dict[str, dict] = {_FALLBACK_LOCALE: base}
    for locale in _SUPPORTED_LOCALES:
        if locale == _FALLBACK_LOCALE:
            continue
        locales[locale] = _deep_merge(base, _read_locale_file(locale))
    return locales


_LOCALES = _load_locales()
_PANEL_I18N: dict[str, dict] = {
    loc: data.get("panel", {}) for loc, data in _LOCALES.items()
}
_REPLY_I18N: dict[str, dict[str, str]] = {
    loc: data.get("reply", {}) for loc, data in _LOCALES.items()
}
_BUILTIN_DESCRIPTIONS_I18N: dict[str, dict[str, str]] = {
    loc: data.get("builtin_descriptions", {}) for loc, data in _LOCALES.items()
}
_BUILTIN_DESCRIPTIONS: dict[str, str] = _BUILTIN_DESCRIPTIONS_I18N[_FALLBACK_LOCALE]
_PANEL_ITEMS_I18N: dict[str, dict[str, list[str]]] = {
    loc: data.get("panel_items", {}) for loc, data in _LOCALES.items()
}


def _norm_locale(locale: str | None) -> str:
    value = str(locale or "").lower().replace("_", "-")
    if value.startswith("en"):
        return "en-US"
    return _FALLBACK_LOCALE


def _panel_item(handler_name: str, locale: str = "zh-CN") -> tuple[str, str] | None:
    """返回指令在面板中的 (图标, 短标签)。"""
    items = (
        _PANEL_ITEMS_I18N.get(_norm_locale(locale))
        or _PANEL_ITEMS_I18N[_FALLBACK_LOCALE]
    )
    value = items.get(handler_name)
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return str(value[0]), str(value[1])
    return None


def _reply_text(locale: str | None, key: str, **kwargs) -> str:
    loc = _norm_locale(locale)
    template = _REPLY_I18N[loc].get(key) or _REPLY_I18N[_FALLBACK_LOCALE].get(key, key)
    try:
        return template.format(**kwargs)
    except Exception:
        return template


class IntroCard(star.Star):
    """以可点击的卡片面板展示 AstrBot 内置指令。"""

    def __init__(self, context: star.Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        config = config or {}
        self.title = str(config.get("title") or "").strip()
        self.description = str(config.get("description") or "").strip()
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
        try:
            self.panel_width = max(0, int(config.get("panel_width", 520)))
        except (TypeError, ValueError):
            self.panel_width = 520
        self.config = config
        self._locale_pref: dict[str, str] = {}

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

    async def _collect_commands(self, locale: str = "zh-CN") -> list[dict]:
        """收集当前启用的内置指令。

        Returns:
            指令列表，每个元素包含 name/desc/icon/permission/category。
        """
        try:
            from astrbot.core.star import command_management

            commands = await command_management.list_commands()
        except Exception as exc:  # pragma: no cover - 防御性处理
            logger.debug(f"[intro_card] 读取指令列表失败，使用内置指令: {exc}")
            commands = []

        def build(handler_name: str, name: str, desc: str, permission: str) -> dict:
            panel_item = _panel_item(handler_name, locale)
            return {
                "name": name,
                "desc": desc,
                "icon": panel_item[0] if panel_item else "🔹",
                "permission": permission,
                "category": _COMMAND_CATEGORIES.get(handler_name, "其他"),
            }

        result: list[dict] = []
        seen: set[str] = set()
        for item in commands:
            if len(result) >= self.max_commands:
                break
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
            handler_name = item.get("handler_name") or ""
            result.append(
                build(
                    handler_name,
                    name,
                    self._get_command_description(handler_name, item, locale),
                    item.get("permission") or "everyone",
                )
            )

        if not result:
            for handler_name, name in _FALLBACK_COMMANDS[: self.max_commands]:
                result.append(
                    build(
                        handler_name,
                        name,
                        self._get_command_description(handler_name, {}, locale),
                        _FALLBACK_PERMISSIONS.get(handler_name, "everyone"),
                    )
                )
        return result

    @staticmethod
    def _get_command_description(
        handler_name: str, item: dict, locale: str = "zh-CN"
    ) -> str:
        """实时获取指令介绍：优先语言包，其次 AstrBot 内置 i18n，最后 zh-CN。"""
        locale = _norm_locale(locale)
        if handler_name:
            local = _BUILTIN_DESCRIPTIONS_I18N.get(locale, {})
            if handler_name in local:
                return local[handler_name]
            try:
                from astrbot.builtin_stars.builtin_commands.i18n import MESSAGES

                translated = MESSAGES.get(locale, {}).get(f"command.{handler_name}")
                if translated:
                    return str(translated)
            except Exception:
                pass
            if handler_name in _BUILTIN_DESCRIPTIONS:
                return _BUILTIN_DESCRIPTIONS[handler_name]
        raw_desc = (item.get("description") or "").strip().splitlines()
        return raw_desc[0].strip() if raw_desc else ""

    @staticmethod
    def _cmd_input(command: str) -> str:
        """生成 QQ 官方 Markdown 参数指令标签（点击后填入输入框）。"""
        value = quote(command, safe="")
        return f'<qqbot-cmd-input text="{value}" show="{value}" />'

    def _panel_texts(self, locale: str = "zh-CN") -> dict:
        """面板底部按钮文案，供卡片按钮与原始键盘共用。"""
        t = _PANEL_I18N[_norm_locale(locale)]
        return {
            "refresh": t["btn_refresh"],
            "docs": t["btn_docs"],
            "fallback": t.get("action_fallback")
            or _PANEL_I18N[_FALLBACK_LOCALE].get("action_fallback", ""),
        }

    def _build_action_rows(self, locale: str = "zh-CN") -> list[Comp.ActionRow]:
        """构建底部按钮行（刷新面板 / 官方文档 / GitHub）。"""
        b = self._panel_texts(locale)
        buttons = [
            Comp.Button(
                id="intro_card:refresh",
                label=b["refresh"],
                action=Comp.Button.CallbackAction(data={}),
                style=Comp.Button.Style.DEFAULT,
            )
        ]
        if self.docs_url:
            buttons.append(
                Comp.Button(
                    id="intro_card:docs",
                    label=b["docs"],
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
        return [
            Comp.ActionRow(
                buttons=buttons, action_timeout=300, fallback_text=b["fallback"]
            )
        ]

    def _save_config(self) -> None:
        save = getattr(self.config, "save_config", None)
        if callable(save):
            try:
                save()
            except Exception as exc:
                logger.warning(f"[intro_card] 保存插件配置失败: {exc}")

    def _flip(self, key: str, default: bool = False) -> bool:
        """翻转布尔配置项并保存，返回新值。"""
        new_value = not bool(self.config.get(key, default))
        self.config[key] = new_value
        self._save_config()
        return new_value

    @staticmethod
    def _version_category(version: str) -> str:
        """根据版本号后缀判断版本分类：stable / beta。"""
        lower = version.lower()
        if any(tag in lower for tag in ("alpha", "beta", "rc", "pre", "dev")):
            return "beta"
        return "stable"

    async def _build_markdown_result(self, locale: str = "zh-CN") -> MessageEventResult:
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
        defaults = _PANEL_I18N[_FALLBACK_LOCALE]
        title = self.title
        if title in ("", defaults["default_title"]):
            title = t["default_title"]
        description = self.description
        if description in ("", defaults["default_description"]):
            description = t["default_description"]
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
            return t[self._version_category(version)]

        lines.append(
            t["version_line"].format(
                label=t["current_version"],
                version=VERSION,
                category=cat_label(VERSION),
            )
        )
        if dashboard_version:
            lines.append(
                t["version_line"].format(
                    label="**WebUI**",
                    version=dashboard_version,
                    category=cat_label(dashboard_version),
                )
            )
        has_permission_mark = False
        if self.show_commands:
            commands = await self._collect_commands(locale)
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
                        item = self._cmd_input("/" + cmd["name"])
                        permission_mark = _PERMISSION_MARKS.get(
                            cmd.get("permission") or "everyone", ""
                        )
                        if permission_mark:
                            has_permission_mark = True
                        desc = cmd["desc"]
                        suffix = f" — {desc}" if desc else ""
                        lines.append(f"- {cmd['icon']} {item}{suffix}{permission_mark}")
        lines.append("")
        if has_permission_mark:
            lines.extend([t["perm_legend"], ""])
        lines.append(t["click_tip"])
        return "\n".join(lines)

    def _build_raw_keyboard(
        self,
        sender_id: str = "",
        locale: str = "zh-CN",
        restrict_sender: bool = False,
    ) -> dict:
        """构建 QQ 原始 keyboard：群聊/频道限制仅发送者可点。"""
        b = self._panel_texts(locale)

        def permission() -> dict:
            # 单聊对 specify_user_ids 支持不稳定，改用服务端权限校验兜底；
            # 群聊和频道保留仅发送者可点的限制。
            if restrict_sender and sender_id:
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

        def url_button(button_id: str, label: str, url: str) -> dict:
            return {
                "id": button_id,
                **render(label, 0),
                "action": {"type": 0, "permission": permission(), "data": url},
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
        row = [
            {
                "id": "intro_card:refresh",
                **render(b["refresh"], 0),
                "action": {
                    "type": 1,
                    "permission": permission(),
                    "data": refresh_data,
                },
            }
        ]
        if self.docs_url:
            row.append(url_button("intro_card:docs", b["docs"], self.docs_url))
        if self.github_url:
            row.append(url_button("intro_card:github", "GitHub", self.github_url))
        return {"content": {"rows": [{"buttons": row}]}}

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
        if botpy is None or event.get_platform_name() != "qq_official":
            return False
        bot = getattr(event, "bot", None)
        api = getattr(bot, "api", None)
        if api is None:
            return False
        raw = getattr(event.message_obj, "raw_message", None)
        text = await self._build_markdown_text(locale)
        sender_id = str(event.get_sender_id() or "")
        restrict_sender = False
        if isinstance(raw, (botpy.message.GroupMessage, botpy.message.Message)):
            restrict_sender = True
        elif Interaction is not None and isinstance(raw, Interaction):
            restrict_sender = raw.scene in ("group", "guild")
        keyboard = self._build_raw_keyboard(sender_id, locale, restrict_sender)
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
                        Route(
                            "POST",
                            "/v2/users/{openid}/messages",
                            openid=raw.user_openid,
                        ),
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
        alias={"intro", "about", "介绍", "指令面板", "commands", "panel"},
    )
    async def builtin_panel(self, event: AstrMessageEvent):
        """打开内置指令面板（卡片消息）"""
        first = ""
        try:
            first = (event.message_str or "").strip().split()[0]
        except Exception:
            first = ""
        lower = first.lower()
        if self.config.get("locale_by_command", True) and lower in (
            "intro",
            "about",
            "commands",
            "panel",
        ):
            locale = "en-US"
        elif self.config.get("locale_by_command", True) and first in (
            "内置指令",
            "介绍",
            "指令面板",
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
        locale = self._locale_pref.get(
            event.unified_msg_origin
        ) or await self._get_locale(event)
        if await self._try_send_raw_panel(event, locale):
            event.stop_event()
            return
        yield await self._build_markdown_result(locale)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("指令语言开关", alias={"toggle_locale_by_command"})
    async def toggle_locale_by_command(self, event: AstrMessageEvent):
        """切换是否根据指令语言显示界面"""
        locale = await self._reply_locale(event)
        state = _reply_text(
            locale, "on" if self._flip("locale_by_command", True) else "off"
        )
        yield event.plain_result(
            _reply_text(locale, "locale_switch", state=state)
        ).use_t2i(False)
