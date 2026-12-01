"""Compatibility patches for chat-downloader 0.2.8 against current YouTube pages.

Observed in December 2026:

1. YouTube may answer the watch page with an empty player response ("Sign in to confirm you're not a bot").
   chat-downloader then can't tell whether the stream is live and treats it as a finished premiere. We pass the
   status we already know from the Data API as a hint, and fall back to the "watching now" flag in ytInitialData.
2. The "Top chat / Live chat" selector on the watch page now carries placeholder tokens without a video ID.
   The watch page still has one real default continuation (the Top chat view). We switch it to the unfiltered
   Live chat view by changing the view byte in the token. The popout chat page is a fallback for live streams.
3. The `/live_chat?continuation=…` page that chat-downloader loads for the first batch of messages now returns an
   error page. We fetch that first batch through the same `get_live_chat(_replay)` API the rest of the session uses.

Each patch only takes effect when the original code path comes up empty, so they turn into no-ops once
chat-downloader is fixed upstream. `apply()` is idempotent.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
from typing import Any
from urllib.parse import unquote

log = logging.getLogger(__name__)

_INIT_PAGE_RE = re.compile(r"^https://www\.youtube\.com/(live_chat(?:_replay)?)\?continuation=(.+)$")
_SUBMENU_PATH = (
    "contents",
    "liveChatRenderer",
    "header",
    "liveChatHeaderRenderer",
    "viewSelector",
    "sortFilterSubMenuRenderer",
    "subMenuItems",
)
_WATCH_CHAT = ("contents", "twoColumnWatchNextResults", "conversationBar")
# Protobuf bytes for the chat view inside a continuation token: field 14 (len 12) -> field 1 = view.
_VIEW_PREFIX = b"r\x0c\x08"
TOP_CHAT, LIVE_CHAT = 4, 1

_local = threading.local()
_applied = False


def set_status_hint(status: str | None) -> None:
    """Tell the next chat lookup on this thread whether the video is 'live', 'upcoming' or 'past'."""
    _local.status = status


def status_from_initial_data(yt_initial_data: dict[str, Any] | None) -> str | None:
    """Best-effort live/past detection from the watch page's ytInitialData."""
    if not yt_initial_data:
        return None
    contents = (
        yt_initial_data.get("contents", {})
        .get("twoColumnWatchNextResults", {})
        .get("results", {})
        .get("results", {})
        .get("contents", [])
    )
    for block in contents:
        primary = block.get("videoPrimaryInfoRenderer")
        if primary:
            view_count = primary.get("viewCount", {}).get("videoViewCountRenderer", {})
            if view_count.get("isLive"):
                return "live"
            date_text = json.dumps(primary.get("dateText", {})).lower()
            if "scheduled" in date_text or "premieres" in date_text:
                return "upcoming"
            return "past"
    return None


def with_chat_view(token: str, view: int) -> str | None:
    """Return `token` switched to another chat view (TOP_CHAT / LIVE_CHAT), or None if it has no view field."""
    raw = unquote(token)
    urlsafe = "-" in raw or "_" in raw
    decode = base64.urlsafe_b64decode if urlsafe else base64.b64decode
    encode = base64.urlsafe_b64encode if urlsafe else base64.b64encode
    try:
        data = decode(raw + "=" * (-len(raw) % 4))
    except ValueError:
        return None
    for current in (TOP_CHAT, LIVE_CHAT):
        marker = _VIEW_PREFIX + bytes([current])
        if marker in data:
            switched = data.replace(marker, _VIEW_PREFIX + bytes([view]), 1)
            return encode(switched).decode().replace("=", "%3D")
    return None


def _usable(continuation_info: dict[str, str] | None) -> bool:
    """The bot-check watch page carries placeholder tokens (~40 chars, no video ID); real ones are 150+ chars."""
    return bool(continuation_info) and all(len(token) >= 100 for token in continuation_info.values())


def apply() -> None:
    global _applied
    if _applied:
        return
    from chat_downloader.errors import ChatDisabled, ParsingError
    from chat_downloader.sites.youtube import YouTubeChatDownloader
    from chat_downloader.utils.core import multi_get

    original_parse = YouTubeChatDownloader._parse_video_data
    original_initial_info = YouTubeChatDownloader._get_initial_info

    def _continuations(self, video_id, details, yt_initial_data, params) -> dict[str, str]:
        default = multi_get(
            yt_initial_data, *_WATCH_CHAT, "liveChatRenderer", "continuations", 0, "reloadContinuationData", "continuation"
        )
        if default:
            top, live = with_chat_view(default, TOP_CHAT), with_chat_view(default, LIVE_CHAT)
            if top and live:
                return {"Top chat": top, "Live chat": live}
        if details.get("status") != "past":
            try:
                popout, _, _ = original_initial_info(self, f"https://www.youtube.com/live_chat?is_popout=1&v={video_id}", params)
                items = multi_get(popout, *_SUBMENU_PATH) or []
                found = {
                    item["title"]: item["continuation"]["reloadContinuationData"]["continuation"]
                    for item in items
                    if multi_get(item, "continuation", "reloadContinuationData", "continuation")
                }
                if _usable(found):
                    return found
            except ParsingError:
                pass
        if default:
            log.warning("Could not switch %s to the unfiltered Live chat view; using the default view", video_id)
            # chat-downloader reads index 1 for "live" chat, so list the default twice.
            return {"Default": default, "Default (live)": default}
        return {}

    def _parse_video_data(self, video_id, params=None, video_type="video"):
        details, player_response, yt_initial_data, ytcfg = original_parse(self, video_id, params, video_type)
        self._chatspectre_ytcfg = ytcfg

        if not (player_response or {}).get("videoDetails"):
            status = getattr(_local, "status", None) or status_from_initial_data(yt_initial_data)
            if status:
                details["status"] = status
                details["video_type"] = "video"
            log.debug("Player response unavailable; using status %r", details.get("status"))

        unavailable = multi_get(
            yt_initial_data, *_WATCH_CHAT, "conversationBarRenderer", "availabilityMessage", "messageRenderer", "text", "runs"
        )
        if unavailable:
            raise ChatDisabled("".join(run.get("text", "") for run in unavailable))

        if not _usable(details.get("continuation_info")):
            details["continuation_info"] = _continuations(self, video_id, details, yt_initial_data, params)
            log.debug("Chat continuations: %s", list(details["continuation_info"]))
        return details, player_response, yt_initial_data, ytcfg

    def _get_initial_info(self, url, params=None):
        match = _INIT_PAGE_RE.match(url)
        ytcfg = getattr(self, "_chatspectre_ytcfg", None)
        if match and ytcfg and ytcfg.get("INNERTUBE_API_KEY"):
            api_type, continuation = match.groups()
            body: dict[str, Any] = {"context": ytcfg.get("INNERTUBE_CONTEXT") or {}, "continuation": continuation}
            if api_type == "live_chat_replay":
                body["currentPlayerState"] = {"playerOffsetMs": "0"}
            info = self._get_continuation_info(
                self._YOUTUBE_CHAT_API_TEMPLATE.format(api_type, ytcfg["INNERTUBE_API_KEY"]), params, json=body
            )
            return info, ytcfg, {}
        return original_initial_info(self, url, params)

    YouTubeChatDownloader._parse_video_data = _parse_video_data
    YouTubeChatDownloader._get_initial_info = _get_initial_info
    _applied = True
