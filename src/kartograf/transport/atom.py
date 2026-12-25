"""
Engine ``atom_files`` (ADR-042 D12): files listed by an ATOM feed.

An ATOM download service (CUZK, GUGiK) has two levels. The service feed has
one entry per dataset (ORTOFOTO: one per SM5 sheet, 16 301 entries, 23.7 MB;
ZABAGED: one dataset; GUGiK NMT 100 m: one per voivodeship), each linking
its dataset feed; the entries of a dataset feed link the files
(``rel="alternate"`` with ``length``) and name their CRS (``category``
``http://www.opengis.net/def/crs/EPSG/0/<code>``). The file names carry the
release (``WRTO24.<rok>.<arkusz>.zip``, ``ZABAGED-5514-gpkg-<data>.zip``),
so the URL of a file exists only in the feeds - a URL template would have
to guess the year.

The service feed is read into an index ``key -> AtomEntry``:
``AtomFilesParams.entry_pattern`` is searched in the dataset feed id of each
entry (entries it does not match are not data of the channel); its named
group ``sheet`` (or ``woj``: a voivodeship TERYT code) is the key, without
them the feed has exactly one dataset (key ``""``). The feed is parsed as a
stream (``iterparse``, every parsed entry dropped from the tree) and the
index is kept in the metadata cache with the feed ``ETag``: within the cache
TTL no request is made; an older index or ``refresh=True`` sends a
conditional GET (``If-None-Match``) and ``304`` keeps the stored index.
``resolve_atom_file`` reads the dataset feed of one key - always fresh: it
is small and its entry carries the edition - and picks the file by its CRS
category. A key missing from a cached index, or a dataset feed answering
404, refreshes the index once (a stale index must not hide a new release).
The file it picks is stored in the same cache (``atom_cache``, a key of its
own), never read back by it: ``cached_atom_file`` gives it, with no request, to
a plan that asks no feed (a plain check, ADR-063 erratum 2).
The edition label is the date of the file entry's ``updated``, prefixed by
the ``year`` group when the pattern has one (``2024_2025-02-06``,
``2026-10-04``): the ``metadata`` freshness signal of the versioned store
(D29). A channel with ``force_https`` follows the ``http://`` links of its
feeds over ``https`` of the same host (GUGiK).

``fetch_atom_file`` downloads a file atomically and checks its size against
the feed ``length`` and ``Content-Length``; ``unpack_members`` stores the
members of ``AtomFilesParams.members`` under ``<stem><stored suffix>``.
Failures: an unknown key = ``NoCoverageError``; HTML or an error page instead
of a feed, an entry without exactly one file link, an ambiguous file or a
cut transfer = ``DownloadError``; a CRS choice the channel does not publish
= ``ValidationError`` (no network).
"""

import io
import json
import logging
import re
import threading
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from kartograf.cache.metadata import MetadataCache
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.messages import message, reason
from kartograf.sources.descriptor import AtomFilesParams
from kartograf.sources.edition import edition_label
from kartograf.transport.http import download_to, get_with_retry, response_signal
from kartograf.transport.unit_package import reject_documents, unpack_member

logger = logging.getLogger(__name__)

# Read timeouts (s): the service feed (ORTOFOTO 23.7 MB answered in 3.2 s on
# 2026-10-15, but GUGiK ATOM feeds had 120 s timeouts - DEV-13.2) and
# one dataset feed (about 1.4 KB).
SERVICE_FEED_TIMEOUT = 120
DATASET_FEED_TIMEOUT = 60

_ATOM = "{http://www.w3.org/2005/Atom}"
_FEED = f"{_ATOM}feed"
_ENTRY = f"{_ATOM}entry"
_CRS_TERM = re.compile(r"https?://www\.opengis\.net/def/crs/EPSG/[^/]+/([0-9]+)")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DIGITS = re.compile(r"[0-9]+")
# Named groups of ``entry_pattern`` keying the index (one dataset per key).
_KEY_GROUPS = ("sheet", "woj")


