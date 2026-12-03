import random 
from datetime import datetime

from ftmgram import filters
from ftmgram.types import Message

from MahiMusic import app
from MahiMusic.core.call import MAHIMUSIC
from MahiMusic.utils import bot_sys_stats
from MahiMusic.utils.decorators.language import language
from MahiMusic.utils.inline import supp_markup
from config import BANNED_USERS, PING_IMG_URL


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

    # Pehle loading wala photo caption bhejenge
    response = await message.reply_photo(
        photo=response_img, 
        caption=_["ping_1"].format(app.mention),
    )
    
    # Stats calculate kar rahe hain
    pytgping = await MAHIMUSIC.ping()
    UP, CPU, RAM, DISK = await bot_sys_stats()
    resp = (datetime.now() - start).microseconds / 1000
    
    # 🟢 THE FIX: Photo ke text ko badalne ke liye 'edit_caption' use hota hai
    await response.edit_caption(
        caption=_["ping_2"].format(resp, app.mention, UP, RAM, CPU, DISK, pytgping),
        reply_markup=supp_markup(_),
    )
