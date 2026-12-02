"""Clone bot player card: custom /setthumb photo is used if set; otherwise uses the fast main card."""
import hashlib
import os

from SHIVMUSIC import app
from SHIVMUSIC.utils.database import clonebotdb


async def get_thumb(videoid, user_id, client=None, *args, **kwargs):
    os.makedirs("cache", exist_ok=True)
    cli = client or app

    # 1. Custom Thumbnail Check (/setthumb)
    try:
        me = getattr(cli, "me", None) or (await cli.get_me() if cli else None)
        bot_id = me.id if me else None
        if bot_id:
            bot_data = await clonebotdb.find_one({"bot_id": bot_id})
            custom_thumb = bot_data.get("custom_thumb") if bot_data else None
            if custom_thumb:
                tag = hashlib.md5(str(custom_thumb).encode()).hexdigest()[:10]
                custom_file = f"cache/custom_{bot_id}_{tag}.jpg"
                if not os.path.exists(custom_file):
                    dl = await cli.download_media(custom_thumb, file_name=custom_file)
                else:
                    dl = custom_file
                if dl and os.path.exists(dl):
                    return dl
    except Exception:
        pass

    # 2. Fallback to lightweight main-bot card (no user DP fetch, zero FloodWait)
    from SHIVMUSIC.utils.thumbnails import get_thumb as main_thumb
    return await main_thumb(videoid, user_id, client=None)