@dataclass(frozen=True)
class AtomEntry:
    """One dataset of a service feed.

    One dataset of a service feed: ``key`` (the ``sheet`` or ``woj`` group, or ``""``),
    the dataset feed URL, its ``updated``, the named groups of ``entry_pattern`` and the
    CRSs of its files (``EPSG:<code>``).
    """

    key: str
    dataset_feed: str
    updated: str
    groups: Mapping[str, str]
    crs: tuple[str, ...]


@dataclass(frozen=True)
class AtomFile:
    """One file of a dataset feed.

    ``length`` in bytes from the feed (``None`` when absent), ``updated`` of
    its entry, ``edition`` = the version label of its release, ``crs`` =
    its CRS category (``EPSG:<code>``), ``dataset_feed`` = the feed it was
    read from, ``groups`` = the named groups of ``entry_pattern`` in the id
    of that feed (``year``, ``sheet``).
    """

    url: str
    length: int | None
    updated: str
    edition: str
    crs: str | None
    dataset_feed: str
    groups: Mapping[str, str]


@dataclass(frozen=True)
class UnpackedMember:
    """A ZIP member stored as ``path``; ``member`` = its name in the ZIP."""

    path: Path
    member: str


def single_dataset(params: AtomFilesParams) -> bool:
    """Check whether the feed has exactly one dataset.

    Whether the feed has exactly one dataset: ``entry_pattern`` has no ``sheet``/``woj``
    group keying the index (a national file, key ``""``).
    """
    groups = re.compile(params.entry_pattern).groupindex
    return not any(group in groups for group in _KEY_GROUPS)


def atom_segment_tokens(params: AtomFilesParams, crs: str | None) -> tuple[str, ...]:
    """Return the content tokens of the storage segment.

    Content tokens of the storage segment: ``segment_tokens`` plus the EPSG number of
    the chosen file when the dataset has several CRSs.
    """
    if len(params.crs) > 1:
        assert crs is not None  # check_atom_crs
        return (*params.segment_tokens, crs.split(":", 1)[1])
    return params.segment_tokens


def check_atom_crs(params: AtomFilesParams, crs: str | None) -> None:
    """Check the CRS choice of a file (no network).

    Raises
    ------
    ValidationError
        A dataset with several CRSs without ``crs``, a ``crs`` it does not
        publish, or a ``crs`` given for a dataset with one file.
    """
    if not params.crs:
        if crs is not None:
            raise ValidationError(
                message("transport.crs_single_file", crs=crs),
                option="horizontal_crs",
            )
        return
    if crs is None:
        raise ValidationError(
            message("transport.crs_required_multi", crs=", ".join(params.crs)),
            option="horizontal_crs",
            allowed=tuple(params.crs),
            reason="missing_option",
        )
    if crs not in params.crs:
        raise ValidationError(
            message(
                "transport.crs_not_published",
                crs=crs,
                available_crs=", ".join(params.crs),
            ),
            option="horizontal_crs",
            allowed=tuple(params.crs),
        )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _link(params: AtomFilesParams, href: str) -> str:
    """Return a feed link as it is followed (``https`` for ``force_https``)."""
    href = href.strip()
    if params.force_https and href.startswith("http://"):
        return "https://" + href.removeprefix("http://")
    return href


def _crs_of(element: ET.Element) -> tuple[str, ...]:
    """EPSG codes of the CRS categories of an entry (other categories skipped)."""
    codes = []
    for category in element.findall(f"{_ATOM}category"):
        match = _CRS_TERM.fullmatch((category.get("term") or "").strip())
        if match:
            codes.append(f"EPSG:{int(match[1])}")
    return tuple(codes)


def _alternate(element: ET.Element, context: str) -> ET.Element:
    """Return the one ``rel="alternate"`` link of an entry."""
    links = [
        link
        for link in element.findall(f"{_ATOM}link")
        if link.get("rel") == "alternate" and (link.get("href") or "").strip()
    ]
    if len(links) != 1:
        raise DownloadError(
            message(
                "transport.atom_alternate_links",
                context=context,
                entry_id=element.findtext(f"{_ATOM}id"),
                links_count=len(links),
            )
        )
    return links[0]


