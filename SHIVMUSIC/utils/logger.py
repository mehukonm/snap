import html
import logging
import random
import time
from datetime import datetime

from pyrogram import Client, enums, filters
from pyrogram.enums import ButtonStyle, ParseMode
from pyrogram.types import ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup

from config import LOGGER_2_ID, LOGGER_ID
from SHIVMUSIC import app
from SHIVMUSIC.core.mongo import mongodb
from SHIVMUSIC.utils.database import (
    add_served_chat,
    delete_served_chat,
    is_on_off,
)

PREMIUM_EMOJIS = [
    "5422831825178206894",
    "5368324170673489600",
    "5206607081334906820",
    "5206380668048496464",
]

daily_statsdb = mongodb["daily_stats"]
LOGGER = logging.getLogger(__name__)

# 1-hour cache to prevent Telegram FloodWait & lag on repeated plays
_CACHE_TTL = 3600
_OWNER_CACHE = {}
_MEMBERS_CACHE = {}
_LINK_CACHE = {}
_CHAT_CACHE = {}


def _get_cached(store, key):
    item = store.get(key)
    if item and (time.monotonic() - item[0]) < _CACHE_TTL:
        return True, item[1]
    return False, None


def _set_cached(store, key, value):
    if len(store) > 2000:
        store.clear()
    store[key] = (time.monotonic(), value)
    return value


def _html(value):
    """Escape dynamic plain text before inserting it into Telegram HTML."""
    return html.escape(str(value or ""), quote=True)


async def _get_bot_me(client):
    me = getattr(client, "me", None)
    if me:
        return me
    return await client.get_me()


async def get_owner(client, chat_id):
    hit, cached = _get_cached(_OWNER_CACHE, chat_id)
    if hit:
        return cached
    try:
        async for member in client.get_chat_members(
            chat_id, filter=enums.ChatMembersFilter.ADMINISTRATORS
        ):
            if member.status == enums.ChatMemberStatus.OWNER and member.user:
                return _set_cached(_OWNER_CACHE, chat_id, member.user.mention)
    except Exception:
        pass
    return _set_cached(_OWNER_CACHE, chat_id, "Unknown")


async def _get_members_count(client, chat_id):
    hit, cached = _get_cached(_MEMBERS_CACHE, chat_id)
    if hit:
        return cached
    try:
        count = await client.get_chat_members_count(chat_id)
        return _set_cached(_MEMBERS_CACHE, chat_id, count)
    except Exception:
        return "Unknown"


async def _get_chat_link(client, chat_id, username=None):
    if username:
        return f"https://t.me/{username}"
    hit, cached = _get_cached(_LINK_CACHE, chat_id)
    if hit:
        return cached
    try:
        link = await client.export_chat_invite_link(chat_id)
        return _set_cached(_LINK_CACHE, chat_id, link)
    except Exception:
        return _set_cached(_LINK_CACHE, chat_id, None)


async def _get_chat_info(client, chat_id):
    hit, cached = _get_cached(_CHAT_CACHE, chat_id)
    if hit:
        return cached
    try:
        chat = await client.get_chat(chat_id)
        info = (chat.title or str(chat_id), getattr(chat, "username", None))
        return _set_cached(_CHAT_CACHE, chat_id, info)
    except Exception:
        return str(chat_id), None


# ====================================================
# PLAY LOGS
# ====================================================
async def play_logs(message, streamtype):
    if await is_on_off(2):
        try:
            query = (message.text or "").split(None, 1)[1]
        except Exception:
            query = "Link/File or Reply"

        members_count = await _get_members_count(app, message.chat.id)
        owner = await get_owner(app, message.chat.id)
        chat_link = await _get_chat_link(app, message.chat.id, message.chat.username)

        logger_text = f"""
<blockquote><b>{app.mention} ᴘʟᴀʏ ʟᴏɢ</b>

<b>• ʀᴇǫᴜᴇsᴛ ʙʏ : {message.from_user.mention}</b>
<b>• ǫᴜᴇʀʏ : {_html(query)}</b>
<b>• ᴄʜᴀᴛ : {_html(message.chat.title)} [<code>{message.chat.id}</code>]</b>
<b>• ᴏᴡɴᴇʀ : {owner}</b>
<b>• ᴍᴇᴍʙᴇʀs : {members_count}</b></blockquote>
"""
        buttons = []
        if chat_link:
            buttons.append(
                [
                    InlineKeyboardButton(
                        "ɢʀᴏᴜᴘ ʟɪɴᴋ",
                        url=chat_link,
                        style=ButtonStyle.PRIMARY,
                        icon_custom_emoji_id=random.choice(PREMIUM_EMOJIS),
                    )
                ]
            )
        buttons.append([InlineKeyboardButton("sᴜᴘᴘᴏʀᴛ", url="https://t.me/betabot_support")])

        reply_markup = InlineKeyboardMarkup(buttons)

        if message.chat.id != LOGGER_ID:
            try:
                await app.send_message(
                    chat_id=LOGGER_ID,
                    text=logger_text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=reply_markup,
                )
            except Exception:
                pass


