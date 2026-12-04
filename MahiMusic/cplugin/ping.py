import random
import re
import time
from datetime import datetime

import psutil
from pyrogram import Client, enums, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

# Config Imports
from config import BANNED_USERS, OWNER_ID, PING_IMG_URL, SUPPORT_CHAT
from MahiMusic import app
from MahiMusic.misc import _boot_
from MahiMusic.utils import get_readable_time

# Database Imports
from MahiMusic.utils.database import clonebotdb
from MahiMusic.utils.database.clonedb import (
    get_cloned_support_chat,
    get_owner_id_from_db,
)


# --- HELPER FUNCTIONS ---

def get_random_ping_img():
    if PING_IMG_URL:
        if isinstance(PING_IMG_URL, list):
            return random.choice(PING_IMG_URL)
        return PING_IMG_URL
    return "https://telegra.ph/file/2e3d368e77c449c287430.jpg"


async def get_ping_image(bot_id: int):
    d = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    return d.get("ping_image")


async def get_ping_video(bot_id: int):
    d = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    return d.get("ping_video")


async def add_ping_content(bot_id, key, value):
    d = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    current = d.get(key)

    if current:
        items = [x for x in current.split("|||") if x]
        if value in items:
            return False  # Duplicate check
        items.append(value)
        final_value = "|||".join(items)
    else:
        final_value = value

    await clonebotdb.update_one(
        {"bot_id": bot_id}, {"$set": {key: final_value}}, upsert=True
    )
    return True


def _build_support_markup(url: str):
    if not url or not str(url).startswith(("http://", "https://", "tg://")):
        return None
    try:
        from MahiMusic.utils.roohi import btn as _mbtn
        return InlineKeyboardMarkup([[_mbtn("Support", url=url)]])
    except Exception:
        return InlineKeyboardMarkup([[InlineKeyboardButton("Support", url=url)]])


# =====================================================================
# /ping COMMAND
# =====================================================================

async def _safe_edit(client: Client, msg: Message, text: str, markup):
    """Never fails silently: rich+button -> plain+button -> plain -> fresh message."""
    plain = re.sub(r"<[^>]+>", "", text)
    is_media = bool(
        getattr(msg, "photo", None)
        or getattr(msg, "video", None)
        or getattr(msg, "animation", None)
    )
    attempts = (
        (text, markup, enums.ParseMode.HTML),
        (plain, markup, enums.ParseMode.DISABLED),
        (plain, None, enums.ParseMode.DISABLED),
    )
    for body, mk, pm in attempts:
        try:
            if is_media:
                await msg.edit_caption(caption=body, reply_markup=mk, parse_mode=pm)
            else:
                await msg.edit_text(body, reply_markup=mk, parse_mode=pm)
            return
        except Exception as e:
            if "MESSAGE_NOT_MODIFIED" in str(e):
                return
            print(f"[CLONE PING] edit failed ({type(e).__name__}): {e}")

    try:
        await msg.delete()
    except Exception:
        pass
    try:
        await client.send_message(
            msg.chat.id,
            text,
            reply_markup=markup,
            parse_mode=enums.ParseMode.HTML,
        )
    except Exception as e:
        print(f"[CLONE PING] could not send result: {e}")


