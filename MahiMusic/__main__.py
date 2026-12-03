import asyncio
try:
    # Raise the open-file limit so many sockets do not hit
    # "[Errno 24] Too many open files" (Linux/VPS only).
    import resource

    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    _target = 65535 if _hard == resource.RLIM_INFINITY else min(65535, _hard)
    if _soft < _target:
        resource.setrlimit(resource.RLIMIT_NOFILE, (_target, _hard))
except Exception:
    pass
import importlib
import os
import glob
import shutil
import sys

from ftmgram import idle
import config
from MahiMusic import LOGGER, app, userbot
from MahiMusic.core.call import MAHIMUSIC
from MahiMusic.error_logger import report_exception
from MahiMusic.utils.cleaner import start_cleaner
from MahiMusic.misc import sudo
from MahiMusic.plugins import ALL_MODULES
from MahiMusic.utils.database import get_banned_users, get_gbanned, load_autoplay_cache
from MahiMusic.plugins.tools.clone import restart_bots
from config import BANNED_USERS


# ==========================================
# 🧹 CACHE SWEEPER: Start hone se pehle kachra saaf karega
# ==========================================
def clear_all_caches():
    LOGGER(__name__).info("🧹 Sweeping old temporary files...")

    directories_to_clean = [
        "downloads", 
        "cache",
        "playback"
    ]

    file_patterns = ["vid_*.mp4", "vid_*.m4a", "vid_*.webm", "*.webm", "*.mp4"]

    cleaned_count = 0

    for pattern in file_patterns:
        for file in glob.glob(pattern):
            try:
                os.remove(file)
                cleaned_count += 1
            except:
                pass

    for directory in directories_to_clean:
        if os.path.exists(directory):
            for filename in os.listdir(directory):
                filepath = os.path.join(directory, filename)
                try:
                    if os.path.isfile(filepath):
                        os.remove(filepath)
                        cleaned_count += 1
                    elif os.path.isdir(filepath):
                        shutil.rmtree(filepath)
                except Exception as e:
                    LOGGER(__name__).warning(f"Could not remove {filepath}: {e}")

    if cleaned_count > 0:
        LOGGER(__name__).info(f"✅ Successfully swept {cleaned_count} leftover temporary files.")
    else:
        LOGGER(__name__).info("✅ Server storage is already clean.")

clear_all_caches()
# ==========================================


