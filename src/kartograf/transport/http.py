"""
Shared HTTP transport of all providers (review 2026-10-06 D1/D2).

The one place of the download policy: writing to a temporary file
``<file>.<pid>_<tid>.tmp`` + ``os.replace`` (atomically), up to ``MAX_RETRIES``
attempts with exponential backoff (``backoff_delay``: 2 s, 4 s), only
network errors, 429 and 5xx are retried (``is_retryable``), ``Retry-After`` extends
the pause (``retry_wait``), ``DownloadError.status_code`` carries the HTTP code
of the last attempt (``http_failure``). Files are downloaded by ``download_to``,
in-memory responses by ``get_with_retry``, a range of a file by ``fetch_range``
(``download_to`` with a ``Range`` header and ``require_partial`` for a large one,
ADR-062); per-thread sessions by ``SessionPerThread``.
A thread of a stopping pool (``kartograf.interrupt``) leaves ``download_to``,
``get_with_retry``, ``fetch_range`` and ``head_signal`` with ``Stopped`` before the
next attempt, between the chunks of a body and instead of a retry pause.
"""

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests
from urllib3.exceptions import NameResolutionError

from kartograf.bounds import answer_bounds, count_request
from kartograf.exceptions import DownloadError
from kartograf.interrupt import Stopped, check_stop, current_stop
from kartograf.messages import message, reason

logger = logging.getLogger(__name__)

# Number of attempts (first + retries) - one for the whole package.
MAX_RETRIES = 3
# Backoff before retry n (n = 1, 2, ...): RETRY_BACKOFF_BASE ** n,
# i.e. 2 s and 4 s. One value for files and queries (D1, 2026-10-07):
# previously providers waited 2 s/4 s, and the shared transport 1 s/2 s.
RETRY_BACKOFF_BASE = 2
# Upper bound of the wait from the Retry-After header (s): we would not outlast a longer
# server outage within three attempts anyway, and the CLI must not "hang".
MAX_RETRY_AFTER = 60
# ``DownloadError.reason`` of a server that does not answer a range request with that
# range (``require_partial``): it sent the whole file, another range or no
# ``Content-Range``. The caller reads the whole file instead (ADR-062).
RANGE_UNSUPPORTED = "range_unsupported"
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")


def backoff_delay(attempt: int) -> float:
    """Pause after failed attempt ``attempt`` (from 0): 2 s, 4 s, ..."""
    delay: float = RETRY_BACKOFF_BASE ** (attempt + 1)
    return delay


def http_status(exc: requests.RequestException) -> int | None:
    """Return the HTTP status code carried by ``exc`` (``None`` without a response)."""
    response = getattr(exc, "response", None)
    return response.status_code if response is not None else None


def is_retryable(exc: requests.RequestException) -> bool:
    """Retry network errors, 429 and 5xx; other 4xx would just repeat."""
    status = http_status(exc) if isinstance(exc, requests.HTTPError) else None
    if status is None:
        return True
    return status == 429 or status >= 500


def retry_wait(exc: requests.RequestException, backoff: float) -> float:
    """Time before the next attempt: Retry-After (<= MAX_RETRY_AFTER) or backoff."""
    response = getattr(exc, "response", None)
    value = response.headers.get("Retry-After") if response is not None else None
    if not value:
        return backoff
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return backoff
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - datetime.now(UTC)).total_seconds()
    if seconds < 0:
        return backoff
    return max(backoff, min(seconds, MAX_RETRY_AFTER))


def _pause(seconds: float) -> None:
    """Wait ``seconds`` before the next attempt.

    Wait ``seconds`` before the next attempt; a thread of a stopping pool does not wait
    it out (``Stopped``).
    """
    stop = current_stop()
    if stop is None:
        time.sleep(seconds)
    elif stop.wait(seconds):
        raise Stopped


