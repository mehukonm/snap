from pyrogram import filters, Client
from pyrogram.types import Message

from SHIVMUSIC.core.call import ANJALI
from SHIVMUSIC.misc import db


# Only react when the voice chat is really CLOSED (not when it starts), so the
# assistant never gets kicked out of a VC while a song is starting/playing.
@Client.on_message(filters.video_chat_ended, group=30)
async def video_chat_events(_, message: Message):
    chat_id = message.chat.id
    try:
        await ANJALI.stop_stream_force(chat_id)
    except Exception:
        pass
    try:
        db[chat_id] = []
    except Exception:
        pass
