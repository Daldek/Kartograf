"""
Update plan ``kartograf-plan/1`` shared by every download track (spec 4.4).

A plan lists the files of a request with their local version and the source
freshness signal, WITHOUT downloading anything. Every position belongs to a
track (``pl_sheet``, ``laz_tile``, ``cz_sheet``, ``cz_laz``, ``pl_cutout``,
``cz_cutout``, ``landcover``, ``hsg``, ``collection``, ``cz_orto``); ``unit``
is the task unit of the track (sheet code, LAZ tile sheet, CZ sheet, CZ LAZ
sheet, bbox coordinates, TERYT, country code of a national file, SM5 sheet of
the CZ orthophoto - four positions: the JPEG and its three world files). The
store root that a write would refuse as a conflict has one position of its own,
of the track ``store``, and the plan lists nothing else (`refusal_plan`).
Executing a plan (``--upgrade --plan``) re-checks the signal:
``select_planned`` keeps only the planned positions
whose fresh check is identical, the rest are ``stale``; positions removed
from the plan file are never executed.

Every position also says where its file comes from (ADR-063 decision 3), from what
the check reads and no request more: ``source``, the registry key of its source;
``fetch``, the URL whose bytes the file is unchanged, with the size and the SHA-256
the check knows (`Fetch`), or ``fetch_reason`` when no URL serves the file
(`fetch_fields`) or the plan cannot name it (``feed_not_cached``, ADR-063 erratum
2); a file read out of an archive the registry pins names that archive
(``archive``, erratum 1); and the plan lists its sources once (``sources``,
`PlanSource`).
A detached plan (`detached_plan`) is the plan of a plain write into a directory
that does not exist, answered as the write into ``.``.

A plan carries the provider lines of its files (``attribution`` and
``terms_notice``, DEV-20.6, DEV-20.7, ADR-064) as far as a plan knows them
(`item_lines`): G and Z name the products of their sources, G the years the
positions name (an index record, an edition, a ``Last-Modified``), and the day of
the download is ``b.d.`` until the files are downloaded. The plan of a plain write
lists ``ATTRIBUTION.txt`` of the directory as one position (`is_attribution`),
after the files, when the lines of the files would change it.
"""

import json
import re
import secrets
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

from kartograf import _clock
from kartograf._version import build_version
from kartograf.attribution import (
    ATTRIBUTION_FILE,
    merge_lines,
    plan_attribution,
    release_lines,
    source_line,
    split_terms,
)
from kartograf.download.failure import FailureKind, UnitFailure
from kartograf.exceptions import ConflictError, KartografError, ValidationError
from kartograf.marker import store_refusal
from kartograf.messages import message, reason
from kartograf.notices import Notice
from kartograf.output import Action, Mode, Staging, plain_of, wrapping
from kartograf.serialization import Document, EncodeContext, utc_text
from kartograf.sources.descriptor import (
    AtomFilesParams,
    LicenseInfo,
    ReleaseFilesParams,
    UnitPackageParams,
)
from kartograf.sources.registry import get_source
from kartograf.sources.sea import release_lines as sea_release_lines
from kartograf.stored_names import provider_id

PLAN_SCHEMA = "kartograf-plan/1"
ItemStatus = Literal["current", "newer", "missing", "unverifiable", "check_failed"]
Track = Literal[
    "pl_sheet",
    "laz_tile",
    "cz_sheet",
    "cz_laz",
    "pl_cutout",
    "cz_cutout",
    "landcover",
    "hsg",
    "collection",
    "cz_orto",
    "store",
]
TRACKS: tuple[Track, ...] = get_args(Track)
# Statuses a plan executes.
TODO_STATUSES: tuple[ItemStatus, ...] = ("newer", "missing")
# Why a planned file has no URL that serves it (ADR-063 decision 3), or why a plain
# plan cannot name it (``feed_not_cached``: no ATOM feed in the cache, erratum 2).
FetchReason = Literal["credentials", "built", "feed_not_cached"]
FETCH_REASONS: tuple[FetchReason, ...] = get_args(FetchReason)
# The ``output_dir`` of a detached plan: its paths are relative to it.
DETACHED = "."
_DETACHED_PREFIX = "kartograf-detached-"