# ====================================================
# AUTOPLAY LOGS (main logger group)
# ====================================================
async def autoplay_logs(client, chat_id, title):
    """Send autoplay log to the main LOGGER_ID group (main bot + clones)."""
    if not LOGGER_ID or int(chat_id) == int(LOGGER_ID):
        return
    try:
        if not await is_on_off(2):
            return
    except Exception:
        pass
    sender = client or app
    chat_title, chat_username = await _get_chat_info(sender, chat_id)
    chat_link = f"https://t.me/{chat_username}" if chat_username else None
    try:
        me = await _get_bot_me(sender)
        bot_label = f"@{me.username}" if me and me.username else app.mention
    except Exception:
        bot_label = app.mention
    is_clone = sender is not app
    text = (
        f"<blockquote><b>{'🤖 ᴄʟᴏɴᴇ ʙᴏᴛ ' if is_clone else ''}ᴀᴜᴛᴏᴘʟᴀʏ ʟᴏɢ : {bot_label}</b>\n\n"
        f"<b>• ʀᴇǫᴜᴇsᴛ ʙʏ :</b> ᴀᴜᴛᴏᴘʟᴀʏ 🎧\n"
        f"<b>• ǫᴜᴇʀʏ :</b> {_html(title)}\n"
        f"<b>• ᴄʜᴀᴛ :</b> {_html(chat_title)} [<code>{chat_id}</code>]</blockquote>"
    )
    buttons = []
    if chat_link:
        buttons.append([InlineKeyboardButton("ɢʀᴏᴜᴘ ʟɪɴᴋ", url=chat_link)])
    try:
        await app.send_message(
            chat_id=LOGGER_ID,
            text=text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
            reply_markup=InlineKeyboardMarkup(buttons) if buttons else None,
        )
    except Exception as e:
        LOGGER.warning(f"Autoplay main log failed: {e}")


# ====================================================
# CLONE BOT PLAY LOGS
# ====================================================
async def clone_bot_logs(client, message, bot_mention, clone_logger_id, streamtype):
    bot = await _get_bot_me(client)
    try:
        query = (message.text or "").split(None, 1)[1]
    except Exception:
        query = "Link/File or Reply"

    if clone_logger_id:
        owner_log_text = f"""
<b><a href="https://t.me/{bot.username}">{_html(bot.first_name)}</a> ᴘʟᴀʏ ʟᴏɢ</b>

<b>• ʀᴇǫᴜᴇsᴛ ʙʏ :</b> {message.from_user.mention}
<b>• ǫᴜᴇʀʏ :</b> {_html(query)}
<b>• ᴄʜᴀᴛ :</b> {_html(message.chat.title)} [<code>{message.chat.id}</code>]
"""
        owner_reply_markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("sᴜᴘᴘᴏʀᴛ", url="https://t.me/betabot_support")]]
        )

        if message.chat.id != int(clone_logger_id):
            try:
                await client.send_message(
                    chat_id=int(clone_logger_id),
                    text=owner_log_text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=owner_reply_markup,
                )
            except Exception as e:
                print(f"[ERROR] Sending to Clone Owner Log Failed: {e}")

    if LOGGER_ID:
        members_count = await _get_members_count(app, message.chat.id)
        owner = await get_owner(app, message.chat.id)
        chat_link = await _get_chat_link(client, message.chat.id, message.chat.username)

        admin_log_text = f"""
<blockquote><b>🤖 ᴄʟᴏɴᴇ ʙᴏᴛ ʟᴏɢ : @{bot.username}</b>

<b>• ʀᴇǫᴜᴇsᴛ ʙʏ : {message.from_user.mention}</b>
<b>• ǫᴜᴇʀʏ : {_html(query)}</b>
<b>• ᴄʜᴀᴛ : {_html(message.chat.title)} [<code>{message.chat.id}</code>]</b>
<b>• ᴏᴡɴᴇʀ : {owner}</b>
<b>• ᴍᴇᴍʙᴇʀs : {members_count}</b></blockquote>
"""
        buttons = []
        if chat_link:
            buttons.append(
                [
                    InlineKeyboardButton(
                        "ɢʀᴏᴜᴘ ʟɪɴᴋ",
                        url=chat_link,
                        style=ButtonStyle.PRIMARY,
                        icon_custom_emoji_id=random.choice(PREMIUM_EMOJIS),
                    )
                ]
            )
        buttons.append([InlineKeyboardButton("sᴜᴘᴘᴏʀᴛ", url="https://t.me/betabot_support")])

        reply_markup = InlineKeyboardMarkup(buttons)

        try:
            await app.send_message(
                chat_id=LOGGER_ID,
                text=admin_log_text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=reply_markup,
            )
        except Exception as e:
            print(f"[ERROR] Sending to Main Admin Log Failed: {e}")