@Client.on_message(
    filters.command(["ping", "alive"], prefixes=["/", "!", "#"]) & ~BANNED_USERS
)
async def ping_clone(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    try:
        from MahiMusic.utils.roohi import tg_link
        C_SUPPORT_CHAT = tg_link(await get_cloned_support_chat(bot_id))
    except Exception:
        C_SUPPORT_CHAT = SUPPORT_CHAT

    if not C_SUPPORT_CHAT or not str(C_SUPPORT_CHAT).startswith(("http://", "https://")):
        C_SUPPORT_CHAT = SUPPORT_CHAT

    # Fetch Custom Media
    raw_ping_video = await get_ping_video(bot_id)
    raw_ping_img = await get_ping_image(bot_id)

    ping_video = (
        random.choice([x for x in raw_ping_video.split("|||") if x])
        if raw_ping_video
        else None
    )
    ping_img = (
        random.choice([x for x in raw_ping_img.split("|||") if x])
        if raw_ping_img
        else None
    )

    start = datetime.now()
    loading_text = (
        f"<blockquote><b>⚡ ᴄʜᴇᴄᴋɪɴɢ sʏsᴛᴇᴍ sᴛᴀᴛs...</b>\n"
        f"<i>{bot.mention} ɪs ᴘɪɴɢɪɴɢ...</i></blockquote>"
    )
    hmm = None

    # 1. VIDEO  2. CUSTOM IMAGE  3. DEFAULT IMAGE  4. TEXT
    if ping_video:
        try:
            hmm = await message.reply_video(
                video=ping_video,
                caption=loading_text,
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception as e:
            print(f"[CLONE PING] video failed: {e}")

    if not hmm and ping_img:
        try:
            hmm = await message.reply_photo(
                photo=ping_img,
                caption=loading_text,
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception as e:
            print(f"[CLONE PING] custom image failed: {e}")

    if not hmm:
        try:
            hmm = await message.reply_photo(
                photo=get_random_ping_img(),
                caption=loading_text,
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception as e:
            print(f"[CLONE PING] default image failed: {e}")
            hmm = await message.reply_text(
                loading_text, parse_mode=enums.ParseMode.HTML
            )

    upt = int(time.time() - _boot_)
    cpu = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory().percent
    try:
        disk = psutil.disk_usage("/").percent
    except Exception:
        disk = "N/A"
    resp = round((datetime.now() - start).total_seconds() * 1000, 2)
    uptime = get_readable_time(upt)

    # --- RICH UI CAPTION ---
    stats_text = (
        f"<blockquote><b>🏓 ᴘᴏɴɢ !</b>  <code>{resp} ms</code></blockquote>\n"
        f"<blockquote expandable>"
        f"<b>✦ ʙᴏᴛ :</b> {bot.mention}\n"
        f"<b>✦ ᴜᴘᴛɪᴍᴇ :</b> <code>{uptime}</code>\n"
        f"<b>✦ ʀᴀᴍ :</b> <code>{mem}%</code>\n"
        f"<b>✦ ᴄᴘᴜ :</b> <code>{cpu}%</code>\n"
        f"<b>✦ ᴅɪsᴋ :</b> <code>{disk}%</code>"
        f"</blockquote>"
    )

    markup = _build_support_markup(C_SUPPORT_CHAT)
    await _safe_edit(client, hmm, stats_text, markup)


# =====================================================================
# SETTINGS COMMANDS (Supports Adding Multiple)
# =====================================================================

async def _is_clone_owner(bot_id: int, message: Message) -> bool:
    if not message.from_user:
        return False
    try:
        owner_id = await get_owner_id_from_db(bot_id)
    except Exception:
        owner_id = OWNER_ID
    return message.from_user.id in (OWNER_ID, owner_id)


@Client.on_message(filters.command(["setpingimg", "addpingimg"]) & ~BANNED_USERS)
async def set_ping_image(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    if message.reply_to_message and message.reply_to_message.photo:
        file_id = message.reply_to_message.photo.file_id
        added = await add_ping_content(bot_id, "ping_image", file_id)
        return await message.reply_text(
            "✅ Photo added to Random Ping List!" if added else "ℹ️ Already in list."
        )

    if len(message.command) == 2:
        url = message.command[1].strip()
        added = await add_ping_content(bot_id, "ping_image", url)
        return await message.reply_text(
            "✅ Image URL added to Random Ping List!" if added else "ℹ️ Already in list."
        )

    return await message.reply_text("❗ Reply to a photo or use /addpingimg [URL]")


@Client.on_message(filters.command(["delpingimg", "resetpingimg"]) & ~BANNED_USERS)
async def del_ping_image(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_image": ""}})
    return await message.reply_text("🗑 All custom ping images removed! (Reset to Default)")


@Client.on_message(filters.command(["setpingvideo", "addpingvideo"]) & ~BANNED_USERS)
async def set_ping_video(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    if message.reply_to_message and message.reply_to_message.video:
        file_id = message.reply_to_message.video.file_id
        added = await add_ping_content(bot_id, "ping_video", file_id)
        return await message.reply_text(
            "✅ Video added to Random Ping List!" if added else "ℹ️ Already in list."
        )

    if message.reply_to_message and message.reply_to_message.animation:
        file_id = message.reply_to_message.animation.file_id
        added = await add_ping_content(bot_id, "ping_video", file_id)
        return await message.reply_text(
            "✅ GIF added to Random Ping List!" if added else "ℹ️ Already in list."
        )

    if len(message.command) == 2:
        url = message.command[1].strip()
        added = await add_ping_content(bot_id, "ping_video", url)
        return await message.reply_text(
            "✅ Video URL added to Random Ping List!" if added else "ℹ️ Already in list."
        )

    return await message.reply_text("❗ Reply to a video/GIF or use /addpingvideo [URL]")


@Client.on_message(filters.command(["delpingvideo", "resetpingvideo"]) & ~BANNED_USERS)
async def del_ping_video(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_video": ""}})
    return await message.reply_text("🗑 All custom ping videos removed! (Reset to Default)")
