"""Vibe-aware autoplay engine.

Old behaviour: take the last song, grab its YouTube Mix and pick a *random*
entry. Result: language / mood drifted (Punjabi -> English -> remix -> bhajan).

New behaviour:
  1. Every played track is fed to ``note_played`` so each chat builds a
     *vibe profile*: language, mood tags, energy, artist/film keywords.
  2. Candidates come from several sources at once
        - the Mix of the song that just finished (keeps the flow),
        - the Mix of a song the humans actually requested (anchor, so autoplay
          cannot drift away from what the group asked for),
        - profile-based search as a top-up.
  3. Candidates are filtered and scored against the profile.
  4. A weighted pick among the best few keeps it fresh but on-vibe.
  5. A small per-chat pool is cached, so the next song starts faster.

Pure helpers (analyze / score / rank) do no network access, so they are
unit-testable.
"""

import asyncio
import os
import random
import re
import time
from difflib import SequenceMatcher
from typing import Optional

import aiohttp
import yt_dlp
from py_yt import VideosSearch

# =========================================================
# CONFIG
# =========================================================
_HISTORY_LIMIT = 300         # remembered video ids per chat (no repeats)
_TITLE_HISTORY_LIMIT = 150   # remembered normalized titles per chat
_ANCHOR_LIMIT = 4            # how many human-picked songs shape the vibe
_POOL_TTL = 20 * 60          # seconds a cached pool stays fresh
_POOL_SIZE = 12
_MIN_SECONDS = 60
_MAX_SECONDS = 12 * 60       # single songs only, no jukeboxes
_TOP_PICK = 3

AUTOPLAY_MARK = "ᴀᴜᴛᴏᴘʟᴀʏ"   # appears in queue item "by" for autoplay tracks

# =========================================================
# VIBE KNOWLEDGE
# =========================================================
_NOISE_WORDS = {
    "official", "video", "videos", "song", "songs", "audio", "lyrical", "lyrics",
    "lyric", "full", "hd", "4k", "1080p", "new", "latest", "music", "version",
    "out", "now", "hit", "hits", "feat", "ft", "featuring", "the", "an",
    "of", "in", "on", "and", "with", "from", "by", "to", "for", "is", "se",
    "ka", "ki", "ke", "ko", "hai", "ho", "main", "mein", "tum", "mera",
    "meri", "mere", "yeh", "jo", "hi", "bhi", "movie",
    "film", "soundtrack", "original", "studio", "visualizer", "visualiser",
    "teaser", "promo", "prod", "produced", "records", "record", "label",
    "presents", "present", "series", "tseries", "vevo", "topic", "youtube",
    "channel", "bass", "boosted", "remix", "slowed", "reverb", "lofi",
}

# language -> (title keyword regex, unicode script regex)
_LANGS = {
    "punjabi": (r"\b(punjabi|panjabi|sidhu|moose ?wala|diljit|ap dhillon|karan aujla|"
                r"amrit maan|babbu maan|gurdas|jass manak|sharry mann|ammy virk|"
                r"shubh|gippy|b praak|kaka|harnoor|jazzy b|hardy sandhu)\b", r"[\u0A00-\u0A7F]"),
    "haryanvi": (r"\b(haryanvi|masoom sharma|renuka panwar|sapna choudhary|raju punjabi|"
                 r"ajay hooda|pranjal dahiya|diler kharkiya)\b", None),
    "bhojpuri": (r"\b(bhojpuri|pawan singh|khesari|neelkamal|dinesh lal|nirahua|"
                 r"shilpi raj|samar singh|arvind akela)\b", None),
    "rajasthani": (r"\b(rajasthani|marwadi|ghoomar|gori nagori)\b", None),
    "tamil": (r"\b(tamil|anirudh|yuvan)\b", r"[\u0B80-\u0BFF]"),
    "telugu": (r"\b(telugu|devi sri prasad|dsp|thaman|pushpa)\b", r"[\u0C00-\u0C7F]"),
    "malayalam": (r"\b(malayalam|mollywood)\b", r"[\u0D00-\u0D7F]"),
    "kannada": (r"\b(kannada|sandalwood)\b", r"[\u0C80-\u0CFF]"),
    "bengali": (r"\b(bengali|bangla)\b", r"[\u0980-\u09FF]"),
    "marathi": (r"\b(marathi|ajay atul)\b", None),
    "gujarati": (r"\b(gujarati|garba)\b", r"[\u0A80-\u0AFF]"),
    "arabic": (r"\b(arabic|khaleeji|nasheed|nashid)\b", r"[\u0600-\u06FF]"),
    "korean": (r"\b(k-?pop|korean|bts|blackpink|stray kids)\b", r"[\uAC00-\uD7AF]"),
    "english": (r"\b(english|taylor swift|ed sheeran|the weeknd|billie eilish|dua lipa|"
                r"justin bieber|imagine dragons|coldplay|post malone|eminem|drake|"
                r"bruno mars|ariana grande|maroon 5|adele|selena gomez)\b", None),
    "hindi": (r"\b(hindi|bollywood|arijit|atif aslam|jubin|shreya ghoshal|sonu nigam|"
              r"neha kakkar|badshah|honey singh|darshan raval|armaan malik|"
              r"kumar sanu|udit narayan|alka yagnik|kishore kumar|lata|rafi|mohit chauhan|"
              r"vishal mishra|tulsi kumar|palak muchhal|guru randhawa|raftaar|divine|emiway)\b",
              r"[\u0900-\u097F]"),
}

