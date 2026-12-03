"""Admin session gate and interactive in-bot assistant login."""

import config
from ftmgram import Client, filters
from ftmgram.errors import (
    PasswordHashInvalid,
    PhoneCodeExpired,
    PhoneCodeInvalid,
    PhoneNumberInvalid,
    SessionPasswordNeeded,
)
from ftmgram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from MahiMusic import app, userbot
from MahiMusic.core.call import MAHIMUSIC
from MahiMusic.core.userbot import assistants
from MahiMusic.misc import SUDOERS
from MahiMusic.utils.session_store import save_session

# Per-admin interactive login state: {user_id: {"step": ..., "client": ..., ...}}
_LOGIN_STATES = {}


def _is_admin(user) -> bool:
    uid = getattr(user, "id", None)
    return bool(uid and (uid == config.OWNER_ID or uid in SUDOERS))


async def _cleanup_state(user_id: int):
    state = _LOGIN_STATES.pop(user_id, None)
    if state and state.get("client"):
        try:
            await state["client"].disconnect()
        except Exception:
            pass


async def _activate_session(session_string: str) -> bool:
    await save_session(session_string, slot=1)
    userbot.set_assistant_session(1, session_string)
    await MAHIMUSIC.activate_assistant_one()
    return await userbot.start_assistant_one()


# ---------------------------------------------------------------------------
# Gate: silent for all non-admin users until an assistant session is active
# ---------------------------------------------------------------------------
@app.on_message(group=-100)
async def _session_gate_message(client, message: Message):
    if assistants:
        return
    if _is_admin(message.from_user):
        return
    message.stop_propagation()


@app.on_callback_query(group=-100)
async def _session_gate_callback(client, callback_query):
    if assistants:
        return
    if _is_admin(callback_query.from_user):
        return
    callback_query.stop_propagation()


@app.on_inline_query(group=-100)
async def _session_gate_inline(client, inline_query):
    if assistants:
        return
    if _is_admin(inline_query.from_user):
        return
    inline_query.stop_propagation()


# ---------------------------------------------------------------------------
# Admin commands: /login, /session, /setsession, /sessionstatus, /cancel
# ---------------------------------------------------------------------------
@app.on_message(filters.command(["login", "session"]) & ~filters.forwarded)
async def start_session_login(client, message: Message):
    if not _is_admin(message.from_user):
        return
    if message.chat.type.name != "PRIVATE":
        return await message.reply_text(
            "🔒 Security ke liye <code>/login</code> mere DM (private chat) me bhejo.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Open DM", url=f"https://t.me/{app.username}?start=login")]]
            ),
        )

    uid = message.from_user.id
    await _cleanup_state(uid)
    _LOGIN_STATES[uid] = {"step": "phone"}
    await message.reply_text(
        "📱 <b>Assistant Session Login</b>\n\n"
        "Apna Telegram phone number country code ke saath bhejo (e.g. <code>+919876543210</code>).\n\n"
        "Cancel karne ke liye <code>/cancel</code> bhejo."
    )


@app.on_message(filters.command("cancel") & filters.private)
async def cancel_session_login(client, message: Message):
    if not _is_admin(message.from_user):
        return
    uid = message.from_user.id
    if uid in _LOGIN_STATES:
        await _cleanup_state(uid)
        await message.reply_text("❌ Session login cancelled.")


@app.on_message(filters.command("sessionstatus"))
async def session_status_cmd(client, message: Message):
    if not _is_admin(message.from_user):
        return
    if assistants:
        name = getattr(userbot.one, "name", "Assistant 1")
        await message.reply_text(
            f"✅ <b>Assistant Active:</b> {name}\n"
            "Bot sabhi users ke liye normal mode me chal raha hai."
        )
    else:
        await message.reply_text(
            "⚠️ <b>No Active Assistant Session</b>\n\n"
            "Bot abhi <b>Admin-Only Mode</b> me hai (users ko koi reply nahi ja raha).\n"
            "DM me <code>/login</code> ya <code>/setsession &lt;string&gt;</code> bhejo."
        )


