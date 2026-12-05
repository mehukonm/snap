import random
import re
import time
from datetime import datetime

import psutil
from pyrogram import Client, enums, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import BANNED_USERS, OWNER_ID, PING_IMG_URL, SUPPORT_CHAT
from MahiMusic import app
from MahiMusic.core.call import MahiMusic
from MahiMusic.misc import _boot_
from MahiMusic.utils import bot_sys_stats, get_readable_time
from MahiMusic.utils.database import clonebotdb
from MahiMusic.utils.database.clonedb import (
    get_cloned_support_chat,
    get_owner_id_from_db,
)


def get_random_ping_img():
    if PING_IMG_URL:
        return random.choice(PING_IMG_URL) if isinstance(PING_IMG_URL, list) else PING_IMG_URL
    return "MahiMusic/assets/poses/pose_ping.jpg"


async def get_ping_image(bot_id: int):
    doc = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    return doc.get("ping_image")


async def get_ping_video(bot_id: int):
    doc = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    return doc.get("ping_video")


async def add_ping_content(bot_id, key, value):
    doc = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    current = doc.get(key)
    if current:
        items = [item for item in current.split("|||") if item]
        if value in items:
            return False
        items.append(value)
        value = "|||".join(items)

    await clonebotdb.update_one(
        {"bot_id": bot_id}, {"$set": {key: value}}, upsert=True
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


def _pick_content(value):
    if not value:
        return None
    if isinstance(value, str):
        value = [item for item in value.split("|||") if item]
    return random.choice(value) if value else None


async def _safe_edit(client: Client, msg: Message, text: str, markup):
    """Edit ping media when possible, and fall back to a normal text response."""
    plain = re.sub(r"<[^>]*>", "", text)
    is_media = bool(
        getattr(msg, "photo", None)
        or getattr(msg, "video", None)
        or getattr(msg, "animation", None)
    )
    try:
        if is_media:
            await msg.edit_caption(
                caption=text, reply_markup=markup, parse_mode=enums.ParseMode.HTML
            )
        else:
            await msg.edit_text(
                text=text, reply_markup=markup, parse_mode=enums.ParseMode.HTML
            )
        return
    except Exception as exc:
        if "MESSAGE_NOT_MODIFIED" in str(exc):
            return
        print(f"[CLONE PING] Rich edit failed ({type(exc).__name__}): {exc}")

    try:
        if is_media:
            await msg.edit_caption(
                caption=plain, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED
            )
        else:
            await msg.edit_text(
                text=plain, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED
            )
        return
    except Exception as exc:
        if "MESSAGE_NOT_MODIFIED" in str(exc):
            return
        print(f"[CLONE PING] Plain edit failed ({type(exc).__name__}): {exc}")

    try:
        await msg.delete()
    except Exception:
        pass
    try:
        await client.send_message(
            chat_id=msg.chat.id,
            text=text,
            reply_markup=markup,
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception as exc:
        print(f"[CLONE PING] Could not send text fallback: {exc}")


@Client.on_message(
    filters.command(["ping", "alive"], prefixes=["/", "!", "#"]) & ~BANNED_USERS
)
async def ping_clone(client: Client, message: Message):
    bot = client.me or await client.get_me()
    bot_id = bot.id

    try:
        from MahiMusic.utils.roohi import tg_link
        support_chat = tg_link(await get_cloned_support_chat(bot_id), fallback=SUPPORT_CHAT)
    except Exception:
        support_chat = SUPPORT_CHAT

    start = datetime.now()
    response = None
    raw_video, raw_image = await get_ping_video(bot_id), await get_ping_image(bot_id)
    ping_video, ping_image = _pick_content(raw_video), _pick_content(raw_image)

    loading_text = (
        "<blockquote><b>⚡ Checking system stats...</b>\n"
        f"<i>{bot.mention} is pinging...</i></blockquote>"
    )
    if ping_video:
        try:
            response = await message.reply_video(
                video=ping_video,
                caption=loading_text,
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception as exc:
            print(f"[CLONE PING] Custom video failed ({type(exc).__name__}): {exc}")

    if response is None:
        photo = ping_image or get_random_ping_img()
        try:
            response = await message.reply_photo(
                photo=photo,
                caption=loading_text,
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception as exc:
            print(f"[CLONE PING] Photo failed ({type(exc).__name__}): {exc}")
            response = await message.reply_text(
                loading_text, parse_mode=enums.ParseMode.HTML
            )

    try:
        uptime, cpu, ram, disk = await bot_sys_stats()
    except Exception:
        uptime = get_readable_time(max(0, int(time.time() - _boot_)))
        cpu = f"{psutil.cpu_percent(interval=None)}%"
        ram = f"{psutil.virtual_memory().percent}%"
        try:
            disk = f"{psutil.disk_usage('/').percent}%"
        except Exception:
            disk = "N/A"

    try:
        pytgping = await MahiMusic.ping()
    except Exception:
        pytgping = 0.0

    latency = round((datetime.now() - start).total_seconds() * 1000, 2)
    stats_text = (
        f"<blockquote><b>🏓 Pong :</b> <code>{latency} ms</code></blockquote>\n"
        f"<blockquote expandable>"
        f"<b>🤖 Bot :</b> {bot.mention}\n"
        f"<b>⏱ Uptime :</b> <code>{uptime}</code>\n"
        f"<b>💾 RAM :</b> <code>{ram}</code>\n"
        f"<b>⚙️ CPU :</b> <code>{cpu}</code>\n"
        f"<b>💽 Disk :</b> <code>{disk}</code>\n"
        f"<b>📡 PyTgCalls :</b> <code>{pytgping} ms</code>"
        f"</blockquote>"
    )
    await _safe_edit(client, response, stats_text, _build_support_markup(support_chat))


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
    bot_id = (client.me or await client.get_me()).id
    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    if message.reply_to_message and message.reply_to_message.photo:
        value = message.reply_to_message.photo.file_id
        added = await add_ping_content(bot_id, "ping_image", value)
        return await message.reply_text(
            "✅ Photo added to Random Ping List!" if added else "ℹ️ Already in list."
        )
    if len(message.command) == 2:
        added = await add_ping_content(bot_id, "ping_image", message.command[1].strip())
        return await message.reply_text(
            "✅ Image URL added to Random Ping List!" if added else "ℹ️ Already in list."
        )
    return await message.reply_text("❗ Reply to a photo or use /addpingimg [URL]")


@Client.on_message(filters.command(["delpingimg", "resetpingimg"]) & ~BANNED_USERS)
async def del_ping_image(client: Client, message: Message):
    bot_id = (client.me or await client.get_me()).id
    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")
    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_image": ""}})
    return await message.reply_text("🗑 All custom ping images removed! (Reset to Default)")


@Client.on_message(filters.command(["setpingvideo", "addpingvideo"]) & ~BANNED_USERS)
async def set_ping_video(client: Client, message: Message):
    bot_id = (client.me or await client.get_me()).id
    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    media = message.reply_to_message
    if media and (media.video or media.animation):
        value = (media.video or media.animation).file_id
        added = await add_ping_content(bot_id, "ping_video", value)
        return await message.reply_text(
            "✅ Video/GIF added to Random Ping List!" if added else "ℹ️ Already in list."
        )
    if len(message.command) == 2:
        added = await add_ping_content(bot_id, "ping_video", message.command[1].strip())
        return await message.reply_text(
            "✅ Video URL added to Random Ping List!" if added else "ℹ️ Already in list."
        )
    return await message.reply_text("❗ Reply to a video/GIF or use /addpingvideo [URL]")


@Client.on_message(filters.command(["delpingvideo", "resetpingvideo"]) & ~BANNED_USERS)
async def del_ping_video(client: Client, message: Message):
    bot_id = (client.me or await client.get_me()).id
    if not await _is_clone_owner(bot_id, message):
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")
    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_video": ""}})
    return await message.reply_text("🗑 All custom ping videos removed! (Reset to Default)")