_RELATED = [
    {"hindi", "punjabi", "haryanvi", "bhojpuri", "rajasthani", "marathi", "gujarati"},
    {"tamil", "telugu", "malayalam", "kannada"},
]

_TAGS = {
    "lofi": r"\b(lo-?fi|chill|study|relax(ing)?|calm)\b",
    "slowed": r"\b(slowed|reverb|sped ?up)\b",
    "remix": r"\b(remix|dj|club mix|edm|dance mix|bounce)\b",
    "phonk": r"\b(phonk|drift)\b",
    "sad": r"\b(sad|dard|bewafa|bewafai|breakup|judai|judaai|tanha|alvida|rula|rona|heartbreak|broken|cry|tears|dukh|yaad|tadap|toota)\b",
    "romantic": r"\b(love|ishq|pyar|pyaar|mohabbat|romantic|dil|ishqa|dilbar|saajan|sanam|jaan|kiss)\b",
    "party": r"\b(party|dance|nagin|club|nacho|dhol|bhangra|garba|dandiya|wedding|shaadi|baraat|mashup)\b",
    "devotional": r"\b(bhajan|aarti|bhakti|mantra|chalisa|shiv|shiva|mahadev|bholenath|krishna|kanha|hanuman|ganesh|durga|mata|sai baba|kirtan|shabad|gurbani|naat|qawwali)\b",
    "rap": r"\b(rap|hip ?hop|drill|trap|rapper|diss|cypher|freestyle)\b",
    "retro": r"\b(retro|90s|80s|70s|old|classic|golden|purane|evergreen|vintage|kishore|rafi|lata|asha|mukesh|rd burman)\b",
    "ghazal": r"\b(ghazal|jagjit|ghulam ali|mehdi hassan|nusrat|sufi|sufiana)\b",
    "instrumental": r"\b(instrumental|flute|piano|bgm|violin|guitar|saxophone)\b",
    "acoustic": r"\b(acoustic|unplugged|stripped|coke studio|sessions?)\b",
    "attitude": r"\b(attitude|gangster|gangsta|badmash|swag|legend|jatt|jatti|yaari|thar|bullet)\b",
}
_ENERGY = {
    "party": 1, "remix": 1, "phonk": 1, "rap": 1, "attitude": 1,
    "lofi": -1, "slowed": -1, "sad": -1, "acoustic": -1, "ghazal": -1,
    "romantic": -0.3, "retro": -0.3, "instrumental": -0.3,
}
_STRICT_TAGS = {"devotional", "ghazal", "instrumental", "rap"}
_BAD_TITLE = re.compile(
    r"\b(cover|karaoke|tutorial|how to|reaction|reacts?|review|interview|trailer|"
    r"teaser|making of|behind the scenes|full album|jukebox|nonstop|non-stop|"
    r"live stream|livestream|24/7|podcast|ringtone|whatsapp status|status video|"
    r"shorts|comedy|roast|dialogue|episode|vlog|news|speech|audiobook|"
    r"lecture|asmr|8d audio|10 hours|1 hour|hour loop|compilation)\b", re.I
)
_LABELS = (
    "t-series", "tseries", "t series", "saregama", "zee music", "sony music",
    "tips official", "tips music", "speed records", "lahari", "times music",
    "eros now", "yrf", "vevo", "- topic",
)


