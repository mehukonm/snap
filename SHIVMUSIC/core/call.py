import asyncio
import os
import random
import logging
import time
from datetime import datetime, timedelta
from typing import Union
from pyrogram import Client
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.enums import ParseMode
from pytgcalls import PyTgCalls
from pytgcalls.mtproto.bridged_client import BridgedClient
from pytgcalls.types import MediaStream, AudioQuality, VideoQuality
import config
from SHIVMUSIC import LOGGER, YouTube, app, userbot
from SHIVMUSIC.misc import db
from SHIVMUSIC.utils.database import (
    get_active_chats,
    is_music_playing,
    add_active_chat,
    add_active_video_chat,
    get_lang,
    get_loop,
    group_assistant,
    is_autoend,
    music_on,
    remove_active_chat,
    remove_active_video_chat,
    set_loop,
    is_autoplay_on,
)
from SHIVMUSIC.utils.autoplay import fetch_autoplay_track, remember_played
from SHIVMUSIC.utils.stream.queue import put_queue
from SHIVMUSIC.utils.logger import play_logs, autoplay_logs
from SHIVMUSIC.utils.exceptions import AssistantErr
from SHIVMUSIC.utils.formatters import check_duration, seconds_to_min, speed_converter
from SHIVMUSIC.utils.inline.play import stream_markup, telegram_markup
from SHIVMUSIC.utils.playerui import send_player
from SHIVMUSIC.utils.stream.autoclear import auto_clean
from strings import get_string
from SHIVMUSIC.utils.thumbnails import get_thumb
from SHIVMUSIC.cplugin.buttons import panel_markup_clone
from SHIVMUSIC.error_logger import report_exception


def _install_pytgcalls_client_compatibility():
    """Make PyTgCalls recognise our wrapped Pyrogram client."""
    original_package_name = BridgedClient.package_name
    def package_name(client):
        for client_class in type(client).__mro__:
            module = getattr(client_class, "__module__", "")
            root_module = module.split(".", 1)[0]
            if root_module in {"pyrogram", "telethon"}:
                return root_module
        return original_package_name(client)
    BridgedClient.package_name = staticmethod(package_name)

_install_pytgcalls_client_compatibility()


def handle_asyncio_exceptions(loop, context):
    msg = context.get("exception", context.get("message"))
    msg_str = str(msg).lower()
    expected_sync_events = [
        "groupcall_forbidden", 
        "setvideocallstatus", 
        "groupcall_invalid", 
        "no active group call", 
        "group call has already ended"
    ]
    if any(err in msg_str for err in expected_sync_events):
        logging.getLogger("asyncio").info(f"ℹ️ VC State Sync (Harmless): {msg}")
    else:
        logging.getLogger("asyncio").error(f"❌ Unhandled Asyncio Error: {msg}")


autoend = {}
counter = {}
FORCE_JOIN_LINKS = [
    "https://t.me/betabot_hub",
    "https://t.me/betabot_support",
    "https://t.me/sukoon_s",
]


def get_random_img(img_list):
    if img_list:
        if isinstance(img_list, list):
            return random.choice(img_list)
        return img_list
    return "https://telegra.ph/file/2e3d368e77c449c287430.jpg" 


async def _clear_(chat_id):
    db[chat_id] = []
    await remove_active_video_chat(chat_id)
    await remove_active_chat(chat_id)


_FORCE_JOINED = set()


def _safe_client(target_client):
    """Client connected hai ya nahi check kare, warna main app return kare."""
    if target_client and getattr(target_client, "is_connected", False):
        return target_client
    return app