async def _run_application():
    if not config.STRING1:
        LOGGER(__name__).error("String Session not filled, please Provide a valid session.")
        exit()
    await sudo()
    await load_autoplay_cache()   # autoplay ON/OFF buttons must be right after a restart
    try:
        users = await get_gbanned()
        for user_id in users:
            BANNED_USERS.add(user_id)
        users = await get_banned_users()
        for user_id in users:
            BANNED_USERS.add(user_id)
    except:
        pass
    await app.start()
    for all_module in ALL_MODULES:
        importlib.import_module("MahiMusic.plugins" + all_module)
    LOGGER("MahiMusic.plugins").info("𝐀𝐥𝐥 𝐅𝐞𝐚𝐭𝐮𝐫𝐞𝐬 𝐋𝐨𝐚𝐝𝐞𝐝 𝐁𝐚𝐛𝐲🥳...")
    try:
        from MahiMusic.utils.session_store import get_saved_session

        saved_s1 = await get_saved_session(1)
        if saved_s1:
            userbot.set_assistant_session(1, saved_s1)
            MAHIMUSIC.rebind_assistant_one()
    except Exception:
        LOGGER("MahiMusic").warning("Could not load saved assistant session from DB", exc_info=True)
    await MAHIMUSIC.start()
    await userbot.start()
    from MahiMusic.core.userbot import assistants as _active_assistants

    if not _active_assistants:
        LOGGER("MahiMusic").warning(
            "Bot is in ADMIN-ONLY mode (no active assistant session). Send /login in bot DM."
        )
        try:
            await app.send_message(
                config.OWNER_ID,
                "⚠️ <b>Assistant session missing or expired!</b>\n\n"
                "Bot abhi <b>Admin-Only Mode</b> me chal raha hai (normal users ko koi reply nahi milega).\n"
                "Session login karne ke liye yahan <code>/login</code> ya <code>/setsession &lt;string&gt;</code> bhejo.",
            )
        except Exception:
            pass
    try:
        from MahiMusic.utils.session_store import get_saved_session_by_key, save_session_by_key

        if not await get_saved_session_by_key("POSES_PREVIEW_V1"):
            for path, cap in (
                ("MahiMusic/assets/poses/pose_original.jpg", "📌 <b>Old / Reference Photo</b>"),
                ("MahiMusic/assets/poses/pose_start.jpg", "✨ <b>New Pose 1 — Start / Welcome</b> (headphones around neck)"),
                ("MahiMusic/assets/poses/pose_help.jpg", "✨ <b>New Pose 2 — Help</b> (chin on hand, gentle smile)"),
                ("MahiMusic/assets/poses/pose_ping.jpg", "✨ <b>New Pose 3 — Ping / Stats</b> (peace sign)"),
            ):
                await app.send_photo(config.OWNER_ID, photo=path, caption=cap)
            await save_session_by_key("POSES_PREVIEW_V1", "sent")
    except Exception:
        pass
    # Start every saved clone bot (up to CLONE_LIMIT, default 1000)
    try:
        await restart_bots()
    except Exception:
        LOGGER("MahiMusic").warning("Could not restart clone bots", exc_info=True)
    start_cleaner()               # wipes thumbnails / downloads every 2h + logger report
    try:
        # Do not require a live voice chat in the logger group during boot.
        pass
    except Exception:
        LOGGER("MahiMusic").error(
            "𝗣𝗹𝗭 𝗦𝗧𝗔𝗥𝗧 𝗬𝗢𝗨𝗥 𝗟𝗢𝗚 𝗚𝗥𝗢𝗨𝗣 𝗩𝗢𝗜𝗖𝗘𝗖𝗛𝗔𝗧\𝗖𝗛𝗔𝗡𝗡𝗘𝗟\n\n𝗠𝗨𝗦𝗜𝗖 𝗕𝗢𝗧 𝗦𝗧𝗢𝗣........"
        )
        exit()
    except:
        pass
    
    # 🟢 ERROR FIXED: Removed 'await MAHIMUSIC.decorators()' because handlers are now auto-initialized inside call.py
    
    LOGGER("MahiMusic").info(
        "╔═════ஜ۩۞۩ஜ════╗\n  ☠︎︎ Mahi Music ☠︎︎\n╚═════ஜ۩۞۩ஜ════╝"
    )
    await idle()
    await app.stop()
    await MAHIMUSIC.stop()
    await userbot.stop()
    LOGGER("MahiMusic").info("𝗦𝗧𝗢𝗣 𝗠𝗨𝗦𝗜𝗖🎻 𝗕𝗢𝗧..")


def _ensure_child_watcher():
    """Ensure asyncio subprocesses (used by py-tgcalls/ffmpeg) have a valid child watcher on Linux."""
    if sys.platform == "win32":
        return
    policy = asyncio.get_event_loop_policy()
    try:
        watcher = policy.get_child_watcher()
    except NotImplementedError:
        default_policy = asyncio.DefaultEventLoopPolicy()
        policy.get_child_watcher = default_policy.get_child_watcher
        policy.set_child_watcher = default_policy.set_child_watcher
        watcher = policy.get_child_watcher()
    try:
        watcher.attach_loop(asyncio.get_running_loop())
    except Exception:
        pass


async def init():
    """Run the application and report fatal startup/runtime failures."""
    _ensure_child_watcher()
    try:
        await _run_application()
    except asyncio.CancelledError:
        raise
    except BaseException as exception:
        await report_exception(
            app,
            exception,
            context="Application startup/runtime",
        )
        raise


if __name__ == "__main__":
    # Keep the event loop used by Pyrogram clients created during import.
    # asyncio.run() creates a second loop and causes:
    # "got Future attached to a different loop".
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    _ensure_child_watcher()
    loop.run_until_complete(init())