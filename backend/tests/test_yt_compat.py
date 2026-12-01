from chatspectre.collect.yt_compat import LIVE_CHAT, TOP_CHAT, status_from_initial_data, with_chat_view

# Placeholder tokens seen on the watch page for "Top chat replay" and "Live chat replay"; they differ only in the view.
TOP = "op2w0wQSGgBAAXIMCAQYACAAKAEwADgA"
LIVE = "op2w0wQSGgBAAXIMCAEYACAAKAEwADgA"


def test_with_chat_view_switches_between_views():
    assert with_chat_view(TOP, LIVE_CHAT) == LIVE
    assert with_chat_view(LIVE, TOP_CHAT) == TOP


def test_with_chat_view_keeps_url_encoded_padding():
    token = "0ofMyAMWGgAwAYIBDAgBGAAgACgBMAA4AKgBAQ%3D%3D"  # no view marker in this shape
    result = with_chat_view(token, LIVE_CHAT)
    assert result is None or result.endswith("%3D")


def test_with_chat_view_returns_none_for_garbage():
    assert with_chat_view("not base64 !!", LIVE_CHAT) is None


def _initial(primary):
    return {"contents": {"twoColumnWatchNextResults": {"results": {"results": {"contents": [{"videoPrimaryInfoRenderer": primary}]}}}}}


def test_status_from_initial_data():
    assert status_from_initial_data(_initial({"viewCount": {"videoViewCountRenderer": {"isLive": True}}})) == "live"
    assert status_from_initial_data(_initial({"dateText": {"simpleText": "Scheduled for Dec 3, 2026"}})) == "upcoming"
    assert status_from_initial_data(_initial({"dateText": {"simpleText": "Streamed live on Nov 2, 2026"}})) == "past"
    assert status_from_initial_data({}) is None
