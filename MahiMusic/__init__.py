# ---- FTMGram + py-tgcalls compatibility shim ----
import importlib as _importlib
import importlib.abc as _importlib_abc
import importlib.util as _importlib_util
import sys as _sys
import ftmgram as _ftmgram


class _PyrogramAliasLoader(_importlib_abc.Loader):
    def __init__(self, target_name: str):
        self.target_name = target_name

    def create_module(self, spec):
        return _importlib.import_module(self.target_name)

    def exec_module(self, module):
        pass


class _PyrogramAliasFinder(_importlib_abc.MetaPathFinder):
    """Redirect any `pyrogram.*` import to the exact same `ftmgram.*` module object."""

    def find_spec(self, fullname, path, target=None):
        if fullname == "pyrogram" or fullname.startswith("pyrogram."):
            ftm_name = "ftmgram" + fullname[len("pyrogram"):]
            return _importlib_util.spec_from_loader(fullname, _PyrogramAliasLoader(ftm_name))
        return None


if not any(isinstance(f, _PyrogramAliasFinder) for f in _sys.meta_path):
    _sys.meta_path.insert(0, _PyrogramAliasFinder())
_sys.modules["pyrogram"] = _ftmgram

# ---- Roohi UI: safe coloured buttons everywhere ----
import config as _cfg
from ftmgram import enums as _enums
from ftmgram.types import InlineKeyboardButton as _IKB

import random as _random

_COLOURS = (_enums.ButtonStyle.PRIMARY, _enums.ButtonStyle.SUCCESS, _enums.ButtonStyle.DANGER)
_ikb_init = _IKB.__init__


def _safe_ikb_init(self, *args, **kwargs):
    style = kwargs.get("style")
    if style is None:
        # every button without a colour gets a random one (blue / green / red)
        kwargs["style"] = _random.choice(_COLOURS)
    elif not isinstance(style, _enums.ButtonStyle):
        name = str(getattr(style, "value", style)).upper()
        kwargs["style"] = getattr(_enums.ButtonStyle, name, _enums.ButtonStyle.PRIMARY)
    icon = kwargs.get("icon_custom_emoji_id")
    if icon is not None:
        if getattr(_cfg, "BUTTON_ICONS", False):
            kwargs["icon_custom_emoji_id"] = str(icon)
        else:
            kwargs.pop("icon_custom_emoji_id")
    _ikb_init(self, *args, **kwargs)


_IKB.__init__ = _safe_ikb_init

from MahiMusic.core.bot import ROOHI
from MahiMusic.core.dir import dirr
from MahiMusic.core.git import git
from MahiMusic.core.userbot import Userbot
from MahiMusic.misc import dbb, heroku
from ftmgram import Client
from SafoneAPI import SafoneAPI
from .logging import LOGGER

dirr()
git()
dbb()
heroku()

app = ROOHI()
api = SafoneAPI()
userbot = Userbot()

from .platforms import *

Apple = AppleAPI()
Carbon = CarbonAPI()
SoundCloud = SoundAPI()
Spotify = SpotifyAPI()
Resso = RessoAPI()
Telegram = TeleAPI()
YouTube = YouTubeAPI()

from MahiMusic.utils.rich import install_rich_message_hooks as _install_rich_hooks

_install_rich_hooks()