@dataclass(frozen=True)
class Fetch:
    """The URL whose bytes a planned file is, unchanged (ADR-063 decision 3).

    ``size_bytes`` is the size the check read (an index record, the ``Content-Length``
    of a probe, an ATOM feed) and ``sha256`` the SHA-256 the registry pins for a file
    downloaded whole (no file has one yet: the files of a release are members read out
    of its ZIP, ADR-063 erratum 1); each is ``None`` when the check does not know it,
    ``url`` too: the file of an ATOM feed in a plain plan whose feed the cache does not
    hold (``fetch_reason`` ``feed_not_cached``, erratum 2), or the file of a sheet
    whose index could not be checked.
    """

    url: str | None
    size_bytes: int | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class ArchiveMember:
    """The archive the registry pins that a planned file is a member of.

    A file read out of a ZIP by range requests (the files of a release of CAMELS-PL)
    is built (``fetch_reason`` ``built``), so its ``fetch`` names no SHA-256; the
    position names the archive and the file's SHA-256 here instead (ADR-063 erratum
    1): ``url`` and ``size_bytes`` of the archive, ``member`` the path of the file
    in it, ``sha256`` the SHA-256 of the file's bytes, all as the registry pins them.
    """

    url: str
    size_bytes: int
    member: str
    sha256: str


@dataclass(frozen=True)
class PlanSource:
    """A source of the files of a plan, as ``<group> list-sources`` writes it.

    ``key`` is the registry key (``pl.gugik.nmt_1m``), ``provider`` the data provider,
    ``license`` its ``{id, attribution, url}`` and ``auth`` ``none`` or the key
    exchange its URLs need (``clms_oauth``).
    """

    key: str
    provider: str
    license: LicenseInfo
    auth: str


@dataclass(frozen=True)
class PlanItem:
    """One file of the request: local version vs. the source signal.

    ``available_signal`` depends on the channel: an index record
    (``url``, ``date``, ...), HTTP headers (``etag``, ``last_modified``,
    ``content_length``) or ``None`` (no cheap signal). ``status``:
    ``current`` (the local version is the newest), ``newer`` (the source
    has newer content, not local), ``missing`` (no local version),
    ``unverifiable`` (no cheap signal), ``check_failed`` (the signal could
    not be read; ``error``).

    A position of a plain write (``output_dir``, DEV-19.10) has no segment, hierarchy
    or local version: ``name`` is the file name, ``action`` says what the write
    would do (``write`` a new file, ``replace`` an existing one with ``--force``,
    ``conflict``), ``path`` is the target and ``reason`` names a conflict
    (``duplicate_output_name``, ``output_in_store``, ``output_exists``). The
    ``status`` is ``missing`` for ``write`` and ``unverifiable`` for the others. A
    position whose source could not be checked stays ``check_failed`` and has none of
    the three, as in the store, where all three are ``None``. The position of the
    track ``store`` is the root of a store that a write would refuse
    (``nested_store``, ``not_empty``; DEV-19.14): ``action`` is ``conflict``,
    ``path`` the root, ``reason`` why, ``error`` the text of the refusal, and
    ``name`` and ``unit`` are the root too.

    ``source`` is the registry key of the source of the file (``None`` for the
    position of the track ``store``); ``fetch`` the URL whose bytes the file is,
    unchanged, or ``None`` with ``fetch_reason`` saying why no URL serves it:
    ``credentials`` (a source whose ``auth`` is not ``none``) or ``built`` (a file
    Kartograf builds; `fetch_fields`). A plain plan of the file of an ATOM feed that
    the cache does not hold has a ``fetch`` without ``url`` and ``fetch_reason``
    ``feed_not_cached`` (ADR-063 erratum 2). ``archive`` names the archive the
    registry pins of a file read out of it (``ArchiveMember``, erratum 1), ``None``
    for every other file.
    """

    track: Track
    segment: str
    hierarchy: str
    name: str
    unit: str
    local_label: str | None
    local_sha256: str | None
    available_label: str | None
    available_signal: dict[str, Any] | None
    status: ItemStatus
    error: str | None = None
    action: Action | None = None
    path: Path | None = None
    reason: str | None = None
    source: str | None = None
    fetch: Fetch | None = None
    fetch_reason: FetchReason | None = None
    archive: ArchiveMember | None = None

    @property
    def store_path(self) -> str:
        """The path of the position below the store (``nmt/pl_1992/N-34.asc``).

        It is the subject of the status lines of the CLI and the ``id`` of the
        position in the ``items`` of the result envelope.
        """
        return "/".join(
            part for part in (self.segment, self.hierarchy, self.name) if part
        )


