"""Helpers for FTMGram Rich Messages and in-message <tg-button> rows."""

from collections import OrderedDict
import html
import os
import re
from typing import Iterable, Optional, Sequence, Tuple, Union

from ftmgram import Client, enums, raw, utils
from ftmgram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
)


_STYLE_MAP = {
    enums.ButtonStyle.PRIMARY: "primary",
    enums.ButtonStyle.SUCCESS: "success",
    enums.ButtonStyle.DANGER: "danger",
    enums.ButtonStyle.DEFAULT: "secondary",
}


def _style_name(style) -> str:
    if style in _STYLE_MAP:
        return _STYLE_MAP[style]
    if isinstance(style, str):
        val = style.strip().lower()
        if val in {"primary", "secondary", "success", "danger"}:
            return val
        if val == "default":
            return "secondary"
    return "primary"


def _button_to_tg_html(btn: InlineKeyboardButton) -> Optional[str]:
    """Convert a single InlineKeyboardButton to a <tg-button> tag, or None if unsupported."""
    if (
        getattr(btn, "switch_inline_query", None) is not None
        or getattr(btn, "switch_inline_query_current_chat", None) is not None
        or getattr(btn, "login_url", None) is not None
    ):
        return None

    label = html.escape(str(btn.text or ""), quote=False)
    style = html.escape(_style_name(getattr(btn, "style", None)), quote=True)

    web_app = getattr(btn, "web_app", None)
    if web_app is not None:
        url = html.escape(str(getattr(web_app, "url", web_app)), quote=True)
        return f'<tg-button type="web_app" style="{style}" url="{url}">{label}</tg-button>'

    if getattr(btn, "url", None):
        url = html.escape(str(btn.url), quote=True)
        return f'<tg-button type="url" style="{style}" url="{url}">{label}</tg-button>'

    if getattr(btn, "user_id", None):
        url = html.escape(f"tg://user?id={btn.user_id}", quote=True)
        return f'<tg-button type="url" style="{style}" url="{url}">{label}</tg-button>'

    copy_text = getattr(btn, "copy_text", None)
    if copy_text is not None:
        val = html.escape(str(getattr(copy_text, "text", copy_text)), quote=True)
        return f'<tg-button type="copy_text" style="{style}" copy_text="{val}">{label}</tg-button>'

    cb = getattr(btn, "callback_data", None)
    if isinstance(cb, bytes):
        cb = cb.decode("utf-8", errors="ignore")
    data = html.escape(str(cb or ""), quote=True)
    return f'<tg-button type="callback_data" style="{style}" data="{data}">{label}</tg-button>'


def ikb_to_tg_buttons_html(
    buttons: Optional[Union[InlineKeyboardMarkup, Sequence[Sequence[InlineKeyboardButton]]]]
) -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    """Convert InlineKeyboardMarkup or button rows into <tg-button-row> HTML.

    Returns ``(tg_html, fallback_reply_markup)``. Rows containing button types
    not supported by <tg-button> (e.g. switch_inline_query) are kept in
    ``fallback_reply_markup``.
    """
    if not buttons:
        return "", None

    rows = buttons.inline_keyboard if isinstance(buttons, InlineKeyboardMarkup) else buttons
    if not rows:
        return "", None

    tg_rows = []
    fallback_rows = []

    for row in rows:
        if not row:
            continue
        row_tags = []
        row_unsupported = False
        for btn in row:
            tag = _button_to_tg_html(btn)
            if tag is None:
                row_unsupported = True
                break
            row_tags.append(tag)
        if row_unsupported:
            fallback_rows.append(list(row))
        elif row_tags:
            tg_rows.append(f'<tg-button-row align="justify">{"".join(row_tags)}</tg-button-row>')

    tg_html = "\n".join(tg_rows)
    fallback_markup = InlineKeyboardMarkup(fallback_rows) if fallback_rows else None
    return tg_html, fallback_markup


_UNQUOTED_HREF_RE = re.compile(r'<a\s+href=([^"\'\s>]+)', re.IGNORECASE)
_MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_MD_CODE_RE = re.compile(r"`([^`\n]+)`")


