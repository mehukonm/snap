import random
from typing import Union

from pyrogram import Client, enums, filters, types
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardMarkup, Message

from MahiMusic import app
from MahiMusic.utils import first_page
from MahiMusic.utils.database import get_lang
from MahiMusic.utils.database.clonedb import (
    get_cloned_support_chat,
    get_owner_id_from_db,
)
from MahiMusic.utils.decorators.language import LanguageStart, languageCB
from MahiMusic.utils.inline.help import clone_back_markup, clone_help_panel, help_back_markup
from config import BANNED_USERS, HELP_IMG_URL, OWNER_ID as _MAIN_OWNER, SUPPORT_CHAT
from strings import get_string, helpers


def get_random_help_img():
    """Retained for callers that still want a clone help banner."""
    if HELP_IMG_URL:
        return random.choice(HELP_IMG_URL)
    return "MahiMusic/assets/poses/pose_help.jpg"


def _format_rich(title: str, body: str) -> str:
    return (
        f"<blockquote><b>✦ {title}</b></blockquote>\n"
        f"<blockquote expandable>{body}</blockquote>"
    )


async def _safe_cb_edit(client: Client, callback_query: types.CallbackQuery, text: str, markup):
    """Edit text messages and replace media messages with a text help menu."""
    msg = callback_query.message
    is_media = bool(
        getattr(msg, "photo", None)
        or getattr(msg, "video", None)
        or getattr(msg, "animation", None)
        or getattr(msg, "document", None)
    )
    try:
        if is_media:
            # Media captions can't be converted to normal text with edit_message_text.
            await client.send_message(
                chat_id=msg.chat.id,
                text=text,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
                disable_web_page_preview=True,
            )
            await msg.delete()
        else:
            await callback_query.edit_message_text(
                text=text,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
                disable_web_page_preview=True,
            )
    except MessageNotModified:
        pass
    except Exception as exc:
        print(f"[HELP] Could not update help menu ({type(exc).__name__}): {exc}")


@Client.on_message(filters.command(["help"]) & filters.private & ~BANNED_USERS)
@Client.on_callback_query(filters.regex(r"^settings_back_helper$") & ~BANNED_USERS)
async def helper_private(client: app, update: Union[types.Message, types.CallbackQuery]):
    bot = client.me or await client.get_me()
    owner_id = await get_owner_id_from_db(bot.id)
    support_chat = await get_cloned_support_chat(bot.id)

    from MahiMusic.utils.roohi import help_markup, tg_link

    support_link = tg_link(support_chat, fallback=SUPPORT_CHAT)
    is_callback = isinstance(update, types.CallbackQuery)
    user_id = update.from_user.id
    is_owner = user_id in (owner_id, _MAIN_OWNER)
    chat_id = update.message.chat.id if is_callback else update.chat.id
    language = await get_lang(chat_id)
    _ = get_string(language)
    keyboard = help_markup(is_clone=True, show_clone_settings=is_owner,
                           back_cb="settingsback_home")
    text = _format_rich("ʜᴇʟᴘ & ᴄᴏᴍᴍᴀɴᴅs", _["help_1"].format(support_link))

    if is_callback:
        try:
            await update.answer()
        except Exception:
            pass
        await _safe_cb_edit(client, update, text, keyboard)
        return

    try:
        await update.delete()
    except Exception:
        pass
    await client.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        parse_mode=enums.ParseMode.HTML,
        disable_web_page_preview=True,
    )


