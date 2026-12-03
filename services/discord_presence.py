# if you make this better do a pr
import time
from threading import Event

from pypresence import Presence

from config import DISCORD_CLIENT_ID

PRESENCE_UPDATE_INTERVAL_SECONDS = 2


class DiscordPresence:
    def __init__(self):
        self.rpc = None
        self.connected = False
        self.last_track = None
        self.playback_started_at = None
        self.last_position = 0
        self.last_status = None

    def reset_playback_clock(self):
        self.last_track = None
        self.playback_started_at = None
        self.last_position = 0
        self.last_status = None

    def connect(self):
        if not DISCORD_CLIENT_ID:
            return False
        try:
            self.rpc = Presence(DISCORD_CLIENT_ID)
            self.rpc.connect()
            self.connected = True
            print("[Discord] Connected successfully.")
            return True
        except Exception as error:
            self.connected = False
            self.rpc = None
            print(f"[Discord] Connection failed: {error}")
            return False

    def disconnect(self):
        try:
            if self.rpc and self.connected:
                self.rpc.clear()
                self.rpc.close()
        except Exception as error:
            print(f"[Discord] Disconnect failed: {error}")
        finally:
            self.connected = False
            self.rpc = None

    def update(self, track):
        if not self.connected:
            return
        if track["status"] == "stopped":
            self.rpc.clear()
            self.reset_playback_clock()
            print("[Discord] Playback stopped.")
            return

        title = track["title"]
        artist = track["artist"]
        album = track["album"]
        artwork = track.get("artwork", "").strip()
        track_key = f"{title}:{artist}"
        is_new_track = track_key != self.last_track
        if is_new_track:
            self.last_track = track_key
            print(f"[Discord] Now playing: {title} - {artist}")
            print(f"[Discord] Artwork: {artwork or 'Not provided'}")

        position = max(0, track["position"])
        now = time.time()
        reported_start = track.get("started_at")
        if isinstance(reported_start, (int, float)):
            self.playback_started_at = reported_start
        elif is_new_track or self.playback_started_at is None:
            self.playback_started_at = now - position
        elif track["status"] == "playing" and (
            self.last_status == "paused" or position != self.last_position
        ):
            self.playback_started_at = now - position
        self.last_position = position
        self.last_status = track["status"]

        state = f"{artist} • {album}"
        if track["status"] == "paused":
            state = f"Paused • {artist}"

        payload = {
            "details": title[:128],
            "state": state[:128],
            "large_text": album[:128] if album else "Apple Music",
            "start": (
                int(self.playback_started_at)
                if track["status"] == "playing"
                else None
            ),
        }
        if artwork.startswith(("https://", "http://")):
            payload["large_image"] = artwork
        else:
            payload["large_image"] = "apple_music"
        self.rpc.update(**payload)


presence = DiscordPresence()


def presence_worker(get_track, stop_event: Event):
    while not stop_event.is_set():
        try:
            track = get_track()
            if not presence.connected:
                presence.connect()
            if presence.connected:
                if track:
                    presence.update(track)
                else:
                    presence.rpc.clear()
                    presence.reset_playback_clock()
        except Exception as error:
            print(f"[Presence] Error: {error}")
            presence.disconnect()
        stop_event.wait(PRESENCE_UPDATE_INTERVAL_SECONDS)