def _updated(element: ET.Element, context: str) -> str:
    updated = (element.findtext(f"{_ATOM}updated") or "").strip()
    if not _DATE.match(updated):
        raise DownloadError(
            message(
                "transport.atom_entry_no_updated",
                context=context,
                entry_id=element.findtext(f"{_ATOM}id"),
                updated=updated,
            )
        )
    return updated


def _not_a_feed(context: str, content_type: str, detail: str) -> DownloadError:
    return DownloadError(
        message(
            "transport.response_not_atom_feed",
            context=context,
            content_type=content_type or message("transport.no_content_type"),
            detail=detail,
        )
    )


def _parse_service(
    content: bytes, params: AtomFilesParams, context: str, content_type: str
) -> dict[str, AtomEntry]:
    """Index of a service feed, parsed as a stream (entries dropped)."""
    pattern = re.compile(params.entry_pattern)
    entries: dict[str, AtomEntry] = {}
    try:
        events = ET.iterparse(io.BytesIO(content), events=("start", "end"))
        _, root = next(events)
        if root.tag != _FEED:
            raise _not_a_feed(context, content_type, f"element {_local(root.tag)}")
        for event, element in events:
            if event != "end" or element.tag != _ENTRY:
                continue
            ident = (element.findtext(f"{_ATOM}id") or "").strip()
            match = pattern.search(ident)
            if match is not None:
                groups = {k: v for k, v in match.groupdict().items() if v is not None}
                key = next((groups[g] for g in _KEY_GROUPS if g in groups), "")
                if key in entries:
                    raise DownloadError(
                        message(
                            "transport.atom_duplicate_dataset",
                            context=context,
                            key_value=key or message("transport.atom_only_dataset"),
                            dataset_feed=entries[key].dataset_feed,
                            ident=ident,
                        )
                    )
                entries[key] = AtomEntry(
                    key=key,
                    dataset_feed=_link(
                        params, str(_alternate(element, context).get("href"))
                    ),
                    updated=_updated(element, context),
                    groups=groups,
                    crs=_crs_of(element),
                )
            root.remove(element)  # bounded memory: drop parsed entries
    except (ET.ParseError, StopIteration) as e:
        raise _not_a_feed(context, content_type, str(e)) from e
    if not entries:
        raise DownloadError(
            message(
                "transport.atom_no_matching_dataset",
                context=context,
                entry_pattern=params.entry_pattern,
            )
        )
    if single_dataset(params) and len(entries) != 1:
        raise DownloadError(
            message(
                "transport.atom_expected_one_dataset",
                context=context,
                entries_count=len(entries),
            )
        )
    return entries


def _payload(index: dict[str, AtomEntry]) -> dict[str, Any]:
    return {
        key: {
            "dataset_feed": entry.dataset_feed,
            "updated": entry.updated,
            "groups": dict(entry.groups),
            "crs": list(entry.crs),
        }
        for key, entry in index.items()
    }


def _from_payload(payload: dict[str, Any]) -> dict[str, AtomEntry]:
    return {
        key: AtomEntry(
            key=key,
            dataset_feed=value["dataset_feed"],
            updated=value["updated"],
            groups=dict(value["groups"]),
            crs=tuple(value["crs"]),
        )
        for key, value in payload.items()
    }


def _cache_key(params: AtomFilesParams) -> str:
    """Return the cache key of an index: the feed and the pattern that keyed it."""
    return f"{params.service_feed}|{params.entry_pattern}"


def _file_key(params: AtomFilesParams, key: str, crs: str | None) -> str:
    """Return the cache key of the file of dataset ``key`` in ``crs``.

    A JSON list, which no key of an index (a feed URL first) can be.
    """
    return json.dumps(["file", params.service_feed, params.entry_pattern, key, crs])


