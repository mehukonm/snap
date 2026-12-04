import time
import random
import psutil
from datetime import datetime
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

# Config Imports
from config import SUPPORT_CHAT, PING_IMG_URL, OWNER_ID, BANNED_USERS
from MahiMusic import app
from MahiMusic.misc import _boot_
from MahiMusic.utils import get_readable_time

# Database Imports
from MahiMusic.utils.database.clonedb import (
    get_owner_id_from_db,
    get_cloned_support_chat,
)
from MahiMusic.utils.database import clonebotdb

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

# ✅ New Helper to Add Random Content
async def add_ping_content(bot_id, key, value):
    d = await clonebotdb.find_one({"bot_id": bot_id}) or {}
    current = d.get(key)
    
    if current:
        if value in current:
            return False # Duplicate check
        final_value = f"{current}|||{value}"
    else:
        final_value = value
        
    await clonebotdb.update_one({"bot_id": bot_id}, {"$set": {key: final_value}}, upsert=True)
    return True

# =====================================================================
# /ping COMMAND
# =====================================================================

async def _safe_edit(msg, text, markup):
    """Never fails silently: rich+button -> plain+button -> plain -> fresh message."""
    import re
    from pyrogram import enums
    plain = re.sub(r"<[^>]+>", "", text)
    is_media = bool(getattr(msg, "photo", None) or getattr(msg, "video", None) or getattr(msg, "animation", None))
    for body, mk, pm in ((text, markup, None),
                         (plain, markup, enums.ParseMode.DISABLED),
                         (plain, None, enums.ParseMode.DISABLED)):
        try:
            kw = {"reply_markup": mk}
            if pm is not None:
                kw["parse_mode"] = pm
            if is_media:
                await msg.edit_caption(caption=body, **kw)
            else:
                await msg.edit_text(body, **kw)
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
        await msg.chat.send_message(plain, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED)
    except Exception as e:
        print(f"[CLONE PING] could not send result: {e}")


@Client.on_message(filters.command("ping") & ~BANNED_USERS)
async def ping_clone(client: Client, message: Message):
    bot = await client.get_me()
    bot_id = bot.id

    # Support link (the old code built "https://t.me/No support chat set." when the
    # owner had not set one -> invalid button URL -> the edit failed silently)
    try:
        from MahiMusic.utils.roohi import tg_link
        C_SUPPORT_CHAT = tg_link(await get_cloned_support_chat(bot_id))
    except Exception:
        C_SUPPORT_CHAT = SUPPORT_CHAT

    # Fetch Custom Media (Raw Data)
    raw_ping_video = await get_ping_video(bot_id)
    raw_ping_img = await get_ping_image(bot_id)

    ping_video = random.choice(raw_ping_video.split("|||")) if raw_ping_video else None
    ping_img = random.choice(raw_ping_img.split("|||")) if raw_ping_img else None

    start = datetime.now()
    caption_text = f"{bot.mention} is pinging..."
    hmm = None

    # 1. VIDEO  2. CUSTOM IMAGE  3. DEFAULT IMAGE  4. TEXT   (no spoiler / blur)
    if ping_video:
        try:
            hmm = await message.reply_video(video=ping_video, caption=caption_text)
        except Exception as e:
            print(f"[CLONE PING] video failed: {e}")
    if not hmm and ping_img:
        try:
            hmm = await message.reply_photo(photo=ping_img, caption=caption_text)
        except Exception as e:
            print(f"[CLONE PING] custom image failed: {e}")
    if not hmm:
        try:
            hmm = await message.reply_photo(photo=get_random_ping_img(), caption=caption_text)
        except Exception as e:
            print(f"[CLONE PING] default image failed: {e}")
            hmm = await message.reply_text(caption_text)

    upt = int(time.time() - _boot_)
    cpu = psutil.cpu_percent(interval=None)
    mem = psutil.virtual_memory().percent
    try:
        disk = psutil.disk_usage("/").percent
    except Exception:
        disk = "N/A"
    resp = round((datetime.now() - start).total_seconds() * 1000, 2)
    uptime = get_readable_time(upt)

    stats_text = (
        f"➻ Pong: {resp}ms\n\n"
        f"{bot.mention} System Stats:\n\n"
        f"๏ Uptime: {uptime}\n"
        f"๏ Ram: {mem}%\n"
        f"๏ Cpu: {cpu}%\n"
        f"๏ Disk: {disk}%"
    )
    markup = InlineKeyboardMarkup([[InlineKeyboardButton("Support", url=C_SUPPORT_CHAT)]])
    await _safe_edit(hmm, stats_text, markup)