@dataclass(frozen=True)
class UpdatePlan(Document):
    """Describe the plan of one write target (``kartograf-plan/1``).

    The plan of the store at ``root`` (the resolved store directory; ``mode``
    ``store``) or of the plain write into ``output_dir`` (the resolved directory;
    ``mode`` ``plain``, ``root`` ``None``): one of them is set. A detached plan
    (`detached_plan`) has ``output_dir`` ``"."`` and the ``path`` of each position
    relative to it.

    ``notices``: the messages emitted while the plan was built (what the
    checking command passed to ``on_notice``); ``failed``: the parts of the request
    that could not be checked and so have no position (a country of
    ``country="auto"``); ``ok``: no position and no part failed to be checked, a part
    without data (``no_coverage``) aside, as in the download (a computed property,
    never read from a plan file); ``sources``: the
    sources of the positions, each once, in the order of their first position;
    ``attribution`` and ``terms_notice``: the provider lines of the files of the
    positions as the plan knows them (`plan_lines`; computed, never read from a plan
    file).
    """

    SCHEMA = PLAN_SCHEMA
    JSON_KEYS = (
        "mode",
        "root",
        "output_dir",
        "checked_at",
        "kartograf_version",
        "items",
        "failed",
        "notices",
        "ok",
        "sources",
        "attribution",
        "terms_notice",
    )

    root: str | None
    checked_at: str
    kartograf_version: str
    items: tuple[PlanItem, ...]
    notices: tuple[Notice, ...] = ()
    output_dir: str | None = None
    sources: tuple[PlanSource, ...] = ()
    failed: tuple[UnitFailure, ...] = ()

    @property
    def mode(self) -> Mode:
        """Return ``plain`` for the plan of a write into a directory, else ``store``."""
        return "plain" if self.output_dir is not None else "store"

    @property
    def target(self) -> str:
        """Return the resolved store directory or output directory of the plan."""
        target = self.output_dir if self.output_dir is not None else self.root
        assert target is not None  # a plan names its store or its directory
        return target

    @property
    def ok(self) -> bool:
        """No position is ``check_failed``, no part failed but for ``no_coverage``."""
        return all(item.status != "check_failed" for item in self.items) and all(
            failure.kind == "no_coverage" for failure in self.failed
        )

    @property
    def attribution(self) -> tuple[str, ...]:
        """Return the attribution lines of the files of the plan (DEV-20.6)."""
        return split_terms(plan_lines(self.items))[0]

    @property
    def terms_notice(self) -> tuple[str, ...]:
        """Return the terms lines of the files of the plan (DEV-20.7)."""
        return split_terms(plan_lines(self.items))[1]

    def prepare_context(self, ctx: EncodeContext) -> None:
        """Keep the paths of a detached plan relative to its ``output_dir`` ``"."``."""
        if self.output_dir == DETACHED:
            ctx.relative_paths = True

    @classmethod
    def from_json(cls, text: str) -> "UpdatePlan":
        """Read a plan; an unknown schema or a malformed plan = ``ValidationError``."""
        try:
            payload = json.loads(text)
        except ValueError as e:
            raise ValidationError(
                message("download.plan_not_json", error=reason(e))
            ) from e
        return cls.from_dict(payload)

    @classmethod
    def from_dict(cls, payload: object) -> "UpdatePlan":
        """Read a plan document (``to_dict`` or a plan file of 0.8.0-dev).

        A plan without ``notices`` and ``ok`` loads; ``ok``, ``attribution`` and
        ``terms_notice`` are ignored (they are computed). A plan without ``sources``
        and without the ``source``, ``fetch``, ``fetch_reason`` and ``archive`` of its
        positions (0.9.0) loads with none of them, one without ``failed`` (0.16) with
        no failed part. An unknown schema or a malformed plan = ``ValidationError``.
        """
        if not isinstance(payload, Mapping) or payload.get("schema") != PLAN_SCHEMA:
            schema = payload.get("schema") if isinstance(payload, Mapping) else None
            raise ValidationError(
                message(
                    "download.plan_unknown_schema",
                    schema=schema,
                    plan_schema=PLAN_SCHEMA,
                )
            )
        if "store" in payload and "root" not in payload:
            raise ValidationError(message("download.old_plan_store_key"), option="plan")
        try:
            items = tuple(_item(raw) for raw in payload["items"])
            notices = tuple(_notice(raw) for raw in payload.get("notices", ()))
            sources = tuple(_source(raw) for raw in payload.get("sources", ()))
            failed = tuple(_failure(raw) for raw in payload.get("failed", ()))
            root, output_dir = payload["root"], payload.get("output_dir")
            if (root is None) == (output_dir is None):
                raise ValueError("exactly one of root and output_dir is set")
            return cls(
                root=None if root is None else str(root),
                output_dir=None if output_dir is None else str(output_dir),
                checked_at=str(payload["checked_at"]),
                kartograf_version=str(payload["kartograf_version"]),
                items=items,
                notices=notices,
                sources=sources,
                failed=failed,
            )
        except (KeyError, TypeError, AttributeError, ValueError) as e:
            raise ValidationError(
                message("download.plan_incomplete", error=reason(e))
            ) from e

    def merge(self, other: "UpdatePlan") -> "UpdatePlan":
        """One plan of both (``--country auto``); the earlier ``checked_at`` wins.

        The notices of both plans are joined, in order, without repeats, and so are
        their failed parts and their sources (one per key, the first one).
        ``ATTRIBUTION.txt`` of a plain
        write is one position after the files: the first one of the two plans.

        Raises
        ------
        ValidationError
            The plans describe different stores.
        """
        if (other.root, other.output_dir) != (self.root, self.output_dir):
            raise ValidationError(
                message(
                    "download.plan_merge_stores_differ",
                    target=self.target,
                    other_target=other.target,
                )
            )
        sources: dict[str, PlanSource] = {}
        for source in self.sources + other.sources:
            sources.setdefault(source.key, source)
        both = self.items + other.items
        attribution = [item for item in both if is_attribution(item)]
        return replace(
            self,
            checked_at=min(self.checked_at, other.checked_at),
            items=(
                *(item for item in both if not is_attribution(item)),
                *attribution[:1],
            ),
            notices=tuple(dict.fromkeys(self.notices + other.notices)),
            sources=tuple(sources.values()),
            failed=tuple(dict.fromkeys(self.failed + other.failed)),
        )

    def items_for(self, track: Track) -> tuple[PlanItem, ...]:
        """Positions of one track, in plan order."""
        return tuple(item for item in self.items if item.track == track)