def _norm(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def _tokens(text: str) -> set:
    return {w for w in _norm(text).split() if len(w) > 2 and w not in _NOISE_WORDS and not w.isdigit()}


def song_key(title: str) -> str:
    return " ".join(w for w in _norm(title).split() if w not in _NOISE_WORDS)


def parse_duration(value) -> int:
    """Convert 3:45 / 1:02:03 / 225 / None to seconds."""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    try:
        nums = [int(part) for part in str(value).strip().split(":")]
    except ValueError:
        return 0
    result = 0
    for number in nums:
        result = result * 60 + number
    return result


def format_duration(seconds: int) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def analyze(title: str, channel: str = "") -> dict:
    """Extract language, mood, energy, and useful keywords from a track."""
    raw = title or ""
    text = f"{raw} {channel or ''}".lower()
    lang_scores = {}
    for lang, (keywords, script) in _LANGS.items():
        score = 2 if keywords and re.search(keywords, text, re.I) else 0
        if script and re.search(script, raw):
            score += 3
        if score:
            lang_scores[lang] = score
    lang = max(lang_scores, key=lang_scores.get) if lang_scores else None
    tags = {tag for tag, pattern in _TAGS.items() if re.search(pattern, text, re.I)}
    channel_lower = (channel or "").strip().lower()
    tokens = _tokens(raw)
    if channel_lower and not any(label in channel_lower for label in _LABELS):
        tokens |= _tokens(channel)
    return {"lang": lang, "tags": tags, "energy": sum(_ENERGY.get(tag, 0) for tag in tags), "tokens": tokens}


def _blend(profiles: list) -> dict:
    """Blend taste profiles, giving more weight to recent human requests."""
    if not profiles:
        return {"lang": None, "langs": {}, "tags": set(), "energy": 0.0, "tokens": {}, "total_w": 0.0}
    langs, tag_weights, token_weights = {}, {}, {}
    energy = total_weight = 0.0
    for index, profile in enumerate(profiles):
        weight = 1.0 + 1.5 * index
        total_weight += weight
        if profile["lang"]:
            langs[profile["lang"]] = langs.get(profile["lang"], 0) + weight
        for tag in profile["tags"]:
            tag_weights[tag] = tag_weights.get(tag, 0) + weight
        for token in profile["tokens"]:
            token_weights[token] = token_weights.get(token, 0) + weight
        energy += profile["energy"] * weight
    return {
        "lang": max(langs, key=langs.get) if langs else None,
        "langs": langs,
        "tags": {tag for tag, weight in tag_weights.items() if weight >= total_weight * 0.4},
        "energy": energy / total_weight,
        "tokens": token_weights,
        "total_w": total_weight,
    }


# =========================================================
# PER-CHAT STATE
# =========================================================
_played_ids: dict = {}
_played_titles: dict = {}
_anchors: dict = {}
_last_auto: dict = {}
_pool: dict = {}
_anchor_rr: dict = {}
_last_yt: dict = {}
_fetch_locks: dict = {}
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def remember_played(chat_id: int, vidid: str):
    if not vidid:
        return
    history = _played_ids.setdefault(chat_id, [])
    if vidid in history:
        history.remove(vidid)
    history.append(vidid)
    if len(history) > _HISTORY_LIMIT:
        del history[:len(history) - _HISTORY_LIMIT]


def clear_history(chat_id: int):
    _played_ids.pop(chat_id, None)
    _played_titles.pop(chat_id, None)
    _pool.pop(chat_id, None)


def reset_chat(chat_id: int):
    """Forget recommendation state after a chat's playback session ends."""
    for store in (_played_ids, _played_titles, _anchors, _last_auto, _pool, _anchor_rr, _last_yt):
        store.pop(chat_id, None)
    lock = _fetch_locks.get(chat_id)
    if lock is not None and not lock.locked():
        _fetch_locks.pop(chat_id, None)


def note_played(chat_id: int, title: str, vidid: str = None, by: str = "",
                channel: str = "", seconds: int = 0):
    """Record tracks and let human requests update the chat's taste profile."""
    if not title:
        return
    remember_played(chat_id, vidid)
    if vidid and _YT_ID.match(str(vidid)):
        _last_yt[chat_id] = {"vidid": vidid, "title": title}
    key = song_key(title)
    if key:
        titles = _played_titles.setdefault(chat_id, [])
        if key in titles:
            titles.remove(key)
        titles.append(key)
        if len(titles) > _TITLE_HISTORY_LIMIT:
            del titles[:len(titles) - _TITLE_HISTORY_LIMIT]
    if AUTOPLAY_MARK in (by or ""):
        _last_auto[chat_id] = key
        return
    anchors = _anchors.setdefault(chat_id, [])
    anchors[:] = [item for item in anchors if item["vidid"] != vidid or not vidid]
    anchors.append({"vidid": vidid, "title": title, "seconds": seconds, "profile": analyze(title, channel)})
    if len(anchors) > _ANCHOR_LIMIT:
        del anchors[:len(anchors) - _ANCHOR_LIMIT]
    _pool.pop(chat_id, None)


def _is_dup(key: str, known: list) -> bool:
    """Detect the same song under a different upload/title format."""
    if not key:
        return False
    words = set(key.split())
    for other_key in known:
        if not other_key:
            continue
        if key == other_key:
            return True
        if len(key) > 6 and len(other_key) > 6 and SequenceMatcher(None, key, other_key).ratio() >= 0.82:
            return True
        other_words = set(other_key.split())
        smaller, larger = (words, other_words) if len(words) <= len(other_words) else (other_words, words)
        if len(smaller) >= 3 and smaller <= larger:
            return True
    return False


def score_candidate(cand: dict, vibe: dict, chat_id: int = 0,
                    anchor_seconds: int = 0) -> Optional[float]:
    """Return a vibe score, or None when candidate fails quality/profile rules."""
    title = cand.get("title") or ""
    seconds = cand.get("duration_sec", 0)
    if _BAD_TITLE.search(title) or not seconds or seconds < _MIN_SECONDS:
        return None
    max_seconds = max(_MAX_SECONDS, anchor_seconds + 120) if anchor_seconds > _MAX_SECONDS else _MAX_SECONDS
    if seconds > max_seconds:
        return None

    profile = analyze(title, cand.get("channel", ""))
    vibe_tags, candidate_tags = vibe.get("tags", set()), profile["tags"]
    if vibe.get("lang") and profile["lang"] and profile["lang"] != vibe["lang"] \
            and profile["lang"] not in (vibe.get("langs") or {}):
        return None
    for tag in ("phonk", "slowed", "remix", "lofi"):
        if tag in candidate_tags and tag not in vibe_tags:
            return None
    if vibe.get("total_w"):
        for tag in _STRICT_TAGS:
            if tag in candidate_tags and tag not in vibe_tags:
                return None

    score = 0.0
    if vibe.get("lang"):
        score += 4.0 if profile["lang"] == vibe["lang"] else 0.5
    score += 1.6 * len(vibe_tags & candidate_tags)
    for tag in ("remix", "slowed", "lofi", "phonk"):
        if tag in vibe_tags and tag not in candidate_tags:
            score -= 1.0
    score -= 0.9 * abs(profile["energy"] - vibe.get("energy", 0.0))

    token_weights = vibe.get("tokens") or {}
    total_weight = vibe.get("total_w") or 1.0
    overlap = sum(token_weights[token] / total_weight for token in profile["tokens"] if token in token_weights)
    score += min(overlap, 2.0) * 1.8
    if anchor_seconds:
        ratio = seconds / anchor_seconds
        if ratio > 2.2 or ratio < 0.4:
            score -= 1.0
    last_auto = _last_auto.get(chat_id)
    if last_auto and SequenceMatcher(None, song_key(title), last_auto).ratio() > 0.6:
        score -= 1.5
    if re.search(r"\b(official|video song|lyrical|audio)\b", title, re.I):
        score += 0.4
    mix_position = cand.get("mix_pos")
    if mix_position is not None:
        score += max(0.0, 3.0 - 0.2 * mix_position)
    # Prefer reliable/known candidates when scores otherwise tie.
    score += min(float(cand.get("views", 0) or 0) / 1_000_000, 0.5)
    return score


def rank_candidates(cands: list, chat_id: int) -> list:
    """Filter, score, and de-duplicate a raw candidate list."""
    anchors = _anchors.get(chat_id, [])
    vibe = _blend([item["profile"] for item in anchors])
    anchor_seconds = (anchors[-1].get("seconds") or 0) if anchors else 0
    played_ids = set(_played_ids.get(chat_id, []))
    known_titles = list(_played_titles.get(chat_id, []))
    seen_ids, seen_titles, ranked = set(), [], []
    for candidate in cands:
        video_id = candidate.get("vidid")
        if not video_id or video_id in seen_ids or video_id in played_ids:
            continue
        key = song_key(candidate.get("title", ""))
        if _is_dup(key, known_titles) or _is_dup(key, seen_titles):
            continue
        score = score_candidate(candidate, vibe, chat_id, anchor_seconds)
        if score is None:
            continue
        seen_ids.add(video_id)
        seen_titles.append(key)
        ranked.append((score, candidate))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [dict(candidate, score=round(score, 2)) for score, candidate in ranked]


def weighted_pick(items: list) -> Optional[dict]:
    """Weighted, bounded exploration among near-best candidates."""
    if not items:
        return None
    best = items[0]["score"]
    top = [item for item in items[:_TOP_PICK] if item["score"] >= best - 1.0] or items[:1]
    weights = [max(0.05, 2.0 - (best - item["score"])) for item in top]
    return random.choices(top, weights=weights, k=1)[0]


# =========================================================
# CANDIDATE SOURCES
# =========================================================
def _cookie_file():
    folder = os.path.join(os.getcwd(), "MahiMusic", "assets")
    try:
        files = [filename for filename in os.listdir(folder) if filename.endswith(".txt")]
    except OSError:
        return None
    return os.path.join(folder, random.choice(files)) if files else None


def _fetch_mix_sync(video_id: str, limit: int = 25) -> list:
    options = {"quiet": True, "extract_flat": True, "skip_download": True,
               "playlistend": limit, "no_warnings": True}
    cookie = _cookie_file()
    if cookie:
        options["cookiefile"] = cookie
    url = f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}"
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)
    return (info or {}).get("entries") or []


