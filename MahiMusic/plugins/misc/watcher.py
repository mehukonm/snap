"""Group chat activity watcher (VC events, admin changes, assistant status)."""

from ftmgram import filters
from ftmgram.enums import ChatMemberStatus
from ftmgram.types import ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup, Message

from MahiMusic import app
from MahiMusic.core.call import MAHIMUSIC
from MahiMusic.core.userbot import assistantids
from MahiMusic.utils.database import is_active_chat

welcome = 20
close = 30


@app.on_message(filters.video_chat_started, group=welcome)
async def on_vc_started(_, message: Message):
    await MAHIMUSIC.stop_stream_force(message.chat.id)
    try:
        await message.reply_text(
            "🎙️ <b>Voice Chat Started!</b>\n"
            "Ab aap <code>/play &lt;song&gt;</code> ya <code>/vplay &lt;video&gt;</code> se stream kar sakte ho.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Close", callback_data="close")]]
            ),
        )
    except Exception:
        pass


@app.on_message(filters.video_chat_ended, group=close)
async def on_vc_ended(_, message: Message):
    was_active = await is_active_chat(message.chat.id)
    await MAHIMUSIC.stop_stream_force(message.chat.id)
    if was_active:
        try:
            await message.reply_text(
                "⏹️ <b>Voice Chat Ended.</b>\n"
                "Playback stop kar diya gaya hai aur queue clear ho gayi hai.",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("Close", callback_data="close")]]
                ),
            )
        except Exception:
            pass


@app.on_message(filters.migrate_to_chat_id, group=35)
async def on_group_migrated(_, message: Message):
    await MAHIMUSIC.stop_stream_force(message.chat.id)


@app.on_chat_member_updated(filters.group, group=40)
async def on_gc_member_update(_, update: ChatMemberUpdated):
    new_m = update.new_chat_member
    old_m = update.old_chat_member
    if not new_m or not new_m.user:
        return

    uid = new_m.user.id
    chat_id = update.chat.id

    # Track main bot promotion / demotion
    if uid == app.id:
        old_status = getattr(old_m, "status", None)
        new_status = new_m.status
        if old_status != ChatMemberStatus.ADMINISTRATOR and new_status == ChatMemberStatus.ADMINISTRATOR:
            try:
                await app.send_message(
                    chat_id,
                    "✅ <b>Mahi Music Promoted to Admin!</b>\n"
                    "Ab main smoothly VC stream aur group controls manage kar sakta hoon.",
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("Close", callback_data="close")]]
                    ),
                )
            except Exception:
                pass
        elif old_status == ChatMemberStatus.ADMINISTRATOR and new_status in (
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.RESTRICTED,
        ):
            try:
                await app.send_message(
                    chat_id,
                    "⚠️ <b>Admin Rights Removed!</b>\n"
                    "Kuch commands (auto-delete / VC controls) bina admin rights ke kaam nahi karenge.",
                    reply_markup=InlineKeyboardMarkup(
                        [[InlineKeyboardButton("Close", callback_data="close")]]
                    ),
                )
            except Exception:
                pass
        return

    # Track assistant removal / ban
    if uid in assistantids and new_m.status in (ChatMemberStatus.BANNED, ChatMemberStatus.LEFT):
        await MAHIMUSIC.stop_stream_force(chat_id)
        action = "banned" if new_m.status == ChatMemberStatus.BANNED else "removed"
        try:
            await app.send_message(
                chat_id,
                f"⚠️ <b>Assistant {action} from group!</b>\n"
                "Music playback ruk gaya hai. Dobara play karne ke liye assistant ko unban/re-add karein.",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("Unban Assistant", callback_data="unban_assistant")]]
                ),
            )
        except Exception:
            pass
