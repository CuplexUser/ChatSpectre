import io
import logging

import httpx
import pytest

from chatspectre.collect.youtube_api import YouTubeApi
from chatspectre.logs import mask_secrets

KEY = "AIzaNotARealKey-123_456"


@pytest.fixture
def log():
    """A logger with its own handler, set up like the worker's, and what it has written."""
    out = io.StringIO()
    logger = logging.getLogger("test-mask")
    handler = logging.StreamHandler(out)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    mask_secrets(KEY)
    yield logger, out
    logger.removeHandler(handler)


def test_key_is_masked_in_messages_and_arguments(log):
    logger, out = log
    logger.warning("GET %s", httpx.URL(f"https://example.com/videos?key={KEY}&id=1"))
    assert out.getvalue() == "WARNING GET https://example.com/videos?key=***&id=1\n"


def test_key_is_masked_in_tracebacks(log):
    logger, out = log
    try:
        raise RuntimeError(f"failed: {KEY}")
    except RuntimeError:
        logger.exception("oops")
    assert "RuntimeError: failed: ***" in out.getvalue()
    assert KEY not in out.getvalue()


def test_masking_twice_changes_nothing(log):
    logger, out = log
    mask_secrets(KEY)
    logger.warning("plain")
    assert out.getvalue() == "WARNING plain\n"


def test_key_is_sent_as_a_header_not_in_the_url(conn):
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(200, json={"items": []})

    api = YouTubeApi(conn, api_key=KEY)
    api.client = httpx.Client(transport=httpx.MockTransport(respond))
    api.videos(["abc"])
    assert KEY not in str(seen[0].url)
    assert seen[0].headers["X-Goog-Api-Key"] == KEY
