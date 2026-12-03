import asyncio
import json
import re
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from threading import Event, Lock
from typing import Literal
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import FastAPI
from pydantic import BaseModel, Field, field_validator

from config import API_HOST, API_PORT
from services.discord_presence import presence, presence_worker

track_lock = Lock()
current_track: dict | None = None
artwork_cache: OrderedDict[str, str] = OrderedDict()
artwork_cache_lock = Lock()
ARTWORK_CACHE_LIMIT = 256


def parse_duration(value: object) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return 0.0
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            return float(value)

        if value.startswith(":"):
            value = value[1:]
        parts = value.split(":")
        if len(parts) == 2:
            minutes, seconds = parts
            if re.fullmatch(r"\d+", minutes) and re.fullmatch(
                r"\d+(?:\.\d+)?", seconds
            ):
                seconds_value = float(seconds)
                if seconds_value < 60:
                    return int(minutes) * 60 + seconds_value
        elif len(parts) == 3:
            hours, minutes, seconds = parts
            if (
                re.fullmatch(r"\d+", hours)
                and re.fullmatch(r"\d+", minutes)
                and re.fullmatch(r"\d+(?:\.\d+)?", seconds)
            ):
                minutes_value = int(minutes)
                seconds_value = float(seconds)
                if minutes_value < 60 and seconds_value < 60:
                    return (
                        int(hours) * 3600
                        + minutes_value * 60
                        + seconds_value
                    )
    raise ValueError("Invalid duration format")


class PlaybackUpdate(BaseModel):
    title: str = Field(default="", max_length=512)
    artist: str = Field(default="", max_length=512)
    album: str = Field(default="", max_length=512)
    artwork: str = Field(default="", max_length=2048)
    status: Literal["playing", "paused", "stopped"] = "stopped"
    position: float = Field(default=0, ge=0)
    duration: float = Field(default=0, ge=0)

    @field_validator("duration", "position", mode="before")
    @classmethod
    def convert_time_values(cls, value):
        return parse_duration(value)


def find_artwork(title: str, artist: str) -> str:
    normalized_title = title.strip().casefold()
    normalized_artist = artist.strip().casefold()
    if not normalized_title or not normalized_artist:
        return ""

    key = f"{normalized_title}:{normalized_artist}"
    with artwork_cache_lock:
        if key in artwork_cache:
            artwork_cache.move_to_end(key)
            return artwork_cache[key]

    params = urlencode(
        {
            "term": f"{title} {artist}",
            "entity": "song",
            "limit": 10,
            "country": "us",
        }
    )
    request = Request(
        f"https://itunes.apple.com/search?{params}",
        headers={"User-Agent": "M2D-Bridge/1.0"},
    )
    artwork = ""
    lookup_succeeded = False
    try:
        with urlopen(request, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Unexpected iTunes Search response")
        lookup_succeeded = True
        for result in data.get("results", []):
            track_name = result.get("trackName", "")
            artist_name = result.get("artistName", "")
            if (
                isinstance(track_name, str)
                and isinstance(artist_name, str)
                and track_name.strip().casefold() == normalized_title
                and artist_name.strip().casefold() == normalized_artist
            ):
                artwork = result.get("artworkUrl100", "")
                if isinstance(artwork, str) and artwork:
                    artwork = artwork.replace("100x100", "600x600")
                    print(f"[Artwork] Found: {artwork}")
                    break
                artwork = ""
    except Exception as error:
        print(f"[Artwork] Lookup failed: {error}")

    if lookup_succeeded:
        with artwork_cache_lock:
            artwork_cache[key] = artwork
            artwork_cache.move_to_end(key)
            while len(artwork_cache) > ARTWORK_CACHE_LIMIT:
                artwork_cache.popitem(last=False)
    return artwork


def get_track():
    global current_track
    with track_lock:
        if current_track is None:
            return None
        track = current_track.copy()
        if track["status"] == "stopped":
            return None
        now = time.time()
        duration = track.get("duration", 0)
        started_at = track.get("started_at", now)
        if (
            track["status"] == "playing"
            and duration > 0
            and now > started_at + duration + 30
        ):
            current_track = None
            return None
        return track


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = Event()
    worker = asyncio.create_task(
        asyncio.to_thread(presence_worker, get_track, stop_event)
    )
    try:
        yield
    finally:
        stop_event.set()
        await worker
        presence.disconnect()


app = FastAPI(title="M2D Bridge", version="1.0.0", lifespan=lifespan)


@app.get("/")
def home():
    return {"name": "M2D Bridge", "version": "1.0.0", "status": "online"}


@app.get("/health")
def health():
    track = get_track()
    return {
        "api": "online",
        "discord": presence.connected,
        "playing": track is not None and track["status"] == "playing",
    }


@app.get("/api/v1/debug/latest")
def debug_latest():
    with track_lock:
        if current_track is None:
            return {
                "received": False,
                "message": "No playback data received yet",
            }
        track = current_track.copy()

    artwork = track.get("artwork", "")
    return {
        "received": True,
        "title": track.get("title"),
        "artist": track.get("artist"),
        "album": track.get("album"),
        "status": track.get("status"),
        "position": track.get("position"),
        "duration": track.get("duration"),
        "artwork": artwork,
        "artwork_type": type(artwork).__name__,
        "artwork_length": len(artwork) if isinstance(artwork, str) else None,
        "artwork_is_url": isinstance(artwork, str)
        and artwork.startswith(("https://", "http://")),
    }


@app.post("/api/v1/playback")
def playback(update: PlaybackUpdate):
    global current_track
    data = update.model_dump()

    if data["status"] != "stopped" and not data["title"].strip():
        return {"success": False, "message": "Song title is missing"}

    received_at = time.time()
    if data["status"] != "stopped" and not data["artwork"].startswith(
        ("https://", "http://")
    ):
        data["artwork"] = find_artwork(data["title"], data["artist"])

    with track_lock:
        previous = current_track
        same_track = False
        if previous is not None and previous.get("status") in ("playing", "paused"):
            same_track = (
                data["status"] in ("playing", "paused")
                and data["title"].strip().casefold()
                == previous.get("title", "").strip().casefold()
                and data["artist"].strip().casefold()
                == previous.get("artist", "").strip().casefold()
                and data["album"].strip().casefold()
                == previous.get("album", "").strip().casefold()
            )

        if same_track:
            previous_status = previous["status"]
            previous_started_at = previous.get(
                "started_at", received_at - previous.get("position", 0)
            )
            previous_position = previous.get("position", 0)

            if data["status"] == "paused":
                data["started_at"] = previous_started_at
                data["paused_at"] = (
                    previous.get("paused_at", received_at)
                    if previous_status == "paused"
                    else received_at
                )
            elif previous_status == "paused":
                paused_at = previous.get("paused_at", received_at)
                if data["position"] != previous_position and data["position"] > 0:
                    data["started_at"] = received_at - data["position"]
                else:
                    data["started_at"] = previous_started_at + max(
                        0, received_at - paused_at
                    )
                data.pop("paused_at", None)
            elif data["position"] != previous_position:
                data["started_at"] = received_at - data["position"]
            else:
                data["started_at"] = previous_started_at
        else:
            data["started_at"] = received_at - data["position"]
            if data["status"] == "paused":
                data["paused_at"] = received_at

        current_track = data
    return {
        "success": True,
        "message": "Playback updated",
        "artwork_found": bool(data["artwork"]),
    }


@app.post("/api/v1/clear")
def clear():
    global current_track
    with track_lock:
        current_track = None
    return {"success": True, "message": "Playback cleared"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=API_HOST, port=API_PORT)
