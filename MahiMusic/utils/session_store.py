"""Persistent storage for assistant string sessions in MongoDB."""

from typing import Optional

from MahiMusic.core.mongo import mongodb

_collection = mongodb.assistant_sessions


async def get_saved_session(slot: int = 1) -> Optional[str]:
    """Return the saved string session for the given assistant slot, if any."""
    doc = await _collection.find_one({"_id": f"STRING{slot}"})
    if not doc:
        return None
    val = doc.get("session")
    return str(val).strip() if val else None


async def save_session(session_string: str, slot: int = 1) -> None:
    """Persist an assistant string session to MongoDB."""
    await _collection.update_one(
        {"_id": f"STRING{slot}"},
        {"$set": {"session": str(session_string).strip()}},
        upsert=True,
    )


async def clear_session(slot: int = 1) -> None:
    """Remove a saved assistant string session from MongoDB."""
    await _collection.delete_one({"_id": f"STRING{slot}"})


async def get_saved_session_by_key(key: str) -> Optional[str]:
    """Return a saved session string by arbitrary key."""
    doc = await _collection.find_one({"_id": str(key)})
    if not doc:
        return None
    val = doc.get("session")
    return str(val).strip() if val else None


async def save_session_by_key(key: str, session_string: str) -> None:
    """Persist a session string by arbitrary key."""
    await _collection.update_one(
        {"_id": str(key)},
        {"$set": {"session": str(session_string).strip()}},
        upsert=True,
    )
