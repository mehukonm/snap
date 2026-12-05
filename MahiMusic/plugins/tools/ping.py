import random
from datetime import datetime

from ftmgram import enums, filters
from ftmgram.types import Message

from MahiMusic import LOGGER, app
from MahiMusic.core.call import MahiMusic
from MahiMusic.utils import bot_sys_stats
from IstkharMusic.utils.decorators.language import language
from MahiMusic.utils.inline import supp_markup
from config import BANNED_USERS, PING_IMG_URL


@app.on_message(
    filters.command(["ping", "alive"], prefixes=["/", "!", "#"])
    & ~BANNED_USERS
)
@language
async def ping_com(client, message: Message, _):
    start = datetime.now()
    chat_id = message.chat.id

    response_img = (
        random.choice(PING_IMG_URL)
        if isinstance(PING_IMG_URL, list) and PING_IMG_URL
        else (PING_IMG_URL or "MahiMusic/assets/poses/pose_ping.jpg")
    )

    try:
        pytgping = await MahiMusic.ping()
    except Exception:
        pytgping = 0.0

    try:
        UP, CPU, RAM, DISK = await bot_sys_stats()
    except Exception:
        UP, CPU, RAM, DISK = "0s", "0%", "0%", "0%"

    resp = round((datetime.now() - start).total_seconds() * 1000, 2)
    final_caption = _["ping_2"].format(resp, app.mention, UP, RAM, CPU, DISK, pytgping)
    markup = supp_markup(_)

    # Send once WITH reply_markup so rich.py renders photo + full HTML caption + button cleanly
    try:
        await client.send_photo(
            chat_id=chat_id,
            photo=response_img,
            caption=final_caption,
            reply_markup=markup,
            parse_mode=enums.ParseMode.HTML,
        )
    except Exception as exc:
        LOGGER(__name__).warning("ping send_photo failed (%s), falling back to text", exc)
        try:
            await client.send_message(
                chat_id=chat_id,
                text=final_caption,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
                disable_web_page_preview=True,
            )
        except Exception as final_exc:
            LOGGER(__name__).exception("ping send_message fallback failed: %s", final_exc)