def failure_reason(exc: requests.RequestException | None) -> str:
    """Return a short class of a failed request for user lines.

    Short class of a failed request for user lines (``proba 1/3 nieudana (...)``): the
    HTTP code, a timeout, no network/DNS or a broken connection. The full exception
    stays in the cause chain (``KARTOGRAF_DEBUG=1``).
    """
    if exc is None:  # retries=0: no attempt was made
        return message("transport.no_attempt")
    status = http_status(exc)
    if status is not None:
        return f"HTTP {status}"
    if isinstance(exc, requests.Timeout):
        return message("transport.response_timeout")
    reason = getattr(exc.args[0], "reason", None) if exc.args else None
    if isinstance(reason, NameResolutionError):
        return message("transport.dns_failure")
    if isinstance(
        exc, requests.ConnectionError | requests.exceptions.ChunkedEncodingError
    ):
        return message("transport.connection_broken")
    return type(exc).__name__


def http_failure(
    message: str, exc: requests.RequestException | None, **kwargs: Any
) -> DownloadError:
    """DownloadError with the HTTP code of the last attempt (if any)."""
    status = http_status(exc) if exc is not None else None
    return DownloadError(message, status_code=status, **kwargs)


class _BoundedResponse(requests.Response):
    """A response whose body in memory (``content``) is bounded in size and time.

    The size is counted as the body is decoded (a compressed one by what it unpacks
    to). ``iter_content``, which writes a file, is not bounded. A body that is too
    large is a ``DownloadError`` at once: a retry would bring it again.
    """

    @property
    def content(self) -> bytes | Any:
        if self._content is False:
            max_bytes, seconds = answer_bounds()
            until = time.monotonic() + seconds
            body = bytearray()
            for piece in self.iter_content(requests.models.CONTENT_CHUNK_SIZE):
                body += piece
                if len(body) > max_bytes:
                    self.close()
                    raise DownloadError(
                        message(
                            "transport.answer_too_large",
                            url=self.url,
                            maximum=max_bytes // 1024**2,
                        ),
                        reason="answer_too_large",
                    )
                if time.monotonic() > until:
                    self.close()
                    raise requests.ReadTimeout(message("transport.response_timeout"))
            self._content = bytes(body)
            self._content_consumed = True
        return self._content


class _BoundedAdapter(requests.adapters.HTTPAdapter):
    """``HTTPAdapter`` whose responses are ``_BoundedResponse``."""

    def build_response(self, req: Any, resp: Any) -> requests.Response:
        response = super().build_response(req, resp)
        response.__class__ = _BoundedResponse
        return response


def bounded(session: requests.Session, **pool: Any) -> requests.Session:
    """Return ``session`` with its answers in memory bounded (``bounds``).

    ``pool``: the options of its ``HTTPAdapter``.
    """
    for scheme in ("http://", "https://"):
        session.mount(scheme, _BoundedAdapter(**pool))
    return session


def make_gugik_session() -> requests.Session:
    """Create a GUGiK keep-alive session; the application handles retries."""
    from kartograf import __version__

    session = requests.Session()
    session.headers["User-Agent"] = f"kartograf/{__version__}"
    return bounded(session, pool_connections=4, pool_maxsize=8)


class SessionPerThread:
    """One session per thread, or a session entrusted by the caller.

    ``requests.Session`` has no thread-safety guarantee, so a
    provider shared by a thread pool keeps a separate session for each
    thread. An injected session (``injected``) always wins - its use
    from many threads is the caller's concern. ``factory`` (default
    ``make_gugik_session``) is resolved on the first ``get()``
    in a given thread.
    """

    def __init__(
        self,
        injected: requests.Session | None = None,
        factory: Callable[[], requests.Session] | None = None,
    ) -> None:
        self.injected = injected
        self._factory = factory
        self._local = threading.local()

    def get(self) -> requests.Session:
        """Return the injected session or the one of the current thread."""
        if self.injected is not None:
            return self.injected
        session = getattr(self._local, "session", None)
        if session is None:
            factory = self._factory or make_gugik_session
            session = self._local.session = factory()
        return session


def reject_error_document(service: str) -> Callable[[requests.Response], None]:
    """``download_to`` validator: an XML/HTML error report instead of data.

    OGC services (WMS/WCS) can answer HTTP 200 with a
    ``ServiceException`` document - such a file must not land on disk as a raster.
    A content error is not retried (the same URL gives the same report).
    """

    def validate(response: requests.Response) -> None:
        content_type = response.headers.get("Content-Type", "").lower()
        if "xml" in content_type or "html" in content_type:
            raise DownloadError(
                f"{service} returned error response: {response.text[:500]}"
            )

    return validate