# ====================================================
# AUTO GROUP ADD/REMOVE EVENT LOGGER
# ====================================================
def _member_status(member):
    """Return a stable lowercase status for Pyrogram/Kurigram versions."""
    status = getattr(member, "status", None)
    value = getattr(status, "value", status)
    return str(value or "").lower().split(".")[-1]


def _member_user_id(member):
    user = getattr(member, "user", None)
    return getattr(user, "id", None)


def _is_join_status(status):
    return status in {"member", "administrator", "owner"}


def _is_leave_status(status):
    return status in {"left", "kicked", "banned"}


async def _record_daily_activity(action: str, chat_id: int) -> None:
    """Record one unique chat action per day."""
    if action not in {"added", "removed"}:
        raise ValueError("Invalid daily activity action")

    today = datetime.now().strftime("%Y-%m-%d")
    field = f"{action}_chat_ids"

    try:
        old_stats = await daily_statsdb.find_one({"date": today}) or {}

        update = {
            "$setOnInsert": {
                "date": today,
            },
            "$addToSet": {
                field: int(chat_id),
            },
        }

        if action in old_stats and isinstance(old_stats.get(action), int):
            update["$set"] = {
                f"legacy_{action}": old_stats[action]
            }

        await daily_statsdb.update_one(
            {"date": today},
            update,
            upsert=True,
        )
    except Exception:
        LOGGER.warning(
            "Could not update daily group statistics",
            exc_info=True,
        )


@app.on_chat_member_updated(filters.group, group=1)
async def auto_group_logger(client: Client, message: ChatMemberUpdated):
    try:
        bot = await _get_bot_me(client)

        old_member = getattr(message, "old_chat_member", None)
        new_member = getattr(message, "new_chat_member", None)
        member = new_member if _member_user_id(new_member) == bot.id else old_member
        if _member_user_id(member) != bot.id:
            return

        old_status = _member_status(old_member)
        new_status = _member_status(new_member)
        was_added = _is_join_status(new_status) and not _is_join_status(old_status)
        was_removed = _is_leave_status(new_status) and not _is_leave_status(old_status)
        if not (was_added or was_removed):
            return

        chat = message.chat
        action_by = message.from_user

        if was_added:
            await _record_daily_activity("added", chat.id)
            try:
                await add_served_chat(chat.id)
            except Exception:
                LOGGER.warning("Could not save newly joined chat", exc_info=True)
        else:
            await _record_daily_activity("removed", chat.id)
            try:
                await delete_served_chat(chat.id)
            except Exception:
                LOGGER.warning("Could not remove departed chat", exc_info=True)

        target_logger = LOGGER_ID
        if not target_logger:
            return

        members_count = await _get_members_count(client, chat.id)
        owner = await get_owner(client, chat.id)
        action_by_mention = action_by.mention if action_by else "<b>Unknown User</b>"
        bot_details = app.mention
        chat_title = html.escape(chat.title or "Unknown", quote=True)

        log_image = "https://files.catbox.moe/10zwqs.jpg"

        chat_link = None
        if chat.username:
            chat_link = f"https://t.me/{chat.username}"
        elif new_status in {"administrator", "owner"}:
            chat_link = await _get_chat_link(client, chat.id)

        reply_markup = None
        if chat_link:
            buttons = [[InlineKeyboardButton("🔗 ɢʀᴏᴜᴘ ʟɪɴᴋ", url=chat_link)]]
            reply_markup = InlineKeyboardMarkup(buttons)

        if was_added:
            log_caption = f"""
#Added
<blockquote><b>✅ ʙᴏᴛ ᴀᴅᴅᴇᴅ ᴛᴏ ɢʀᴏᴜᴘ</b>

<b>• ʙᴏᴛ : {bot_details}</b>
<b>• ᴀᴅᴅᴇᴅ ʙʏ : {action_by_mention}</b>
<b>• ᴄʜᴀᴛ : {chat_title} [<code>{chat.id}</code>]</b>
<b>• ᴏᴡɴᴇʀ : {owner}</b>
<b>• ᴍᴇᴍʙᴇʀs : {members_count}</b></blockquote>
"""
            await client.send_photo(
                chat_id=target_logger,
                photo=log_image,
                caption=log_caption,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )

        elif was_removed:
            log_caption = f"""
#Removed
<blockquote><b>❌ ʙᴏᴛ ʀᴇᴍᴏᴠᴇᴅ ꜰʀᴏᴍ ɢʀᴏᴜᴘ</b>

<b>• ʙᴏᴛ : {bot_details}</b>
<b>• ʀᴇᴍᴏᴠᴇᴅ ʙʏ : {action_by_mention}</b>
<b>• ᴄʜᴀᴛ : {chat_title} [<code>{chat.id}</code>]</b>
<b>• ᴏᴡɴᴇʀ : {owner}</b>
<b>• ᴍᴇᴍʙᴇʀs : {members_count}</b></blockquote>
"""
            await client.send_photo(
                chat_id=target_logger,
                photo=log_image,
                caption=log_caption,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )

    except Exception:
        LOGGER.error("Auto Group Logger Failed", exc_info=True)