@app.on_message(filters.command("setsession") & filters.private)
async def set_session_cmd(client, message: Message):
    if not _is_admin(message.from_user):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        return await message.reply_text(
            "Usage: <code>/setsession &lt;STRING_SESSION&gt;</code>"
        )

    session_str = parts[1].strip()
    status_msg = await message.reply_text("⏳ Session verify aur start kar raha hoon...")
    try:
        ok = await _activate_session(session_str)
    except Exception as ex:
        return await status_msg.edit_text(f"❌ Session start failed: <code>{ex}</code>")

    if ok:
        await status_msg.edit_text(
            "✅ <b>Assistant 1 Started &amp; Saved!</b>\n"
            "Bot ab sabhi users ke liye active hai."
        )
    else:
        await status_msg.edit_text(
            "❌ Session valid nahi tha ya start nahi ho saka. Dobara <code>/login</code> try karo."
        )


@app.on_message(filters.private & filters.text & ~filters.command(["login", "session", "cancel", "setsession", "sessionstatus"]), group=-99)
async def handle_login_steps(client, message: Message):
    uid = getattr(message.from_user, "id", None)
    if uid not in _LOGIN_STATES:
        return
    if not _is_admin(message.from_user):
        return

    state = _LOGIN_STATES[uid]
    step = state["step"]
    text = (message.text or "").strip()

    try:
        if step == "phone":
            temp_client = Client(
                f"login_{uid}",
                api_id=config.API_ID,
                api_hash=config.API_HASH,
                in_memory=True,
            )
            try:
                await temp_client.connect()
                sent = await temp_client.send_code(text)
            except PhoneNumberInvalid:
                await temp_client.disconnect()
                return await message.reply_text(
                    "❌ Phone number invalid hai. Country code ke saath sahi number bhejo (e.g. <code>+919876543210</code>)."
                )
            except Exception as ex:
                await temp_client.disconnect()
                await _cleanup_state(uid)
                return await message.reply_text(f"❌ OTP bhejne me error: <code>{ex}</code>")

            state["client"] = temp_client
            state["phone"] = text
            state["phone_code_hash"] = sent.phone_code_hash
            state["step"] = "otp"
            return await message.reply_text(
                "📩 <b>OTP bhej diya gaya hai!</b>\n\n"
                "Telegram par aaya OTP yahan bhejo (e.g. <code>1 2 3 4 5</code>)."
            )

        if step == "otp":
            temp_client: Client = state["client"]
            code = text.replace(" ", "").replace("-", "")
            try:
                await temp_client.sign_in(
                    phone_number=state["phone"],
                    phone_code_hash=state["phone_code_hash"],
                    phone_code=code,
                )
            except SessionPasswordNeeded:
                state["step"] = "password"
                return await message.reply_text(
                    "🔐 <b>2-Step Verification enabled hai.</b>\n\nApna 2FA password bhejo:"
                )
            except PhoneCodeInvalid:
                return await message.reply_text("❌ Galat OTP. Dobara sahi OTP bhejo:")
            except PhoneCodeExpired:
                await _cleanup_state(uid)
                return await message.reply_text("❌ OTP expire ho gaya. <code>/login</code> se dobara start karo.")
            except Exception as ex:
                await _cleanup_state(uid)
                return await message.reply_text(f"❌ Sign in error: <code>{ex}</code>")

        elif step == "password":
            temp_client: Client = state["client"]
            try:
                await temp_client.check_password(password=text)
            except PasswordHashInvalid:
                return await message.reply_text("❌ Galat 2FA password. Dobara try karo:")
            except Exception as ex:
                await _cleanup_state(uid)
                return await message.reply_text(f"❌ Password error: <code>{ex}</code>")

        # Signed in! Export session string and activate assistant 1
        status_msg = await message.reply_text("⏳ Login successful! Session save aur assistant start kar raha hoon...")
        try:
            session_string = await state["client"].export_session_string()
        finally:
            await _cleanup_state(uid)

        try:
            ok = await _activate_session(session_string)
        except Exception as ex:
            return await status_msg.edit_text(
                f"⚠️ Session generated par assistant start failed: <code>{ex}</code>\n\n"
                f"Backup ke liye string:\n<code>{session_string}</code>"
            )

        if ok:
            await status_msg.edit_text(
                "✅ <b>Assistant Logged In &amp; Activated!</b>\n\n"
                "Session MongoDB me save ho gaya hai aur bot ab sabhi users ke liye live hai."
            )
        else:
            await status_msg.edit_text(
                "⚠️ Session save ho gaya par Assistant 1 start nahi hua. Logs check karo."
            )
    finally:
        message.stop_propagation()