def get_with_retry(
    session: requests.Session,
    url: str,
    *,
    timeout: float,
    retries: int = MAX_RETRIES,
    description: str = "",
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> requests.Response:
    """Fetch an HTTP response; every failed attempt keeps the same URL.

    ``params`` and ``headers`` (optional) go to ``session.get`` unchanged -
    every attempt sends the same query parameters and headers.
    """
    extra: dict[str, Any] = {"params": params} if params is not None else {}
    if headers is not None:
        extra["headers"] = headers
    context = description or url
    last_error: requests.RequestException | None = None
    for attempt in range(retries):
        check_stop()
        count_request()
        try:
            response = session.get(url, timeout=timeout, **extra)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            if not is_retryable(exc):
                raise http_failure(
                    message(
                        "transport.http_error_no_retry",
                        context=context,
                        http_status=http_status(exc),
                        error=reason(exc),
                    ),
                    exc,
                ) from exc
            if attempt < retries - 1:
                delay = retry_wait(exc, backoff_delay(attempt))
                logger.warning(
                    message(
                        "transport.attempt_failed_retrying",
                        context=context,
                        attempt=attempt + 1,
                        retries=retries,
                        failure_reason=failure_reason(exc),
                        delay=delay,
                    ),
                )
                logger.debug("%s: %r", context, exc)
                _pause(delay)
    raise http_failure(
        message(
            "transport.download_failed_retries",
            context=context,
            retries=retries,
            failure_reason=failure_reason(last_error),
        ),
        last_error,
    ) from last_error


def _range_header(start: int | None, length: int) -> str:
    """Return the ``Range`` of ``length`` bytes from ``start``, or the last ones."""
    if start is None:
        return f"bytes=-{length}"
    return f"bytes={start}-{start + length - 1}"


def require_partial(
    response: requests.Response, start: int | None, length: int, context: str
) -> tuple[int, int | None]:
    """Check that ``response`` holds the range it was asked for (HTTP 206).

    ``start`` ``None``: the last ``length`` bytes were asked (a suffix range), so the
    answer ends at the last byte of the file and holds at most ``length`` bytes;
    otherwise exactly the bytes ``start`` to ``start + length - 1``. Usable as the
    ``validate`` of ``download_to`` through a closure.

    Returns
    -------
    tuple of (int, int or None)
        The offset of the first byte of the answer in the file and the length of
        the file its ``Content-Range`` gives (``None``: ``*``, never for a suffix).

    Raises
    ------
    DownloadError
        ``reason`` ``RANGE_UNSUPPORTED``: another status (a server that ignores
        ``Range`` sends the whole file with 200), no ``Content-Range`` or another
        range. The response is closed before its body is read.
    """
    header = response.headers.get("Content-Range")
    found = (
        _CONTENT_RANGE.fullmatch(header.strip()) if isinstance(header, str) else None
    )
    if response.status_code == 206 and found is not None:
        first, last = int(found[1]), int(found[2])
        total = None if found[3] == "*" else int(found[3])
        if start is None:
            if total is not None and last == total - 1 and 0 < total - first <= length:
                return first, total
        elif first == start and last == start + length - 1:
            return first, total
    response.close()
    raise DownloadError(
        message(
            "transport.range_unsupported",
            context=context,
            range=_range_header(start, length),
            http_status=response.status_code,
            content_range=header or "-",
        ),
        status_code=response.status_code,
        reason=RANGE_UNSUPPORTED,
    )


def fetch_range(
    session: requests.Session,
    url: str,
    start: int | None,
    length: int,
    *,
    timeout: float,
    retries: int = MAX_RETRIES,
    description: str = "",
) -> tuple[bytes, int, int | None]:
    """Fetch a range of a file into memory with the retry policy of ``get_with_retry``.

    ``length`` bytes from ``start``, or the last ``length`` bytes of the file when
    ``start`` is ``None``. The file is asked without a content coding (a range counts
    the bytes of the coded answer) and the body is read only after the answer was
    checked (``require_partial``): of a server that sends the whole file instead
    nothing but its headers is read. Meant for small ranges (a ZIP directory); a
    large one goes to a file through ``download_to`` with ``headers``.

    Returns
    -------
    tuple of (bytes, int, int or None)
        The bytes, the offset of the first of them in the file and the length of
        the file (``None``: the server did not give it).

    Raises
    ------
    DownloadError
        ``reason`` ``RANGE_UNSUPPORTED`` at once (no retry), a non-retryable HTTP
        error at once, otherwise after ``retries`` attempts; a body shorter than
        its range is retried like a broken connection.
    """
    headers = {"Range": _range_header(start, length), "Accept-Encoding": "identity"}
    context = description or url
    last_error: requests.RequestException | None = None
    for attempt in range(retries):
        check_stop()
        count_request()
        try:
            response = session.get(url, timeout=timeout, headers=headers, stream=True)
            response.raise_for_status()
            first, total = require_partial(response, start, length, context)
            body = response.content
            expected = length if start is not None or total is None else total - first
            if len(body) != expected:
                raise requests.ConnectionError(
                    message(
                        "transport.range_short",
                        context=context,
                        got=len(body),
                        expected=expected,
                    )
                )
            return body, first, total
        except requests.RequestException as exc:
            last_error = exc
            if not is_retryable(exc):
                raise http_failure(
                    message(
                        "transport.http_error_no_retry",
                        context=context,
                        http_status=http_status(exc),
                        error=reason(exc),
                    ),
                    exc,
                ) from exc
            if attempt < retries - 1:
                delay = retry_wait(exc, backoff_delay(attempt))
                logger.warning(
                    message(
                        "transport.attempt_failed_retrying",
                        context=context,
                        attempt=attempt + 1,
                        retries=retries,
                        failure_reason=failure_reason(exc),
                        delay=delay,
                    ),
                )
                logger.debug("%s: %r", context, exc)
                _pause(delay)
    raise http_failure(
        message(
            "transport.download_failed_retries",
            context=context,
            retries=retries,
            failure_reason=failure_reason(last_error),
        ),
        last_error,
    ) from last_error


def response_signal(response: requests.Response) -> dict[str, Any]:
    """HTTP freshness signal of a response (versioned store, ``extra.http``).

    ``{"etag", "last_modified", "content_length"}``; a missing header (or a
    non-numeric ``Content-Length``) is ``None``. ``content_length`` is the
    length of the file: ``None`` for an answer with a content coding (``gzip``),
    whose ``Content-Length`` counts the coded bytes (``requests`` decodes them).
    """

    def text(name: str) -> str | None:
        # str only: anything else (e.g. a test double) is "absent"
        value = response.headers.get(name)
        return value if isinstance(value, str) else None

    length = text("Content-Length")
    coding = text("Content-Encoding")
    if coding is not None and coding.strip().lower() != "identity":
        length = None
    return {
        "etag": text("ETag"),
        "last_modified": text("Last-Modified"),
        "content_length": int(length) if length and length.isdigit() else None,
    }


def head_signal(
    session: requests.Session,
    url: str,
    *,
    timeout: float,
    retries: int = MAX_RETRIES,
    description: str = "",
    identity: bool = False,
) -> dict[str, Any]:
    """Return the ``response_signal`` of a ``HEAD`` request, with retries.

    ``response_signal`` of a ``HEAD`` request, with the retry policy of
    ``get_with_retry`` (network errors, 429 and 5xx retried). ``identity``: ask
    for the file without a content coding (``Accept-Encoding: identity``), so a
    server that compresses its answers gives the length of the file - for a
    size; a freshness probe keeps the coding of the downloads, whose ``ETag``
    may differ per coding.

    Raises
    ------
    DownloadError
        A non-retryable HTTP error (e.g. 404) at once, otherwise after
        ``retries`` attempts.
    """
    context = description or url
    coding: dict[str, Any] = (
        {"headers": {"Accept-Encoding": "identity"}} if identity else {}
    )
    last_error: requests.RequestException | None = None
    for attempt in range(retries):
        check_stop()
        count_request()
        try:
            response = session.head(
                url, timeout=timeout, allow_redirects=True, **coding
            )
            response.raise_for_status()
            return response_signal(response)
        except requests.RequestException as exc:
            last_error = exc
            if not is_retryable(exc):
                raise http_failure(
                    message(
                        "transport.http_error_no_retry",
                        context=context,
                        http_status=http_status(exc),
                        error=reason(exc),
                    ),
                    exc,
                ) from exc
            if attempt < retries - 1:
                delay = retry_wait(exc, backoff_delay(attempt))
                logger.warning(
                    message(
                        "transport.attempt_failed_retrying",
                        context=context,
                        attempt=attempt + 1,
                        retries=retries,
                        failure_reason=failure_reason(exc),
                        delay=delay,
                    ),
                )
                logger.debug("%s: %r", context, exc)
                _pause(delay)
    raise http_failure(
        message(
            "transport.check_failed_retries",
            context=context,
            retries=retries,
            failure_reason=failure_reason(last_error),
        ),
        last_error,
    ) from last_error


def _write_atomic(
    response: requests.Response, output_path: Path, chunk_size: int
) -> Path:
    """Write the response stream to output_path via a temporary file."""
    temp_path = output_path.with_name(
        f"{output_path.name}.{os.getpid()}_{threading.get_ident()}.tmp"
    )
    try:
        with open(temp_path, "wb") as f:
            for chunk in response.iter_content(chunk_size):
                check_stop()
                if chunk:
                    f.write(chunk)
        os.replace(temp_path, output_path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return output_path


def download_to(
    session: requests.Session,
    url: str,
    output_path: Path,
    *,
    timeout: float,
    retries: int = MAX_RETRIES,
    description: str = "",
    validate: Callable[[requests.Response], None] | None = None,
    save: Callable[[requests.Response, Path], Path] | None = None,
    chunk_size: int = 1_048_576,
    on_response: Callable[[requests.Response], None] | None = None,
    headers: dict[str, str] | None = None,
) -> Path:
    """Download a URL to a file (atomically, with a retry policy); return the path.

    Parameters
    ----------
    description : str, optional
        Description for messages and logs (default: the URL).
    validate : callable, optional
        Called with the response after ``raise_for_status``, before writing; an
        exception other than ``requests.RequestException`` ends the download without
        retries (e.g. ``reject_error_document``).
    save : callable, optional
        Write the response instead of the default atomic stream write;
        returns the path of the file actually written (e.g. an unpacked ZIP).
        An interrupted stream (``RequestException``) is retried.
    on_response : callable, optional
        Called with the response after ``validate``, before writing (e.g. to
        capture ``response_signal``); a retried attempt calls it again, so
        the last attempt wins.
    headers : dict, optional
        Request headers of every attempt (a ``Range`` with ``require_partial`` as
        ``validate``).

    The target directory is created only after a successful response - an HTTP error
    leaves no empty directories.
    """
    output_path = Path(output_path)
    context = description or url

    last_error: requests.RequestException | None = None
    for attempt in range(retries):
        check_stop()
        count_request()
        try:
            logger.debug(f"Downloading {context} (attempt {attempt + 1}/{retries})")
            extra: dict[str, Any] = {"headers": headers} if headers is not None else {}
            response = session.get(url, stream=True, timeout=timeout, **extra)
            response.raise_for_status()
            if validate is not None:
                validate(response)
            if on_response is not None:
                on_response(response)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            if save is not None:
                saved = save(response, output_path)
            else:
                saved = _write_atomic(response, output_path, chunk_size)
            logger.info(f"Downloaded {context} -> {saved}")
            return saved
        except requests.RequestException as e:
            last_error = e
            if not is_retryable(e):
                raise http_failure(
                    message(
                        "transport.download_http_no_retry",
                        context=context,
                        http_status=http_status(e),
                        error=reason(e),
                    ),
                    e,
                ) from e
            if attempt < retries - 1:
                wait = retry_wait(e, backoff_delay(attempt))
                logger.warning(
                    message(
                        "transport.download_failed_retrying",
                        context=context,
                        attempt=attempt + 1,
                        retries=retries,
                        failure_reason=failure_reason(e),
                        wait=wait,
                    ),
                )
                logger.debug("%s: %r", context, e)
                _pause(wait)

    raise http_failure(
        message(
            "transport.download_gave_up",
            context=context,
            retries=retries,
            failure_reason=failure_reason(last_error),
        ),
        last_error,
    ) from last_error