# =====================================================================
# SETTINGS COMMANDS (Now Supports Adding Multiple)
# =====================================================================

@Client.on_message(filters.command(["setpingimg", "addpingimg"]) & ~BANNED_USERS)
async def set_ping_image(client: Client, message: Message):
    bot = await client.get_me()
    bot_id = bot.id
    
    # 🚀 FIXED: Proper Exception Handling for Async Function
    try:
        owner_id = await get_owner_id_from_db(bot_id)
    except Exception:
        owner_id = OWNER_ID
        
    if message.from_user.id not in [OWNER_ID, owner_id]:
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    # 1. Reply to Photo
    if message.reply_to_message and message.reply_to_message.photo:
        file_id = message.reply_to_message.photo.file_id
        await add_ping_content(bot_id, "ping_image", file_id)
        return await message.reply_text("✅ Photo added to Random Ping List!")

    # 2. URL Argument
    if len(message.command) == 2:
        url = message.command[1].strip()
        await add_ping_content(bot_id, "ping_image", url)
        return await message.reply_text("✅ Image URL added to Random Ping List!")

    return await message.reply_text("❗ Reply to a photo or use /addpingimg [URL]")


@Client.on_message(filters.command(["delpingimg", "resetpingimg"]) & ~BANNED_USERS)
async def del_ping_image(client: Client, message: Message):
    bot = await client.get_me()
    bot_id = bot.id

    try:
        owner_id = await get_owner_id_from_db(bot_id)
    except Exception:
        owner_id = OWNER_ID
        
    if message.from_user.id not in [OWNER_ID, owner_id]:
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_image": ""}})
    return await message.reply_text("🗑 All custom ping images removed! (Reset to Default)")


@Client.on_message(filters.command(["setpingvideo", "addpingvideo"]) & ~BANNED_USERS)
async def set_ping_video(client: Client, message: Message):
    bot = await client.get_me()
    bot_id = bot.id
    
    try:
        owner_id = await get_owner_id_from_db(bot_id)
    except Exception:
        owner_id = OWNER_ID
        
    if message.from_user.id not in [OWNER_ID, owner_id]:
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    # 1. Reply to Video
    if message.reply_to_message and message.reply_to_message.video:
        file_id = message.reply_to_message.video.file_id
        await add_ping_content(bot_id, "ping_video", file_id)
        return await message.reply_text("✅ Video added to Random Ping List!")

    # 2. Reply to GIF
    if message.reply_to_message and message.reply_to_message.animation:
        file_id = message.reply_to_message.animation.file_id
        await add_ping_content(bot_id, "ping_video", file_id)
        return await message.reply_text("✅ GIF added to Random Ping List!")

    # 3. URL Argument
    if len(message.command) == 2:
        url = message.command[1].strip()
        await add_ping_content(bot_id, "ping_video", url)
        return await message.reply_text("✅ Video URL added to Random Ping List!")

    return await message.reply_text("❗ Reply to a video/GIF or use /addpingvideo [URL]")


@Client.on_message(filters.command(["delpingvideo", "resetpingvideo"]) & ~BANNED_USERS)
async def del_ping_video(client: Client, message: Message):
    bot = await client.get_me()
    bot_id = bot.id

    try:
        owner_id = await get_owner_id_from_db(bot_id)
    except Exception:
        owner_id = OWNER_ID
        
    if message.from_user.id not in [OWNER_ID, owner_id]:
        return await message.reply_text("🚫 Only the Bot Owner can use this command.")

    await clonebotdb.update_one({"bot_id": bot_id}, {"$unset": {"ping_video": ""}})
    return await message.reply_text("🗑 All custom ping videos removed! (Reset to Default)")