def _item(raw: dict[str, Any]) -> PlanItem:
    status = raw["status"]
    if status not in get_args(ItemStatus):
        raise ValidationError(
            message("download.plan_unknown_item_status", status=status)
        )
    track = raw["track"]
    if track not in TRACKS:
        raise ValidationError(message("download.plan_unknown_item_track", track=track))
    fetch_reason = raw.get("fetch_reason")
    if fetch_reason is not None and fetch_reason not in FETCH_REASONS:
        raise ValidationError(
            message("download.plan_unknown_fetch_reason", fetch_reason=fetch_reason)
        )
    fetch = raw.get("fetch")
    archive = raw.get("archive")
    return PlanItem(
        track=cast(Track, track),
        segment=str(raw["segment"]),
        hierarchy=str(raw["hierarchy"]),
        name=str(raw["name"]),
        unit=str(raw["unit"]),
        local_label=raw.get("local_label"),
        local_sha256=raw.get("local_sha256"),
        available_label=raw.get("available_label"),
        available_signal=raw.get("available_signal"),
        status=cast(ItemStatus, status),
        error=raw.get("error"),
        action=cast(Action | None, raw.get("action")),
        path=Path(raw["path"]) if raw.get("path") is not None else None,
        reason=raw.get("reason"),
        source=raw.get("source"),
        fetch=None if fetch is None else _fetch(fetch),
        fetch_reason=cast(FetchReason | None, fetch_reason),
        archive=None if archive is None else _archive(archive),
    )


