import asyncio
import random
import re
from datetime import datetime

from ftmgram import enums, filters
from ftmgram.types import Message

from MahiMusic import app
from MahiMusic.core.call import MAHIMUSIC
from MahiMusic.utils import bot_sys_stats
from MahiMusic.utils.decorators.language import language
from MahiMusic.utils.inline import supp_markup
from config import BANNED_USERS, PING_IMG_URL


async def _safe_edit(client, msg, text, markup):
    """Put the ping result on the message with Rich HTML UI."""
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
            print(f"[PING] edit failed ({type(e).__name__}): {e}")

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
        print(f"[PING] could not send result: {e}")


@app.on_message(
    filters.command(["ping", "alive"], prefixes=["/", "!", "#"])
    & ~BANNED_USERS
)
@language
async def ping_com(client, message: Message, _):
    start = datetime.now()

    # --- RANDOM IMAGE FROM CONFIG ---
    if isinstance(PING_IMG_URL, list):
        response_img = random.choice(PING_IMG_URL)
    else:
        response_img = PING_IMG_URL

    loading_text = (
        f"<blockquote><b>⚡ ᴄʜᴇᴄᴋɪɴɢ sʏsᴛᴇᴍ sᴛᴀᴛs...</b>\n"
        f"<i>{app.mention} ɪs ᴡᴀᴋɪɴɢ ᴜᴘ...</i></blockquote>"
    )

    try:
        response = await message.reply_photo(
            photo=response_img,
            caption=loading_text,
            parse_mode=enums.ParseMode.HTML,
        )
    except Exception as e:
        print(f"[PING] photo failed, using text: {e}")
        response = await message.reply_text(
            loading_text,
            parse_mode=enums.ParseMode.HTML,
        )

    # --- FETCH STATS ---
    try:
        pytgping = await asyncio.wait_for(MAHIMUSIC.ping(), timeout=8)
    except Exception:
        pytgping = 0.0

    try:
        UP, CPU, RAM, DISK = await bot_sys_stats()
    except Exception:
        UP = CPU = RAM = DISK = "N/A"

    resp = round((datetime.now() - start).total_seconds() * 1000, 2)

    # --- RICH UI CAPTION ---
    text = (
        f"<blockquote><b>🏓 ᴘᴏɴɢ !</b>  <code>{resp} ms</code></blockquote>\n"
        f"<blockquote expandable>"
        f"<b>✦ ʙᴏᴛ :</b> {app.mention}\n"
        f"<b>✦ ᴜᴘᴛɪᴍᴇ :</b> <code>{UP}</code>\n"
        f"<b>✦ ʀᴀᴍ :</b> <code>{RAM}</code>\n"
        f"<b>✦ ᴄᴘᴜ :</b> <code>{CPU}</code>\n"
        f"<b>✦ ᴅɪsᴋ :</b> <code>{DISK}</code>\n"
        f"<b>✦ ᴘʏ-ᴛɢᴄᴀʟʟs :</b> <code>{pytgping} ms</code>"
        f"</blockquote>"
    )

    await _safe_edit(client, response, text, supp_markup(_))