# ====================================================
# AUTOPLAY LOGS
# ====================================================
async def autoplay_log(client, chat_id, query, vibe="Unknown", is_clone=False, clone_logger_id=None):
    if not await is_on_off(2):
        return

    try:
        bot = await _get_bot_me(client)
        bot_mention = bot.mention
    except Exception:
        return

    chat_title, chat_username = await _get_chat_info(client, chat_id)
    members_count = await _get_members_count(app, chat_id)
    owner = await get_owner(app, chat_id)
    chat_link = await _get_chat_link(client, chat_id, chat_username)

    if is_clone and clone_logger_id:
        owner_autoplay_text = f"""
<b><a href="https://t.me/{bot.username}">{_html(bot.first_name)}</a> ᴀᴜᴛᴏᴘʟᴀʏ ʟᴏɢ</b>

<b>• ᴀᴄᴛɪᴏɴ : ᴀᴜᴛᴏᴘʟᴀʏ ᴛʀɪɢɢᴇʀᴇᴅ 🔄</b>
<b>• ᴛʀᴀᴄᴋ :</b> {_html(query)}
<b>• ᴠɪʙᴇ :</b> {_html(vibe)}
<b>• ᴄʜᴀᴛ :</b> {_html(chat_title)} [<code>{chat_id}</code>]
"""
        owner_reply_markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("sᴜᴘᴘᴏʀᴛ", url="https://t.me/betabot_support")]]
        )

        if chat_id != int(clone_logger_id):
            try:
                await client.send_message(
                    chat_id=int(clone_logger_id),
                    text=owner_autoplay_text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=owner_reply_markup,
                )
            except Exception as e:
                print(f"[ERROR] Sending to Clone Owner Autoplay Log Failed: {e}")

    if is_clone:
        header_text = f"🤖 <b>ᴄʟᴏɴᴇ ᴀᴜᴛᴏᴘʟᴀʏ ʟᴏɢ : @{bot.username}</b>"
    else:
        header_text = f"<b>{bot_mention} ᴀᴜᴛᴏᴘʟᴀʏ ʟᴏɢ</b>"

    logger_text = f"""
<blockquote>{header_text}

<b>• ᴀᴄᴛɪᴏɴ : ᴀᴜᴛᴏᴘʟᴀʏ ᴛʀɪɢɢᴇʀᴇᴅ 🔄</b>
<b>• ᴛʀᴀᴄᴋ : {_html(query)}</b>
<b>• ᴠɪʙᴇ : {_html(vibe)}</b>
<b>• ᴄʜᴀᴛ : {_html(chat_title)} [<code>{chat_id}</code>]</b>
<b>• ᴏᴡɴᴇʀ : {owner}</b>
<b>• ᴍᴇᴍʙᴇʀs : {members_count}</b></blockquote>
"""
    buttons = []
    if chat_link:
        buttons.append(
            [
                InlineKeyboardButton(
                    "ɢʀᴏᴜᴘ ʟɪɴᴋ",
                    url=chat_link,
                    style=ButtonStyle.SUCCESS,
                    icon_custom_emoji_id=random.choice(PREMIUM_EMOJIS),
                )
            ]
        )
    buttons.append([InlineKeyboardButton("sᴜᴘᴘᴏʀᴛ", url="https://t.me/betabot_support")])

    reply_markup = InlineKeyboardMarkup(buttons)

    if chat_id != LOGGER_ID:
        try:
            await app.send_message(
                chat_id=LOGGER_ID,
                text=logger_text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
                reply_markup=reply_markup,
            )
        except Exception as e:
            print(f"[ERROR] Sending Autoplay Log Failed: {e}")