@Client.on_message(filters.command(["help"]) & filters.group & ~BANNED_USERS)
@LanguageStart
async def help_com_group(client, message: Message, _):
    from MahiMusic.utils.roohi import btn as _mbtn

    me = client.me or await client.get_me()
    keyboard = InlineKeyboardMarkup(
        [[_mbtn("Help & Commands", url=f"https://t.me/{me.username}?start=help")]]
    )
    await message.reply_text(
        f"<blockquote>{_['help_2']}</blockquote>",
        reply_markup=keyboard,
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_callback_query(filters.regex(r"^help_callback(?:\s|$)") & ~BANNED_USERS)
@languageCB
async def helper_cb(client, query: types.CallbackQuery, _):
    try:
        await query.answer()
    except Exception:
        pass

    parts = (query.data or "").strip().split(None, 1)
    if len(parts) != 2:
        return
    cb = parts[1]
    keyboard = help_back_markup(_)
    clone_back_kb = clone_back_markup(_)

    help_pages = {
        "hb1": ("ᴀᴅᴍɪɴ ᴄᴏᴍᴍᴀɴᴅs", helpers.HELP_1),
        "hb2": ("ᴀᴜᴛʜ ᴜsᴇʀs", helpers.HELP_2),
        "hb3": ("ʙʀᴏᴀᴅᴄᴀsᴛ", helpers.HELP_3),
        "hb4": ("ʙʟᴀᴄᴋʟɪsᴛ ᴄʜᴀᴛ", helpers.HELP_4),
        "hb5": ("ʙʟᴏᴄᴋ ᴜsᴇʀs", helpers.HELP_5),
        "hb6": ("ᴄʜᴀɴɴᴇʟ ᴘʟᴀʏ", helpers.HELP_6),
        "hb7": ("ɢʟᴏʙᴀʟ ʙᴀɴ", helpers.HELP_7),
        "hb8": ("ʟᴏᴏᴘ sᴛʀᴇᴀᴍ", helpers.HELP_8),
        "hb9": ("ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ", helpers.HELP_9),
        "hb10": ("ᴘɪɴɢ & sᴛᴀᴛs", helpers.HELP_10),
        "hb11": ("ᴘʟᴀʏ ᴄᴏᴍᴍᴀɴᴅs", helpers.HELP_11),
        "hb12": ("sʜᴜғғʟᴇ ǫᴜᴇᴜᴇ", helpers.HELP_12),
        "hb13": ("sᴇᴇᴋ sᴛʀᴇᴀᴍ", helpers.HELP_13),
        "hb14": ("sᴏɴɢ ᴅᴏᴡɴʟᴏᴀᴅ", helpers.HELP_14),
        "hb15": ("sᴘᴇᴇᴅ ᴄᴏɴᴛʀᴏʟ", helpers.HELP_15),
    }
    clone_pages = {
        "clone_manage": ("ᴄʟᴏɴᴇ ᴍᴀɴᴀɢᴇ", helpers.CLONE_MANAGE),
        "clone_start": ("ᴄʟᴏɴᴇ sᴛᴀʀᴛ", helpers.CLONE_START),
        "clone_ping": ("ᴄʟᴏɴᴇ ᴘɪɴɢ", helpers.CLONE_PING),
        "clone_buttons": ("ᴄʟᴏɴᴇ ʙᴜᴛᴛᴏɴs", helpers.CLONE_BUTTONS),
        "clone_play": ("ᴄʟᴏɴᴇ ᴘʟᴀʏ ᴍᴏᴅᴇ", helpers.CLONE_PLAY_MODE),
        "clone_logger": ("ᴄʟᴏɴᴇ ʟᴏɢɢᴇʀ", helpers.CLONE_LOGGER),
    }

    if cb in help_pages:
        title, body = help_pages[cb]
        await _safe_cb_edit(client, query, _format_rich(title, body), keyboard)
    elif cb == "chelp":
        await _safe_cb_edit(
            client,
            query,
            _format_rich("ᴄʟᴏɴᴇ ᴏᴡɴᴇʀ ᴍᴇɴᴜ", helpers.CLONE_HELP_MENU),
            clone_help_panel(_),
        )
    elif cb in clone_pages:
        title, body = clone_pages[cb]
        await _safe_cb_edit(client, query, _format_rich(title, body), clone_back_kb)