def _normalize_rich_html(text: str) -> str:
    """Ensure <a href=...> attributes are quoted, markdown bold/code is HTML, and newlines use <br/>."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = _UNQUOTED_HREF_RE.sub(r'<a href="\1"', s)
    s = _MD_BOLD_RE.sub(r"<b>\1</b>", s)
    s = _MD_CODE_RE.sub(r"<code>\1</code>", s)
    s = s.replace("\r\n", "\n").replace("\n", "<br/>")
    return s


_RICH_CACHE: "OrderedDict[Tuple[int, int], dict]" = OrderedDict()
_RICH_CACHE_MAX = 1000


def _cache_rich_msg(chat_id, msg_id, body: str, media_tag: str = "", files=None):
    if not msg_id:
        return
    try:
        key = (int(chat_id), int(msg_id))
    except Exception:
        key = (chat_id, msg_id)
    _RICH_CACHE[key] = {
        "body": body,
        "media_tag": media_tag,
        "files": list(files) if files else [],
    }
    _RICH_CACHE.move_to_end(key)
    while len(_RICH_CACHE) > _RICH_CACHE_MAX:
        _RICH_CACHE.popitem(last=False)


def _get_cached_rich_msg(chat_id, msg_id):
    try:
        key = (int(chat_id), int(msg_id))
    except Exception:
        key = (chat_id, msg_id)
    return _RICH_CACHE.get(key)


def build_rich_message(
    text: str,
    buttons: Optional[Union[InlineKeyboardMarkup, Sequence[Sequence[InlineKeyboardButton]]]] = None,
) -> Tuple[InputRichMessage, Optional[InlineKeyboardMarkup]]:
    """Build an InputRichMessage combining HTML text and <tg-button> rows."""
    tg_html, fallback_markup = ikb_to_tg_buttons_html(buttons)
    body = _normalize_rich_html(text)
    if tg_html:
        full_html = f"{body}\n{tg_html}" if body else tg_html
    else:
        full_html = body
    return InputRichMessage(html=full_html), fallback_markup


def _clean_rich_kwargs(kwargs: dict) -> dict:
    cleaned = dict(kwargs)
    for key in ("disable_web_page_preview", "link_preview_options", "parse_mode", "quote"):
        cleaned.pop(key, None)
    return cleaned


def _has_media(msg: Optional[Message]) -> bool:
    if msg is None:
        return False
    return any(
        getattr(msg, attr, None) is not None
        for attr in ("photo", "video", "animation", "document", "audio", "voice", "sticker")
    )


async def send_rich(
    target: Union[Client, Message],
    text: str,
    buttons: Optional[Union[InlineKeyboardMarkup, Sequence[Sequence[InlineKeyboardButton]]]] = None,
    chat_id: Optional[Union[int, str]] = None,
    reply_to_message_id: Optional[int] = None,
    **kwargs,
):
    """Send a RichMessage with <tg-button> rows via a Client or reply to a Message."""
    rich_msg, fallback_markup = build_rich_message(text, buttons)
    quote = kwargs.pop("quote", True)
    clean_kw = _clean_rich_kwargs(kwargs)

    if isinstance(target, Message):
        client = target._client
        dest_chat_id = chat_id if chat_id is not None else target.chat.id
        if reply_to_message_id is None and quote:
            reply_to_message_id = target.id
    else:
        client = target
        dest_chat_id = chat_id

    if reply_to_message_id is not None:
        clean_kw["reply_to_message_id"] = reply_to_message_id

    try:
        return await client.send_rich_message(
            chat_id=dest_chat_id,
            rich_message=rich_msg,
            reply_markup=fallback_markup,
            **clean_kw,
        )
    except Exception:
        markup = (
            buttons
            if isinstance(buttons, InlineKeyboardMarkup)
            else (InlineKeyboardMarkup(buttons) if buttons else None)
        )
        fallback_kw = _clean_rich_kwargs(kwargs)
        if reply_to_message_id is not None:
            fallback_kw["reply_to_message_id"] = reply_to_message_id
        return await client.send_message(
            chat_id=dest_chat_id,
            text=text,
            reply_markup=markup,
            disable_web_page_preview=True,
            **fallback_kw,
        )


async def edit_rich(
    target: Union[CallbackQuery, Message],
    text: str,
    buttons: Optional[Union[InlineKeyboardMarkup, Sequence[Sequence[InlineKeyboardButton]]]] = None,
    **kwargs,
):
    """Edit a text message into a RichMessage with <tg-button> rows (or caption if media)."""
    markup = (
        buttons
        if isinstance(buttons, InlineKeyboardMarkup)
        else (InlineKeyboardMarkup(buttons) if buttons else None)
    )

    if isinstance(target, CallbackQuery):
        if target.inline_message_id:
            rich_msg, fallback_markup = build_rich_message(text, buttons)
            return await target._client.edit_inline_text(
                inline_message_id=target.inline_message_id,
                rich_message=rich_msg,
                reply_markup=fallback_markup,
            )
        msg = target.message
        if _has_media(msg):
            return await target.edit_message_caption(caption=text, reply_markup=markup)
        client = target._client
    else:
        msg = target
        if _has_media(msg):
            return await msg.edit_caption(caption=text, reply_markup=markup)
        client = msg._client

    rich_msg, fallback_markup = build_rich_message(text, buttons)
    clean_kw = _clean_rich_kwargs(kwargs)
    try:
        return await client.edit_message_text(
            chat_id=msg.chat.id,
            message_id=msg.id,
            rich_message=rich_msg,
            reply_markup=fallback_markup,
            **clean_kw,
        )
    except Exception:
        return await client.edit_message_text(
            chat_id=msg.chat.id,
            message_id=msg.id,
            text=text,
            reply_markup=markup,
            disable_web_page_preview=True,
        )


_SEND_RICH_ALLOWED_KWARGS = {
    "disable_notification",
    "message_thread_id",
    "direct_messages_topic_id",
    "effect_id",
    "reply_to_message_id",
    "reply_to_chat_id",
    "reply_to_story_id",
    "quote_text",
    "quote_entities",
    "quote_offset",
    "reply_parameters",
    "protect_content",
    "business_connection_id",
    "allow_paid_broadcast",
    "suggested_post_parameters",
}

_hooks_installed = False


def install_rich_message_hooks():
    """Convert text send/edit calls with InlineKeyboardMarkup into Rich Messages with <tg-button>."""
    global _hooks_installed
    if _hooks_installed:
        return
    _hooks_installed = True

    orig_send_message = Client.send_message
    orig_edit_message_text = Client.edit_message_text
    orig_edit_inline_text = Client.edit_inline_text

    async def _rich_send_message(self, chat_id, text, *args, **kwargs):
        reply_markup = kwargs.get("reply_markup")
        parse_mode = kwargs.get("parse_mode")
        if (
            isinstance(reply_markup, InlineKeyboardMarkup)
            and isinstance(text, str)
            and text.strip()
            and parse_mode != enums.ParseMode.MARKDOWN
            and not kwargs.get("entities")
        ):
            rich_msg, fallback_markup = build_rich_message(text, reply_markup)
            rich_kw = {k: v for k, v in kwargs.items() if k in _SEND_RICH_ALLOWED_KWARGS}
            if "effect_id" not in rich_kw and kwargs.get("message_effect_id") is not None:
                rich_kw["effect_id"] = kwargs["message_effect_id"]
            try:
                msg = await self.send_rich_message(
                    chat_id=chat_id,
                    rich_message=rich_msg,
                    reply_markup=fallback_markup,
                    **rich_kw,
                )
                if msg is not None:
                    _cache_rich_msg(chat_id, getattr(msg, "id", None), _normalize_rich_html(text))
                return msg
            except Exception:
                pass
        return await orig_send_message(self, chat_id, text, *args, **kwargs)

    async def _rich_edit_message_text(self, chat_id, message_id, text=None, *args, **kwargs):
        reply_markup = kwargs.get("reply_markup")
        parse_mode = kwargs.get("parse_mode")
        if (
            kwargs.get("rich_message") is None
            and isinstance(reply_markup, InlineKeyboardMarkup)
            and isinstance(text, str)
            and text.strip()
            and parse_mode != enums.ParseMode.MARKDOWN
            and not kwargs.get("entities")
        ):
            rich_msg, fallback_markup = build_rich_message(text, reply_markup)
            rich_kw = dict(kwargs)
            rich_kw["rich_message"] = rich_msg
            rich_kw["reply_markup"] = fallback_markup
            rich_kw.pop("parse_mode", None)
            rich_kw.pop("entities", None)
            try:
                res = await orig_edit_message_text(
                    self, chat_id=chat_id, message_id=message_id, text=None, **rich_kw
                )
                _cache_rich_msg(chat_id, message_id, _normalize_rich_html(text))
                return res
            except Exception:
                pass
        return await orig_edit_message_text(self, chat_id, message_id, text, *args, **kwargs)

    async def _rich_edit_inline_text(self, inline_message_id, text=None, *args, **kwargs):
        reply_markup = kwargs.get("reply_markup")
        parse_mode = kwargs.get("parse_mode")
        if (
            kwargs.get("rich_message") is None
            and isinstance(reply_markup, InlineKeyboardMarkup)
            and isinstance(text, str)
            and text.strip()
            and parse_mode != enums.ParseMode.MARKDOWN
            and not kwargs.get("entities")
        ):
            rich_msg, fallback_markup = build_rich_message(text, reply_markup)
            rich_kw = dict(kwargs)
            rich_kw["rich_message"] = rich_msg
            rich_kw["reply_markup"] = fallback_markup
            rich_kw.pop("parse_mode", None)
            rich_kw.pop("entities", None)
            try:
                return await orig_edit_inline_text(
                    self, inline_message_id=inline_message_id, text=None, **rich_kw
                )
            except Exception:
                pass
        return await orig_edit_inline_text(self, inline_message_id, text, *args, **kwargs)

    Client.send_message = _rich_send_message
    Client.edit_message_text = _rich_edit_message_text
    Client.edit_inline_text = _rich_edit_inline_text

    orig_send_photo = Client.send_photo
    orig_send_video = Client.send_video
    orig_edit_message_media = Client.edit_message_media

    async def _resolve_photo_file(photo):
        """Return a local path or BytesIO stream for UploadMedia, or None."""
        if isinstance(photo, str) and os.path.isfile(photo):
            return photo
        if hasattr(photo, "read"):
            return photo
        if isinstance(photo, str) and photo.startswith(("http://", "https://")):
            import io
            import aiohttp

            async with aiohttp.ClientSession() as session:
                async with session.get(photo, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status == 200:
                        data = await resp.read()
                        buf = io.BytesIO(data)
                        buf.name = "image.jpg"
                        return buf
        return None

    async def _send_rich_media_impl(
        self,
        chat_id,
        html_body: str,
        media_tag: str,
        rich_file,
        reply_markup,
        kwargs,
    ):
        tg_html, fallback_markup = ikb_to_tg_buttons_html(reply_markup)
        clean_body = _normalize_rich_html(html_body)
        parts = [p for p in (media_tag, clean_body, tg_html) if p]
        full_html = "\n".join(parts)

        reply_to_message_id = kwargs.get("reply_to_message_id")
        reply_parameters = kwargs.get("reply_parameters")
        if reply_to_message_id is not None and reply_parameters is None:
            reply_parameters = ReplyParameters_or_none(reply_to_message_id, kwargs)

        reply_to = await utils.get_reply_to(
            self,
            reply_parameters,
            kwargs.get("message_thread_id"),
            kwargs.get("direct_messages_topic_id"),
        )
        r = await self.invoke(
            raw.functions.messages.SendMessage(
                peer=await self.resolve_peer(chat_id),
                silent=kwargs.get("disable_notification") or None,
                reply_to=reply_to,
                random_id=self.rnd_id(),
                reply_markup=await fallback_markup.write(self) if fallback_markup else None,
                message="",
                noforwards=kwargs.get("protect_content"),
                rich_message=raw.types.InputRichMessageHTML(
                    html=full_html,
                    files=[rich_file],
                ),
                effect=kwargs.get("effect_id") or kwargs.get("message_effect_id"),
            ),
            business_connection_id=kwargs.get("business_connection_id"),
        )
        msg = next(iter(await utils.parse_messages(client=self, messages=r)), None)
        if msg is not None:
            _cache_rich_msg(chat_id, getattr(msg, "id", None), clean_body, media_tag, [rich_file])
        return msg

    def ReplyParameters_or_none(reply_to_message_id, kwargs):
        from ftmgram.types import ReplyParameters

        return ReplyParameters(
            message_id=reply_to_message_id,
            chat_id=kwargs.get("reply_to_chat_id"),
            story_id=kwargs.get("reply_to_story_id"),
        )

    async def _rich_send_photo(self, chat_id, photo, *args, **kwargs):
        reply_markup = kwargs.get("reply_markup")
        caption = kwargs.get("caption", args[0] if args else "") or ""
        parse_mode = kwargs.get("parse_mode")
        if (
            isinstance(reply_markup, InlineKeyboardMarkup)
            and parse_mode != enums.ParseMode.MARKDOWN
            and not kwargs.get("caption_entities")
            and not kwargs.get("has_spoiler")
        ):
            try:
                src = await _resolve_photo_file(photo)
                if src is not None:
                    peer = await self.resolve_peer(chat_id)
                    uploaded = await self.invoke(
                        raw.functions.messages.UploadMedia(
                            peer=peer,
                            media=raw.types.InputMediaUploadedPhoto(
                                file=await self.save_file(src)
                            ),
                        )
                    )
                    input_photo = raw.types.InputPhoto(
                        id=uploaded.photo.id,
                        access_hash=uploaded.photo.access_hash,
                        file_reference=uploaded.photo.file_reference,
                    )
                    msg = await _send_rich_media_impl(
                        self,
                        chat_id,
                        str(caption),
                        '<img src="tg://photo?id=img1"/>',
                        raw.types.InputRichFilePhoto(id="img1", photo=input_photo),
                        reply_markup,
                        kwargs,
                    )
                    if msg is not None:
                        return msg
            except Exception:
                pass
        return await orig_send_photo(self, chat_id, photo, *args, **kwargs)

    async def _rich_send_video(self, chat_id, video, *args, **kwargs):
        reply_markup = kwargs.get("reply_markup")
        caption = kwargs.get("caption", args[0] if args else "") or ""
        parse_mode = kwargs.get("parse_mode")
        is_local = isinstance(video, str) and os.path.isfile(video)
        if (
            isinstance(reply_markup, InlineKeyboardMarkup)
            and is_local
            and parse_mode != enums.ParseMode.MARKDOWN
            and not kwargs.get("caption_entities")
            and not kwargs.get("has_spoiler")
        ):
            try:
                peer = await self.resolve_peer(chat_id)
                uploaded = await self.invoke(
                    raw.functions.messages.UploadMedia(
                        peer=peer,
                        media=raw.types.InputMediaUploadedDocument(
                            file=await self.save_file(video),
                            mime_type="video/mp4",
                            attributes=[
                                raw.types.DocumentAttributeVideo(
                                    duration=int(kwargs.get("duration") or 0),
                                    w=int(kwargs.get("width") or 640),
                                    h=int(kwargs.get("height") or 360),
                                    supports_streaming=True,
                                ),
                                raw.types.DocumentAttributeFilename(
                                    file_name=os.path.basename(video)
                                ),
                            ],
                        ),
                    )
                )
                input_doc = raw.types.InputDocument(
                    id=uploaded.document.id,
                    access_hash=uploaded.document.access_hash,
                    file_reference=uploaded.document.file_reference,
                )
                msg = await _send_rich_media_impl(
                    self,
                    chat_id,
                    str(caption),
                    '<video src="tg://video?id=vid1"/>',
                    raw.types.InputRichFileDocument(id="vid1", document=input_doc),
                    reply_markup,
                    kwargs,
                )
                if msg is not None:
                    return msg
            except Exception:
                pass
        return await orig_send_video(self, chat_id, video, *args, **kwargs)

    async def _rich_edit_message_media(self, chat_id, message_id, media, *args, **kwargs):
        from ftmgram.types import InputMediaPhoto

        reply_markup = kwargs.get("reply_markup")
        if isinstance(media, InputMediaPhoto) and isinstance(reply_markup, InlineKeyboardMarkup):
            try:
                src = await _resolve_photo_file(media.media)
                if src is not None:
                    peer = await self.resolve_peer(chat_id)
                    uploaded = await self.invoke(
                        raw.functions.messages.UploadMedia(
                            peer=peer,
                            media=raw.types.InputMediaUploadedPhoto(
                                file=await self.save_file(src)
                            ),
                        )
                    )
                    input_photo = raw.types.InputPhoto(
                        id=uploaded.photo.id,
                        access_hash=uploaded.photo.access_hash,
                        file_reference=uploaded.photo.file_reference,
                    )
                    tg_html, fallback_markup = ikb_to_tg_buttons_html(reply_markup)
                    clean_body = _normalize_rich_html(media.caption or "")
                    parts = [p for p in ('<img src="tg://photo?id=img1"/>', clean_body, tg_html) if p]
                    rich_msg = InputRichMessage(html="\n".join(parts))
                    r = await self.invoke(
                        raw.functions.messages.EditMessage(
                            peer=peer,
                            id=message_id,
                            reply_markup=await fallback_markup.write(self) if fallback_markup else None,
                            message="",
                            rich_message=raw.types.InputRichMessageHTML(
                                html=rich_msg.html,
                                files=[raw.types.InputRichFilePhoto(id="img1", photo=input_photo)],
                            ),
                        ),
                        business_connection_id=kwargs.get("business_connection_id"),
                    )
                    for i in getattr(r, "updates", []):
                        if hasattr(i, "message"):
                            from ftmgram.types import Message as _Msg

                            _cache_rich_msg(
                                chat_id,
                                message_id,
                                clean_body,
                                '<img src="tg://photo?id=img1"/>',
                                [raw.types.InputRichFilePhoto(id="img1", photo=input_photo)],
                            )
                            return await _Msg._parse(
                                self,
                                i.message,
                                {u.id: u for u in r.users},
                                {c.id: c for c in r.chats},
                            )
            except Exception:
                pass
        return await orig_edit_message_media(self, chat_id, message_id, media, *args, **kwargs)

    orig_edit_reply_markup = Client.edit_message_reply_markup

    async def _rich_edit_reply_markup(self, chat_id, message_id, reply_markup=None, *args, **kwargs):
        cached = _get_cached_rich_msg(chat_id, message_id)
        if cached is not None and (reply_markup is None or isinstance(reply_markup, InlineKeyboardMarkup)):
            try:
                tg_html, fallback_markup = ikb_to_tg_buttons_html(reply_markup)
                parts = [p for p in (cached["media_tag"], cached["body"], tg_html) if p]
                full_html = "\n".join(parts)
                r = await self.invoke(
                    raw.functions.messages.EditMessage(
                        peer=await self.resolve_peer(chat_id),
                        id=message_id,
                        reply_markup=await fallback_markup.write(self) if fallback_markup else None,
                        message="",
                        rich_message=raw.types.InputRichMessageHTML(
                            html=full_html,
                            files=cached["files"] or None,
                        ),
                    ),
                    business_connection_id=kwargs.get("business_connection_id"),
                )
                for i in getattr(r, "updates", []):
                    if hasattr(i, "message"):
                        from ftmgram.types import Message as _Msg

                        return await _Msg._parse(
                            self,
                            i.message,
                            {u.id: u for u in r.users},
                            {c.id: c for c in r.chats},
                        )
                return True
            except Exception:
                pass
        return await orig_edit_reply_markup(self, chat_id, message_id, reply_markup, *args, **kwargs)

    Client.send_photo = _rich_send_photo
    Client.send_video = _rich_send_video
    Client.edit_message_media = _rich_edit_message_media
    Client.edit_message_reply_markup = _rich_edit_reply_markup
