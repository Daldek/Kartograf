"""The sizes of the files a plan would download, asked of GUGiK's file server.

The sheet indexes, the LAZ index and the package channels name a URL and no size, so a
plan could not say how much it downloads. ``opendata.geoportal.gov.pl`` answers a
``HEAD`` of a sheet or a tile in 0.1-0.3 s (measured 2026-12-25), so a plan of up to
``MAX_ASKED`` files asks each; a larger one stays without sizes.
"""

import logging
from collections.abc import Iterable
from dataclasses import replace
from urllib.parse import urlsplit

from kartograf.bounds import carried
from kartograf.download.plan import TODO_STATUSES, PlanItem
from kartograf.exceptions import DownloadError
from kartograf.interrupt import run_parallel
from kartograf.transport.http import SessionPerThread, head_signal

logger = logging.getLogger(__name__)

_HOST = "opendata.geoportal.gov.pl"
# As the volume limit of an area of packages (``collections.VOLUME_FILES``).
MAX_ASKED = 100
_WORKERS = 8
# A large package is answered after about 3.5 s per GB; a plan does not wait longer.
_TIMEOUT = 30
_sessions = SessionPerThread()


def _length(url: str) -> int | None:
    """Return the ``Content-Length`` of a file; ``None``: no answer or none given."""
    try:
        signal = head_signal(
            _sessions.get(), url, timeout=_TIMEOUT, retries=1, identity=True
        )
    except DownloadError as e:
        logger.debug("HEAD %s: %s", url, e)
        return None
    length: int | None = signal["content_length"]
    return length


def with_sizes(items: Iterable[PlanItem]) -> tuple[PlanItem, ...]:
    """Return the positions, those to download with the size of their file.

    Asked: a ``missing`` or ``newer`` position whose bytes are a file of GUGiK's file
    server and whose size nothing has told yet. A request that fails leaves the size
    unknown; it is no failed check.
    """
    found = tuple(items)
    urls = {
        item.fetch.url
        for item in found
        if item.status in TODO_STATUSES
        and item.fetch is not None
        and item.fetch.size_bytes is None
        and item.fetch.url is not None
        and urlsplit(item.fetch.url).hostname == _HOST
    }
    if not urls or len(urls) > MAX_ASKED:
        return found
    asked = sorted(urls)
    lengths = run_parallel(carried(_length), asked, workers=_WORKERS)
    sizes: dict[str | None, int | None] = dict(zip(asked, lengths, strict=True))
    return tuple(
        replace(item, fetch=replace(item.fetch, size_bytes=sizes[item.fetch.url]))
        if item.fetch is not None and sizes.get(item.fetch.url) is not None
        else item
        for item in found
    )
