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


async def _safe_edit(msg, text, markup):
    """Put the ping result on the message. Never fails silently:
    1) rich text + button  2) plain text + button  3) plain text only
    4) delete the message and send a fresh one."""
    plain = re.sub(r"<[^>]+>", "", text)
    is_media = bool(getattr(msg, "photo", None) or getattr(msg, "video", None) or getattr(msg, "animation", None))
    attempts = (
        (text, markup, None),
        (plain, markup, enums.ParseMode.DISABLED),
        (plain, None, enums.ParseMode.DISABLED),
    )
    for body, mk, pm in attempts:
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
            print(f"[PING] edit failed ({type(e).__name__}): {e}")
    try:
        await msg.delete()
    except Exception:
        pass
    try:
        await msg.chat.send_message(plain, reply_markup=markup, parse_mode=enums.ParseMode.DISABLED)
    except Exception as e:
        print(f"[PING] could not send result: {e}")


@app.on_message(
    filters.command(["ping", "alive"], prefixes=["/", "!", "#"])
    & ~BANNED_USERS
)
@language
async def ping_com(client, message: Message, _):
    start = datetime.now()

    # --- RANDOM IMAGE LOGIC ---
    if isinstance(PING_IMG_URL, list):
        response_img = random.choice(PING_IMG_URL)
    else:
        response_img = PING_IMG_URL

    # loading message first (photo, or plain text if the photo cannot be sent)
    try:
        response = await message.reply_photo(
            photo=response_img,
            caption=_["ping_1"].format(app.mention),
        )
    except Exception as e:
        print(f"[PING] photo failed, using text: {e}")
        response = await message.reply_text(_["ping_1"].format(app.mention))

    # stats - each one is optional, a failing one must not kill the whole ping
    try:
        pytgping = await asyncio.wait_for(MAHIMUSIC.ping(), timeout=8)
    except Exception:
        pytgping = 0.0
    try:
        UP, CPU, RAM, DISK = await bot_sys_stats()
    except Exception:
        UP = CPU = RAM = DISK = "N/A"
    resp = round((datetime.now() - start).total_seconds() * 1000, 2)

    try:
        text = _["ping_2"].format(resp, app.mention, UP, RAM, CPU, DISK, pytgping)
    except Exception:
        text = f"{app.mention}\n\nPong : {resp}ms\nUptime : {UP}\nRam : {RAM}\nCpu : {CPU}\nDisk : {DISK}\nPy-TgCalls : {pytgping}ms"
    await _safe_edit(response, text, supp_markup(_))
