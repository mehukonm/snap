"""Personal playlists (main bot + every clone share the same logic & database).

Commands
    /createplaylist <name>                    create a new playlist
    /deleteplaylist <name | no>               delete a playlist (asks for confirmation)
    /addtoplaylist <name> <song / link>       add a song (youtube link, search text or a youtube
                                              playlist link). In a group with no song given it adds
                                              the track that is playing right now.
    /removefromplaylist <name> <no / 2-5>     remove tracks by number or range
    /playlistinfo <name | no>                 show the tracks (paged) of a playlist
    /myplaylists                              list all of your playlists
    /playplaylist <name | no>                 (group) queue a whole playlist in the voice chat

A playlist can be addressed by its name (spaces allowed) or by its number from /myplaylists.
Playlists belong to the user, so the same playlist works in every group and in every clone.
"""
import asyncio
import html
import time
from datetime import datetime
from typing import List, Optional, Tuple

from bson import ObjectId
from ftmgram.errors import MessageNotModified
from ftmgram.types import InlineKeyboardMarkup

import config
from MahiMusic.core.mongo import mongodb
from MahiMusic.utils.roohi import btn, fancy

playlistsdb = mongodb.user_playlists

MAX_PLAYLISTS = int(getattr(config, "PLAYLIST_MAX_PER_USER", 20))
MAX_TRACKS = int(getattr(config, "PLAYLIST_MAX_TRACKS", 100))
NAME_MAX = 32
PAGE_SIZE = 10

LINE = "━━━━━━━━━━━━━━━━━━"


# ------------------------------------------------------------------ helpers
def _esc(text, limit=None) -> str:
    text = html.escape(str(text or ""), quote=False)
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _secs(value) -> int:
    try:
        return sum(int(x) * 60 ** i for i, x in enumerate(reversed(str(value).split(":"))))
    except Exception:
        return 0


def fmt_time(seconds: int) -> str:
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def total_time(tracks) -> str:
    return fmt_time(sum(_secs(t.get("dur")) for t in tracks))


def _head(title: str) -> str:
    return f"⊚ <b><u>{fancy(title)} :</u></b>"


def _note(icon: str, text: str) -> str:
    return f"{icon} <b>{text}</b>"


def _usage(cmd: str, example: str, what: str) -> str:
    return (
        f"{_head('Usage')}\n\n"
        f"<blockquote><b>{fancy(what)}</b></blockquote>\n"
        f"<blockquote>➻ <code>/{cmd} {example}</code></blockquote>"
    )


def _arg(message) -> str:
    """Everything after the command (keeps spaces / unicode)."""
    try:
        parts = (message.text or message.caption or "").split(None, 1)
        return parts[1].strip() if len(parts) > 1 else ""
    except Exception:
        return ""


async def _reply(message, text, **kw):
    """reply_text that survives the command message being deleted already (play wrappers delete it)."""
    try:
        return await message.reply_text(text, quote=True, disable_web_page_preview=True, **kw)
    except Exception:
        return await message.reply_text(text, quote=False, disable_web_page_preview=True, **kw)


def _clean_name(name: str) -> str:
    name = " ".join(str(name or "").replace("\n", " ").split())
    return name.strip("\"'“”‘’ ")[:NAME_MAX]


# ------------------------------------------------------------------ database
async def get_playlists(user_id: int) -> List[dict]:
    return [p async for p in playlistsdb.find({"user_id": int(user_id)}).sort("created", 1)]


async def get_playlist_by_id(oid) -> Optional[dict]:
    try:
        return await playlistsdb.find_one({"_id": ObjectId(str(oid))})
    except Exception:
        return None


