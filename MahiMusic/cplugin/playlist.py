"""Playlist commands for CLONE bots (main bot uses MahiMusic/plugins/play/playlist.py).

Playlists are stored per user, so a playlist made on the main bot also works on every clone.
"""
from pyrogram import Client, filters
from pyrogram.errors import MessageIdInvalid

from MahiMusic.cplugin.play import (
    VC_OFF_MSG,
    god_mode_filter,
    is_vc_off,
    stream as clone_stream,
)
from MahiMusic.utils.database import get_assistant
from MahiMusic.utils.decorators.play import CPlayWrapper
from MahiMusic.utils.playlist import (
    cmd_add,
    cmd_create,
    cmd_delete,
    cmd_info,
    cmd_my,
    cmd_remove,
    pick_playlist_for_play,
    playlist_callback,
)
from MahiMusic.utils.roohi import fancy
from config import BANNED_USERS

PREFIXES = ["/", "!", "."]


@Client.on_message(filters.command(["createplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_create_playlist(client, message):
    await cmd_create(client, message)


@Client.on_message(filters.command(["deleteplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_delete_playlist(client, message):
    await cmd_delete(client, message)


@Client.on_message(filters.command(["addtoplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_add_to_playlist(client, message):
    await cmd_add(client, message)


@Client.on_message(filters.command(["removefromplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_remove_from_playlist(client, message):
    await cmd_remove(client, message)


@Client.on_message(filters.command(["playlistinfo"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_playlist_info(client, message):
    await cmd_info(client, message)


@Client.on_message(filters.command(["myplaylists", "myplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def c_my_playlists(client, message):
    await cmd_my(client, message)


@Client.on_callback_query(filters.regex(r"^plst_") & ~BANNED_USERS)
async def c_playlist_cb(client, cq):
    await playlist_callback(client, cq)


@Client.on_message(
    filters.command(["playplaylist", "playplaylistforce"], prefixes=PREFIXES)
    & filters.group
    & ~BANNED_USERS
    & god_mode_filter
)
@CPlayWrapper
async def c_play_playlist(client, message, _, chat_id, video, channel, playmode, url, fplay):
    if not message.from_user:
        return
    force = bool(message.command and message.command[0].lower().endswith("force"))
    pl, ids = await pick_playlist_for_play(message)
    if not pl:
        return

    # same assistant selection as the clone /play command
    userbot = None
    assistant = getattr(client, "assistant", None)
    if assistant:
        try:
            if not assistant.is_connected:
                await assistant.start()
            await assistant.get_me()
            userbot = assistant
        except Exception:
            client.assistant = None
    if userbot is None:
        userbot = await get_assistant(chat_id)

    mystic = await message.reply_text(fancy("Loading your playlist..."))
    try:
        await clone_stream(
            client,
            _,
            mystic,
            message.from_user.id,
            ids,
            chat_id,
            message.from_user.mention,
            message.chat.id,
            video,
            streamtype="playlist",
            spotify=None,
            forceplay=True if (force or fplay) else None,
            userbot=userbot,
        )
    except Exception as e:
        if is_vc_off(e):
            try:
                return await mystic.edit_text(VC_OFF_MSG)
            except MessageIdInvalid:
                return await message.reply_text(VC_OFF_MSG)
        try:
            return await mystic.edit_text(f"❌ {fancy('Stream error')} : <code>{type(e).__name__}</code>")
        except Exception:
            return
