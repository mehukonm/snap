import asyncio
from ftmgram import errors
from ftmgram.enums import ChatMemberStatus, ParseMode

import config

from ..logging import LOGGER
from ..error_logger import ErrorLoggingClient


class ROOHI(ErrorLoggingClient):
    def __init__(self):
        LOGGER(__name__).info("Starting Mahi Music...")
        super().__init__(
            name="Mahi Music",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            bot_token=config.BOT_TOKEN,
            in_memory=True,
            max_concurrent_transmissions=4,
            workers=8,
        )

    async def start(self):
        bot_slot = f"BOT_{str(config.BOT_TOKEN).split(':', 1)[0]}"
        try:
            from MahiMusic.utils.session_store import get_saved_session_by_key

            saved_bot_session = await get_saved_session_by_key(bot_slot)
            if saved_bot_session:
                self.session_string = saved_bot_session
                self.in_memory = True
        except Exception:
            pass

        while True:
            try:
                await super().start()
                break
            except errors.FloodWait as fw:
                wait_sec = int(getattr(fw, "value", 60)) + 5
                LOGGER(__name__).warning(
                    f"Bot auth FloodWait: sleeping {wait_sec}s instead of crashing..."
                )
                await asyncio.sleep(wait_sec)

        try:
            from MahiMusic.utils.session_store import save_session_by_key

            exported = await self.export_session_string()
            if exported:
                await save_session_by_key(bot_slot, exported)
        except Exception:
            pass
        self.id = self.me.id
        self.name = self.me.first_name + " " + (self.me.last_name or "")
        self.username = self.me.username
        self.mention = self.me.mention

        try:
            await self.send_message(
                chat_id=config.LOGGER_ID,
                text=f"<u><b>» {self.mention} ʙᴏᴛ sᴛᴀʀᴛᴇᴅ :</b><u>\n\nɪᴅ : <code>{self.id}</code>\nɴᴀᴍᴇ : {self.name}\nᴜsᴇʀɴᴀᴍᴇ : @{self.username}",
            )
        except (errors.ChannelInvalid, errors.PeerIdInvalid):
            LOGGER(__name__).error(
                "Bot has failed to access the log group/channel. Make sure that you have added your bot to your log group/channel."
            )
            exit()
        except Exception as ex:
            LOGGER(__name__).error(
                f"Bot has failed to access the log group/channel.\n  Reason : {type(ex).__name__}."
            )
            exit()

        a = await self.get_chat_member(config.LOGGER_ID, self.id)
        if a.status != ChatMemberStatus.ADMINISTRATOR:
            LOGGER(__name__).error(
                "Please Promote your bot as an admin in your log group/channel."
            )
            exit()
        LOGGER(__name__).info(f"Mahi Music Started as {self.name}")

    async def stop(self):
        await super().stop()