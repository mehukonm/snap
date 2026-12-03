import config

from ..logging import LOGGER
from ..error_logger import ErrorLoggingClient

assistants = []
assistantids = []


class Userbot:
    def __init__(self):
        self.one = ErrorLoggingClient(
            name="ROOHIAss1",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING1),
            no_updates=True,
            error_logger_name="Assistant 1",
        )
        self.two = ErrorLoggingClient(
            name="ROOHIAss2",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING2),
            no_updates=True,
            error_logger_name="Assistant 2",
        )
        self.three = ErrorLoggingClient(
            name="ROOHIAss3",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING3),
            no_updates=True,
            error_logger_name="Assistant 3",
        )
        self.four = ErrorLoggingClient(
            name="ROOHIAss4",
            api_id=config.API_ID,
            api_hash=config.API_HASH,
            session_string=str(config.STRING4),
            no_updates=True,
            error_logger_name="Assistant 4",
        )

    def set_assistant_session(self, slot: int, session_string: str):
        """Replace an assistant client's session string before/after startup."""
        session_string = str(session_string or "").strip()
        if slot == 1:
            config.STRING1 = session_string
            self.one = ErrorLoggingClient(
                name="ROOHIAss1",
                api_id=config.API_ID,
                api_hash=config.API_HASH,
                session_string=session_string,
                no_updates=True,
                error_logger_name="Assistant 1",
            )

    async def start_assistant_one(self):
        """Start Assistant 1 and register it in assistants/assistantids."""
        if not config.STRING1 or str(config.STRING1).strip().lower() in ("", "none"):
            return False
        try:
            if not self.one.is_connected:
                await self.one.start()
            try:
                pass
            except Exception:
                pass
            if 1 not in assistants:
                assistants.append(1)
            try:
                await self.one.send_message(config.LOGGER_ID, "Assistant 1 Started")
            except Exception:
                LOGGER(__name__).warning(
                    "Assistant Account 1 could not message LOGGER_ID; make sure it is added & admin there."
                )
            self.one.id = self.one.me.id
            self.one.name = self.one.me.mention
            self.one.username = self.one.me.username
            if self.one.id not in assistantids:
                assistantids.append(self.one.id)
            LOGGER(__name__).info(f"Assistant 1 Started as {self.one.name}")
            return True
        except Exception as ex:
            LOGGER(__name__).warning(f"Assistant 1 failed to start: {ex}")
            return False

    async def start(self):
        LOGGER(__name__).info(f"Starting Assistants...")

        # Assistant 1
        await self.start_assistant_one()

        # Assistant 2
        if config.STRING2:
            if not self.two.is_connected:
                await self.two.start()
            try:
                pass
            except:
                pass
            assistants.append(2)
            try:
                await self.two.send_message(config.LOGGER_ID, "Assistant 2 Started")
            except:
                LOGGER(__name__).error(
                    "Assistant Account 2 has failed to access the log Group. Make sure that you have added your assistant to your log group and promoted as admin!"
                )
                exit()
            self.two.id = self.two.me.id
            self.two.name = self.two.me.mention
            self.two.username = self.two.me.username
            assistantids.append(self.two.id)
            LOGGER(__name__).info(f"Assistant 2 Started as {self.two.name}")

        # Assistant 3
        if config.STRING3:
            if not self.three.is_connected:
                await self.three.start()
            try:
                pass
            except:
                pass
            assistants.append(3)
            try:
                await self.three.send_message(config.LOGGER_ID, "Assistant 3 Started")
            except:
                LOGGER(__name__).error(
                    "Assistant Account 3 has failed to access the log Group. Make sure that you have added your assistant to your log group and promoted as admin!"
                )
                exit()
            self.three.id = self.three.me.id
            self.three.name = self.three.me.mention
            self.three.username = self.three.me.username
            assistantids.append(self.three.id)
            LOGGER(__name__).info(f"Assistant 3 Started as {self.three.name}")

        # Assistant 4
        if config.STRING4:
            if not self.four.is_connected:
                await self.four.start()
            try:
                pass
            except:
                pass
            assistants.append(4)
            try:
                await self.four.send_message(config.LOGGER_ID, "Assistant 4 Started")
            except:
                LOGGER(__name__).error(
                    "Assistant Account 4 has failed to access the log Group. Make sure that you have added your assistant to your log group and promoted as admin!"
                )
                exit()
            self.four.id = self.four.me.id
            self.four.name = self.four.me.mention
            self.four.username = self.four.me.username
            assistantids.append(self.four.id)
            LOGGER(__name__).info(f"Assistant 4 Started as {self.four.name}")


    async def stop(self):
        LOGGER(__name__).info(f"Stopping Assistants...")
        try:
            if config.STRING1:
                if self.one.is_connected:
                    await self.one.stop()
            if config.STRING2:
                if self.two.is_connected:
                    await self.two.stop()
            if config.STRING3:
                if self.three.is_connected:
                    await self.three.stop()
            if config.STRING4:
                if self.four.is_connected:
                    await self.four.stop()
        except:
            pass