def _fetch(raw: Mapping[str, object]) -> Fetch:
    url, size, sha256 = raw["url"], raw["size_bytes"], raw["sha256"]
    if size is not None and (not isinstance(size, int) or isinstance(size, bool)):
        raise ValueError(f"size_bytes {size!r} is not a whole number")
    return Fetch(
        url=None if url is None else str(url),
        size_bytes=size,
        sha256=None if sha256 is None else str(sha256),
    )


def _archive(raw: Mapping[str, object]) -> ArchiveMember:
    url, size, member, sha256 = (
        raw["url"],
        raw["size_bytes"],
        raw["member"],
        raw["sha256"],
    )
    if not isinstance(size, int) or isinstance(size, bool):
        raise ValueError(f"size_bytes {size!r} is not a whole number")
    return ArchiveMember(
        url=str(url), size_bytes=size, member=str(member), sha256=str(sha256)
    )


def _source(raw: Mapping[str, Any]) -> PlanSource:
    license = raw["license"]
    return PlanSource(
        key=str(raw["key"]),
        provider=provider_id(str(raw["provider"])),
        license=LicenseInfo(
            str(license["id"]), str(license["attribution"]), str(license["url"])
        ),
        auth=str(raw["auth"]),
    )


def _failure(raw: Mapping[str, object]) -> UnitFailure:
    kind = raw["kind"]
    if kind not in get_args(FailureKind):
        raise ValueError(f"unknown kind of a failure: {kind!r}")
    return UnitFailure(
        unit=str(raw["unit"]),
        country=str(raw["country"]),
        error=str(raw["error"]),
        kind=cast(FailureKind, kind),
    )


def _notice(raw: Mapping[str, object]) -> Notice:
    level = raw["level"]
    if level not in ("info", "warning"):
        raise ValidationError(
            message("download.plan_unknown_notice_level", level=level)
        )
    return Notice(level, str(raw["code"]), str(raw["message"]))


def source_of(provider: object) -> str | None:
    """Return the registry key of the files of ``provider`` (``None``: it names none).

    The ``descriptor_key`` of a provider of the registry; a provider without one (a
    foreign provider, a stub) gives positions without a source.
    """
    key = getattr(provider, "descriptor_key", None)
    return key if isinstance(key, str) else None


def fetch_fields(
    source: str | None, fetch: Fetch | None
) -> tuple[Fetch | None, FetchReason | None]:
    """Return the ``fetch`` and ``fetch_reason`` of a planned file of ``source``.

    ``fetch`` is what the track knows of the URL whose bytes the file is unchanged,
    ``None`` for a file Kartograf builds rather than fetches (``built``: a WCS or
    ImageServer cutout, a merged or reprojected raster, HSG, a file written from
    features, a member read out of a ZIP, any file converted). A file of a source
    whose ``auth`` is not ``none`` is ``credentials`` whatever the track says: its
    URLs need a key exchange (CLMS OAuth). A position without
    a source (the root of a store) has neither.
    """
    if source is None:
        return None, None
    if get_source(source).auth != "none":
        return None, "credentials"
    if fetch is None:
        return None, "built"
    return fetch, None


def plan_sources(items: Iterable[PlanItem]) -> tuple[PlanSource, ...]:
    """Return the sources of ``items`` from the registry, once each, in item order."""
    keys = dict.fromkeys(item.source for item in items if item.source is not None)
    return tuple(_plan_source(key) for key in keys)


def _plan_source(key: str) -> PlanSource:
    descriptor = get_source(key)
    return PlanSource(key, descriptor.provider, descriptor.license, descriptor.auth)


def store_id(root: str | Path) -> str:
    """Identity of a store in a plan: the resolved output directory.

    Written as every document writes a path (``Path.as_posix()``), so a plan names
    its store as the documents of the run do, on Windows too.
    """
    return Path(root).resolve().as_posix()


def is_attribution(item: PlanItem) -> bool:
    """Say whether a position is ``ATTRIBUTION.txt`` of a plain write (DEV-20.5)."""
    return item.name == ATTRIBUTION_FILE