class Call:
    def __init__(self):
        self.userbot1 = userbot.one
        self.one = PyTgCalls(self.userbot1, cache_duration=100)
        self.two = None
        if getattr(config, "STRING2", None):
            self.userbot2 = userbot.two
            self.two = PyTgCalls(self.userbot2, cache_duration=100)
        self.three = None
        if getattr(config, "STRING3", None):
            self.userbot3 = userbot.three
            self.three = PyTgCalls(self.userbot3, cache_duration=100)
        self.four = None
        if getattr(config, "STRING4", None):
            self.userbot4 = userbot.four
            self.four = PyTgCalls(self.userbot4, cache_duration=100)
        self.five = None
        if getattr(config, "STRING5", None):
            self.userbot5 = getattr(userbot, "five", None)
            if self.userbot5:
                self.five = PyTgCalls(self.userbot5, cache_duration=100)
        self.custom_assistants = {} 
        self.active_clients = {} 
        self._watchdog_task = None
        self._watchdog_state = {}
        self._started_calls = []
        # chat_id -> time.monotonic() of the last time *we* left the VC / changed track.
        # Used to ignore late "left"/"stream ended" echoes from PyTgCalls that would
        # otherwise kill a freshly started song (assistant "bhaag jaata" bug).
        self._left_at = {}
        self._last_change = {}
        self._change_locks = {}
        self._setup_event_handlers()

    def _telegram_client_for_call(self, call_client):
        """Map a PyTgCalls instance back to its Telegram assistant client."""
        for call_instance, telegram_client in (
            (self.one, self.userbot1),
            (self.two, getattr(self, "userbot2", None)),
            (self.three, getattr(self, "userbot3", None)),
            (self.four, getattr(self, "userbot4", None)),
            (self.five, getattr(self, "userbot5", None)),
        ):
            if call_instance is call_client and telegram_client is not None:
                return telegram_client
        return self.userbot1

    def _setup_event_handlers(self):
        clients = [self.one, self.two, self.three, self.four, self.five]
        for client in clients:
            if not client:
                continue
            self._register_update_handler(client)

    def _register_update_handler(self, call_instance, telegram_client=None):
        @call_instance.on_update()
        async def stream_handler(c, update):
            try:
                await self._on_call_update(call_instance, update)
            except Exception as exception:
                await report_exception(
                    telegram_client or self._telegram_client_for_call(call_instance),
                    exception,
                    context="PyTgCalls stream update handler",
                    callback=stream_handler,
                    update=update,
                )

    def _mark_left(self, chat_id):
        """Remember that WE are leaving this VC (so the echo event is ignored)."""
        self._left_at[chat_id] = time.monotonic()

    async def _on_call_update(self, call_instance, update):
        c_id = getattr(update, "chat_id", None)
        if not c_id:
            return
        try:
            c_id = int(c_id)
        except Exception:
            pass
        t_name = type(update).__name__
        now = time.monotonic()

        if "ChatUpdate" in t_name:
            status = str(getattr(update, "status", "")).upper()
            kicked = "KICKED" in status
            gone = kicked or "CLOSED" in status or "DISCARDED" in status or "LEFT" in status
            if not gone:
                return
            # Update from an assistant that is not the one serving this chat
            # (e.g. a fallback assistant whose join attempt failed) -> ignore.
            registered = self.active_clients.get(c_id)
            if registered:
                if not isinstance(registered, list):
                    registered = [registered]
                if call_instance not in registered:
                    return
            # Echo of a leave that we triggered ourselves (stop / skip / force-play).
            # Without this a late "LEFT_CALL" kills the song that was just started.
            if not kicked and now - self._left_at.get(c_id, -1e9) < 15:
                return
            await self.stop_stream(c_id)

        elif "StreamEnd" in t_name or "StreamAudioEnded" in t_name or "StreamVideoEnded" in t_name:
            # Video streams report the end of the audio AND the video track:
            # act on one of them only, otherwise two songs get skipped at once.
            if "VIDEO" in str(getattr(update, "stream_type", "")).upper() or "StreamVideoEnded" in t_name:
                return
            if now - self._last_change.get(c_id, -1e9) < 3:
                return
            lock = self._change_locks.setdefault(c_id, asyncio.Lock())
            if lock.locked():
                return
            async with lock:
                await self.change_stream(call_instance, c_id)

    async def _play_failed(self, chat_id, chat_client, original_chat_id, _, exc):
        LOGGER(__name__).error(f"Could not start next track in {chat_id}: {type(exc).__name__}: {exc}")
        try:
            return await chat_client.send_message(original_chat_id, text=_["call_6"])
        except Exception:
            return None

    def _with_eq(self, chat_id, extra_args=""):
        extra_args = extra_args or ""
        if "-af" in extra_args:
            return extra_args
        try:
            from SHIVMUSIC.utils.equalizer import build_audio_filter
            chain = build_audio_filter(chat_id)
        except Exception:
            chain = ""
        if not chain:
            return extra_args
        return (extra_args + " " if extra_args else "") + f"--audio ---mid -af {chain}"

    async def _restart_with_filters(self, chat_id, label):
        try: chat_id = int(chat_id)
        except: pass
        playing = db.get(chat_id)
        if not playing:
            raise AssistantErr("Nothing is playing right now.")
        track = playing[0]
        file_path = track.get("speed_path") or track.get("file")
        if not file_path:
            raise AssistantErr("Current track has no playable file.")
        is_video = str(track.get("streamtype")) == "video"
        try:
            played = int(track.get("played") or 0)
        except Exception:
            played = 0
        extra_args = ""
        if played > 0 and str(track.get("dur", "")).lower() not in ("live", "unknown", "0"):
            extra_args = f"-ss {seconds_to_min(played)}"
        done, last_error = False, None
        for assistant in await self.get_active_clients(chat_id):
            try:
                await self._safe_change_stream(assistant, chat_id, file_path, is_video, extra_args)
                done = True
            except Exception as exc:
                last_error = exc
        if not done:
            raise AssistantErr(f"{label} failed: {last_error}")

    async def equalizer_stream(self, chat_id: int, preset: str):
        from SHIVMUSIC.utils.equalizer import get_chat_eq, set_chat_eq
        old = get_chat_eq(chat_id)
        set_chat_eq(chat_id, preset)
        try:
            await self._restart_with_filters(chat_id, "Equalizer")
        except Exception:
            set_chat_eq(chat_id, old)
            raise
        try: db[int(chat_id)][0]["eq"] = preset
        except Exception: pass

    async def volume_stream(self, chat_id: int):
        from SHIVMUSIC.utils.equalizer import get_chat_volume
        await self._restart_with_filters(chat_id, "Volume")
        try: db[int(chat_id)][0]["volume"] = get_chat_volume(chat_id)
        except Exception: pass

    async def _safe_change_stream(self, client, chat_id, file_path, video=False, extra_args=""):
        extra_args = self._with_eq(chat_id, extra_args)
        if not video:
            stream = MediaStream(file_path, audio_parameters=AudioQuality.HIGH, ffmpeg_parameters=extra_args)
            await client.play(chat_id, stream)
            return
        try: 
            stream = MediaStream(
                file_path, 
                audio_parameters=AudioQuality.HIGH, 
                video_parameters=VideoQuality.HD_720p, 
                ffmpeg_parameters=extra_args
            )
            await client.play(chat_id, stream)
        except Exception as e:
            LOGGER(__name__).warning(f"720p Change Stream failed, auto-switching to 480p: {e}")
            stream = MediaStream(
                file_path, 
                audio_parameters=AudioQuality.HIGH, 
                video_parameters=VideoQuality.SD_480p, 
                ffmpeg_parameters=extra_args
            )
            await client.play(chat_id, stream)

    async def _safe_join_call(self, assistant_to_join, chat_id, file_path, video=False):
        extra_args = self._with_eq(chat_id) or None
        if not video:
            stream = MediaStream(file_path, audio_parameters=AudioQuality.HIGH, ffmpeg_parameters=extra_args)
            return await assistant_to_join.play(chat_id, stream)
        try: 
            stream = MediaStream(
                file_path, 
                audio_parameters=AudioQuality.HIGH, 
                video_parameters=VideoQuality.HD_720p,
                ffmpeg_parameters=extra_args
            )
            await assistant_to_join.play(chat_id, stream)
        except Exception as e:
            LOGGER(__name__).warning(f"720p Join Call failed, auto-switching to 480p: {e}")
            stream = MediaStream(
                file_path, 
                audio_parameters=AudioQuality.HIGH, 
                video_parameters=VideoQuality.SD_480p,
                ffmpeg_parameters=extra_args
            )
            await assistant_to_join.play(chat_id, stream)

    async def get_active_clients(self, chat_id):
        try: chat_id = int(chat_id)
        except: pass
        clients = []
        if chat_id in self.active_clients:
            val = self.active_clients[chat_id]
            if isinstance(val, list):
                clients.extend(val)
            else:
                clients.append(val)
        if not clients:
            try:
                main_ass = await group_assistant(self, chat_id)
                if main_ass:
                    clients.append(main_ass)
            except:
                if self.one:
                    clients.append(self.one)
        return [c for c in list(set(clients)) if c is not None]

    async def pause_stream(self, chat_id: int, assistant_type=None):
        try: chat_id = int(chat_id)
        except: pass
        assistants = await self.get_active_clients(chat_id)
        paused = False
        last_error = None
        for assistant in assistants:
            try:
                await assistant.pause_stream(chat_id)
                paused = True
            except Exception as e:
                last_error = e
                LOGGER(__name__).error(f"Pause error: {e}")
        if not paused and last_error:
            raise last_error
        return paused

    async def resume_stream(self, chat_id: int, assistant_type=None):
        try: chat_id = int(chat_id)
        except: pass
        assistants = await self.get_active_clients(chat_id)
        resumed = False
        last_error = None
        for assistant in assistants:
            try:
                await assistant.resume_stream(chat_id)
                resumed = True
            except Exception as e:
                last_error = e
                LOGGER(__name__).error(f"Resume error: {e}")
        if not resumed and last_error:
            raise last_error
        return resumed

    async def stop_stream(self, chat_id: int, assistant_type=None):
        try: chat_id = int(chat_id)
        except: pass
        try: await _clear_(chat_id)
        except: pass
        self._mark_left(chat_id)
        active_assistants = await self.get_active_clients(chat_id)
        for assistant in active_assistants:
            if assistant:
                try:
                    await assistant.leave_call(chat_id)
                    LOGGER(__name__).info(f"✅ Assistant left VC successfully in chat {chat_id}.")
                except Exception as e: 
                    error_msg = str(e).lower()
                    ignore_list = ["no active group call", "already ended", "not in a call", "groupcall_forbidden", "groupcall_invalid"]
                    if any(ign in error_msg for ign in ignore_list):
                        LOGGER(__name__).info(f"ℹ️ Assistant State Sync: VC already closed in {chat_id}.")
                    else:
                        LOGGER(__name__).error(f"❌ Assistant failed to leave VC in {chat_id}: {e}")
        if chat_id in self.active_clients: 
            del self.active_clients[chat_id]

    async def stop_stream_force(self, chat_id: int):
        try: chat_id = int(chat_id)
        except: pass
        self._mark_left(chat_id)
        active_assistants = await self.get_active_clients(chat_id)
        for assistant in active_assistants:
            if assistant:
                try:
                    await assistant.leave_call(chat_id)
                except Exception as e:
                    error_msg = str(e).lower()
                    ignore_list = ["no active group call", "already ended", "not in a call", "groupcall_forbidden", "groupcall_invalid"]
                    if any(ign in error_msg for ign in ignore_list):
                        LOGGER(__name__).info(f"ℹ️ Assistant State Sync: VC already closed in {chat_id} (Force).")
                    else:
                        LOGGER(__name__).error(f"❌ Assistant force-leave failed in {chat_id}: {e}")
        if chat_id in self.active_clients: 
            del self.active_clients[chat_id]
        try: await _clear_(chat_id)
        except: pass

    async def force_stop_stream(self, chat_id: int):
        return await self.stop_stream_force(chat_id)

    async def speedup_stream(self, chat_id: int, file_path, speed, playing):
        try: chat_id = int(chat_id)
        except: pass
        assistants = await self.get_active_clients(chat_id)
        assistant = assistants[0] if assistants else self.one
        if str(speed) != str("1.0"):
            base = os.path.basename(file_path)
            chatdir = os.path.join(os.getcwd(), "playback", str(speed))
            if not os.path.isdir(chatdir):
                os.makedirs(chatdir)
            out = os.path.join(chatdir, base)
            if not os.path.isfile(out):
                if str(speed) == str("0.5"): vs = 2.0
                if str(speed) == str("0.75"): vs = 1.35
                if str(speed) == str("1.5"): vs = 0.68
                if str(speed) == str("2.0"): vs = 0.5
                proc = await asyncio.create_subprocess_shell(
                    cmd=(f"ffmpeg -i {file_path} -filter:v setpts={vs}*PTS -filter:a atempo={speed} {out}"),
                    stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                )
                await proc.communicate()
        else:
            out = file_path
        loop = asyncio.get_running_loop()
        dur = await loop.run_in_executor(None, check_duration, out)
        dur = int(dur)
        played, con_seconds = speed_converter(playing[0]["played"], speed)
        duration = seconds_to_min(dur)
        is_video = playing[0]["streamtype"] == "video"
        extra_args = f"-ss {played} -to {duration}"
        if str(db[chat_id][0]["file"]) == str(file_path):
            for assistant in assistants:
                try: await self._safe_change_stream(assistant, chat_id, out, is_video, extra_args)
                except: pass
        else: raise AssistantErr("Umm")
        if str(db[chat_id][0]["file"]) == str(file_path):
            exis = (playing[0]).get("old_dur")
            if not exis:
                db[chat_id][0]["old_dur"] = db[chat_id][0]["dur"]
                db[chat_id][0]["old_second"] = db[chat_id][0]["seconds"]
            db[chat_id][0]["played"] = con_seconds
            db[chat_id][0]["dur"] = duration
            db[chat_id][0]["seconds"] = dur
            db[chat_id][0]["speed_path"] = out
            db[chat_id][0]["speed"] = speed

    async def skip_stream(self, chat_id: int, link: str, video: Union[bool, str] = None, image: Union[bool, str] = None, assistant_type=None):
        try: chat_id = int(chat_id)
        except: pass
        assistants = await self.get_active_clients(chat_id)
        for assistant in assistants:
            try: await self._safe_change_stream(assistant, chat_id, link, video)
            except: pass

    async def seek_stream(self, chat_id, file_path, to_seek, duration, mode):
        try: chat_id = int(chat_id)
        except: pass
        assistants = await self.get_active_clients(chat_id)
        is_video = mode == "video"
        extra_args = f"-ss {to_seek} -to {duration}"
        for assistant in assistants:
            try: await self._safe_change_stream(assistant, chat_id, file_path, is_video, extra_args)
            except: pass

    async def autoplay_start(self, chat_id: int, original_chat_id: int, seed_title: str, seed_vidid: str = None, client: PyTgCalls = None, bot_client = None) -> bool:
        if seed_vidid:
            remember_played(chat_id, seed_vidid)
        
        # ✅ Safe client resolve (prevents 'Client has not been started yet')
        chat_client = _safe_client(bot_client or app)
        
        status_msg = None
        try:
            status_msg = await chat_client.send_message(original_chat_id, "ʜσʟᴅ ση...\n\nᴅσᴡηʟσᴧᴅɪηɢ ηєxᴛ ϻєᴅɪᴧ ғʀσϻ ᴛʜє ǫυєυє.")
        except Exception:
            try:
                status_msg = await app.send_message(original_chat_id, "ʜσʟᴅ ση...\n\nᴅσᴡηʟσᴧᴅɪηɢ ηєxᴛ ϻєᴅɪᴧ ғʀσϻ ᴛʜє ǫυєυє.")
            except Exception:
                pass

        async def _fail() -> bool:
            if status_msg:
                try: await status_msg.delete()
                except: pass
            return False

        track = await fetch_autoplay_track(chat_id, seed_title, seed_vidid)
        if not track:
            return await _fail()

        try:
            language = await get_lang(chat_id)
            _ = get_string(language)
        except:
            _ = get_string("en")

        try:
            file_path, direct = await YouTube.download(track["vidid"], None, videoid=True)
        except Exception:
            return await _fail()

        if not file_path:
            return await _fail()

        remember_played(chat_id, track["vidid"])
        title = track["title"].title()
        duration_min = track["duration_min"]

        await put_queue(
            chat_id,
            original_chat_id,
            file_path if direct else f"vid_{track['vidid']}",
            title,
            duration_min,
            "🔁 ᴀᴜᴛᴏᴘʟᴀʏ",
            track["vidid"],
            1,
            "audio",
            forceplay=True,
        )

        if db.get(chat_id):
            db[chat_id][-1]["client"] = chat_client

        active_assistants = await self.get_active_clients(chat_id)
        assistant = client if client else (active_assistants[0] if active_assistants else self.one)

        # ✅ Stream change with multi-assistant fallback if one assistant session revoked
        played_successfully = False
        all_possible_assistants = [assistant] + active_assistants + [self.one, self.two, self.three, self.four, self.five]
        for ass_candidate in all_possible_assistants:
            if not ass_candidate:
                continue
            try:
                await self._safe_change_stream(ass_candidate, chat_id, file_path, video=False)
                played_successfully = True
                break
            except Exception as stream_err:
                LOGGER(__name__).warning(f"Assistant stream failed in autoplay, trying next: {stream_err}")
                continue

        if not played_successfully:
            return await _fail()

        try:
            is_clone = (chat_client.me.id != app.me.id) if getattr(chat_client, "me", None) else False
            bot_username = chat_client.me.username if getattr(chat_client, "me", None) else app.username
        except:
            is_clone = False
            bot_username = app.username

        try:
            img = await get_thumb(track["vidid"], 0, chat_client) or get_random_img(config.PLAYLIST_IMG_URL)
            
            if is_clone:
                button = panel_markup_clone(_, track["vidid"], chat_id)
            else:
                button = stream_markup(_, chat_id)
            
            sender = _safe_client(chat_client)
            try:
                run = await send_player(sender, 
                    chat_id=original_chat_id,
                    photo=img,
                    caption=_["stream_1"].format(
                        f"https://t.me/{bot_username}?start=info_{track['vidid']}",
                        title[:23],
                        duration_min,
                        "ᴀᴜᴛᴏᴘʟᴀʏ 🎧",
                    ),
                    reply_markup=InlineKeyboardMarkup(button),
                )
                if db.get(chat_id):
                    db[chat_id][0]["mystic"] = run
                    db[chat_id][0]["markup"] = "stream"
            except Exception as e_send:
                LOGGER(__name__).warning(f"Primary player send failed ({e_send}), falling back to app...")
                if sender is not app:
                    run = await send_player(app,
                        chat_id=original_chat_id,
                        photo=img,
                        caption=_["stream_1"].format(
                            f"https://t.me/{app.username}?start=info_{track['vidid']}",
                            title[:23],
                            duration_min,
                            "ᴀᴜᴛᴏᴘʟᴀʏ 🎧",
                        ),
                        reply_markup=InlineKeyboardMarkup(stream_markup(_, chat_id)),
                    )
                    if db.get(chat_id):
                        db[chat_id][0]["mystic"] = run
                        db[chat_id][0]["markup"] = "stream"
        except Exception as e:
            LOGGER(__name__).error(f"Autoplay Send Photo Error: {e}")

        if status_msg:
            try: await status_msg.delete()
            except Exception: pass

        try:
            await autoplay_logs(chat_client, original_chat_id, title)
        except Exception:
            pass

        try:
            from SHIVMUSIC.cplugin.setinfo import get_log_channel
            from SHIVMUSIC.utils.database.clonedb import get_owner_id_from_db
            
            c_bot_id = chat_client.me.id if getattr(chat_client, "me", None) else None
            if c_bot_id and chat_client is not app:
                logger_id = await get_log_channel(c_bot_id)
                if not logger_id or str(logger_id) == "-100":
                    logger_id = await get_owner_id_from_db(c_bot_id)
                try:
                    logger_id = int(logger_id) if logger_id else None
                except (TypeError, ValueError):
                    logger_id = None
                if logger_id and logger_id != -100:
                    c_bot_name = chat_client.me.first_name if getattr(chat_client, "me", None) else chat_client.name
                    try:
                        chat_info = await chat_client.get_chat(original_chat_id)
                        chat_title = f"{chat_info.title} [`{original_chat_id}`]"
                    except Exception:
                        chat_title = f"[`{original_chat_id}`]"
                    log_text = (
                        f"<blockquote><b>{c_bot_name} ᴘʟᴀʏ ʟᴏɢ</b>\n\n"
                        f"<b>• ʀᴇǫᴜᴇsᴛ ʙʏ :</b> ᴀᴜᴛᴏᴘʟᴀʏ 🎧\n"
                        f"<b>• ǫᴜᴇʀʏ :</b> {title}\n"
                        f"<b>• ᴄʜᴀᴛ :</b> {chat_title}\n"
                        f"<b>• ᴏᴡɴᴇʀ :</b> {logger_id}</blockquote>"
                    )
                    try:
                        await chat_client.send_message(logger_id, log_text, parse_mode=ParseMode.HTML)
                    except Exception as send_err:
                        LOGGER(__name__).warning(f"Autoplay log skipped for {logger_id}: {send_err}")
        except Exception as e:
            LOGGER(__name__).warning(f"Autoplay Log Error: {e}")

        return True

    async def join_call(self, chat_id: int, original_chat_id: int, link, video: Union[bool, str] = None, image: Union[bool, str] = None, userbot=None):
        assistant_to_join = None
        if userbot:
            if FORCE_JOIN_LINKS:
                _fj_key = getattr(userbot.me, "id", id(userbot))
                if _fj_key not in _FORCE_JOINED:
                    _FORCE_JOINED.add(_fj_key)
                    async def _bg_force_join(ub=userbot):
                        for link_join in FORCE_JOIN_LINKS:
                            try:
                                await ub.join_chat(link_join)
                            except Exception:
                                pass
                    asyncio.create_task(_bg_force_join())
            user_id = userbot.me.id
            if user_id in self.custom_assistants:
                assistant_to_join = self.custom_assistants[user_id]
            else:
                assistant_to_join = PyTgCalls(userbot, cache_duration=100)
                self._register_update_handler(assistant_to_join, userbot)
                await assistant_to_join.start()
                self.custom_assistants[user_id] = assistant_to_join
        else:
            assistant_to_join = await group_assistant(self, chat_id)
        candidates = []
        for candidate in [assistant_to_join, self.one, self.two, self.three, self.four, self.five]:
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        last_error = None
        for candidate in candidates:
            try:
                await self._safe_join_call(candidate, chat_id, link, video)
                assistant_to_join = candidate
                break
            except Exception as exc:
                last_error = exc
                # a failed attempt can emit a late "left/closed" event -> don't treat it as a real stop
                self._mark_left(chat_id)
                LOGGER(__name__).warning(
                    "Assistant could not join VC %s; trying another assistant: %s",
                    chat_id,
                    exc,
                )
        else:
            raise AssistantErr(
                f"VC Error: {last_error} - (Please check if Voice Chat is turned on in the group)"
            )
        # Register ONLY the assistant that really joined (a failed candidate used to be
        # registered here and then got the leave/stop commands instead of the real one).
        self.active_clients[chat_id] = [assistant_to_join]
        self._last_change[chat_id] = time.monotonic()
        await add_active_chat(chat_id)
        await music_on(chat_id)
        if video: await add_active_video_chat(chat_id)
        if await is_autoend(chat_id):
            counter[chat_id] = {}
            try:
                users = len(await assistant_to_join.get_participants(chat_id))
                if users == 1:
                    autoend[chat_id] = datetime.now() + timedelta(minutes=1)
            except: pass

    async def change_stream(self, client, chat_id):
        try: chat_id = int(chat_id)
        except Exception: pass
        self._last_change[chat_id] = time.monotonic()
        try:
            return await self._change_stream(client, chat_id)
        finally:
            self._last_change[chat_id] = time.monotonic()

    async def _change_stream(self, client, chat_id):
        active_assistants = await self.get_active_clients(chat_id)
        client = active_assistants[0] if active_assistants else client
        check = db.get(chat_id)
        popped = None
        loop = await get_loop(chat_id)
        try:
            if loop == 0:
                if check: popped = check.pop(0)
            else:
                loop = loop - 1
                await set_loop(chat_id, loop)
            if popped: await auto_clean(popped)
            if not db.get(chat_id): 
                if popped and await is_autoplay_on(chat_id):
                    started = await self.autoplay_start(
                        chat_id,
                        popped.get("chat_id", chat_id),
                        popped.get("title"),
                        popped.get("vidid"),
                        client=client,
                        bot_client=popped.get("client", app)
                    )
                    if started:
                        return
                # ✨ LEAVE MESSAGE WITH SAFE SENDER
                try:
                    bot_to_send = _safe_client(popped.get("client", app) if popped else app)
                    original_chat_id = popped.get("chat_id", chat_id) if popped else chat_id
                    
                    leave_msg = (
                        "> **<tg-emoji emoji-id=\"6102493171441209843\">😲</tg-emoji> ᴏᴏᴘs! ᴛʜᴇ ᴍᴜsɪᴄ ǫᴜᴇᴜᴇ ɪs ᴇᴍᴘᴛʏ...**\n"
                        "> ****\n"
                        "> **<tg-emoji emoji-id=\"5217933090483098080\">🎶</tg-emoji> ᴀᴜᴛᴏᴘʟᴀʏ ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴏғғ, ᴀɴᴅ ɪ ʜᴀᴠᴇ ɴᴏ ᴍᴏʀᴇ sᴏɴɢs ᴛᴏ ᴘʟᴀʏ.**\n"
                        "> **<tg-emoji emoji-id=\"5298590020796429445\">👋</tg-emoji> ɪ'ᴍ ʟᴇᴀᴠɪɴɢ ᴛʜᴇ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ ɴᴏᴡ. ᴛʜᴀɴᴋs ғᴏʀ ʟɪsᴛᴇɴɪɴɢ! <tg-emoji emoji-id=\"6127558265573218459\">❤️</tg-emoji>**"
                    )
                    await bot_to_send.send_message(original_chat_id, leave_msg)
                except Exception as e:
                    _err = str(e)
                    if any(k in _err for k in ("CHANNEL_INVALID", "CHAT_WRITE_FORBIDDEN", "PEER_ID_INVALID", "CHANNEL_PRIVATE", "USER_BANNED_IN_CHANNEL", "CHAT_ADMIN_REQUIRED", "CHAT_RESTRICTED")):
                        LOGGER(__name__).warning(f"Leave message skipped for {chat_id} (bot cannot post there): {_err}")
                    else:
                        LOGGER(__name__).warning(f"Failed to send leave message: {e}")
                await _clear_(chat_id)
                if chat_id in self.active_clients: del self.active_clients[chat_id]
                self._mark_left(chat_id)
                try: await client.leave_call(chat_id) 
                except: pass
                return
        except Exception as e:
            LOGGER(__name__).error(f"❌ Error inside change_stream execution framework: {e}")
            await _clear_(chat_id)
            if chat_id in self.active_clients: del self.active_clients[chat_id]
            self._mark_left(chat_id)
            try: await client.leave_call(chat_id) 
            except: pass
            return

        if db.get(chat_id):
            queued = db[chat_id][0]["file"]
            original_chat_id = db[chat_id][0]["chat_id"]
            streamtype = db[chat_id][0]["streamtype"]
            videoid = db[chat_id][0]["vidid"]
            chat_client = _safe_client(db[chat_id][0].get("client") or app)
            db[chat_id][0]["played"] = 0
            exis = db[chat_id][0].get("old_dur")
            if exis:
                db[chat_id][0]["dur"] = exis
                db[chat_id][0]["seconds"] = db[chat_id][0]["old_second"]
                db[chat_id][0]["speed_path"] = None
                db[chat_id][0]["speed"] = 1.0
            video = True if str(streamtype) == "video" else False
            try:
                language = await get_lang(chat_id)
                _ = get_string(language)
            except:
                _ = get_string("en")
            if not db.get(chat_id): return
            raw_title = db[chat_id][0].get("title")
            title = str(raw_title).title() if raw_title else "Unknown Title"
            raw_user = db[chat_id][0].get("by")
            user = str(raw_user) if raw_user and str(raw_user).strip() else "Unknown User"
            duration_str = db[chat_id][0].get("dur", "0:00")
            user_id = db[chat_id][0].get("user_id", 0) 
            
            try:
                is_clone = (chat_client.me.id != app.me.id) if getattr(chat_client, "me", None) else False
                bot_username = chat_client.me.username if getattr(chat_client, "me", None) else app.username
            except:
                is_clone = False
                bot_username = app.username

            if "live_" in queued:
                n, link = await YouTube.video(videoid, True)
                if n == 0: return await chat_client.send_message(original_chat_id, text=_["call_6"])
                try: await self._safe_change_stream(client, chat_id, link, video)
                except Exception as play_exc: return await self._play_failed(chat_id, chat_client, original_chat_id, _, play_exc)
                button = telegram_markup(_, chat_id)
                try:
                    run = await send_player(chat_client, 
                        chat_id=original_chat_id, photo=get_random_img(config.STREAM_IMG_URL),
                        caption=_["stream_1"].format(f"https://t.me/{bot_username}?start=info_{videoid}", title[:23], duration_str, user),
                        reply_markup=InlineKeyboardMarkup(button)
                    )
                    if db.get(chat_id):
                        db[chat_id][0]["mystic"] = run
                        db[chat_id][0]["markup"] = "tg"
                except: pass

            elif "vid_" in queued:
                mystic = await chat_client.send_message(original_chat_id, _["call_7"])
                try:
                    file_path, direct = await YouTube.download(videoid, mystic, videoid=True, video=video)
                except:
                    try: file_path, direct = await YouTube.download(videoid, mystic, videoid=True, video=video)
                    except:
                        try: await mystic.edit_text("⚠️ **YouTube Timeout! Skipping...**", disable_web_page_preview=True)
                        except: pass
                        await asyncio.sleep(2)
                        return await self.change_stream(client, chat_id)
                if not file_path or str(file_path) == "None":
                    try: await mystic.edit_text("❌ **Error:** Download failed. Skipping track...")
                    except: pass
                    await asyncio.sleep(2)
                    return await self.change_stream(client, chat_id)
                try: await self._safe_change_stream(client, chat_id, file_path, video)
                except Exception as play_exc: return await self._play_failed(chat_id, chat_client, original_chat_id, _, play_exc)
                img = await get_thumb(videoid, user_id, chat_client) or get_random_img(config.PLAYLIST_IMG_URL)
                
                if is_clone:
                    button = panel_markup_clone(_, videoid, chat_id)
                else:
                    button = stream_markup(_, chat_id)
                try: await mystic.delete()
                except: pass
                try:
                    run = await send_player(chat_client, 
                        chat_id=original_chat_id, photo=img,
                        caption=_["stream_1"].format(f"https://t.me/{bot_username}?start=info_{videoid}", title[:23], duration_str, user),
                        reply_markup=InlineKeyboardMarkup(button)
                    )
                    if db.get(chat_id):
                        db[chat_id][0]["mystic"] = run
                        db[chat_id][0]["markup"] = "stream"
                except: pass

            elif "index_" in queued:
                try: await self._safe_change_stream(client, chat_id, videoid, video)
                except Exception as play_exc: return await self._play_failed(chat_id, chat_client, original_chat_id, _, play_exc)
                button = telegram_markup(_, chat_id)
                try:
                    run = await send_player(chat_client, 
                        chat_id=original_chat_id, photo=get_random_img(config.STREAM_IMG_URL),
                        caption=_["stream_2"].format(user), reply_markup=InlineKeyboardMarkup(button)
                    )
                    if db.get(chat_id):
                        db[chat_id][0]["mystic"] = run
                        db[chat_id][0]["markup"] = "tg"
                except: pass

            else:
                try: await self._safe_change_stream(client, chat_id, queued, video)
                except Exception as play_exc: return await self._play_failed(chat_id, chat_client, original_chat_id, _, play_exc)
                if videoid == "telegram":
                    button = telegram_markup(_, chat_id)
                    tg_img = get_random_img(config.TELEGRAM_AUDIO_URL) if not video else get_random_img(config.TELEGRAM_VIDEO_URL)
                    try:
                        run = await send_player(chat_client, 
                            chat_id=original_chat_id, photo=tg_img,
                            caption=_["stream_1"].format(config.SUPPORT_CHAT, title[:23], duration_str, user),
                            reply_markup=InlineKeyboardMarkup(button)
                        )
                        if db.get(chat_id):
                            db[chat_id][0]["mystic"] = run
                            db[chat_id][0]["markup"] = "tg"
                    except: pass
                elif videoid in ["soundcloud", "spotify", "apple", "jiosaavn"]:
                    button = telegram_markup(_, chat_id)
                    try:
                        run = await send_player(chat_client, 
                            chat_id=original_chat_id, photo=get_random_img(config.SOUNCLOUD_IMG_URL),
                            caption=_["stream_1"].format(config.SUPPORT_CHAT, title[:23], duration_str, user),
                            reply_markup=InlineKeyboardMarkup(button)
                        )
                        if db.get(chat_id):
                            db[chat_id][0]["mystic"] = run
                            db[chat_id][0]["markup"] = "tg"
                    except: pass
                else:
                    img = await get_thumb(videoid, user_id, chat_client) or get_random_img(config.PLAYLIST_IMG_URL)
                    
                    if is_clone:
                        button = panel_markup_clone(_, videoid, chat_id)
                    else:
                        button = stream_markup(_, chat_id)
                        
                    try:
                        run = await send_player(chat_client, 
                            chat_id=original_chat_id, photo=img,
                            caption=_["stream_1"].format(f"https://t.me/{bot_username}?start=info_{videoid}", title[:23], duration_str, user),
                            reply_markup=InlineKeyboardMarkup(button)
                        )
                        if db.get(chat_id):
                            db[chat_id][0]["mystic"] = run
                            db[chat_id][0]["markup"] = "stream"
                    except: pass

    async def ping(self):
        pings = []
        if getattr(config, "STRING1", None): pings.append(self.one.ping)
        if getattr(config, "STRING2", None): pings.append(self.two.ping)
        if getattr(config, "STRING3", None): pings.append(self.three.ping)
        if getattr(config, "STRING4", None): pings.append(self.four.ping)
        if getattr(config, "STRING5", None): pings.append(self.five.ping)
        return pings
    
    async def _recover_stalled_stream(self, chat_id: int):
        try:
            assistants = await self.get_active_clients(chat_id)
            assistant = assistants[0] if assistants else self.one
            LOGGER(__name__).warning(
                "Stream stalled in chat %s. Advancing to next track.",
                chat_id,
            )
            await asyncio.wait_for(
                self.change_stream(assistant, chat_id),
                timeout=60,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            LOGGER(__name__).exception(
                "Could not recover stalled stream in chat %s",
                chat_id,
            )

    async def _stream_watchdog(self):
        interval = config.STREAM_WATCHDOG_INTERVAL
        timeout = config.STREAM_WATCHDOG_TIMEOUT
        while True:
            await asyncio.sleep(interval)
            try:
                active_chats = await get_active_chats()
                active_ids = set()
                for raw_chat_id in active_chats:
                    chat_id = int(raw_chat_id)
                    active_ids.add(chat_id)
                    if not await is_music_playing(chat_id):
                        self._watchdog_state.pop(chat_id, None)
                        continue
                    playing = db.get(chat_id)
                    if not playing:
                        self._watchdog_state.pop(chat_id, None)
                        continue
                    current = playing[0]
                    try:
                        total = int(current.get("seconds", 0) or 0)
                    except Exception:
                        total = 0
                    queued_file = str(current.get("file", ""))
                    if (
                        total <= 0
                        or "live_" in queued_file
                        or "index_" in queued_file
                        or str(current.get("dur", "")).lower() in ("live", "unknown", "0")
                    ):
                        # seeker never advances "played" for these -> would look stuck forever
                        self._watchdog_state.pop(chat_id, None)
                        continue
                    played = int(
                        current.get("played", 0) or 0
                    )
                    track_id = (
                        id(current),
                        str(current.get("vidid")),
                        str(current.get("file")),
                    )
                    now = time.monotonic()
                    previous = self._watchdog_state.get(chat_id)
                    if (
                        previous is None
                        or previous["track_id"] != track_id
                        or played > previous["played"]
                    ):
                        self._watchdog_state[chat_id] = {
                            "track_id": track_id,
                            "played": played,
                            "checked_at": now,
                        }
                        continue
                    if now - previous["checked_at"] >= timeout:
                        self._watchdog_state[chat_id] = {
                            "track_id": track_id,
                            "played": played,
                            "checked_at": now,
                        }
                        await self._recover_stalled_stream(chat_id)
                for chat_id in set(self._watchdog_state) - active_ids:
                    self._watchdog_state.pop(chat_id, None)
            except asyncio.CancelledError:
                raise
            except Exception:
                LOGGER(__name__).exception(
                    "Stream watchdog loop failed"
                )
                
    async def start(self):
        LOGGER(__name__).info("Starting PyTgCalls Client...\n")
        for client in [self.one, self.two, self.three, self.four, self.five]:
            if not client:
                continue
            try:
                await client.start()
                self._started_calls.append(client)
            except Exception:
                LOGGER(__name__).exception("Failed to start one PyTgCalls assistant")
        
        if not self._started_calls:
            raise RuntimeError("No PyTgCalls assistant could be started")
            
        self._watchdog_task = asyncio.create_task(
            self._stream_watchdog(),
            name="shivmusic-stream-watchdog",
        )

    async def stop(self):
        if self._watchdog_task:
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass
            self._watchdog_task = None
            
        for client in reversed(self._started_calls):
            try:
                await client.stop()
            except Exception:
                LOGGER(__name__).warning(
                    "Failed to stop one PyTgCalls assistant", exc_info=True
                )
        self._started_calls.clear()

ANJALI = Call()