def _from_mix_entry(entry: dict) -> Optional[dict]:
    if not entry:
        return None
    video_id, title = entry.get("id"), entry.get("title")
    if not video_id or not title:
        return None
    seconds = parse_duration(entry.get("duration"))
    return {
        "vidid": video_id, "title": title,
        "channel": entry.get("channel") or entry.get("uploader") or "",
        "link": f"https://www.youtube.com/watch?v={video_id}",
        "duration_sec": seconds,
        "duration_min": format_duration(seconds) if seconds else "Live",
        "thumb": entry.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    }


def _from_search_result(result: dict) -> Optional[dict]:
    video_id, title, duration = result.get("id"), result.get("title"), result.get("duration")
    if not video_id or not title or not duration:
        return None
    seconds = parse_duration(duration)
    thumbnails = result.get("thumbnails") or []
    channel = result.get("channel")
    channel = channel.get("name") if isinstance(channel, dict) else (channel or "")
    views = result.get("viewCount")
    if isinstance(views, dict):
        views = views.get("text") or views.get("short") or 0
    try:
        views = int(re.sub(r"[^0-9]", "", str(views or "0")))
    except ValueError:
        views = 0
    return {
        "vidid": video_id, "title": title, "channel": channel,
        "link": result.get("link") or f"https://www.youtube.com/watch?v={video_id}",
        "duration_sec": seconds, "duration_min": format_duration(seconds),
        "thumb": thumbnails[0].get("url", "").split("?")[0] if thumbnails else None,
        "views": views,
    }