# A position's label or signal that names the year of its data: a date or a year,
# alone or before ``_`` (the flight ``2022-05-10_83233``, the edition ``2025``).
_DATED = re.compile(r"(\d{4})(?:-\d{2}-\d{2})?(?:_|$)")


def _item_years(item: PlanItem) -> tuple[int, ...]:
    """Return the year a position names for its data, as the sidecar would know it.

    The date of its index record (``available_signal.date``) or its label (a flight,
    an edition), else the ``Last-Modified`` of its signal; none in a plain plan of a
    position whose check reads none.
    """
    signal = item.available_signal or {}
    for value in (signal.get("date"), item.available_label):
        if isinstance(value, str) and (found := _DATED.match(value)):
            return (int(found[1]),)
    modified = signal.get("last_modified")
    if isinstance(modified, str):
        try:
            moment = parsedate_to_datetime(modified)
        except (TypeError, ValueError, IndexError):
            return ()
        return ((moment.astimezone(UTC) if moment.tzinfo else moment).year,)
    return ()


def _as_published(item: PlanItem) -> bool:
    """Say whether the file of a position will be as its provider publishes it.

    The bytes of a URL (``fetch``), or a file read unchanged out of a ZIP, which has no
    URL of its own: a LAZ file and the orthophoto of ČÚZK, the GeoPackage of the package
    of a powiat or voivodeship (its unit is a TERYT code; an area of the same source is
    written by Kartograf).
    """
    if item.fetch is not None:
        return True
    try:
        source = get_source(item.source or "")
    except KeyError:
        return False
    for channel in source.channels:
        params = channel.params
        if isinstance(params, AtomFilesParams) and params.members:
            return True
        if isinstance(params, UnitPackageParams) and params.unpack is not None:
            return item.unit.isdigit()
    return source.country == "CZ" and source.product == "laz"


def _source_lines(
    key: str, years: tuple[int, ...], release: str | None, published: bool
) -> tuple[str, ...]:
    """Return the lines of a file of the source ``key`` (`item_lines`)."""
    sea = sea_release_lines(key, release)
    if sea is not None:
        return sea  # a release of EMODnet (ADR-067)
    try:
        source = get_source(key)
    except KeyError:
        return ()  # a source of a plan this Kartograf does not know
    line = source_line(source, years=years, published=published)
    if line is not None:
        return (line,)
    for channel in source.channels:
        params = channel.params
        if isinstance(params, ReleaseFilesParams):
            for found in params.releases:
                if release in (found.version, found.url):
                    return release_lines(params, found)
            return ()
    return tuple(row for row in source.license.attribution.splitlines() if row.strip())


def item_lines(item: PlanItem) -> tuple[str, ...]:
    """Return the provider lines the file of a position would carry (DEV §20).

    The line of its source (``kartograf.attribution.source_line``) with the year the
    position names and the day of the download unknown (``b.d.``: nothing is
    downloaded yet), which says whether the file will be as published
    (`_as_published`); the lines of the release of CAMELS-PL
    (``available_signal.version`` or the ZIP of ``archive``, ADR-062) or of EMODnet
    (``available_signal.version``, ADR-067) the position names; else the text of its
    source. None for a position without a source and for ``ATTRIBUTION.txt``.
    """
    if item.source is None or is_attribution(item):
        return ()
    signal = item.available_signal or {}
    version = signal.get("version")
    release = (
        version
        if isinstance(version, str)
        else item.archive.url
        if item.archive is not None
        else None
    )
    return _source_lines(item.source, _item_years(item), release, _as_published(item))


def plan_lines(items: Iterable[PlanItem]) -> tuple[str, ...]:
    """Return the provider lines of the files of ``items``, merged (`item_lines`)."""
    return merge_lines(*(item_lines(item) for item in items))


