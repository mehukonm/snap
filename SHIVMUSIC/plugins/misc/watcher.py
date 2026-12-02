from pyrogram import filters
from pyrogram.types import Message

from SHIVMUSIC import app
from SHIVMUSIC.core.call import ANJALI
from SHIVMUSIC.misc import db


# Only react when the voice chat is really CLOSED.
# (Reacting to "video chat started" used to force-stop the stream and made the
#  assistant leave the VC while a song was starting/playing.)
@app.on_message(filters.video_chat_ended, group=30)
async def vc_ended_cleanup(_, message: Message):
    chat_id = message.chat.id
    try:
        await ANJALI.stop_stream_force(chat_id)
    except Exception:
        pass
    try:
        db[chat_id] = []
    except Exception:
        pass