async def find_playlist(user_id: int, text: str) -> Tuple[Optional[dict], str]:
    """Match `text` against the user's playlists.

    Order: longest playlist name that `text` starts with  ->  playlist number.
    Returns (playlist or None, remaining text).
    """
    text = (text or "").strip()
    if not text:
        return None, ""
    lists = await get_playlists(user_id)
    low = text.lower().lstrip("\"'“”‘’")
    best = None
    for pl in lists:
        key = pl["key"]
        if low == key or low.startswith(key + " ") or low.startswith(key + "\"") or low.startswith(key + "'"):
            if best is None or len(key) > len(best["key"]):
                best = pl
    if best:
        rest = text.lstrip("\"'“”‘’")[len(best["key"]):].lstrip("\"'“” ")
        return best, rest.strip()
    first, _, rest = text.partition(" ")
    if first.isdigit() and 1 <= int(first) <= len(lists):
        return lists[int(first) - 1], rest.strip()
    return None, text


async def create_playlist(user_id: int, name: str) -> Tuple[Optional[dict], Optional[str]]:
    name = _clean_name(name)
    if not name:
        return None, "empty"
    if name.isdigit():
        return None, "digits"
    key = name.lower()
    lists = await get_playlists(user_id)
    if any(p["key"] == key for p in lists):
        return None, "exists"
    if len(lists) >= MAX_PLAYLISTS:
        return None, "limit"
    doc = {
        "user_id": int(user_id),
        "name": name,
        "key": key,
        "tracks": [],
        "created": time.time(),
    }
    res = await playlistsdb.insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc, None


async def delete_playlist(oid) -> bool:
    res = await playlistsdb.delete_one({"_id": ObjectId(str(oid))})
    return res.deleted_count > 0


async def add_tracks(pl: dict, tracks: List[dict]) -> Tuple[int, int, int]:
    """Returns (added, duplicates, skipped_because_full)."""
    have = {t.get("vidid") for t in pl.get("tracks", [])}
    room = MAX_TRACKS - len(pl.get("tracks", []))
    new, dup, full = [], 0, 0
    for t in tracks:
        if not t or not t.get("vidid"):
            continue
        if t["vidid"] in have:
            dup += 1
            continue
        if len(new) >= room:
            full += 1
            continue
        have.add(t["vidid"])
        new.append(
            {
                "vidid": t["vidid"],
                "title": str(t.get("title") or "Unknown")[:150],
                "dur": t.get("dur") or "0:00",
                "added": time.time(),
            }
        )
    if new:
        await playlistsdb.update_one({"_id": pl["_id"]}, {"$push": {"tracks": {"$each": new}}})
    return len(new), dup, full


async def remove_tracks(pl: dict, numbers: List[int]) -> List[dict]:
    tracks = pl.get("tracks", [])
    drop = {n - 1 for n in numbers if 1 <= n <= len(tracks)}
    removed = [tracks[i] for i in sorted(drop)]
    if removed:
        kept = [t for i, t in enumerate(tracks) if i not in drop]
        await playlistsdb.update_one({"_id": pl["_id"]}, {"$set": {"tracks": kept}})
    return removed


def parse_numbers(text: str) -> List[int]:
    """'1 3 5-7, 9' -> [1,3,5,6,7,9]"""
    out = []
    for chunk in text.replace(",", " ").split():
        if "-" in chunk:
            a, _, b = chunk.partition("-")
            if a.isdigit() and b.isdigit() and 0 < int(a) <= int(b) <= int(a) + 500:
                out.extend(range(int(a), int(b) + 1))
        elif chunk.isdigit():
            out.append(int(chunk))
    return out


# ------------------------------------------------------------------ track lookup
async def _one_track(query: str) -> Optional[dict]:
    from MahiMusic import YouTube

    data, vidid = await YouTube.track(query)
    if not data or not vidid:
        return None
    return {"vidid": vidid, "title": data.get("title"), "dur": data.get("duration_min")}