_YT_NEXT_URL = "https://www.youtube.com/youtubei/v1/next?key=AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8"
_YT_CONTEXT = {"client": {"clientName": "WEB", "clientVersion": "2.20240229.01.00", "hl": "en"}}
_LABEL_RE = re.compile(r"(\d+)\s*(hour|minute|second)", re.I)


def _dig(node, *path):
    for key in path:
        if isinstance(key, int):
            if not isinstance(node, list) or key >= len(node):
                return None
            node = node[key]
        else:
            if not isinstance(node, dict):
                return None
            node = node.get(key)
        if node is None:
            return None
    return node


def _innertube_duration(video: dict) -> int:
    text = _dig(video, "lengthText", "simpleText")
    if text:
        return parse_duration(text)
    label = _dig(video, "lengthText", "accessibility", "accessibilityData", "label") or ""
    multipliers = {"hour": 3600, "minute": 60, "second": 1}
    return sum(int(number) * multipliers[unit.lower()] for number, unit in _LABEL_RE.findall(label))


def _from_innertube_entry(item: dict) -> Optional[dict]:
    video = (item or {}).get("playlistPanelVideoRenderer")
    if not video:
        return None
    video_id = video.get("videoId")
    title = _dig(video, "title", "simpleText") or _dig(video, "title", "runs", 0, "text")
    if not video_id or not title:
        return None
    seconds = _innertube_duration(video)
    return {
        "vidid": video_id, "title": title,
        "channel": _dig(video, "shortBylineText", "runs", 0, "text") or "",
        "link": f"https://www.youtube.com/watch?v={video_id}",
        "duration_sec": seconds,
        "duration_min": format_duration(seconds) if seconds else "Live",
        "thumb": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    }


