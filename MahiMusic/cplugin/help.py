import random
from typing import Union

from pyrogram import Client, enums, filters, types
from pyrogram.errors import MessageNotModified
from pyrogram.types import InlineKeyboardMarkup, Message

from MahiMusic import app
from MahiMusic.utils import first_page, help_pannel
from MahiMusic.utils.database import get_lang
from MahiMusic.utils.database.clonedb import (
    get_cloned_support_channel,
    get_cloned_support_chat,
    get_owner_id_from_db,
)
from MahiMusic.utils.decorators.language import LanguageStart, languageCB
from MahiMusic.utils.inline.help import (
    clone_back_markup,
    clone_help_panel,
    help_back_markup,
    private_help_panel,
)
from MahiMusic.utils.stuffs.helper import Helper
from config import BANNED_USERS, HELP_IMG_URL, OWNER_ID as _MAIN_OWNER, SUPPORT_CHAT
from strings import get_string, helpers


# ✅ Safe Random Image Helper
def get_random_help_img():
    if HELP_IMG_URL:
        if isinstance(HELP_IMG_URL, list):
            return random.choice(HELP_IMG_URL)
        return HELP_IMG_URL
    return "https://files.catbox.moe/10zwqs.jpg"


# ✅ Rich UI Formatter
def _format_rich(title: str, body: str) -> str:
    return (
        f"<blockquote><b>✦ {title}</b></blockquote>\n"
        f"<blockquote expandable>{body}</blockquote>"
    )


# ✅ Safe Edit Helper (handles both Photo Caption & Text Messages)
async def _safe_cb_edit(callback_query: types.CallbackQuery, text: str, markup):
    msg = callback_query.message
    is_media = bool(
        getattr(msg, "photo", None)
        or getattr(msg, "video", None)
        or getattr(msg, "animation", None)
    )
    try:
        if is_media:
            await callback_query.edit_message_caption(
                caption=text,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
            )
        else:
            await callback_query.edit_message_text(
                text=text,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
            )
    except MessageNotModified:
        pass
    except Exception as e:
        print(f"[HELP] HTML edit failed ({type(e).__name__}): {e}")
        try:
            if is_media:
                await callback_query.edit_message_caption(
                    caption=text, reply_markup=markup
                )
            else:
                await callback_query.edit_message_text(
                    text=text, reply_markup=markup
                )
        except Exception as e2:
            print(f"[HELP] Fallback edit failed: {e2}")


@Client.on_message(filters.command(["help"]) & filters.private & ~BANNED_USERS)
@Client.on_callback_query(filters.regex("settings_back_helper") & ~BANNED_USERS)
async def helper_private(
    client: app, update: Union[types.Message, types.CallbackQuery]
):
    bot = await client.get_me()
    C_BOT_OWNER_ID = await get_owner_id_from_db(bot.id)
    C_BOT_SUPPORT_CHAT = await get_cloned_support_chat(bot.id)

    from MahiMusic.utils.roohi import tg_link

    C_SUPPORT_CHAT = tg_link(C_BOT_SUPPORT_CHAT)
    is_callback = isinstance(update, types.CallbackQuery)
    user_id = update.from_user.id
    is_owner = user_id in (C_BOT_OWNER_ID, _MAIN_OWNER)

    if is_callback:
        try:
            await update.answer()
        except Exception:
            pass
        chat_id = update.message.chat.id
        language = await get_lang(chat_id)
        _ = get_string(language)
        keyboard = first_page(_, is_owner)
        caption = _format_rich("ʜᴇʟᴘ & ᴄᴏᴍᴍᴀɴᴅs", _["help_1"].format(C_SUPPORT_CHAT))
        await _safe_cb_edit(update, caption, keyboard)
    else:
        try:
            await update.delete()
        except Exception:
            pass
        language = await get_lang(update.chat.id)
        _ = get_string(language)
        keyboard = first_page(_, is_owner)
        caption = _format_rich("ʜᴇʟᴘ & ᴄᴏᴍᴍᴀɴᴅs", _["help_1"].format(C_SUPPORT_CHAT))

        await update.reply_photo(
            photo=get_random_help_img(),
            caption=caption,
            reply_markup=keyboard,
            parse_mode=enums.ParseMode.HTML,
        )


@Client.on_message(filters.command(["help"]) & filters.group & ~BANNED_USERS)
@LanguageStart
async def help_com_group(client, message: Message, _):
    from MahiMusic.utils.roohi import btn as _mbtn

    me = client.me or await client.get_me()
    keyboard = InlineKeyboardMarkup(
        [[_mbtn("Help & Commands", url=f"https://t.me/{me.username}?start=help")]]
    )
    text = f"<blockquote>{_['help_2']}</blockquote>"
    await message.reply_text(
        text, reply_markup=keyboard, parse_mode=enums.ParseMode.HTML
    )


@Client.on_callback_query(filters.regex("help_callback") & ~BANNED_USERS)
@languageCB
async def helper_cb(client, CallbackQuery: types.CallbackQuery, _):
    try:
        await CallbackQuery.answer()
    except Exception:
        pass

    callback_data = CallbackQuery.data.strip()
    parts = callback_data.split(None, 1)
    if len(parts) < 2:
        return
    cb = parts[1]

    keyboard = help_back_markup(_)
    clone_back_kb = clone_back_markup(_)

    # --- STANDARD HELP PAGES ---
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

    # --- CLONE OWNER MENU ---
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
        await _safe_cb_edit(CallbackQuery, _format_rich(title, body), keyboard)
    elif cb == "chelp":
        clone_kb = clone_help_panel(_)
        await _safe_cb_edit(
            CallbackQuery,
            _format_rich("ᴄʟᴏɴᴇ ᴏᴡɴᴇʀ ᴍᴇɴᴜ", helpers.CLONE_HELP_MENU),
            clone_kb,
        )
    elif cb in clone_pages:
        title, body = clone_pages[cb]
        await _safe_cb_edit(CallbackQuery, _format_rich(title, body), clone_back_kb)