async def resolve_tracks(query: str, user_id: int, room: int) -> List[dict]:
    """YouTube link / search text / YouTube playlist link -> list of {vidid,title,dur}."""
    from MahiMusic import YouTube

    query = query.strip()
    if "list=" in query and await YouTube.exists(query):
        limit = max(1, int(getattr(config, "PLAYLIST_FETCH_LIMIT", 25)))  # add_tracks() enforces the playlist capacity
        ids = await YouTube.playlist(query, limit, user_id)
        sem = asyncio.Semaphore(4)

        async def grab(vid):
            async with sem:
                try:
                    return await _one_track(vid)
                except Exception:
                    return None

        res = await asyncio.gather(*(grab(v) for v in ids))
        return [r for r in res if r]
    one = await _one_track(query)
    return [one] if one else []


# ------------------------------------------------------------------ cards
def _info_markup(pl: dict, page: int, pages: int) -> InlineKeyboardMarkup:
    oid = str(pl["_id"])
    rows = []
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(btn("⟵ Prev", cb=f"plst_info|{oid}|{page - 1}"))
        nav.append(btn(f"{page + 1}/{pages}", cb="plst_none", font=False))
        if page < pages - 1:
            nav.append(btn("Next ⟶", cb=f"plst_info|{oid}|{page + 1}"))
        rows.append(nav)
    rows.append([btn("Delete", cb=f"plst_del|{oid}"), btn("My Playlists", cb="plst_my")])
    rows.append([btn("Close", cb="plst_close")])
    return InlineKeyboardMarkup(rows)


