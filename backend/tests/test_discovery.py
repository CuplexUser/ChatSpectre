from chatspectre.collect.discovery import backfill_channel
from chatspectre.collect.youtube_api import YouTubeApiError
from chatspectre.db import utcnow

CHANNEL = "UCabcdefghijklmnopqrstuv"


class FakeApi:
    """Two pages in the live-streams playlist; optionally no live playlist at all (HTTP 404)."""

    def __init__(self, has_live_playlist=True):
        self.has_live_playlist = has_live_playlist
        self.playlists: list[str] = []

    def playlist_items(self, playlist_id, page_token=None):
        self.playlists.append(playlist_id)
        if playlist_id.startswith("UULV"):
            if not self.has_live_playlist:
                raise YouTubeApiError("playlistItems: HTTP 404: The playlist identified with the request's playlistId parameter cannot be found.")
            return (["live1", "live2"], "page2") if page_token is None else (["live3"], None)
        return ["vid1"], None

    def videos(self, ids):
        return [
            {"id": i, "snippet": {"title": i, "liveBroadcastContent": "none"},
             "liveStreamingDetails": {"actualStartTime": "2026-11-01T00:00:00Z", "actualEndTime": "2026-11-01T02:00:00Z"}}
            for i in ids
        ]


def _add_channel(conn):
    conn.execute(
        "INSERT INTO channels(channel_id, title, uploads_playlist, added_at) VALUES(?, 'Test', ?, ?)",
        (CHANNEL, "UU" + CHANNEL[2:], utcnow()),
    )


def test_backfill_pages_through_live_streams_playlist(conn):
    _add_channel(conn)
    api = FakeApi()
    assert backfill_channel(conn, api, CHANNEL) == 2
    assert backfill_channel(conn, api, CHANNEL) == 1
    assert backfill_channel(conn, api, CHANNEL) == 0  # END reached, no API call
    assert api.playlists == ["UULV" + CHANNEL[2:]] * 2
    statuses = {r[0] for r in conn.execute("SELECT live_status FROM streams")}
    assert statuses == {"completed"}


def test_backfill_falls_back_to_uploads_without_live_playlist(conn):
    _add_channel(conn)
    api = FakeApi(has_live_playlist=False)
    assert backfill_channel(conn, api, CHANNEL) == 1
    assert tuple(conn.execute("SELECT live_backfill_token, backfill_token FROM channels").fetchone()) == ("NONE", "END")
    assert backfill_channel(conn, api, CHANNEL) == 0
    assert api.playlists == ["UULV" + CHANNEL[2:], "UU" + CHANNEL[2:]]  # 404 is remembered


def test_refresh_marks_streams_youtube_no_longer_returns(conn, monkeypatch):
    from chatspectre.collect import discovery

    _add_channel(conn)
    for vid, record_state in (("gone", "queued"), ("kept", "none")):
        conn.execute(
            "INSERT INTO streams(video_id, channel_id, live_status, record_state) VALUES(?, ?, 'upcoming', ?)",
            (vid, CHANNEL, record_state),
        )
    monkeypatch.setattr(discovery, "fetch_rss_video_ids", lambda _: [])

    class Api(FakeApi):
        def videos(self, ids):
            return [v for v in super().videos(ids) if v["id"] != "gone"]

    discovery.refresh_channel(conn, Api(), CHANNEL)
    rows = {r[0]: tuple(r)[1:] for r in conn.execute("SELECT video_id, live_status, record_state FROM streams")}
    assert rows == {"gone": ("unavailable", "error"), "kept": ("completed", "none")}