def _attribution_position(
    write: Staging, items: tuple[PlanItem, ...]
) -> PlanItem | None:
    """Return the position of ``ATTRIBUTION.txt`` of a plain write, or ``None``.

    Judged by ``kartograf.attribution.plan_attribution`` for the lines of the files
    the write would place (the positions whose action is ``write`` or ``replace``;
    one that failed its check or is a conflict places nothing): ``write``,
    ``replace`` or ``conflict``; none without lines or when the file holds them all.
    Written by Kartograf (``built``), of the source of the first file with lines and
    the track of the first position.
    """
    placed = [item for item in items if item.action in ("write", "replace")]
    lines = plan_lines(placed)
    entry = plan_attribution(write, lines) if write.attributed else None
    if entry is None:
        return None
    source = next(item.source for item in placed if item_lines(item))
    fetch, why = fetch_fields(source, None)
    return PlanItem(
        track=items[0].track,
        segment="",
        hierarchy="",
        name=ATTRIBUTION_FILE,
        unit=ATTRIBUTION_FILE,
        local_label=None,
        local_sha256=None,
        available_label=None,
        available_signal=None,
        status="missing" if entry.action == "write" else "unverifiable",
        action=entry.action,
        path=entry.path,
        reason=entry.reason,
        source=source,
        fetch=fetch,
        fetch_reason=why,
    )


def plain_items(write: Staging, items: Iterable[PlanItem]) -> tuple[PlanItem, ...]:
    """Judge the positions of a plain write as a whole (DEV-19.10).

    One `plan_plain` over the names of every position: each gets its ``action``
    (``write``, ``replace`` with ``--force``, ``conflict``), its ``path`` and, for a
    conflict, its ``reason``; the ``status`` is ``missing`` for ``write`` and
    ``unverifiable`` for the others. A position whose source could not be checked
    stays as it is, as in the store: ``check_failed`` with its ``error`` and no
    action, path or reason, so the plan is not ``ok`` (the run fails that unit); its
    name still counts for the others, as in the preflight of the run. Called again on
    positions already judged, it judges them again (a plan merged from several tracks
    sees their duplicates). ``ATTRIBUTION.txt`` keeps its own judgment
    (`is_attribution`): the lines of the files are merged into it.
    """
    listed = tuple(items)
    entries = iter(
        write.plan([item.name for item in listed if not is_attribution(item)])
    )
    judged: list[PlanItem] = []
    for item in listed:
        if is_attribution(item):
            judged.append(item)
            continue
        entry = next(entries)
        judged.append(
            item
            if item.status == "check_failed"
            else replace(
                item,
                status="missing" if entry.action == "write" else "unverifiable",
                action=entry.action,
                path=entry.path,
                reason=entry.reason,
            )
        )
    return tuple(judged)


def new_plan(
    root: str | Path | None,
    items: Iterable[PlanItem],
    *,
    output_dir: str | Path | None = None,
) -> UpdatePlan:
    """Return the plan checked now: of the store ``root``, or of ``output_dir``.

    A ``root`` that is the handle root of a plain write (``kartograf.output.plain_of``)
    gives the plan of that write: its positions are judged by `plain_items`, the
    position of ``ATTRIBUTION.txt`` follows them when the lines of their files would
    change it (DEV-20.5), and its directory is the ``output_dir`` of the plan.
    ``sources`` are those of the positions (`plan_sources`).
    """
    write = plain_of(root)
    if write is not None:
        items, root, output_dir = plain_items(write, items), None, write.directory
        position = _attribution_position(write, items)
        if position is not None:
            items = (*items, position)
    listed = tuple(items)
    return UpdatePlan(
        root=None if root is None else store_id(root),
        output_dir=None if output_dir is None else store_id(output_dir),
        checked_at=utc_text(_clock.now()),
        kartograf_version=build_version(),
        items=listed,
        sources=plan_sources(listed),
    )


def detached_directory() -> Path:
    """Return a directory that does not exist, for a detached plan (ADR-063 dec. 4).

    A fresh name in the temporary directory of the system; nothing creates it (a check
    writes nothing), so the plan shows nothing of the disk of the process.
    """
    while True:
        directory = Path(tempfile.gettempdir()) / (
            _DETACHED_PREFIX + secrets.token_hex(8)
        )
        if not directory.exists():
            return directory