def info_card(pl: dict, page: int = 0):
    tracks = pl.get("tracks", [])
    pages = max(1, (len(tracks) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    created = datetime.fromtimestamp(pl.get("created", time.time())).strftime("%d-%m-%Y")
    text = (
        f"{_head('Playlist info')}\n\n"
        f"<blockquote><b>🎧 {_esc(pl['name'])}</b>\n"
        f"<b>{fancy('Tracks')} :</b> {len(tracks)} / {MAX_TRACKS}\n"
        f"<b>{fancy('Duration')} :</b> {total_time(tracks)}\n"
        f"<b>{fancy('Created')} :</b> {created}</blockquote>\n"
    )
    if tracks:
        start = page * PAGE_SIZE
        lines = [
            f"<b>{i}.</b> {_esc(t.get('title'), 46)} <code>[{_esc(t.get('dur'))}]</code>"
            for i, t in enumerate(tracks[start:start + PAGE_SIZE], start + 1)
        ]
        text += "\n<blockquote expandable>" + "\n".join(lines) + "</blockquote>"
        text += f"\n\n▶ <code>/playplaylist {_esc(pl['name'])}</code>"
    else:
        text += (
            "\n<blockquote>" + fancy("This playlist is empty.") + "</blockquote>"
            f"\n➻ <code>/addtoplaylist {_esc(pl['name'])} song name</code>"
        )
    return text, _info_markup(pl, page, pages)


def my_card(lists: List[dict]):
    if not lists:
        text = (
            f"{_head('My playlists')}\n\n"
            f"<blockquote>{fancy('You have no playlists yet.')}</blockquote>\n"
            "➻ <code>/createplaylist My Mix</code>"
        )
        return text, InlineKeyboardMarkup([[btn("Close", cb="plst_close")]])
    lines = [
        f"<b>{i}.</b> {_esc(p['name'], 30)} — <code>{len(p.get('tracks', []))}</code> {fancy('tracks')}"
        f" · <code>{total_time(p.get('tracks', []))}</code>"
        for i, p in enumerate(lists, 1)
    ]
    text = (
        f"{_head('My playlists')}\n\n"
        f"<blockquote expandable>{chr(10).join(lines)}</blockquote>\n\n"
        f"<b>{fancy('Total')} :</b> {len(lists)} / {MAX_PLAYLISTS}\n"
        f"{fancy('Tap a playlist below to open it.')}"
    )
    rows, row = [], []
    for i, p in enumerate(lists, 1):
        row.append(btn(f"{i}. {p['name'][:14]}", cb=f"plst_info|{p['_id']}|0", font=False))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([btn("Close", cb="plst_close")])
    return text, InlineKeyboardMarkup(rows)


# ------------------------------------------------------------------ command handlers
# (client-agnostic: used by the main bot plugin and by the clone plugin)
async def _need_user(message) -> bool:
    if not message.from_user:
        try:
            await _reply(message, _note("⚠️", fancy("Please send this from your own account (not anonymously).")))
        except Exception:
            pass
        return False
    return True


async def _not_found(message, name: str):
    return await _reply(message, 
        _note("❌", fancy("Playlist not found")) + f" : <code>{_esc(name)}</code>\n\n"
        "➻ <code>/myplaylists</code> " + fancy("to see your playlists."),
    )


async def cmd_create(client, message):
    if not await _need_user(message):
        return
    name = _clean_name(_arg(message))
    if not name:
        return await _reply(message, 
            _usage("createplaylist", "My Favourites", "Create a new playlist"))
    pl, err = await create_playlist(message.from_user.id, name)
    if err == "exists":
        return await _reply(message, _note("⚠️", fancy("You already have a playlist with this name.")))
    if err == "limit":
        return await _reply(message, 
            _note("⚠️", fancy(f"Playlist limit reached ({MAX_PLAYLISTS}). Delete one first.")))
    if err == "digits":
        return await _reply(message, 
            _note("⚠️", fancy("A playlist name can't be only digits (numbers are used as shortcuts).")))
    if err:
        return await _reply(message, _note("⚠️", fancy("Invalid playlist name.")))
    await _reply(message, 
        f"{_head('Playlist created')}\n\n"
        f"<blockquote><b>🎧 {_esc(pl['name'])}</b></blockquote>\n"
        f"➻ <code>/addtoplaylist {_esc(pl['name'])} song name</code>\n"
        f"➻ <code>/playlistinfo {_esc(pl['name'])}</code>",
        reply_markup=InlineKeyboardMarkup([[btn("My Playlists", cb="plst_my"), btn("Close", cb="plst_close")]]),
    )


async def cmd_delete(client, message):
    if not await _need_user(message):
        return
    arg = _arg(message)
    if not arg:
        return await _reply(message, 
            _usage("deleteplaylist", "My Favourites", "Delete one of your playlists"))
    pl, _rest = await find_playlist(message.from_user.id, arg)
    if not pl:
        return await _not_found(message, arg)
    await _reply(message, 
        f"{_head('Delete playlist')}\n\n"
        f"<blockquote><b>🗑 {_esc(pl['name'])}</b> — {len(pl.get('tracks', []))} {fancy('tracks')}</blockquote>\n"
        + _note("❓", fancy("Are you sure? This can't be undone.")),
        reply_markup=InlineKeyboardMarkup(
            [[btn("Yes, delete", cb=f"plst_delyes|{pl['_id']}"), btn("No", cb=f"plst_info|{pl['_id']}|0")]]
        ),
    )


async def _current_track(chat_id) -> Optional[dict]:
    try:
        from MahiMusic.misc import db

        cur = (db.get(chat_id) or [None])[0]
        if cur and cur.get("vidid") and str(cur.get("vidid")).isascii() and len(str(cur["vidid"])) <= 20 \
                and "/" not in str(cur["vidid"]) and "." not in str(cur["vidid"]):
            return {"vidid": cur["vidid"], "title": cur.get("title"), "dur": cur.get("dur")}
    except Exception:
        pass
    return None


async def cmd_add(client, message):
    if not await _need_user(message):
        return
    uid = message.from_user.id
    arg = _arg(message)
    if not arg:
        return await _reply(message, 
            _usage(
                "addtoplaylist",
                "My Favourites despacito",
                "Add a song (name / youtube link / youtube playlist link) to a playlist. "
                "Use it without a song while music is playing to add the current track.",
            ),
        )
    pl, query = await find_playlist(uid, arg)
    if not pl:
        # `/addtoplaylist name` with nothing else -> maybe "add current track" for a known playlist
        return await _not_found(message, arg.split(" ", 1)[0] if arg else arg)

    room = MAX_TRACKS - len(pl.get("tracks", []))
    if room <= 0:
        return await _reply(message, 
            _note("⚠️", fancy(f"This playlist is full ({MAX_TRACKS} tracks).")))

    found: List[dict] = []
    status = None
    if not query:
        cur = await _current_track(message.chat.id) if message.chat else None
        if message.reply_to_message and (message.reply_to_message.text or message.reply_to_message.caption):
            query = (message.reply_to_message.text or message.reply_to_message.caption).strip()
        elif cur:
            found = [cur]
        else:
            return await _reply(message, 
                _note("⚠️", fancy("Give a song name / link, or use this while a song is playing.")))
    if not found:
        status = await _reply(message, _note("🔎", fancy("Searching...")))
        try:
            found = await resolve_tracks(query, uid, room)
        except Exception:
            found = []
    if not found:
        text = _note("❌", fancy("Could not find that song. Try another name or a youtube link."))
        return await (status.edit_text(text) if status else _reply(message, text))

    pl = await get_playlist_by_id(pl["_id"]) or pl
    added, dup, full = await add_tracks(pl, found)
    pl = await get_playlist_by_id(pl["_id"]) or pl

    if added == 1:
        body = f"<blockquote><b>✅ {_esc(pl['tracks'][-1]['title'], 60)}</b> <code>[{_esc(pl['tracks'][-1]['dur'])}]</code></blockquote>"
    elif added:
        body = f"<blockquote><b>✅ {added}</b> {fancy('tracks added')}</blockquote>"
    else:
        body = "<blockquote>" + fancy("Nothing new was added.") + "</blockquote>"
    extra = ""
    if dup:
        extra += f"\n• {dup} {fancy('already in the playlist')}"
    if full:
        extra += f"\n• {full} {fancy('skipped (playlist full)')}"
    text = (
        f"{_head('Added to playlist')}\n\n🎧 <b>{_esc(pl['name'])}</b>\n{body}{extra}\n\n"
        f"<b>{fancy('Tracks')} :</b> {len(pl['tracks'])} / {MAX_TRACKS} · <b>{fancy('Duration')} :</b> {total_time(pl['tracks'])}"
    )
    markup = InlineKeyboardMarkup(
        [[btn("Open playlist", cb=f"plst_info|{pl['_id']}|0"), btn("Close", cb="plst_close")]]
    )
    if status:
        try:
            return await status.edit_text(text, reply_markup=markup)
        except Exception:
            pass
    await _reply(message, text, reply_markup=markup)


async def cmd_remove(client, message):
    if not await _need_user(message):
        return
    arg = _arg(message)
    if not arg:
        return await _reply(message, 
            _usage("removefromplaylist", "My Favourites 3", "Remove tracks by number (e.g. 3 or 2-5 or 1 4 7)"),
        )
    pl, rest = await find_playlist(message.from_user.id, arg)
    if not pl:
        return await _not_found(message, arg)
    nums = parse_numbers(rest)
    if not nums:
        return await _reply(message, 
            _note("⚠️", fancy("Give the track number(s) to remove, see /playlistinfo.")))
    removed = await remove_tracks(pl, nums)
    if not removed:
        return await _reply(message, _note("⚠️", fancy("No track found on those numbers.")))
    lines = "\n".join(f"• {_esc(t.get('title'), 55)}" for t in removed[:15])
    more = f"\n… +{len(removed) - 15}" if len(removed) > 15 else ""
    await _reply(message, 
        f"{_head('Removed from playlist')}\n\n🎧 <b>{_esc(pl['name'])}</b>\n"
        f"<blockquote expandable>{lines}{more}</blockquote>",
        reply_markup=InlineKeyboardMarkup(
            [[btn("Open playlist", cb=f"plst_info|{pl['_id']}|0"), btn("Close", cb="plst_close")]]
        ),
    )


async def cmd_info(client, message):
    if not await _need_user(message):
        return
    arg = _arg(message)
    if not arg:
        lists = await get_playlists(message.from_user.id)
        if len(lists) == 1:
            text, markup = info_card(lists[0])
            return await _reply(message, text, reply_markup=markup)
        return await _reply(message, 
            _usage("playlistinfo", "My Favourites", "Show the tracks of a playlist (or its number from /myplaylists)"),
        )
    pl, _rest = await find_playlist(message.from_user.id, arg)
    if not pl:
        return await _not_found(message, arg)
    text, markup = info_card(pl)
    await _reply(message, text, reply_markup=markup)


async def cmd_my(client, message):
    if not await _need_user(message):
        return
    text, markup = my_card(await get_playlists(message.from_user.id))
    await _reply(message, text, reply_markup=markup)


async def pick_playlist_for_play(message) -> Tuple[Optional[dict], Optional[list]]:
    """Used by /playplaylist (main bot + clone). Returns (playlist, track ids) or (None, None)."""
    uid = message.from_user.id
    arg = _arg(message)
    pl = None
    if arg:
        pl, _rest = await find_playlist(uid, arg)
        if not pl:
            await _not_found(message, arg)
            return None, None
    else:
        lists = await get_playlists(uid)
        if len(lists) == 1:
            pl = lists[0]
        else:
            await _reply(message, 
                _usage("playplaylist", "My Favourites", "Play one of your playlists in the voice chat"))
            return None, None
    if not pl.get("tracks"):
        await _reply(message, _note("⚠️", fancy("This playlist is empty.")))
        return None, None
    limit = int(getattr(config, "PLAYLIST_FETCH_LIMIT", 25))
    ids = [t["vidid"] for t in pl["tracks"]][:limit]
    return pl, ids


# ------------------------------------------------------------------ callbacks
async def _edit(cq, text, markup):
    try:
        await cq.edit_message_text(text, reply_markup=markup, disable_web_page_preview=True)
    except MessageNotModified:
        pass


async def playlist_callback(client, cq):
    data = cq.data or ""
    parts = data.split("|")
    action = parts[0]
    uid = cq.from_user.id

    if action == "plst_none":
        return await cq.answer()
    if action == "plst_close":
        try:
            await cq.message.delete()
        except Exception:
            await cq.answer()
        return

    if action == "plst_my":
        text, markup = my_card(await get_playlists(uid))
        await cq.answer()
        return await _edit(cq, text, markup)

    pl = await get_playlist_by_id(parts[1]) if len(parts) > 1 else None
    if not pl:
        return await cq.answer(fancy("Playlist not found (maybe deleted)."), show_alert=True)
    if pl["user_id"] != uid:
        return await cq.answer(fancy("This is not your playlist."), show_alert=True)

    if action == "plst_info":
        page = int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else 0
        text, markup = info_card(pl, page)
        await cq.answer()
        return await _edit(cq, text, markup)

    if action == "plst_del":
        await cq.answer()
        return await _edit(
            cq,
            f"{_head('Delete playlist')}\n\n"
            f"<blockquote><b>🗑 {_esc(pl['name'])}</b> — {len(pl.get('tracks', []))} {fancy('tracks')}</blockquote>\n"
            + _note("❓", fancy("Are you sure? This can't be undone.")),
            InlineKeyboardMarkup(
                [[btn("Yes, delete", cb=f"plst_delyes|{pl['_id']}"), btn("No", cb=f"plst_info|{pl['_id']}|0")]]
            ),
        )

    if action == "plst_delyes":
        await delete_playlist(pl["_id"])
        await cq.answer(fancy("Playlist deleted"), show_alert=False)
        text, markup = my_card(await get_playlists(uid))
        return await _edit(cq, _note("🗑", fancy("Deleted:") + " " + _esc(pl["name"])) + "\n\n" + text, markup)

    await cq.answer()