def _file_payload(file: AtomFile) -> dict[str, Any]:
    return {
        "url": file.url,
        "length": file.length,
        "updated": file.updated,
        "edition": file.edition,
        "crs": file.crs,
        "dataset_feed": file.dataset_feed,
        "groups": dict(file.groups),
    }


def cached_atom_file(
    params: AtomFilesParams,
    *,
    key: str,
    crs: str | None,
    cache: MetadataCache | None,
) -> AtomFile | None:
    """Return the file of dataset ``key`` in ``crs`` as the cache holds it, no request.

    The file the last ``resolve_atom_file`` of this dataset and CRS picked from its
    dataset feed, while it is younger than the TTL of the cache, in refresh mode too:
    a plan that may ask no feed (a plain check, ADR-063 erratum 2) names the URL and
    the length of the file from it. ``None``: no cache, no such file, an older one or
    an entry that cannot be read.
    """
    if cache is None:
        return None
    stored = cache.peek_atom_entries(_file_key(params, key, crs))
    if stored is None or not stored[2]:
        return None
    payload = stored[1]
    try:
        length = payload["length"]
        return AtomFile(
            url=str(payload["url"]),
            length=length if isinstance(length, int) else None,
            updated=str(payload["updated"]),
            edition=str(payload["edition"]),
            crs=None if payload["crs"] is None else str(payload["crs"]),
            dataset_feed=str(payload["dataset_feed"]),
            groups=dict(payload["groups"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _index(
    session: requests.Session,
    params: AtomFilesParams,
    *,
    cache: MetadataCache | None,
    refresh: bool,
    timeout: float,
) -> tuple[dict[str, AtomEntry], bool]:
    """Return the datasets of the service feed by key and whether it was confirmed.

    ``cache``: the index store (``None``: the feed is read on every call);
    ``refresh``: revalidate a stored index even within its TTL. The flag is true when
    the service confirmed the index in this call (a 200 or a 304).

    Raises
    ------
    DownloadError
        HTTP/network failure, a document that is not an ATOM feed, no
        matching dataset, two datasets of one key, an entry without exactly
        one dataset feed link or without ``updated``.
    """
    key = _cache_key(params)
    stored = cache.get_atom_entries(key) if cache is not None else None
    if stored is not None and stored[2] and not refresh:
        return _from_payload(stored[1]), False
    etag = stored[0] if stored is not None else None
    context = f"ATOM {params.service_feed}"
    response = get_with_retry(
        session,
        params.service_feed,
        timeout=timeout,
        description=context,
        headers={"If-None-Match": etag} if etag else None,
    )
    if response.status_code == 304:
        if stored is None or not etag:
            raise DownloadError(
                message("transport.atom_unexpected_304", context=context)
            )
        logger.debug(f"{context}: 304, index unchanged")
        if cache is not None:
            cache.set_atom_entries(key, etag, stored[1])
        return _from_payload(stored[1]), True
    content_type = str(response.headers.get("Content-Type", ""))
    index = _parse_service(response.content, params, context, content_type)
    new_etag = response.headers.get("ETag")
    if cache is not None:
        cache.set_atom_entries(
            key, new_etag if isinstance(new_etag, str) else None, _payload(index)
        )
    logger.info(f"{context}: {len(index)} datasets")
    return index, True


class FeedIndexes:
    """The service feeds confirmed in one run, asked once for all its datasets.

    For a caller that resolves many datasets one right after another: in refresh mode
    each of them would ask for the whole service feed again (ORTOFOTO: 23.7 MB). A
    failure is remembered too.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._known: dict[str, dict[str, AtomEntry] | DownloadError] = {}

    def index(
        self, params: AtomFilesParams, ask: Callable[[], dict[str, AtomEntry]]
    ) -> dict[str, AtomEntry]:
        """Return the index of a service feed, from ``ask`` the first time."""
        key = _cache_key(params)
        with self._lock:
            if key not in self._known:
                try:
                    self._known[key] = ask()
                except DownloadError as e:
                    self._known[key] = e
            known = self._known[key]
        if isinstance(known, DownloadError):
            raise known
        return known


def _dataset_entries(
    session: requests.Session, url: str, timeout: float
) -> list[ET.Element]:
    """Entries of a dataset feed (``DownloadError`` with ``status_code``)."""
    context = f"ATOM {url}"
    response = get_with_retry(session, url, timeout=timeout, description=context)
    content_type = str(response.headers.get("Content-Type", ""))
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError as e:
        raise _not_a_feed(context, content_type, str(e)) from e
    if root.tag != _FEED:
        raise _not_a_feed(context, content_type, f"element {_local(root.tag)}")
    return root.findall(_ENTRY)


def _edition(entry: AtomEntry, updated: str, context: str) -> str:
    date = updated[:10]
    year = entry.groups.get("year")
    return edition_label(f"{year}_{date}" if year else date, what=context)


def _select(
    entries: list[ET.Element],
    entry: AtomEntry,
    crs: str | None,
    context: str,
    params: AtomFilesParams,
) -> AtomFile:
    """Select the file of a dataset: the entry of the CRS category (or the only one)."""
    found = [(element, _crs_of(element)) for element in entries]
    if crs is not None:
        chosen = [element for element, codes in found if crs in codes]
        if not chosen:
            published = sorted({code for _, codes in found for code in codes})
            raise DownloadError(
                message(
                    "transport.atom_no_file_in_crs",
                    context=context,
                    crs=crs,
                    published=", ".join(published)
                    or message("transport.atom_no_crs_category"),
                )
            )
    else:
        chosen = [element for element, _ in found]
    if len(chosen) != 1:
        raise DownloadError(
            message(
                "transport.atom_ambiguous_dataset",
                context=context,
                chosen_count=len(chosen),
            )
        )
    (element,) = chosen
    link = _alternate(element, context)
    length = (link.get("length") or "").strip()
    updated = _updated(element, context)
    codes = _crs_of(element)
    return AtomFile(
        url=_link(params, str(link.get("href"))),
        length=int(length) if _DIGITS.fullmatch(length) else None,
        updated=updated,
        edition=_edition(entry, updated, context),
        crs=crs if crs is not None else (codes[0] if len(codes) == 1 else None),
        dataset_feed=entry.dataset_feed,
        groups=entry.groups,
    )


def resolve_atom_file(
    session: requests.Session,
    params: AtomFilesParams,
    *,
    key: str,
    crs: str | None,
    cache: MetadataCache | None,
    refresh: bool = False,
    timeout: float = DATASET_FEED_TIMEOUT,
    indexes: FeedIndexes | None = None,
) -> AtomFile:
    """Return the file of dataset ``key`` in ``crs`` (``""``: the only dataset).

    The index of the service feed is read through the cache (``refresh``); the dataset
    feed is always read. A key missing from a cached index or a dataset
    feed answering 404 refreshes the index once. ``force_https``: the
    dataset feed and the file are asked over ``https``. ``indexes``: the service feed
    is confirmed once for every call that is given the same object.

    Raises
    ------
    ValidationError
        ``crs`` not allowed for the channel (``check_atom_crs``).
    NoCoverageError
        No dataset ``key`` in the service feed (e.g. a sheet without
        orthophoto).
    DownloadError
        Failures of the service feed, a dataset feed that is not a feed,
        no file in ``crs``, several files without a choice, an entry without
        exactly one file link.
    """
    check_atom_crs(params, crs)

    def renew() -> dict[str, AtomEntry]:
        return _index(
            session, params, cache=cache, refresh=True, timeout=SERVICE_FEED_TIMEOUT
        )[0]

    if indexes is not None:
        index, confirmed = indexes.index(params, renew), True
    else:
        index, confirmed = _index(
            session, params, cache=cache, refresh=refresh, timeout=SERVICE_FEED_TIMEOUT
        )
    if key not in index and not confirmed:
        index, confirmed = renew(), True
    entry = index.get(key)
    if entry is None:
        raise NoCoverageError(
            message(
                "transport.atom_dataset_not_in_feed",
                service_feed=params.service_feed,
                dataset_key=key,
            )
        )
    context = f"ATOM {entry.dataset_feed}"
    try:
        entries = _dataset_entries(session, entry.dataset_feed, timeout)
    except DownloadError as e:
        if e.status_code != 404 or confirmed:
            raise
        renewed = renew().get(key)
        if renewed is None:
            raise NoCoverageError(
                message(
                    "transport.atom_dataset_not_in_feed",
                    service_feed=params.service_feed,
                    dataset_key=key,
                )
            ) from e
        entry = renewed
        context = f"ATOM {entry.dataset_feed}"
        entries = _dataset_entries(session, entry.dataset_feed, timeout)
    found = _select(entries, entry, crs, context, params)
    if cache is not None:
        cache.set_atom_entries(_file_key(params, key, crs), None, _file_payload(found))
    return found


def fetch_atom_file(
    session: requests.Session, file: AtomFile, staged: Path, *, timeout: float
) -> dict[str, Any]:
    """Download ``file`` into ``staged`` (atomically); its HTTP signal.

    Raises
    ------
    DownloadError
        HTTP/network failure (after the retry policy), a document instead of
        the file, or a size other than the feed ``length`` or
        ``Content-Length`` (no file is left).
    """
    staged = Path(staged)
    signal: dict[str, Any] = {}
    download_to(
        session,
        file.url,
        staged,
        timeout=timeout,
        description=file.url,
        validate=reject_documents(file.url),
        on_response=lambda response: signal.update(response_signal(response)),
    )
    size = staged.stat().st_size
    for source, expected in (
        ("feed ATOM (length)", file.length),
        ("Content-Length", signal.get("content_length")),
    ):
        if expected is not None and expected != size:
            staged.unlink(missing_ok=True)
            raise DownloadError(
                message(
                    "transport.atom_truncated_download",
                    url=file.url,
                    size=size,
                    expected=expected,
                    source=source,
                )
            )
    return signal


def unpack_members(
    archive: Path, params: AtomFilesParams, target_dir: Path, stem: str, *, url: str
) -> dict[str, UnpackedMember]:
    """Unpack the members of ``params.members`` from a downloaded ZIP.

    Members of ``params.members`` from a downloaded ZIP as ``<target_dir>/<stem><stored
    suffix>``; stored suffix -> the stored file and its member name.

    Every member suffix must match exactly one ZIP member (the longest
    suffix wins: ``.TM33N.jgw`` before ``.jgw``); other members are left in
    the ZIP. Bytes are copied 1:1 (``zipfile`` checks the CRC).

    Raises
    ------
    DownloadError
        An unreadable ZIP, a suffix matching no member or several members.
    """
    ordered = sorted(params.members, key=lambda pair: len(pair[0]), reverse=True)
    found: dict[str, list[zipfile.ZipInfo]] = {stored: [] for _, stored in ordered}
    paths: dict[str, UnpackedMember] = {}
    try:
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                name = info.filename.lower()
                for member, stored in ordered:
                    if name.endswith(member.lower()):
                        found[stored].append(info)
                        break
            wrong = {s: len(infos) for s, infos in found.items() if len(infos) != 1}
            if wrong:
                raise DownloadError(
                    message(
                        "transport.atom_package_ambiguous_files",
                        url=url,
                        mismatches=", ".join(f"{s} ({n})" for s, n in wrong.items()),
                        filenames=", ".join(i.filename for i in zf.infolist()),
                    )
                )
            for stored, (info,) in found.items():
                target = Path(target_dir) / f"{stem}{stored}"
                unpack_member(zf, info, target)
                paths[stored] = UnpackedMember(target, info.filename)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as e:
        for unpacked in paths.values():
            unpacked.path.unlink(missing_ok=True)
        raise DownloadError(
            message("transport.atom_zip_corrupt", url=url, error=reason(e))
        ) from e
    except BaseException:
        for unpacked in paths.values():
            unpacked.path.unlink(missing_ok=True)
        raise
    return paths