def detached_plan(plan: UpdatePlan, directory: Path) -> UpdatePlan:
    """Return the plan of a plain write into ``directory`` as the write into ``.``.

    ``directory`` is the `detached_directory` the plan was made for: ``output_dir``
    becomes ``"."`` and the ``path`` of each position is relative to it (a JSON
    document writes it as relative POSIX text, `UpdatePlan.prepare_context`).
    """
    bases = (directory, directory.resolve())

    def relative(path: Path) -> Path:
        for base in bases:
            if path.is_relative_to(base):
                return path.relative_to(base)
        return path

    return replace(
        plan,
        output_dir=DETACHED,
        items=tuple(
            item if item.path is None else replace(item, path=relative(item.path))
            for item in plan.items
        ),
    )


def conflict_plan(root: str | Path, refusal: KartografError) -> UpdatePlan:
    """Return the plan that lists the refusal of a store root as its one conflict.

    A write into a store root that is inside another store, holds one or is not
    empty is refused with ``conflict`` (``nested_store``, ``not_empty``; DEV-19.14).
    The plan of that write lists the refusal instead of raising it (DEV-19.10): one
    position of the track ``store`` with the action ``conflict``, the root as
    ``path`` and the ``reason``, status ``unverifiable``. The plan is ``ok``: only
    the run fails with ``conflict``. Nothing else is looked at, so no request is made.

    Raises
    ------
    KartografError
        ``refusal`` itself when it is no ``conflict``: a root without its marker is
        ``store_unavailable`` (``no_marker``) and an unreadable marker ``data_error``,
        and the plan fails as the run does, before any request.
    """
    if not isinstance(refusal, ConflictError):
        raise refusal
    root_id = store_id(root)
    item = PlanItem(
        track="store",
        segment="",
        hierarchy="",
        name=root_id,
        unit=root_id,
        local_label=None,
        local_sha256=None,
        available_label=None,
        available_signal=None,
        status="unverifiable",
        error=str(refusal),
        action="conflict",
        path=Path(root_id),
        reason=refusal.reason,
    )
    return new_plan(root, [item])


def refusal_plan(root: str | Path) -> UpdatePlan | None:
    """Plan the refusal of the store at ``root``, or return None when a write may go on.

    The first step of every check of a store write (``check_*``, ``--check``): the
    plan of a root that a write would refuse as a conflict is `conflict_plan`, a
    refusal of another code is raised (the run raises every one of them, `guard_store`).
    The handle root of a plain write is no store: None.
    """
    if plain_of(root) is not None:
        return None
    refusal = store_refusal(root)
    return None if refusal is None else conflict_plan(root, refusal)


def plans[F: Callable[..., UpdatePlan]](method: F) -> F:
    """Wrap a check method of an object that writes plain files or a store.

    Like `kartograf.output.writes`, and a store root that a write would refuse as a
    conflict is the plan of that conflict (`refusal_plan`), not the error.
    """
    return wrapping(method, refusal=refusal_plan)


def require_store(plan: UpdatePlan, store: str) -> None:
    """Reject a plan of another store.

    Raises
    ------
    ValidationError
        Before any request to the source.
    """
    if plan.root != store:
        raise ValidationError(
            message("download.plan_other_store", target=plan.target, store=store),
            option="plan",
        )


def _key(item: PlanItem) -> tuple[str, str, str, str | None, str]:
    signal = json.dumps(item.available_signal, sort_keys=True)
    return (item.segment, item.hierarchy, item.name, item.available_label, signal)


def select_planned(
    plan: UpdatePlan, fresh: list[PlanItem], track: Track
) -> tuple[list[PlanItem], list[PlanItem]]:
    """Positions of ``track`` to execute now: ``(todo, stale)``.

    ``todo``: fresh items matching a planned ``newer``/``missing`` position
    (same segment, hierarchy, name, available label and signal) and still
    ``newer``/``missing``. ``stale``: planned positions without such a
    fresh item (the source changed since the plan, or the file left the
    selection). A planned position now ``current`` is neither (already
    done); fresh items absent from the plan are skipped.
    """
    by_key = {_key(item): item for item in fresh if item.track == track}
    todo: list[PlanItem] = []
    stale: list[PlanItem] = []
    for planned in plan.items_for(track):
        if planned.status not in TODO_STATUSES:
            continue
        match = by_key.get(_key(planned))
        if match is None:
            stale.append(planned)
        elif match.status in TODO_STATUSES:
            todo.append(match)
    return todo, stale