async def _mix_innertube(video_id: str) -> list:
    payload = {"context": _YT_CONTEXT, "videoId": video_id, "playlistId": f"RD{video_id}"}
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(_YT_NEXT_URL, json=payload) as response:
            if response.status != 200:
                raise RuntimeError(f"innertube status {response.status}")
            data = await response.json(content_type=None)
    entries = _dig(data, "contents", "twoColumnWatchNextResults", "playlist", "playlist", "contents") or []
    return [item for item in (_from_innertube_entry(entry) for entry in entries) if item]


async def _mix(video_id: str) -> list:
    if not video_id:
        return []
    try:
        fast = await _mix_innertube(video_id)
        if len(fast) >= 3:
            return fast
    except Exception as exc:
        print(f"[AUTOPLAY INNERTUBE ERROR] {type(exc).__name__}: {exc}")
    loop = asyncio.get_running_loop()
    try:
        entries = await asyncio.wait_for(
            loop.run_in_executor(None, _fetch_mix_sync, video_id, 25), timeout=45
        )
    except Exception as exc:
        print(f"[AUTOPLAY MIX ERROR] {type(exc).__name__}: {exc}")
        return []
    return [item for item in (_from_mix_entry(entry) for entry in entries) if item]


async def _search(query: str, limit: int = 15) -> list:
    if not query:
        return []
    try:
        data = await asyncio.wait_for(VideosSearch(query, limit=limit).next(), timeout=25)
    except Exception as exc:
        print(f"[AUTOPLAY SEARCH ERROR] {type(exc).__name__}: {exc}")
        return []
    results = data.get("result", []) if isinstance(data, dict) else []
    return [item for item in (_from_search_result(result) for result in results) if item]


def _profile_queries(chat_id: int, seed_title: str) -> list:
    """Build distinct searches from the most recent user-picked listening vibe."""
    vibe = _blend([item["profile"] for item in _anchors.get(chat_id, [])])
    lang = vibe.get("lang")
    moods = [tag for tag in ("sad", "romantic", "party", "devotional", "lofi", "slowed",
                             "remix", "phonk", "rap", "retro", "ghazal", "acoustic",
                             "attitude", "instrumental") if tag in vibe.get("tags", set())]
    token_weights = vibe.get("tokens") or {}
    top_tokens = [token for token, _ in sorted(token_weights.items(), key=lambda item: -item[1])[:2]]
    queries = []
    if top_tokens:
        queries.append(f"{' '.join(top_tokens)} songs")
    if lang and moods:
        queries.append(f"{lang} {moods[0]} songs")
    elif lang:
        queries.append(f"{lang} songs latest hits")
    if seed_title:
        queries.append(f"songs like {seed_title}")
    return list(dict.fromkeys(queries))[:3]


