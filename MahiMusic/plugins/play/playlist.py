"""Playlist commands for the MAIN bot (clones use MahiMusic/cplugin/playlist.py).

/createplaylist /deleteplaylist /addtoplaylist /removefromplaylist /playlistinfo
/myplaylists  +  /playplaylist (plays a saved playlist in the group's voice chat)
The logic lives in MahiMusic/utils/playlist.py (shared with the clones).
"""
from ftmgram import filters
from ftmgram.errors import MessageIdInvalid

from MahiMusic import LOGGER, app
from MahiMusic.plugins.play.play import VC_OFF_MSG, god_mode_filter, is_vc_off
from MahiMusic.utils.decorators.play import PlayWrapper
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
from MahiMusic.utils.stream.stream import stream
from config import BANNED_USERS

PREFIXES = ["/", "!", "."]


@app.on_message(filters.command(["createplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def create_playlist_cmd(client, message):
    await cmd_create(client, message)


@app.on_message(filters.command(["deleteplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def delete_playlist_cmd(client, message):
    await cmd_delete(client, message)


@app.on_message(filters.command(["addtoplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def add_to_playlist_cmd(client, message):
    await cmd_add(client, message)


@app.on_message(filters.command(["removefromplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def remove_from_playlist_cmd(client, message):
    await cmd_remove(client, message)


@app.on_message(filters.command(["playlistinfo"], prefixes=PREFIXES) & ~BANNED_USERS)
async def playlist_info_cmd(client, message):
    await cmd_info(client, message)


@app.on_message(filters.command(["myplaylists", "myplaylist"], prefixes=PREFIXES) & ~BANNED_USERS)
async def my_playlists_cmd(client, message):
    await cmd_my(client, message)


@app.on_callback_query(filters.regex(r"^plst_") & ~BANNED_USERS)
async def playlist_cb(client, cq):
    await playlist_callback(client, cq)


@app.on_message(
    filters.command(["playplaylist", "playplaylistforce"], prefixes=PREFIXES)
    & filters.group
    & ~BANNED_USERS
    & god_mode_filter
)
@PlayWrapper
async def play_playlist_cmd(client, message, _, chat_id, video, channel, playmode, url, fplay):
    if not message.from_user:
        return
    # `playplaylistforce` -> stop the current stream and play the playlist right away
    force = bool(message.command and message.command[0].lower().endswith("force"))
    pl, ids = await pick_playlist_for_play(message)
    if not pl:
        return
    mystic = await message.reply_text(fancy("Loading your playlist..."))
    try:
        await stream(
            _,
            mystic,
            message.from_user.id,
            ids,
            chat_id,
            message.from_user.mention,
            message.chat.id,
            video=video,
            streamtype="playlist",
            spotify=None,
            forceplay=True if (force or fplay) else None,
        )
    except Exception as e:
        if is_vc_off(e):
            try:
                return await mystic.edit_text(VC_OFF_MSG)
            except MessageIdInvalid:
                return await message.reply_text(VC_OFF_MSG)
        ex_type = type(e).__name__
        if ex_type == "AssistantErr":
            err = e
        else:
            err = _["general_2"].format(ex_type)
            LOGGER(__name__).error(ex_type, exc_info=True)
        return await mystic.edit_text(err)
