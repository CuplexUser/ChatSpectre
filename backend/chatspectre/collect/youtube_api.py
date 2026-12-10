"""Thin YouTube Data API v3 client. Every call records its quota cost in the database."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import settings
from ..db import add_quota

API_BASE = "https://www.googleapis.com/youtube/v3"

_CHANNEL_ID_RE = re.compile(r"^UC[\w-]{22}$")
_HANDLE_RE = re.compile(r"^@[\w.\-·]{3,30}$")


class YouTubeApiError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChannelRef:
    channel_id: str | None = None
    handle: str | None = None


def parse_channel_input(value: str) -> ChannelRef:
    """Accepts @handle, a bare channel ID, or a youtube.com channel URL."""
    value = value.strip()
    if _CHANNEL_ID_RE.match(value):
        return ChannelRef(channel_id=value)
    if _HANDLE_RE.match(value):
        return ChannelRef(handle=value)
    match = re.search(r"youtube\.com/(?:channel/(UC[\w-]{22})|(@[^/?#]+))", value)
    if match:
        if match.group(1):
            return ChannelRef(channel_id=match.group(1))
        return ChannelRef(handle=match.group(2))
    if re.match(r"^[\w.\-]{3,30}$", value):
        return ChannelRef(handle="@" + value)
    raise ValueError(f"Could not read a channel handle or ID from {value!r}")


class YouTubeApi:
    def __init__(self, conn: sqlite3.Connection, api_key: str | None = None) -> None:
        self.conn = conn
        self.api_key = api_key if api_key is not None else settings.youtube_api_key
        self.client = httpx.Client(timeout=20)

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def _get(self, resource: str, params: dict[str, Any], cost: int = 1) -> dict[str, Any]:
        if not self.api_key:
            raise YouTubeApiError("YOUTUBE_API_KEY is not set; add it to .env")
        # The key goes in a header, not the URL: URLs end up in logs and error messages.
        resp = self.client.get(f"{API_BASE}/{resource}", params=params, headers={"X-Goog-Api-Key": self.api_key})
        add_quota(self.conn, cost)
        if resp.status_code != 200:
            try:
                message = resp.json()["error"]["message"]
            except Exception:
                message = resp.text[:300]
            raise YouTubeApiError(f"{resource}: HTTP {resp.status_code}: {message}")
        return resp.json()

    def resolve_channel(self, ref: ChannelRef) -> dict[str, Any] | None:
        params: dict[str, Any] = {"part": "snippet,contentDetails"}
        if ref.channel_id:
            params["id"] = ref.channel_id
        else:
            params["forHandle"] = ref.handle
        items = self._get("channels", params).get("items", [])
        return items[0] if items else None

    def channels(self, ids: list[str]) -> list[dict[str, Any]]:
        """channels.list for up to 50 IDs (snippet + statistics)."""
        if not ids:
            return []
        data = self._get("channels", {"part": "snippet,statistics", "id": ",".join(ids[:50]), "maxResults": 50})
        return data.get("items", [])

    def videos(self, ids: list[str]) -> list[dict[str, Any]]:
        """videos.list for up to 50 IDs with live streaming details."""
        if not ids:
            return []
        data = self._get(
            "videos",
            {"part": "snippet,liveStreamingDetails", "id": ",".join(ids[:50]), "maxResults": 50},
        )
        return data.get("items", [])

    def playlist_items(self, playlist_id: str, page_token: str | None = None) -> tuple[list[str], str | None]:
        params: dict[str, Any] = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50}
        if page_token:
            params["pageToken"] = page_token
        data = self._get("playlistItems", params)
        ids = [item["contentDetails"]["videoId"] for item in data.get("items", [])]
        return ids, data.get("nextPageToken")

    def close(self) -> None:
        self.client.close()