async def _build_pool(chat_id: int, seed_title: str, seed_vidid: str) -> list:
    anchors = _anchors.get(chat_id, [])
    anchor_ids = [item["vidid"] for item in anchors if item.get("vidid") and _YT_ID.match(str(item["vidid"]))]
    main_id = anchor_ids[-1] if anchor_ids else seed_vidid
    raw = []
    if main_id:
        for index, candidate in enumerate(await _mix(main_id)):
            candidate["mix_pos"] = index
            raw.append(candidate)
    ranked = rank_candidates(raw, chat_id)
    if len(ranked) < 3 and seed_vidid and seed_vidid != main_id:
        raw.extend(await _mix(seed_vidid))
        ranked = rank_candidates(raw, chat_id)
    if len(ranked) < 3:
        for query in _profile_queries(chat_id, seed_title):
            raw.extend(await _search(query))
            ranked = rank_candidates(raw, chat_id)
            if len(ranked) >= 5:
                break
    return ranked[:_POOL_SIZE]


# =========================================================
# PUBLIC API
# =========================================================
async def fetch_autoplay_track(chat_id: int, seed_title: str, seed_vidid: str = None):
    """Return and reserve the next on-vibe track, or None when no match exists.

    A per-chat lock prevents concurrent end-of-stream callbacks from handing
    out the same recommendation twice. Reserving the selected ID before the
    lock is released also keeps a second request from selecting that same track
    while the first caller is downloading it.
    """
    lock = _fetch_locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        return await _fetch_autoplay_track_locked(chat_id, seed_title, seed_vidid)


async def _fetch_autoplay_track_locked(chat_id: int, seed_title: str, seed_vidid: str = None):
    if not (seed_vidid and _YT_ID.match(str(seed_vidid))):
        last = _last_yt.get(chat_id)
        if last:
            seed_vidid, seed_title = last["vidid"], last["title"]

    if seed_vidid:
        remember_played(chat_id, seed_vidid)
    if not _anchors.get(chat_id) and seed_title:
        note_played(chat_id, seed_title, seed_vidid)

    state = _pool.get(chat_id)
    pool_fresh = bool(state) and time.time() - state["ts"] < _POOL_TTL
    played_ids = set(_played_ids.get(chat_id, []))
    items = [item for item in (state["items"] if pool_fresh else [])
             if item["vidid"] not in played_ids]

    # Refresh a shallow pool before it becomes empty; fetching is serialized by
    # the per-chat lock, so concurrent callbacks cannot create duplicate picks.
    if len(items) < 2:
        new_items = await _build_pool(chat_id, seed_title, seed_vidid)
        known_ids = {item["vidid"] for item in items}
        items.extend(item for item in new_items if item["vidid"] not in known_ids)
        items.sort(key=lambda item: item["score"], reverse=True)

    if not items:
        _pool.pop(chat_id, None)
        return None

    picked = weighted_pick(items)
    if not picked:
        return None

    # Reserve immediately; the playback caller may still need time to resolve
    # or download the stream before the next callback is received.
    remember_played(chat_id, picked["vidid"])
    _played_titles.setdefault(chat_id, []).append(song_key(picked["title"]))
    if len(_played_titles[chat_id]) > _TITLE_HISTORY_LIMIT:
        del _played_titles[chat_id][:_TITLE_HISTORY_LIMIT]
    _last_auto[chat_id] = song_key(picked["title"])
    remaining = [item for item in items if item["vidid"] != picked["vidid"]]
    _pool[chat_id] = {"ts": time.time(), "items": remaining}
    return picked

# ===========================================================
# ©️ 2026-27 All Rights Reserved by Beta Bots
# ===========================================================
