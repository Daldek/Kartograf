"""
Download manager for coordinating NMT data downloads.

This module provides the DownloadManager class for downloading
single sheets and entire hierarchies of map sheets.

Supports parallel downloads via ThreadPoolExecutor when workers > 1.
"""

import copy
import logging
import os
import shutil
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Literal, Protocol, cast

import requests

from kartograf.bounds import carried
from kartograf.config import resolve_root
from kartograf.core.sheet_parser import SheetParser
from kartograf.download.arguments import require_bool, require_workers
from kartograf.download.campaigns import (
    RASTER_EXTENSIONS,
    CampaignRef,
    campaign_extension,
    failure_text,
    has_no_value,
    in_year_range,
    record_year,
    validate_year_bounds,
    verify_cell_size,
    verify_file_format,
    verify_record_url,
    verify_record_vertical_crs,
    verify_sheet_extent,
    year_range_error,
)
from kartograf.download.fetch import (
    FileSlot,
    UpdateMode,
    VersionedFile,
    built_lines,
    committed_file,
    discard_staging,
    fetch_version,
    local_file,
    new_staging,
    store_plain_file,
    validate_update,
)
from kartograf.download.links import ensure_link, linked_version, update_sidecar_extra
from kartograf.download.plan import (
    TODO_STATUSES,
    PlanItem,
    UpdatePlan,
    new_plan,
    plans,
    require_store,
    select_planned,
    store_id,
)
from kartograf.download.storage import FileStorage, storage_for_provider
from kartograf.download.versions import (
    BrokenVersion,
    ContentDigest,
    LocalVersion,
    VersionCommit,
    VersionRef,
    broken_error,
    commit_version,
    current_version,
    list_versions,
    new_incoming_dir,
    newest_version,
    pick_current,
    read_content,
    read_version,
    scan_versions,
    version_key,
)
from kartograf.exceptions import (
    BrokenVersionError,
    DownloadError,
    NoCoverageError,
    ResolutionMismatchError,
    ValidationError,
    YearRangeError,
)
from kartograf.interrupt import run_parallel
from kartograf.marker import lenient_store, prepare_store
from kartograf.messages import message, reason
from kartograf.notices import (
    ALL_NODATA,
    CHECK_FAILED,
    DOWNLOAD_SIZE,
    LARGE_FILE_BYTES,
    NEWER_AVAILABLE,
    SHEET_FROM_POINTS,
    Notice,
    NoticeSink,
    ascii_text,
    size_text,
)
from kartograf.output import plain_of, preflight, resolve_target, store_only, writes
from kartograf.providers.base import BaseProvider
from kartograf.providers.pl.skorowidz import SkorowidzRecord
from kartograf.sources.registry import get_source
from kartograf.transport.xyz_grid import CONVERSION_VERSION, write_asc_from_xyz

# Outcome of one sheet: the strongest status among its files (spec 4.5).
SheetStatus = Literal["new", "unchanged", "relabeled", "local", "written", "replaced"]

logger = logging.getLogger(__name__)

# ``extra.derived`` of a sheet written from a list of points (ADR-079)
_FROM_POINTS: Final = "asc_from_xyz"

# Sheet level of a provider that declares none (7-part PL-1992 codes).
_DEFAULT_SHEET_SCALE = "1:10000"


def _coarser(parser: SheetParser, scale: str) -> bool:
    """Check whether a PL-1992 code is coarser than the sheet level ``scale``."""
    hierarchy = SheetParser.SCALE_HIERARCHY
    return parser.sheet_system != "2000" and hierarchy.index(
        parser.scale
    ) < hierarchy.index(scale)


@dataclass
class DownloadProgress:
    """
    Progress information for download operations.

    Attributes
    ----------
    current : int
        Number of units (sheets, powiats, tiles) processed so far
    total : int
        Total number of units to process
    sheet : str
        Current unit: sheet code, TERYT of a BDOT10k powiat
    status : str
        Status of current operation ("downloading", "skipped", "completed",
        "failed", "no_coverage"). ``no_coverage`` is a sheet the source has
        no data for (``NoCoverageError``: sea, area beyond the border) — an
        expected outcome, not a transport failure; it is still listed in
        ``DownloadResult.failed`` (and ``no_coverage``). Campaign events of
        one sheet with several selected flights (``all_campaigns``,
        ``full_sheet``), right before the first transfer of that sheet:
        ``campaigns`` (``current`` flights to download of ``total``
        selected, ``message`` = ``<label> lokalna|do pobrania`` per flight,
        newest first) and then ``campaign`` before each flight download
        (``current``/``total`` among the flights to download, ``message`` =
        its label). With ``workers > 1`` campaign events come from worker
        threads. ``download_data`` adds ``start`` (a transfer of a sheet or
        hierarchy begins) and ``tiles`` (LAZ tiles done/total).
    message : str
        Optional message with additional details
    """

    current: int
    total: int
    sheet: str
    status: str
    message: str = ""

    @property
    def progress_percent(self) -> float:
        """Return progress as percentage (0-100)."""
        if self.total == 0:
            return 100.0
        return (self.current / self.total) * 100


@dataclass
class DownloadResult:
    """
    Result of a batch/hierarchy download operation.

    Attributes
    ----------
    succeeded : list[Path]
        Paths to successfully downloaded files
    failed : list[str]
        Sheet identifiers that failed to download
    skipped : list[str]
        Sheet identifiers that were skipped (already existed)
    no_coverage : list[str]
        Subset of ``failed``: sheets the source has no data for
        (``NoCoverageError``) — as opposed to a transport/service failure.
    resolution_mismatch : list[str]
        Subset of ``failed``: sheets whose downloaded grid has another cell size
        than its index record declares (``ResolutionMismatchError``, ADR-060);
        nothing of that flight was written.
    broken_version : list[str]
        Subset of ``failed``: sheets whose current version in the store is broken
        (``BrokenVersionError``, ADR-075).
    campaign_files : dict[str, tuple[Path, ...]]
        Campaign flow (ADR-030): sheet -> version files of the campaigns
        selected by this run, downloaded and already local (for successful
        sheets). Flow without campaigns: empty.
    new, relabeled, unchanged, local : list[str]
        Successful sheets by strongest file status: a new version, the same
        content under a new campaign label (D23), downloaded content equal
        to an existing version, or only local versions used (no download).
    reused_campaign_files : dict[str, tuple[Path, ...]]
        Subset of ``campaign_files``: sheet -> version files already local
        (not downloaded in this run). Flow without campaigns: empty.
    no_coverage_hints : dict[str, tuple[str, ...]]
        Subset of the ``no_coverage`` keys: sheet -> ``NoCoverageError.hints``
        (e.g. ``use --scale 1:2000``); only sheets with a hint.
    unverified : dict[str, str]
        Subset of ``skipped``: sheet -> GUGiK index transport error with
        which a local campaign was used without checking for a newer one.
    better_coverage : dict[str, str]
        With a ranged ``all`` request, sheets whose older flight measured
        higher pixel coverage than the standard link: sheet -> flight ID.
    link_outside_range : dict[str, Path]
        With year bounds, sheets whose standard path still points to a newer
        local flight outside this request: sheet -> that campaign file.
    full_links : dict[str, Path]
        Sheets with a ``full_sheet/`` link (ADR-033) after this request:
        sheet -> that link path.
    full_link_outside_range : dict[str, Path]
        With year bounds, sheets whose ``full_sheet/`` link still points to a
        full flight outside this request: sheet -> that campaign file.
    written, replaced : list[str]
        Successful sheets of a plain write (``output_dir``) by the status of their
        file: a new file, or an existing one replaced with ``update="force"``.
    incomplete : dict[str, str]
        Plain write: sheets left out because the index lists no FULL flight of
        them within the year bounds (a file without a sidecar cannot say it is
        partial): sheet -> the text naming its newest partial flight (ADR-054
        decision 5).
    without_full : list[str]
        With ``full_sheet=True``: sheets whose newest flight is partial and
        whose index lists no full flight within the year bounds.
    newer : dict[str, str]
        Default mode: sheet -> label of a newer campaign available in the
        index that was NOT downloaded (``update="upgrade"`` fetches it, D5).
    files : dict[str, tuple[VersionedFile, ...]]
        Successful sheets: one versioned file per selected campaign.
    stale : tuple[PlanItem, ...]
        Planned files whose source signal changed since the plan was created.
    notices : tuple[Notice, ...]
        Data messages emitted during this call, also forwarded to ``on_notice``.
    """

    succeeded: list[Path] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    no_coverage: list[str] = field(default_factory=list)
    campaign_files: dict[str, tuple[Path, ...]] = field(default_factory=dict)
    new: list[str] = field(default_factory=list)
    relabeled: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    local: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    incomplete: dict[str, str] = field(default_factory=dict)
    reused_campaign_files: dict[str, tuple[Path, ...]] = field(default_factory=dict)
    unverified: dict[str, str] = field(default_factory=dict)
    no_coverage_hints: dict[str, tuple[str, ...]] = field(default_factory=dict)
    better_coverage: dict[str, str] = field(default_factory=dict)
    link_outside_range: dict[str, Path] = field(default_factory=dict)
    full_links: dict[str, Path] = field(default_factory=dict)
    full_link_outside_range: dict[str, Path] = field(default_factory=dict)
    without_full: list[str] = field(default_factory=list)
    newer: dict[str, str] = field(default_factory=dict)
    files: dict[str, tuple[VersionedFile, ...]] = field(default_factory=dict)
    stale: tuple[PlanItem, ...] = ()
    notices: tuple[Notice, ...] = ()
    errors: dict[str, str] = field(default_factory=dict)
    resolution_mismatch: list[str] = field(default_factory=list)
    broken_version: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        """Return total number of sheets processed."""
        return len(self.succeeded) + len(self.failed) + len(self.skipped)

    @property
    def all_paths(self) -> list[Path]:
        """Return paths of successfully downloaded files."""
        return list(self.succeeded)

    @property
    def hard_failures(self) -> list[str]:
        """``failed`` minus the states of the data and of the store.

        Transport/service failures only: the sheets worth retrying — a sheet
        the source has no data for, or a grid of another cell size than its
        record declares, stays so no matter how often it is requested.
        """
        data_states = {
            *self.no_coverage,
            *self.resolution_mismatch,
            *self.broken_version,
        }
        return [g for g in self.failed if g not in data_states]


@dataclass(frozen=True)
class YearRangeCheck:
    """Pre-download classification of every sheet against the requested year range.

    ``selected`` contains the records to download, newest first; ``available``
    includes all known years even when none fall inside the requested range.
    ``no_data`` identifies sheets with no years at all, while ``conflicts``
    identifies sheets with years only outside the range. ``failed`` contains
    index errors for which the year cannot be established. ``incomplete``
    (plain write only) holds the sheets that have flights within the range and
    no full one, with their newest flight: they are neither selected nor a
    conflict.
    """

    selected: dict[str, tuple[SkorowidzRecord, ...]]
    available: dict[str, tuple[int, ...]]
    no_data: dict[str, NoCoverageError]
    conflicts: dict[str, tuple[int, ...]]
    failed: dict[str, DownloadError]
    incomplete: dict[str, SkorowidzRecord] = field(default_factory=dict)


@dataclass(frozen=True)
class SheetFetch:
    """Internal result of downloading one sheet.

    Attributes
    ----------
    sheet : str
        The sheet.
    path : Path
        Standard path — a hardlink of the newest local version.
    skipped : bool
        Nothing was downloaded in this call (everything already local).
    downloaded : tuple[Path, ...]
        Version files committed from downloads in this call.
    reused : tuple[Path, ...]
        Version files already local (no download).
    status : str
        ``new`` (a new version), ``relabeled`` (same content, new campaign
        label, D23), ``unchanged`` (downloaded content equal to a local
        version) or ``local`` (no download) — the strongest among the files.
    version : str or None
        Label of the version the standard path points to after this call.
    unverified : str or None
        ``newest``: text of the GUGiK index TRANSPORT error
        (network, 429, 5xx) with which an existing local campaign was used
        without checking whether a newer one exists (``skipped=True``, link
        untouched). ``None`` = record resolved normally.
    better_coverage : str or None
        Flight ID with better measured coverage than the standard path
        (only for ranged ``all`` requests).
    link_outside_range : Path or None
        With year bounds: the campaign file the standard path still points to
        when it is a newer local flight this request did not select (the link
        never moves back, ADR-030 (d)). ``None`` = the link points at a
        selected flight, or no bounds.
    full_link : Path or None
        The ``full_sheet/`` link path (ADR-033) when it exists after this
        call; ``None`` = no local flight declared full has ever been linked.
    full_link_outside_range : Path or None
        With year bounds: the campaign file the ``full_sheet/`` link still
        points to when this request did not select it (never moves back).
    no_full_flight : bool
        ``full_sheet=True`` and the index has no full flight within the
        year bounds, while the newest one is partial.
    newer : str or None
        Default mode, newest flight: label of a newer campaign in the index
        kept out of the store (the local version stays, D5).
    files : tuple[VersionedFile, ...]
        One result per selected file, with its path, status, label and hash.
    """

    sheet: str
    path: Path
    skipped: bool
    downloaded: tuple[Path, ...] = ()
    reused: tuple[Path, ...] = ()
    status: SheetStatus = "local"
    version: str | None = None
    unverified: str | None = None
    better_coverage: str | None = None
    link_outside_range: Path | None = None
    full_link: Path | None = None
    full_link_outside_range: Path | None = None
    no_full_flight: bool = False
    newer: str | None = None
    files: tuple[VersionedFile, ...] = ()


@dataclass(frozen=True)
class _Pick:
    """Decision for one record of a sheet (``DownloadManager._select``).

    ``local`` set = keep that local version (``local_ref`` its campaign);
    ``None`` = download the record. ``newer``: the kept version is older
    than the record (D5, default mode). ``previous``: a local version with
    the record's label when it is downloaded anyway (``force``).
    """

    record: SkorowidzRecord
    ref: CampaignRef
    ext: str
    name: str
    local: LocalVersion | None
    local_ref: CampaignRef | None
    newer: bool
    previous: LocalVersion | None = None


def is_point_list(provider: object, record: SkorowidzRecord) -> bool:
    """Whether the sheet of ``record`` is written from its list of points (ADR-079)."""
    ask = getattr(provider, "is_point_list", None)
    # `is True`, not truthiness: a Mock answers with a Mock
    return callable(ask) and ask(record) is True


def _from_points(version: LocalVersion) -> bool:
    """Whether a stored sheet was written from a list of points (ADR-079)."""
    extra = version.meta.get("extra")
    return isinstance(extra, dict) and extra.get("derived") == _FROM_POINTS


def _campaign_list(picks: list[_Pick]) -> str:
    """Format the flights of a sheet for the ``campaigns`` progress event.

    ``<label> lokalna, <label> do pobrania, ...`` of a sheet's flights (message of
    the ``campaigns`` progress event).
    """
    return message(
        "notices.list",
        items=[
            message("campaigns.campaign_local", label=pick.local.label)
            if pick.local is not None and pick.local_ref is not None
            else message("campaigns.campaign_to_download", dirname=pick.ref.dirname)
            for pick in picks
        ],
    )


@dataclass(frozen=True)
class SheetInspection:
    """Freshness of one sheet without downloading (``inspect_sheets``).

    ``picks`` follow the default-mode rule (the same as downloads);
    ``records`` are the resolved records (``upgrade`` reuses them);
    ``error`` = the index could not be checked (or no data / a year
    conflict); ``record_errors`` = invalid records (campaign, error).
    ``local`` = the current version of a sheet without campaigns. ``incomplete``
    (plain write) = the newest flight of a sheet that has no full one in range.
    """

    sheet: str
    std: Path
    picks: tuple[_Pick, ...] = ()
    records: tuple[SkorowidzRecord, ...] = ()
    available: tuple[int, ...] | None = None
    error: Exception | None = None
    record_errors: tuple[tuple[str, DownloadError], ...] = ()
    local: LocalVersion | None = None
    incomplete: SkorowidzRecord | None = None


class CampaignProvider(Protocol):
    """GUGiK provider campaign API (ADR-030; a PL-ONLY mechanism).

    ``BaseProvider`` does not declare it — the manager picks the campaign
    flow by ``supports_campaigns is True`` and casts the provider to this
    protocol. ``record_length`` (``HEAD``) is called only for a provider
    with ``announces_size is True`` (image sheets, K9), ``download_archive`` only for
    one whose ``is_point_list`` is true for a record (ADR-079).
    """

    def resolve_campaigns(
        self,
        sheet: str,
        *,
        all_campaigns: bool = False,
        min_year: int | None = None,
        max_year: int | None = None,
    ) -> list[SkorowidzRecord]:
        """Resolve the campaigns of a sheet.

        False selects the newest flight within year bounds; True selects all.
        """

    def download_record(self, record: SkorowidzRecord, output_path: Path) -> Path:
        """Download ``record`` to ``output_path``."""
        ...

    def download_archive(self, record: SkorowidzRecord, output_path: Path) -> Path:
        """Download the archive of ``record`` as the provider serves it."""
        ...

    def record_source(self, record: SkorowidzRecord) -> dict[str, Any]:
        """Return the source description of ``record``."""
        ...

    def record_length(self, record: SkorowidzRecord) -> int | None:
        """Return the size of the file of ``record`` in bytes, if known."""
        ...


# The outcomes of a failed sheet in a list; those of ``_STATES`` are no failed
# transfer, but progress says ``failed`` for them too.
_STATES: Final = ("resolution_mismatch", "broken_version")
_FAILED: Final = ("failed", "no_coverage", *_STATES)

# Type alias for progress callback
ProgressCallback = Callable[[DownloadProgress], None]


def _sheet_status(commits: list[VersionCommit]) -> SheetStatus:
    """Return the strongest commit status of a sheet; no commit = ``local``."""
    statuses = {c.status for c in commits}
    for status in ("new", "relabeled", "unchanged"):
        if status in statuses:
            return cast(SheetStatus, status)
    return "local"


def _label_of(path: Path | None) -> str | None:
    """Label of the version file ``path`` (from its version sidecar)."""
    if path is None:
        return None
    version = read_version(path.parent, path.name)
    return version.label if version is not None else None


def _version_coverage(version: LocalVersion | None) -> float | None:
    """``extra.coverage`` of a version sidecar (measured at commit, D13)."""
    extra = version.meta.get("extra") if version is not None else None
    value = extra.get("coverage") if isinstance(extra, dict) else None
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        return float(value) if 0 <= value <= 1 else None
    return None


def _is_transport_failure(error: DownloadError) -> bool:
    """Check whether ``error`` is a transport error per ``transport/http.py``.

    ``status_code`` carries the HTTP code of the last attempt
    (``http_failure``): 429 and 5xx = transport, other 4xx not. Without a
    code the cause decides (``get_with_retry`` raises ``... from`` a
    ``requests`` exception): a network/timeout error. No coverage
    (``NoCoverageError``) and response content errors (OGC report, bad
    template, XML) have neither a code nor a ``requests`` cause — they are
    not transport.
    """
    if error.status_code is not None:
        return error.status_code == 429 or error.status_code >= 500
    return isinstance(error.__cause__, requests.RequestException)


def no_coverage_text(total: int) -> str:
    """Return the failure text of a sheet list in which no sheet has data.

    The download (``download_data``) and the check
    (``DownloadManager.check_sheets``) of the same area say it the same way.
    """
    return message("campaigns.no_coverage_text", total=total)


def incomplete_text(sheet: str, record: SkorowidzRecord) -> str:
    """Say why a plain write leaves a sheet out: its newest flight is partial.

    The flight is named as the store names a campaign (``<date>_<id>``).
    """
    try:
        flight = CampaignRef.from_record(record).dirname
    except DownloadError:
        flight = record.url
    return message("output.skipped_incomplete", sheet=sheet, flight=flight)


class DownloadManager:
    """
    Manages downloading of NMT data sheets.

    Coordinates between the provider (data source), storage (file system),
    and sheet parser to download single sheets or entire hierarchies.

    The injected provider selects the product, its format, resolution (NMT 1m or 5m)
    and vertical CRS (EVRF2007 or KRON86 for PL). NMT 5m exists only in
    EVRF2007. An image of an area (``--cutout``) is not of this class.

    The manager owns no metadata cache: index records come from the
    provider and its own ``cache``. ``update="force"`` downloads the files
    again but does NOT refresh that cache (records may still be served from
    it until its TTL); for a full refresh build the provider with
    ``MetadataCache(path, refresh=True)`` or call
    ``download_data(update="force")``, which creates its provider itself.

    Examples
    --------
    >>> from kartograf.providers.pl import create_nmt_provider
    >>> manager = DownloadManager(
    ...     create_nmt_provider("EVRF2007", "1m"), root="./data"
    ... )
    >>> result = manager.download_sheet("N-34-130-D-d-2-4")
    >>> result.files["N-34-130-D-d-2-4"][0].status
    'new'
    """

    def __init__(
        self,
        provider: BaseProvider,
        *,
        root: str | Path | None = None,
        output_dir: str | Path | None = None,
        storage: FileStorage | None = None,
        workers: int = 1,
        sidecar_extra: dict[str, Any] | None = None,
        year: int | None = None,
        all_campaigns: bool = False,
        min_year: int | None = None,
        max_year: int | None = None,
        full_sheet: bool = False,
        on_notice: Callable[[Notice], None] | None = None,
    ):
        """
        Initialize download manager.

        Parameters
        ----------
        provider : BaseProvider
            Source of the downloaded data, its resolution and vertical CRS.
            PL NMT supports 1m (EVRF2007 or KRON86) or 5m (EVRF2007 only);
            NMPT supports 1m (EVRF2007 or KRON86); orthophotos select RGB,
            CIR or B/W in the provider. No provider is created implicitly.
        root : str or Path, optional
            The store root; the provider selects the segment. Default: the
            store root of the settings (``store_root()``, DEV-19.2).
        output_dir : str or Path, optional
            Write plain files, named as in the store, into this directory instead
            of the store (no sidecar, no version, no link; ``update="force"``
            replaces existing files, a conflict stops before the first byte). A PL
            sheet is the newest FULL flight within the year bounds; a sheet without
            a full flight is left out (``DownloadResult.incomplete``). Excludes
            ``root``, ``storage``, ``all_campaigns`` and ``update="upgrade"``.
        storage : FileStorage, optional
            Explicit storage manager (default: storage from the provider's
            descriptor, resolution, vertical CRS and optional variant).
        workers : int, optional
            Maximum number of parallel download threads (default: 1).
            When > 1, uses ThreadPoolExecutor for parallel downloads.
        sidecar_extra : dict, optional
            Extra fields merged into the `extra` of every sidecar (stage 1:
            `parent_request` in bbox/geometry mode).
        all_campaigns : bool, optional
            False (default) selects the newest flight per sheet within the year
            bounds; True selects every flight within them. Year bounds only
            restrict admissible years. Only PL GUGiK supports campaigns;
            LAZ with True does not deduplicate coverage.
        year : int, optional
            One acquisition year (equivalent to equal ``min_year``/``max_year``).
        min_year, max_year : int, optional
            Inclusive bounds on the campaign acquisition year.
        full_sheet : bool, optional
            ADR-033: with ``all_campaigns=False``, when the newest flight within
            the year bounds is not declared full, also download the newest
            flight declared full within them (at most one extra flight per
            sheet) and link it in ``full_sheet/``. No effect with True.

        Raises
        ------
        ValidationError
            Invalid year bounds or a provider without campaigns used with
            a year bound, ``all_campaigns=True`` or ``full_sheet=True``;
            incompatible resolution/CRS; ``workers`` not an ``int`` or a
            switch not a ``bool``.
        """
        require_workers(workers, "workers")
        require_bool(all_campaigns, "all_campaigns")
        require_bool(full_sheet, "full_sheet")
        if year is not None:
            if min_year is not None or max_year is not None:
                raise ValidationError(message("campaigns.year_excludes_bounds"))
            min_year = max_year = year
        validate_year_bounds(min_year, max_year)
        self._provider = provider
        # Do not infer a different dataset when the provider has no resolution
        # or height dimension (e.g. ortho or lightweight test providers).
        provider_resolution = getattr(provider, "resolution", None)
        resolution = (
            provider_resolution if isinstance(provider_resolution, str) else None
        )
        provider_vertical_crs = getattr(provider, "vertical_crs", None)
        vertical_crs = (
            provider_vertical_crs if isinstance(provider_vertical_crs, str) else None
        )
        self._record_vertical_crs = vertical_crs
        if output_dir is not None and storage is not None:
            raise ValidationError(
                message("output.output_dir_excludes_storage"),
                options=("output_dir", "storage"),
            )
        if output_dir is not None and all_campaigns:
            raise store_only("--all-campaigns")
        self._output_dir: Path | None = None
        if output_dir is not None:
            self._output_dir = resolve_target(output_dir=output_dir, root=root).path
        if storage is None:
            storage = storage_for_provider(
                self._output_dir or resolve_root(root),
                provider,
                resolution=resolution,
                vertical_crs=vertical_crs,
            )
        self._storage = storage
        self._vertical_crs = vertical_crs
        self._resolution = resolution
        self._default_ext = self._provider.default_extension
        self._workers = workers
        self._sidecar_extra = sidecar_extra
        self._on_notice = on_notice
        # `is True`, not truthiness: Mock/Mock(spec=...) yields a Mock -> plain flow.
        self._campaign_aware = (
            getattr(self._provider, "supports_campaigns", False) is True
        )
        # Archive variants (source files, ADR-041) are published on sheets of
        # several scales: their index sheet codes are never expanded to 1:10000.
        self._source_files = (
            getattr(getattr(self._provider, "variant", None), "source_file", False)
            is True
        )
        # PL-1992 sheet level of the provider (``BaseProvider.sheet_scale``;
        # a test double without one: the 7-part sheets)
        scale = getattr(self._provider, "sheet_scale", None)
        self._sheet_scale = (
            scale if scale in SheetParser.SCALE_HIERARCHY else _DEFAULT_SHEET_SCALE
        )
        # File name suffix of the provider's files (a view direction of the
        # oblique orthophotomap): the record URL ends with it too (B4).
        suffix = getattr(self._provider, "storage_suffix", None)
        self._url_suffix = suffix if isinstance(suffix, str) else ""
        # HEAD before each transfer, DOWNLOAD_SIZE above LARGE_FILE_BYTES (K9).
        self._announces_size = getattr(self._provider, "announces_size", False) is True
        # The cell size of a downloaded grid against ``resolution_m`` of its
        # record (ADR-060): the elevation grids only.
        self._checks_cell_size = (
            getattr(self._provider, "checks_cell_size", False) is True
        )
        # Notices of single files (DOWNLOAD_SIZE, ALL_NODATA) of the current call
        # (worker threads), drained into ``DownloadResult.notices`` by
        # ``_finish_result``.
        self._file_notices: list[Notice] = []
        self._file_notices_lock = threading.Lock()
        if not self._campaign_aware and (
            all_campaigns or min_year is not None or max_year is not None or full_sheet
        ):
            raise ValidationError(
                message("campaigns.provider_no_campaigns", name=self._provider.name)
            )
        self._all_campaigns = all_campaigns
        self._min_year = min_year
        self._max_year = max_year
        self._full_sheet = full_sheet
        self._has_range = min_year is not None or max_year is not None

    def _on(self, handle: Path) -> "DownloadManager":
        """Return a copy of this manager that writes where a plain write says.

        The copy shares the provider, the lock and the notices of this manager; its
        storage lies under ``handle``, the handle root of the plain write of one call.
        """
        view = copy.copy(self)
        view._storage = storage_for_provider(
            handle,
            self._provider,
            resolution=self._resolution,
            vertical_crs=self._vertical_crs,
        )
        view._output_dir = None
        return view

    @property
    def _store_root(self) -> Path:
        """Return the store root (a handle root inside a plain write)."""
        return self._storage.root

    @property
    def vertical_crs(self) -> str | None:
        """Actual provider vertical CRS, or None for data without heights."""
        return self._vertical_crs

    @property
    def resolution(self) -> str | None:
        """Actual provider resolution, or None when the product has no grid."""
        return self._resolution

    @property
    def all_campaigns(self) -> bool:
        """False selects the newest flight in the year range; True selects all."""
        return self._all_campaigns

    @property
    def full_sheet(self) -> bool:
        """Whether the newest declared-full flight is fetched too (ADR-033)."""
        return self._full_sheet

    @property
    def min_year(self) -> int | None:
        """Lower bound of the campaign year (``None`` = no bound)."""
        return self._min_year

    @property
    def max_year(self) -> int | None:
        """Upper bound of the campaign year (``None`` = no bound)."""
        return self._max_year

    @property
    def provider(self) -> BaseProvider:
        """Return the data provider."""
        return self._provider

    @property
    def storage(self) -> FileStorage:
        """Return the storage manager."""
        return self._storage

    @property
    def _campaign_provider(self) -> CampaignProvider:
        """Campaign-flow provider (``supports_campaigns is True``, GUGiK)."""
        return cast(CampaignProvider, self._provider)

    def check_year_range(
        self, sheets: list[str], workers: int | None = None, *, plain: bool = False
    ) -> YearRangeCheck:
        """Check every PL sheet against the year bounds before any download.

        The complete campaign list for each sheet is fetched exactly once,
        without year bounds, so callers can inspect ``available`` even when
        ``selected`` is empty. This public phase performs no file downloads;
        callers must abort if ``failed`` or ``conflicts`` is nonempty.
        ``workers`` overrides the manager's default worker count for the queries.

        ``plain`` (the selection of a write into ``output_dir``, ADR-054 decision 5;
        the year bounds are optional then): ``selected`` holds ONE flight per sheet,
        the newest one declared FULL within the bounds, because a plain file has no
        sidecar that says it is partial; a sheet with flights within the bounds and
        none of them full is in ``incomplete`` (its newest flight), not in
        ``selected`` and not a conflict.
        """
        if not self._campaign_aware or not (self._has_range or plain):
            raise ValidationError(message("campaigns.range_check_requirements"))

        def classify(
            sheet: str,
        ) -> tuple[
            str,
            tuple[SkorowidzRecord, ...],
            tuple[int, ...],
            SkorowidzRecord | None,
            Exception | None,
        ]:
            try:
                records = self._campaign_provider.resolve_campaigns(
                    sheet, all_campaigns=True
                )
            except DownloadError as e:
                return sheet, (), (), None, e
            years = tuple(
                sorted({y for r in records if (y := record_year(r)) is not None})
            )
            selected = tuple(
                sorted(
                    (
                        r
                        for r in records
                        if in_year_range(record_year(r), self._min_year, self._max_year)
                    ),
                    key=lambda r: (r.aktualnosc, r.dt_pzgik or "", r.url),
                    reverse=True,
                )
            )
            partial: SkorowidzRecord | None = None
            if plain:
                full = tuple(r for r in selected if r.full_sheet is True)
                partial = selected[0] if selected and not full else None
                selected = full[:1]
            elif not self._all_campaigns:
                selected = selected[:1]
            return sheet, selected, years, partial, None

        pool = self._workers if workers is None else workers
        with self._provider.asked_together(sheets):
            if len(sheets) > 1 and pool > 1:
                rows = run_parallel(carried(classify), sheets, workers=pool)
            else:
                rows = [classify(g) for g in sheets]

        selected: dict[str, tuple[SkorowidzRecord, ...]] = {}
        available: dict[str, tuple[int, ...]] = {}
        no_data: dict[str, NoCoverageError] = {}
        conflicts: dict[str, tuple[int, ...]] = {}
        failed: dict[str, DownloadError] = {}
        incomplete: dict[str, SkorowidzRecord] = {}
        for sheet, records, years, partial, error in rows:
            if isinstance(error, NoCoverageError):
                no_data[sheet] = error
            elif isinstance(error, DownloadError):
                failed[sheet] = error
            elif not years:
                no_data[sheet] = NoCoverageError(
                    message("providers.no_campaign", sheet=sheet), sheet=sheet
                )
            elif partial is not None:
                incomplete[sheet] = partial
                available[sheet] = years
            elif not records:
                conflicts[sheet] = years
            else:
                selected[sheet] = records
                available[sheet] = years
        return YearRangeCheck(
            selected, available, no_data, conflicts, failed, incomplete
        )

    def _checked_range(
        self,
        sheets: list[str],
        workers: int | None = None,
        update: UpdateMode | None = None,
        *,
        plain: bool = False,
    ) -> YearRangeCheck:
        """Abort the whole task on an index failure or a year conflict.

        D14: in the default mode an index TRANSPORT failure is not fatal when
        EVERY sheet of the task (except those without data) has a local
        version from the year range — the failed sheets stay in
        ``check.failed`` and are served from local versions with a warning. A
        plain write has no local version: the failure is always fatal.
        """
        check = self.check_year_range(sheets, workers, plain=plain)
        if check.failed and not (
            not plain
            and update is None
            and all(_is_transport_failure(e) for e in check.failed.values())
            and all(
                self._local_in_range(g) is not None
                for g in sheets
                if g not in check.no_data
            )
        ):
            names = ", ".join(check.failed)
            raise DownloadError(
                message(
                    "campaigns.year_check_failed",
                    failed_count=len(check.failed),
                    sheets_count=len(sheets),
                    names=names,
                )
            )
        if check.conflicts:
            raise year_range_error(
                check.conflicts, self._min_year, self._max_year, total=len(sheets)
            )
        return check

    def _in_range(self, version: LocalVersion) -> bool:
        """Check whether a campaign version's acquisition year is in the bounds."""
        ref = CampaignRef.from_sidecar(version.meta)
        if ref is None:
            return False
        return not self._has_range or in_year_range(
            ref.year, self._min_year, self._max_year
        )

    def _current_local(
        self, versions: tuple[list[LocalVersion], list[BrokenVersion]]
    ) -> LocalVersion | None:
        """Return the current version in range, which the default mode keeps (D5).

        The link at the standard path is not asked: it is set to this version.

        Raises
        ------
        BrokenVersionError
            The current one is broken.
        """
        valid, broken = versions

        def in_range(version: BrokenVersion) -> bool:
            year = int(version.date[:4]) if version.date else None
            return not self._has_range or in_year_range(
                year, self._min_year, self._max_year
            )

        return pick_current(filter(self._in_range, valid), filter(in_range, broken))

    def _local_in_range(self, sheet: str) -> LocalVersion | None:
        std = self._storage.get_path(sheet, self._default_ext)
        root = self._storage.get_versions_root(sheet)
        return self._current_local(scan_versions(root, std.name))

    def _local_unverified(self, sheet: str, error: DownloadError) -> SheetFetch:
        """D14: a sheet whose index check failed, served from a local version."""
        version = self._local_in_range(sheet)
        if version is None:  # pragma: no cover — guarded by _checked_range
            raise error
        std = self._storage.get_path(sheet, self._default_ext)
        linked = self._link(std, version.path, version_key(version), refresh=False)
        logger.debug(
            f"{sheet}: GUGiK sheet index not available ({error}) - used local "
            f"version {version.label} from the year range without checking for "
            f"a newer one"
        )
        full = self._storage.get_full_sheet_path(sheet, self._default_ext)
        outside = os.path.abspath(linked) != os.path.abspath(version.path)
        return SheetFetch(
            sheet,
            std,
            skipped=True,
            reused=(version.path,),
            status="local",
            version=_label_of(linked),
            link_outside_range=linked if self._has_range and outside else None,
            unverified=str(error),
            files=(local_file(std, version, unverified=f"check_failed: {error}"),),
            full_link=full if linked_version(full) is not None else None,
        )

    # =========================================================================
    # Download by sheet code → ASC
    # =========================================================================

    @writes
    def download_sheet(
        self,
        sheet: str,
        *,
        update: UpdateMode | None = None,
        plan: UpdatePlan | None = None,
        on_progress: ProgressCallback | None = None,
        on_download: Callable[[], None] | None = None,
    ) -> DownloadResult:
        """Download one PL sheet (expand coarser PL-1992 codes of grid variants).

        A direct leaf failure raises ``DownloadError``. A hierarchy collects
        per-sheet failures in the result. With ``plan``, only matching positions
        are executed and changed source signals are reported in ``stale``.
        ``on_download`` runs before the first actual leaf download;
        ``on_progress`` gets the list events and, for a sheet with several
        selected flights, ``campaigns``/``campaign`` (``DownloadProgress``).
        """
        validate_update(update, check="check_sheets")
        if plan is not None and update != "upgrade":
            raise ValidationError(message("hydrology.plan_requires_upgrade"))
        parser = SheetParser(sheet)
        if self.is_hierarchy(sheet):
            return self.download_hierarchy(
                sheet,
                self._sheet_scale,
                update=update,
                plan=plan,
                on_progress=on_progress,
            )
        self._drain_file_notices()  # a notice of an earlier failed call
        if plan is not None:
            return self.download_sheets(
                [parser.sheet], update=update, plan=plan, on_progress=on_progress
            )

        plain = self._campaign_aware and self._is_plain()
        check = (
            self._checked_range([parser.sheet], update=update, plain=plain)
            if (self._has_range or plain)
            else None
        )
        if check is not None and parser.sheet in check.no_data:
            raise check.no_data[parser.sheet]
        if check is not None and parser.sheet in check.incomplete:
            raise NoCoverageError(
                incomplete_text(parser.sheet, check.incomplete[parser.sheet]),
                sheet=parser.sheet,
                hint=message("output.skipped_incomplete_hint"),
                reason="skipped_incomplete",
            )
        if plain or not self._campaign_aware:
            self._preflight_plain([parser.sheet], check)
        if check is not None and parser.sheet in check.failed:
            fetch = self._local_unverified(parser.sheet, check.failed[parser.sheet])
        else:
            fetch = self._fetch_sheet(
                parser.sheet,
                update,
                on_download,
                records=check.selected[parser.sheet] if check is not None else None,
                available=check.available[parser.sheet] if check is not None else None,
                on_progress=on_progress,
            )
        result = DownloadResult()
        self._record(
            result, parser.sheet, fetch, "skipped" if fetch.skipped else "completed"
        )
        return self._finish_result(result, single=True)

    def is_hierarchy(self, sheet: str) -> bool:
        """Check whether ``download_sheet`` expands ``sheet`` to the provider's level.

        A PL-1992 code coarser than it (grids and images; an archive variant
        keeps its index codes) - the result is a list of sheets.
        """
        return not self._source_files and _coarser(
            SheetParser(sheet), self._sheet_scale
        )

    @writes
    def download_hierarchy(
        self,
        sheet: str,
        target_scale: str,
        *,
        update: UpdateMode | None = None,
        plan: UpdatePlan | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> DownloadResult:
        """Download every descendant to ``target_scale``; collect leaf failures."""
        validate_update(update, check="check_sheets")
        descendants = SheetParser(sheet).get_all_descendants(target_scale)
        sheets = [descendant.sheet for descendant in descendants]
        logger.info(
            "Starting hierarchy download: %s -> %s (%d sheets, workers=%d)",
            sheet,
            target_scale,
            len(sheets),
            self._workers,
        )
        return self.download_sheets(
            sheets, update=update, plan=plan, on_progress=on_progress
        )

    @staticmethod
    def expand_sheets(sheets: list[str], scale: str = "1:10000") -> list[str]:
        """
        Leaf sheets actually requested from the provider for a list of sheets.

        PL-1992 sheets coarser than ``scale`` (the provider's sheet level:
        ``1:10000`` = 7-part codes, ``1:5000`` = 8-part codes of the true
        orthophoto) expand to their descendants of that level (like
        :meth:`download_sheet`); sheets of that level or finer and PL-2000
        sheets stay as they are. Identifiers are normalized, duplicates
        dropped, first-seen order kept.

        Raises
        ------
        ParseError
            If any sheet is invalid
        """
        leaves: list[str] = []
        seen: set[str] = set()
        for sheet in sheets:
            parser = SheetParser(sheet)
            if _coarser(parser, scale):
                expanded = [d.sheet for d in parser.get_all_descendants(scale)]
            else:
                expanded = [parser.sheet]
            for leaf in expanded:
                if leaf not in seen:
                    seen.add(leaf)
                    leaves.append(leaf)
        return leaves

    def _leaves(self, sheets: list[str]) -> list[str]:
        """Return the sheets requested from the provider.

        ``expand_sheets`` to the provider's sheet level for grids and images; an
        archive variant keeps the index codes of any scale (normalized,
        duplicates dropped, first-seen order kept).
        """
        if not self._source_files:
            return self.expand_sheets(sheets, self._sheet_scale)
        return list(dict.fromkeys(SheetParser(sheet).sheet for sheet in sheets))

    @writes
    def download_sheets(
        self,
        sheets: list[str],
        *,
        update: UpdateMode | None = None,
        plan: UpdatePlan | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> DownloadResult:
        """Download normalized leaf sheets; with ``plan`` execute only planned files.

        Individual download errors are collected; a year-range preflight
        error aborts the whole unplanned request before the first download.
        """
        validate_update(update, check="check_sheets")
        if plan is not None and update != "upgrade":
            raise ValidationError(message("hydrology.plan_requires_upgrade"))
        if plan is not None:
            require_store(plan, store_id(self._storage.root))
        leaves = self._leaves(sheets)
        self._drain_file_notices()  # a notice of an earlier failed call
        if plan is not None:
            return self._download_planned(leaves, plan, on_progress)
        logger.info(
            "Starting sheet list download: %d sheets, workers=%d",
            len(leaves),
            self._workers,
        )
        return self._download_many(leaves, update, on_progress, self._workers)

    @writes
    def inspect_sheets(self, sheets: list[str]) -> list[SheetInspection]:
        """Freshness of the leaf sheets WITHOUT downloading (spec 4.1, 4.4).

        Campaign providers: the records of the request (strategy, year
        bounds via ``check_year_range``, ``full_sheet``) compared with the
        local versions by the same rule as the default download mode
        (``_select``). An index error, no data or a year conflict is the
        sheet's ``error``. Providers without campaigns have no cheap signal:
        only their local versions are listed.
        """
        leaves = self._leaves(sheets)
        if not self._campaign_aware:
            result = []
            for sheet in leaves:
                std = self._storage.get_path(sheet, self._default_ext)
                root = self._storage.get_versions_root(sheet)
                try:
                    local = current_version(root, std.name)
                    result.append(SheetInspection(sheet, std, local=local))
                except BrokenVersionError as e:
                    result.append(SheetInspection(sheet, std, error=e))
            return result
        plain = self._is_plain()
        check = (
            self.check_year_range(leaves, plain=plain)
            if (self._has_range or plain)
            else None
        )

        def inspect(sheet: str) -> SheetInspection:
            std = self._storage.get_path(sheet, self._default_ext)
            available = None
            try:
                if check is not None:
                    if sheet in check.failed:
                        raise check.failed[sheet]
                    if sheet in check.no_data:
                        raise check.no_data[sheet]
                    if sheet in check.conflicts:
                        raise year_range_error(
                            {sheet: check.conflicts[sheet]},
                            self._min_year,
                            self._max_year,
                            total=1,
                        )
                    available = check.available[sheet]
                    if sheet in check.incomplete:
                        return SheetInspection(
                            sheet,
                            std,
                            available=available,
                            incomplete=check.incomplete[sheet],
                        )
                    chosen, _ = self._resolve_chosen(sheet, check.selected[sheet])
                else:
                    chosen, _ = self._resolve_chosen(sheet)
                picks, errors = self._select(sheet, chosen, None)
            except DownloadError as e:
                return SheetInspection(sheet, std, error=e)
            return SheetInspection(
                sheet,
                std,
                picks=tuple(picks),
                records=tuple(chosen),
                available=available,
                record_errors=tuple(errors),
            )

        with self._provider.asked_together(leaves):
            if len(leaves) > 1 and self._workers > 1:
                return run_parallel(carried(inspect), leaves, workers=self._workers)
            return [inspect(sheet) for sheet in leaves]

    @plans
    def check_sheets(
        self,
        sheets: list[str],
        *,
        on_no_coverage: Callable[[Mapping[str, NoCoverageError], int], None]
        | None = None,
        on_incomplete: Callable[[Mapping[str, SkorowidzRecord], int], None]
        | None = None,
    ) -> UpdatePlan:
        """Return the PL-sheet update plan without downloading any files.

        One position per file the same request would download
        (``inspect_sheets``); the states of the data are those of the download:

        - a sheet the index has no data for (``NoCoverageError``: the sea, an
          area abroad, a resolution the region lacks) is no position - there is
          no file to plan - and not a failed check. ``on_no_coverage(no_data,
          total)`` receives them (sheet -> error) and the number of sheets of
          the request, as ``download_sheets`` reports
          ``DownloadResult.no_coverage``; when no sheet has data at all the
          check raises ``NoCoverageError`` (the one of the sheet, for a list
          ``no_coverage_text``), as the download fails;
        - sheets with data only in other years raise ONE ``YearRangeError``
          for all of them, nothing is planned (as ``download_sheets``);
        - an index error (network, 5xx) is a ``check_failed`` position;
        - a plain write (``output_dir``) lists only the sheets that have a FULL flight
          within the year bounds; ``on_incomplete(incomplete, total)`` receives the
          others (sheet -> newest flight), and when every sheet with data is one of them
          the check raises ``NoCoverageError`` (reason ``skipped_incomplete``), as the
          download fails.

        Raises
        ------
        NoCoverageError
            No sheet of the request has data.
        YearRangeError
            A sheet has data only outside the year bounds.
        """
        from kartograf.download.plan_sizes import with_sizes
        from kartograf.download.updates import _items

        if not self._is_plain():
            lenient_store(self._storage.root)
        inspections = self.inspect_sheets(sheets)
        conflicts: dict[str, tuple[int, ...]] = {}
        no_data: dict[str, NoCoverageError] = {}
        for inspection in inspections:
            error = inspection.error
            if isinstance(error, YearRangeError):
                conflicts.update(error.sheets)
            elif isinstance(error, NoCoverageError):
                no_data[inspection.sheet] = error
        if conflicts:
            raise year_range_error(
                conflicts, self._min_year, self._max_year, total=len(inspections)
            )
        if no_data and on_no_coverage is not None:
            on_no_coverage(no_data, len(inspections))
        if no_data and len(no_data) == len(inspections):
            if len(inspections) == 1:
                raise next(iter(no_data.values()))
            raise NoCoverageError(
                no_coverage_text(len(inspections)),
                hints=tuple(
                    dict.fromkeys(hint for e in no_data.values() for hint in e.hints)
                ),
            )
        incomplete = {
            i.sheet: i.incomplete for i in inspections if i.incomplete is not None
        }
        if incomplete and on_incomplete is not None:
            on_incomplete(incomplete, len(inspections))
        if incomplete and len(incomplete) + len(no_data) == len(inspections):
            raise NoCoverageError(
                message("output.skipped_incomplete_all", count=len(incomplete)),
                hint=message("output.skipped_incomplete_hint"),
                reason="skipped_incomplete",
            )
        items = [
            item
            for inspection in inspections
            if inspection.sheet not in no_data and inspection.incomplete is None
            for item in _items(self, inspection)
        ]
        return new_plan(self._storage.root, with_sizes(items))

    def _download_planned(
        self,
        leaves: list[str],
        plan: UpdatePlan,
        on_progress: ProgressCallback | None,
    ) -> DownloadResult:
        """Recheck and execute exactly the selected positions of this request.

        The positions of its sheets in this manager's segment and files (the
        managers of the view directions of one oblique sheet share the segment;
        their files differ by the name suffix).
        """
        from kartograf.download.updates import _items, _where

        requested = set(leaves)

        def owns(item: PlanItem) -> bool:
            segment, hierarchy = _where(self, item.unit)
            std = self._storage.get_path(item.unit, self._default_ext)
            return (item.segment, item.hierarchy) == (segment, hierarchy) and (
                Path(item.name).stem == std.stem
            )

        planned = [
            item
            for item in plan.items_for("pl_sheet")
            if item.status in TODO_STATUSES and item.unit in requested and owns(item)
        ]
        result = DownloadResult()
        if not planned:
            return result
        sheets = list(dict.fromkeys(item.unit for item in planned))
        checked: set[str] = set()
        fresh: list[PlanItem] = []
        picks: dict[tuple[str, str, str], _Pick] = {}
        available: dict[str, tuple[int, ...] | None] = {}
        for inspection in self.inspect_sheets(sheets):
            sheet = inspection.sheet
            if inspection.error is not None:
                no_data = isinstance(inspection.error, NoCoverageError)
                result.failed.append(sheet)
                result.errors[sheet] = str(inspection.error)
                if isinstance(inspection.error, NoCoverageError):
                    result.no_coverage.append(sheet)
                    if inspection.error.hints:
                        result.no_coverage_hints[sheet] = inspection.error.hints
                elif isinstance(inspection.error, BrokenVersionError):
                    result.broken_version.append(sheet)
                self._emit(
                    on_progress,
                    result.total,
                    len(sheets),
                    sheet,
                    "no_coverage" if no_data else "failed",
                    str(inspection.error),
                )
                continue
            if not inspection.picks:
                # Sources without a comparable signal have only one file.
                current = _items(self, inspection)
                scope = replace(
                    plan, items=tuple(i for i in planned if i.unit == sheet)
                )
                todo, stale = select_planned(scope, current, "pl_sheet")
                result.stale += tuple(stale)
                if todo:
                    _, fetch, status, message, hints = self._download_single_sheet_task(
                        sheet, "upgrade"
                    )
                    self._record(result, sheet, fetch, status, hints, message)
                    self._emit(
                        on_progress, result.total, len(sheets), sheet, status, message
                    )
                continue
            checked.add(sheet)
            fresh.extend(_items(self, inspection))
            available[sheet] = inspection.available
            for pick in inspection.picks:
                picks[(sheet, pick.name, pick.ref.dirname)] = pick
        scope = replace(plan, items=tuple(i for i in planned if i.unit in checked))
        todo, stale = select_planned(scope, fresh, "pl_sheet")
        result.stale += tuple(stale)
        records: dict[str, list[SkorowidzRecord]] = {}
        chosen_picks = {(i.unit, i.name, i.available_label or "") for i in todo}
        planned_sheets = {item.unit for item in todo}
        for key, pick in picks.items():
            # The flights of a range already local go with it: the sidecar lists them
            # and the links are judged by them.
            kept = self._all_campaigns and self._has_range and pick.local is not None
            if key in chosen_picks or (kept and key[0] in planned_sheets):
                records.setdefault(key[0], []).append(pick.record)
        for sheet, chosen in records.items():
            try:
                fetch = self._fetch_campaigns(
                    sheet,
                    "upgrade",
                    records=tuple(chosen),
                    available=available[sheet],
                    exact=True,
                    on_progress=on_progress,
                )
            except DownloadError as error:
                result.failed.append(sheet)
                result.errors[sheet] = failure_text(error)
                if isinstance(error, ResolutionMismatchError):
                    result.resolution_mismatch.append(sheet)
                if isinstance(error, BrokenVersionError):
                    result.broken_version.append(sheet)
                self._emit(
                    on_progress,
                    result.total,
                    len(sheets),
                    sheet,
                    "failed",
                    reason(error),
                )
                continue
            status = "skipped" if fetch.skipped else "completed"
            self._record(result, sheet, fetch, status)
            self._emit(on_progress, result.total, len(sheets), sheet, status)
        return self._finish_result(result)

    def _fetch_sheet(
        self,
        sheet: str,
        update: UpdateMode | None,
        on_download: Callable[[], None] | None = None,
        records: tuple[SkorowidzRecord, ...] | None = None,
        available: tuple[int, ...] | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> SheetFetch:
        """
        Download one sheet — the single "download a sheet" implementation (D10).

        A provider with campaigns (``supports_campaigns is True``) takes the
        campaign flow (``_fetch_campaigns``, which reports ``campaigns``/
        ``campaign`` progress to ``on_progress``), any other — today's flow
        (``_fetch_sheet_plain``). ``on_download`` is called right before the
        first download (sequential mode reports ``"downloading"``).
        """
        if self._campaign_aware and self._is_plain():
            assert records is not None  # the plain check of the year range selected it
            return self._fetch_plain(sheet, records, on_download, available)
        if self._campaign_aware:
            return self._fetch_campaigns(
                sheet,
                update,
                on_download,
                records=records,
                available=available,
                on_progress=on_progress,
            )
        return self._fetch_sheet_plain(sheet, update, on_download)

    def _is_plain(self) -> bool:
        """Say whether this manager works on the handle root of a plain write."""
        return plain_of(self._storage.root) is not None

    def _preflight_plain(self, sheets: list[str], check: YearRangeCheck | None) -> None:
        """Refuse a plain write whose files conflict, before its first transfer.

        The name of a file is known before the transfer: ``<sheet>`` and the extension
        of the flight the survey selected (a provider without campaigns: its own).
        """
        names: list[str] = []
        for sheet in sheets:
            if check is None:
                names.append(self._storage.get_path(sheet, self._default_ext).name)
                continue
            for record in check.selected.get(sheet, ()):
                try:
                    ref = CampaignRef.from_record(record)
                    ext = self._extension(record, ref)
                except DownloadError:
                    continue  # the sheet fails by itself, with that error
                names.append(self._storage.get_path(sheet, ext).name)
        preflight(self._storage.root, names)

    def _fetch_plain(
        self,
        sheet: str,
        records: tuple[SkorowidzRecord, ...],
        on_download: Callable[[], None] | None,
        available: tuple[int, ...] | None = None,
    ) -> SheetFetch:
        """Write the one flight the plain survey selected as the file of the sheet.

        The record is checked before the network like the store does (``verify_record_
        url``, the datum, the extension), the file goes through the staging directory
        (``verify_file_format``, ``verify_sheet_extent``, ``verify_cell_size``) and is
        moved into place with its name in the store; there is no sidecar, no version
        and no link.
        """
        (record,) = records
        ref = CampaignRef.from_record(record)
        verify_record_url(record.url, sheet, self._url_suffix)
        verify_record_vertical_crs(record, self._record_vertical_crs, sheet)
        ext = self._extension(record, ref)
        std = self._storage.get_path(sheet, ext)
        slot = FileSlot(
            root=self._storage.root,
            std=std,
            versions_base=self._storage.get_versions_base(sheet),
            versions_root=self._storage.get_versions_root(sheet),
            ext=ext,
        )
        if self._announces_size:
            self._announce_size(sheet, record)
        if on_download is not None:
            on_download()
        logger.info(f"Downloading {sheet} {ref.dirname}...")
        staged = new_staging(slot)
        try:
            built = self._fetch_record(sheet, record, ref, staged)
            verify_file_format(staged, ext)
            verify_sheet_extent(staged, sheet, ext)
            if self._checks_cell_size:
                verify_cell_size(
                    staged,
                    ext,
                    record,
                    sheet=sheet,
                    campaign=ref.dirname,
                    years=available,
                )
            self._announce_built(sheet, ref, built)
            self._without_heights(sheet, staged, ext)
            digest = read_content(staged, ext=ext, coverage=False)
            # the lines of the sidecar the flight would have in the store (ADR-064)
            lines = built_lines(
                lambda: self._write_campaign_sidecar(
                    staged,
                    sheet,
                    record,
                    ref,
                    available=available,
                    built=built,
                    digest=digest,
                    version=VersionRef(ref.dirname, "campaign"),
                )
            )
        except BaseException:
            discard_staging(staged, slot)
            raise
        file = store_plain_file(slot, staged, lines=lines, digest=digest)
        return SheetFetch(
            sheet,
            file.path,
            skipped=False,
            downloaded=(file.path,),
            status=cast(SheetStatus, file.status),
            files=(file,),
        )

    def _fetch_sheet_plain(
        self,
        sheet: str,
        update: UpdateMode | None,
        on_download: Callable[[], None] | None = None,
    ) -> SheetFetch:
        """
        Flow without campaigns (stubs, foreign providers) on the version store.

        Without ``force`` the newest local version is used without a
        download (no cheap freshness signal: ``upgrade`` keeps it too);
        otherwise the provider downloads into a private staging
        directory and the file becomes a version labelled with the UTC
        download date (``downloaded``, plan 1/3 decision 7). The standard path
        is a hardlink of the newest version. Provider exceptions propagate
        unchanged.
        """
        std = self._storage.get_path(sheet, self._default_ext)
        slot = FileSlot(
            root=self._storage.root,
            std=std,
            versions_base=self._storage.get_versions_base(sheet),
            versions_root=self._storage.get_versions_root(sheet),
            ext=self._default_ext,
        )

        def fetch(staged: Path) -> None:
            if on_download is not None:
                on_download()
            logger.info(f"Downloading {sheet}...")
            path = Path(self._provider.download(sheet, staged))
            if path != staged:
                os.replace(path, staged)

        result = fetch_version(
            slot,
            update,
            signal="none",
            fetch=fetch,
            version=VersionRef.downloaded(),
            write_sidecar=lambda data, ref, dg, _http: self._write_sidecar(
                data, {"sheet": sheet}, digest=dg, version=ref
            ),
        )
        if result.status == "local":
            logger.info(f"{sheet}: local version {result.label}")
        return SheetFetch(
            sheet,
            std,
            skipped=result.status == "local",
            # "reused" is only for derived files (HSG), never a sheet
            status=cast(SheetStatus, result.status),
            version=result.label,
            files=(result,),
        )

    @staticmethod
    def _link(
        link: Path, target: Path, key: tuple[str, str, str], *, refresh: bool
    ) -> Path:
        """``ensure_link`` raising ``DownloadError`` (R5: a sheet failure)."""
        try:
            return ensure_link(link, target, key, refresh=refresh).target
        except OSError as e:
            raise DownloadError(
                message("campaigns.link_error", link=link, error=reason(e))
            ) from e

    def _download_version(
        self,
        sheet: str,
        record: SkorowidzRecord,
        ref: CampaignRef,
        ext: str,
        available: tuple[int, ...] | None,
    ) -> tuple[VersionCommit, CampaignRef]:
        """Download one campaign file and commit it as a version (spec 3.1).

        An image provider (``announces_size``) is asked for the file size
        first (``HEAD``): a file over ``LARGE_FILE_BYTES`` is announced by
        ``DOWNLOAD_SIZE`` before its transfer (K9). ``download_record`` writes
        into a private staging directory, then ``verify_file_format``,
        ``verify_sheet_extent`` (B4) and, for an elevation grid, ``verify_cell_size``
        (ADR-060); one read gives sha256 and — for a flight
        not declared full — ``extra.coverage`` (D13, D20); the mandatory
        version sidecar is written exclusively. Any failure leaves no version
        and no staged file. Returns the commit and the flight as stored: an
        elevation grid without a single height is not a full sheet, whatever its
        record declares (``_without_heights``).
        """
        if self._announces_size:
            self._announce_size(sheet, record)
        root = self._storage.get_versions_root(sheet)
        name = self._storage.get_path(sheet, ext).name
        lenient_store(self._storage.root)
        staged = new_incoming_dir(self._storage.get_versions_base(sheet)) / name
        try:
            built = self._fetch_record(sheet, record, ref, staged)
            verify_file_format(staged, ext)
            verify_sheet_extent(staged, sheet, ext)
            if self._checks_cell_size:
                verify_cell_size(
                    staged,
                    ext,
                    record,
                    sheet=sheet,
                    campaign=ref.dirname,
                    years=available,
                )
            prepare_store(self._storage.root)
            self._announce_built(sheet, ref, built)
            if self._without_heights(sheet, staged, ext):
                # The index declares border sheets full whose part in Poland has no
                # cell with a height (ADR-033 erratum 2); ``extra.source`` keeps
                # the declaration.
                ref = replace(ref, full_sheet=False)
            # coverage only for rasters: archives are source files (ADR-041)
            measure = ref.full_sheet is not True and ext in RASTER_EXTENSIONS
            digest = read_content(staged, ext=ext, coverage=measure)
            commit = commit_version(
                staged,
                root,
                name,
                VersionRef(ref.dirname, "campaign"),
                digest,
                lambda data, version, dg: self._write_campaign_sidecar(
                    data,
                    sheet,
                    record,
                    ref,
                    available=available,
                    built=built,
                    digest=dg,
                    version=version,
                ),
            )
            return commit, ref
        finally:
            shutil.rmtree(staged.parent, ignore_errors=True)

    def _extension(self, record: SkorowidzRecord, ref: CampaignRef) -> str:
        """Extension of the file of ``record`` (``campaign_extension``)."""
        if is_point_list(self._provider, record):
            return self._default_ext
        return campaign_extension(ref, self._default_ext)

    def _fetch_record(
        self, sheet: str, record: SkorowidzRecord, ref: CampaignRef, staged: Path
    ) -> dict[str, Any] | None:
        """Put the file of ``record`` at ``staged``.

        A list of points (ADR-079) is written as a grid: from the archive the store
        holds as a version of this flight, else from the one downloaded for it, which
        is not kept. Returns the ``extra`` fields of such a sheet, else ``None``.
        """
        if not is_point_list(self._provider, record):
            self._campaign_provider.download_record(record, staged)
            return None
        stored = self._stored_archive(sheet, ref)
        if stored is not None:
            write_asc_from_xyz(stored.path, staged)
            file = stored.path.relative_to(self._storage.root).as_posix()
            sha256 = stored.sha256
        else:
            archive = staged.with_name(record.url.rsplit("/", 1)[-1])
            try:
                self._campaign_provider.download_archive(record, archive)
                write_asc_from_xyz(archive, staged)
                sha256 = read_content(archive, ext=".zip", coverage=False).sha256
            finally:
                archive.unlink(missing_ok=True)
            file = archive.name
        source = {"name": "xyz", "file": file, "sha256": sha256, "label": ref.dirname}
        return {
            "derived": _FROM_POINTS,
            "computation_version": CONVERSION_VERSION,
            "source_files": [source],
        }

    def _stored_archive(self, sheet: str, ref: CampaignRef) -> LocalVersion | None:
        """Return the version of the flight's archive of points in this store.

        ``None`` for a plain write, and when the file is not the one its sidecar names.
        """
        if self._is_plain():
            return None
        archives = FileStorage(
            self._storage.root,
            resolution=self._resolution,
            vertical_crs=self._vertical_crs,
            format="XYZ",
        )
        versions = list_versions(
            archives.get_versions_root(sheet), archives.get_path(sheet, ".zip").name
        )
        found = newest_version(v for v in versions if v.label == ref.dirname)
        if found is None:
            return None
        content = read_content(found.path, ext=".zip", coverage=False)
        return found if content.sha256 == found.sha256 else None

    def _announce_built(
        self, sheet: str, ref: CampaignRef, built: dict[str, Any] | None
    ) -> None:
        """Say that a sheet was written from a list of points (``_fetch_record``)."""
        if built is None:
            return
        self._keep_notice(
            Notice(
                "info",
                SHEET_FROM_POINTS,
                message("campaigns.sheet_from_xyz", sheet=sheet, date=ref.date),
            )
        )

    def _without_heights(self, sheet: str, staged: Path, ext: str) -> bool:
        """Whether a downloaded elevation grid is nodata only; a notice says so."""
        if (
            not self._checks_cell_size
            or ext not in RASTER_EXTENSIONS
            or not has_no_value(staged, ext)
        ):
            return False
        self._keep_notice(
            Notice(
                "warning",
                ALL_NODATA,
                message("campaigns.sheet_without_heights", sheet=sheet),
            )
        )
        return True

    def _keep_notice(self, notice: Notice) -> None:
        """Forward a notice of a file at once and keep it for the result of the call."""
        with self._file_notices_lock:
            self._file_notices.append(notice)
        NoticeSink(self._on_notice).add(notice)

    def _announce_size(self, sheet: str, record: SkorowidzRecord) -> None:
        """Record a ``DOWNLOAD_SIZE`` notice for a file over ``LARGE_FILE_BYTES``.

        (the text of the collections), forwarded to ``on_notice`` at once and
        kept for the ``DownloadResult`` of the call.
        """
        length = self._campaign_provider.record_length(record)
        if length is None or length <= LARGE_FILE_BYTES:
            return
        key = getattr(self._provider, "descriptor_key", None)
        what = (
            get_source(key).product
            if isinstance(key, str)
            else message("cli.source_file")
        )
        notice = Notice(
            "warning",
            DOWNLOAD_SIZE,
            message(
                "campaigns.large_file_notice",
                what=what,
                sheet=sheet,
                url=record.url,
                size_text=size_text(length),
            ),
        )
        self._keep_notice(notice)

    def _drain_file_notices(self) -> tuple[Notice, ...]:
        """Return the notices of single files emitted since the last drain."""
        with self._file_notices_lock:
            notices = tuple(self._file_notices)
            self._file_notices.clear()
        return notices

    def _resolve_chosen(
        self, sheet: str, records: tuple[SkorowidzRecord, ...] | None = None
    ) -> tuple[list[SkorowidzRecord], bool]:
        """Resolve the records of the request (strategy, year bounds, ``full_sheet``).

        ``records`` = already selected by the year-range check; otherwise
        ``resolve_campaigns`` (an index error propagates). ``full_sheet`` with
        ``newest``: a partial newest record gets the newest declared-full
        record of the range appended; ``True`` in the result = none exists.
        """
        if records is None:
            chosen = list(
                self._campaign_provider.resolve_campaigns(
                    sheet, all_campaigns=self._all_campaigns, min_year=self._min_year
                )
            )
        else:
            chosen = list(records)
        if (
            self._full_sheet
            and not self._all_campaigns
            and chosen[0].full_sheet is not True
        ):
            pool = self._campaign_provider.resolve_campaigns(
                sheet,
                all_campaigns=True,
                min_year=self._min_year,
                max_year=self._max_year,
            )
            extra_full = next((r for r in pool if r.full_sheet is True), None)
            if extra_full is None:
                return chosen, True
            chosen.append(extra_full)
        return chosen, False

    def _select(
        self,
        sheet: str,
        chosen: list[SkorowidzRecord],
        update: UpdateMode | None,
    ) -> tuple[list[_Pick], list[tuple[str, DownloadError]]]:
        """Apply the single rule "local or download" per record (spec 4.2, D5).

        Each record is checked BEFORE the network (``verify_record_url``, B4;
        ``verify_record_vertical_crs``; extension from ``format``) — a bad
        record is an error of that campaign. Without ``force`` a local
        version with the record's label is kept. Default mode, newest flight
        not local: another local version in range (the standard link target
        first) is kept and ``newer`` says whether the record is newer than
        it. Anything else is downloaded, a broken version of the record too; in the
        default mode that one raises ``BrokenVersionError`` (ADR-075). A kept
        version stored without a single height is no full sheet, whatever its record
        declares (ADR-033 erratum 2).
        Used by downloads and by ``inspect_sheets`` (used by ``check_sheets``), so
        both read one rule.
        """
        root = self._storage.get_versions_root(sheet)
        # file name -> its local versions, the valid and the broken ones
        known: dict[str, tuple[list[LocalVersion], list[BrokenVersion]]] = {}
        picks: list[_Pick] = []
        errors: list[tuple[str, DownloadError]] = []  # (campaign, error)
        for index, record in enumerate(chosen):
            try:  # R16 (cf. Q10): bad date = this campaign fails
                ref = CampaignRef.from_record(record)
            except DownloadError as e:
                errors.append((record.url, e))
                continue
            try:  # B4 + record datum + extension - before the network
                verify_record_url(record.url, sheet, self._url_suffix)
                verify_record_vertical_crs(record, self._record_vertical_crs, sheet)
                ext = self._extension(record, ref)
            except DownloadError as e:
                errors.append((ref.dirname, e))
                continue
            name = self._storage.get_path(sheet, ext).name
            if name not in known:
                known[name] = scan_versions(root, name)
            valid, broken = known[name]
            damaged = next((v for v in broken if v.label == ref.dirname), None)
            if damaged is not None and update is None:
                raise broken_error(damaged)
            points = is_point_list(self._provider, record)
            if points:
                # A grid of GUGiK of the same flight is the newer one (ADR-079);
                # ``extra.source`` keeps the date
                ref = replace(ref, dt_pzgik=None)
            same = newest_version(
                v
                for v in valid
                if v.label == ref.dirname and (points or not _from_points(v))
            )
            if damaged is not None:
                same = None  # downloaded again: another content may be the later one
            if update != "force" and same is not None:
                empty = _version_coverage(same) == 0
                kept = replace(ref, full_sheet=False) if empty else ref
                picks.append(_Pick(record, ref, ext, name, same, kept, False))
                continue
            if (
                update is None
                and same is None
                and not self._all_campaigns
                and index == 0
            ):
                current = self._current_local(known[name])
                current_ref = (
                    CampaignRef.from_sidecar(current.meta)
                    if current is not None
                    else None
                )
                if current is not None and current_ref is not None:
                    newer = ref.sort_key > current_ref.sort_key
                    picks.append(
                        _Pick(record, ref, ext, name, current, current_ref, newer)
                    )
                    continue
            picks.append(_Pick(record, ref, ext, name, None, None, False, same))
        return picks, errors

    def _fetch_campaigns(
        self,
        sheet: str,
        update: UpdateMode | None,
        on_download: Callable[[], None] | None = None,
        records: tuple[SkorowidzRecord, ...] | None = None,
        available: tuple[int, ...] | None = None,
        *,
        exact: bool = False,
        on_progress: ProgressCallback | None = None,
    ) -> SheetFetch:
        """
        Campaign flow (ADR-030) on the version store (spec 3).

        Records from ``provider.resolve_campaigns`` (never an empty list —
        none = ``NoCoverageError``). For each campaign, BEFORE the network:
        ``verify_record_url`` (the record URL must name the sheet, B4),
        ``verify_record_vertical_crs`` (the record vertical datum vs the
        provider ``vertical_crs``) and the extension from the record
        ``format`` field. Without ``force`` a local version labelled
        ``<date>_<id>`` of the campaign is used without a download (the
        existence of the standard path is NOT a reason to skip). Default mode
        (D5): when the newest flight is not local but another local version
        in range is (the standard link target first), that one is kept and a
        newer record is only reported (``SheetFetch.newer``); ``upgrade``
        downloads it. Otherwise ``_download_version`` commits the file as a
        version (``new``, ``unchanged`` or ``relabeled``, D23). After the
        campaigns are
        collected the standard path points to the newest LOCAL version of
        this request (``max`` by ``sort_key``; ``ensure_link`` never moves
        the link back), and the ``full_sheet/`` path (ADR-033) to the newest
        one declared full (``full_sheet is True``); without such a campaign
        the ``full_sheet/`` link stays as it is.

        Ranged ``all`` requests list the local flights in the standard
        sidecar; when the linked flight is partial and there are several,
        their coverage (``extra.coverage`` of the version sidecars, measured
        at commit, D13) gives ``better_coverage`` — a declared-full flight
        counts as fully covered.

        Concurrency: the link is set ONCE per sheet, after all its campaigns
        are collected, and ``expand_sheets`` deduplicates sheets — one sheet =
        one thread; concurrent writers of the same version are resolved by
        ``commit_version`` (D18).

        Index outage (I-1, every strategy) without year bounds in the default
        mode: when ``resolve_campaigns`` ends with a TRANSPORT error
        (``_is_transport_failure``) and the standard path points to an
        existing local version (``linked_version``) — NOT a failure:
        ``SheetFetch(skipped=True, unverified=<error>)`` from the local version;
        ``CHECK_FAILED`` is emitted by ``_finish_result``, link unchanged.
        ``upgrade``/``force``, no local version or another error — an
        exception. With year bounds the outage is handled per task (D14,
        ``_checked_range``).

        ``full_sheet=True`` with ``newest``: when the chosen record is not
        declared full, the full list within the year bounds
        (``resolve_campaigns(all_campaigns=True)``) supplies the newest
        declared-full record as one extra campaign; none =
        ``SheetFetch.no_full_flight``. An index error of that call is a
        sheet failure, as with ``all``.

        Raises
        ------
        NoCoverageError
            No campaigns (from ``resolve_campaigns``).
        DownloadError
            Failure of at least one campaign (an invalid record
            ``aktualnosc`` too) or of a link — all in one message;
            successful versions stay on disk, and the link points to the
            newest of them.
        """
        std = self._storage.get_path(sheet, self._default_ext)
        if records is None:
            try:
                chosen, no_full_flight = self._resolve_chosen(sheet)
            except DownloadError as e:
                # I-1 for every strategy without year bounds (spec 4.2)
                if update is None and not self._has_range and _is_transport_failure(e):
                    fetch = self._local_newest(sheet, std, e)
                    if fetch is not None:
                        return fetch
                raise
        elif exact:  # Execute exactly the records selected by the plan.
            chosen, no_full_flight = list(records), False
        else:
            chosen, no_full_flight = self._resolve_chosen(sheet, records)
        logger.info(
            "%s: %d campaigns (%s)",
            sheet,
            len(chosen),
            "all" if self._all_campaigns else "newest",
        )
        picks, errors = self._select(sheet, chosen, update)
        downloaded: list[Path] = []
        reused: list[Path] = []
        local: list[tuple[CampaignRef, Path]] = []
        commits: list[VersionCommit] = []
        started = False
        newer: str | None = None
        files: list[VersionedFile] = []
        todo = [p for p in picks if p.local is None or p.local_ref is None]
        step = 0

        def emit(current: int, total: int, status: str, message: str) -> None:
            # campaign events only for a sheet with several selected flights
            if on_progress is not None and len(picks) > 1:
                on_progress(DownloadProgress(current, total, sheet, status, message))

        for pick in picks:
            if pick.local is not None and pick.local_ref is not None:
                logger.info(f"{sheet} {pick.local.label}: local version")
                if pick.newer:
                    newer = pick.ref.dirname
                reused.append(pick.local.path)
                files.append(
                    local_file(
                        std,
                        pick.local,
                        newer=pick.ref.dirname if pick.newer else None,
                    )
                )
                local.append((pick.local_ref, pick.local.path))
                continue
            if not started:
                started = True
                if on_download is not None:
                    on_download()
                emit(len(todo), len(picks), "campaigns", _campaign_list(picks))
            step += 1
            emit(step, len(todo), "campaign", pick.ref.dirname)
            logger.info(f"Downloading {sheet} {pick.ref.dirname}...")
            try:
                commit, stored_ref = self._download_version(
                    sheet, pick.record, pick.ref, pick.ext, available
                )
            except DownloadError as e:
                errors.append((pick.ref.dirname, e))
                continue
            commits.append(commit)
            files.append(committed_file(std, commit))
            downloaded.append(commit.path)
            local.append((stored_ref, commit.path))
        refreshed = {c.path for c in commits if c.status != "unchanged"}
        linked_target: Path | None = None
        link_error: DownloadError | None = None
        if local:
            ref, path = max(local, key=lambda rp: rp[0].sort_key)
            try:
                linked_target = self._link(
                    std, path, ref.sort_key, refresh=path in refreshed
                )
            except DownloadError as e:  # R5: sheet failure, not an abort of the list
                link_error = e
        # ADR-033: the second link, same mechanics, only declared-full flights.
        full = self._storage.get_full_sheet_path(sheet, self._default_ext)
        full_target: Path | None = None
        full_link_error: DownloadError | None = None
        candidates = [rp for rp in local if rp[0].full_sheet is True]
        if candidates:
            ref, path = max(candidates, key=lambda rp: rp[0].sort_key)
            try:
                full_target = self._link(
                    full, path, ref.sort_key, refresh=path in refreshed
                )
            except DownloadError as e:
                full_link_error = e
        else:
            full_target = linked_version(full)  # existing link stays untouched
        # A resolution mismatch alone is the failure of the sheet, with its code
        # (data_error) and facts (ADR-060).
        if (
            len(errors) == 1
            and isinstance(errors[0][1], ResolutionMismatchError)
            and link_error is None
            and full_link_error is None
        ):
            raise errors[0][1]
        # Q10: full failure list
        if errors or link_error is not None or full_link_error is not None:
            problems: list[str] = []
            if errors:
                listing = [
                    message("campaigns.error_item", name=name, error=reason(e))
                    for name, e in errors
                ]
                problems.append(
                    message(
                        "campaigns.campaigns_not_downloaded",
                        errors_count=len(errors),
                        chosen_count=len(chosen),
                        listing=listing,
                    )
                )
            problems.extend(
                reason(e) for e in (link_error, full_link_error) if e is not None
            )
            raise DownloadError(
                message("campaigns.sheet_problems", sheet=sheet, problems=problems),
                sheet=sheet,
            )
        better_coverage = None
        if self._has_range and self._all_campaigns and linked_target is not None:
            better_coverage = self._add_range_flights(std, local, linked_target)
        # ADR-032 point 3 (U15): the link never moves back, so with year bounds
        # it may keep pointing at a newer local flight this request did not pick.
        local_paths = {os.path.abspath(path) for _, path in local}
        link_outside_range = None
        if (
            self._has_range
            and linked_target is not None
            and os.path.abspath(linked_target) not in local_paths
        ):
            link_outside_range = linked_target
        full_link_outside_range = None
        if (
            self._has_range
            and full_target is not None
            and os.path.abspath(full_target) not in local_paths
        ):
            full_link_outside_range = full_target
        return SheetFetch(
            sheet,
            std,
            skipped=not downloaded,
            downloaded=tuple(downloaded),
            reused=tuple(reused),
            status=_sheet_status(commits),
            version=_label_of(linked_target),
            better_coverage=better_coverage,
            link_outside_range=link_outside_range,
            full_link=full if full_target is not None else None,
            full_link_outside_range=full_link_outside_range,
            no_full_flight=no_full_flight,
            newer=newer,
            files=tuple(files),
        )

    def _add_range_flights(
        self, std: Path, local: list[tuple[CampaignRef, Path]], linked_target: Path
    ) -> str | None:
        """List local flights (and their coverage) in the standard link sidecar.

        Link selection has already finished and is never changed by this phase.
        Coverage comes from the version sidecars (measured at commit, D13);
        a version sidecar is never written here. A newer local link outside
        the current selection cannot be compared with these flights; keep its
        metadata but do not infer a better flight.
        """
        ordered = sorted(local, key=lambda rp: rp[0].sort_key, reverse=True)
        linked = next(
            (
                ref
                for ref, path in ordered
                if os.path.abspath(path) == os.path.abspath(linked_target)
            ),
            None,
        )
        measure = (
            len(ordered) > 1 and linked is not None and linked.full_sheet is not True
        )
        flights: list[dict[str, Any]] = []
        scored: list[tuple[float, CampaignRef]] = []
        linked_score: float | None = None
        for ref, path in ordered:
            flight: dict[str, object] = {
                "id": ref.id,
                "date": ref.date,
                "full_sheet": ref.full_sheet,
            }
            if measure:
                coverage = _version_coverage(read_version(path.parent, path.name))
                if coverage is not None:
                    flight["coverage"] = coverage
                # a declared-full flight is not measured (D13): fully covered
                score = 1.0 if ref.full_sheet is True else coverage
                if score is not None:
                    scored.append((score, ref))
                    if ref is linked:
                        linked_score = score
            flights.append(flight)
        better = None
        if linked_score is not None and scored:
            best_score, best_ref = max(scored, key=lambda item: item[0])
            if best_score > linked_score:
                better = best_ref.id
        update_sidecar_extra(std, {"flights": flights, "better_coverage": better})
        return better

    def _local_newest(
        self, sheet: str, std: Path, error: DownloadError
    ) -> SheetFetch | None:
        """I-1: the current local version when the GUGiK index is unavailable.

        ``None`` = no local version: the caller reports the original error. The
        ``full_sheet/`` link is not touched.
        """
        version = current_version(self._storage.get_versions_root(sheet), std.name)
        if version is None:
            return None
        target = version.path
        try:
            self._link(std, target, version_key(version), refresh=False)
        except DownloadError:
            return None
        logger.debug(
            f"{sheet}: GUGiK sheet index not available ({error}) - used local "
            f"version {target} without checking for a newer one"
        )
        full = self._storage.get_full_sheet_path(sheet, self._default_ext)
        return SheetFetch(
            sheet,
            std,
            skipped=True,
            reused=(target,),
            status="local",
            version=version.label,
            unverified=str(error),
            files=(
                local_file(
                    std,
                    version,
                    version_path=target,
                    unverified=f"check_failed: {error}",
                ),
            ),
            full_link=full if linked_version(full) is not None else None,
        )

    def _download_single_sheet_task(
        self,
        sheet: str,
        update: UpdateMode | None,
        on_download: Callable[[], None] | None = None,
        check: YearRangeCheck | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> tuple[str, SheetFetch | None, str, str, tuple[str, ...]]:
        """Download a list sheet: ``DownloadError`` -> a status, not an exception.

        Shared by sequential and parallel mode. Another exception (e.g. a
        write ``OSError``) propagates: sequentially it aborts the list, in a
        thread pool ``_download_many`` catches it as ``"failed"``.

        Returns
        -------
        tuple[str, SheetFetch | None, str, str, tuple[str, ...]]
            (sheet, fetch_or_none, status, message, hints)
            status is one of: "skipped", "completed", "failed", "no_coverage",
            "resolution_mismatch" (``ResolutionMismatchError``, ADR-060),
            "broken_version" (``BrokenVersionError``, ADR-075)
        """
        try:
            if check is not None and sheet in check.no_data:
                raise check.no_data[sheet]
            if check is not None and sheet in check.incomplete:
                return (
                    sheet,
                    None,
                    "incomplete",
                    incomplete_text(sheet, check.incomplete[sheet]),
                    (),
                )
            if check is not None and sheet in check.failed:
                fetch = self._local_unverified(sheet, check.failed[sheet])
            else:
                fetch = self._fetch_sheet(
                    sheet,
                    update,
                    on_download,
                    records=check.selected[sheet] if check is not None else None,
                    available=check.available[sheet] if check is not None else None,
                    on_progress=on_progress,
                )
        except NoCoverageError as e:
            logger.debug("No data for %s: %s", sheet, e)
            return (sheet, None, "no_coverage", reason(e), e.hints)
        except ResolutionMismatchError as e:
            logger.debug("Grid of another cell size for %s: %s", sheet, e)
            return (sheet, None, "resolution_mismatch", failure_text(e), ())
        except BrokenVersionError as e:
            return (sheet, None, "broken_version", failure_text(e), ())
        except DownloadError as e:
            logger.debug("Failed to download %s: %s", sheet, e)
            return (sheet, None, "failed", reason(e), ())
        if fetch.skipped:
            return (sheet, fetch, "skipped", "Already exists", ())
        return (sheet, fetch, "completed", "", ())

    @staticmethod
    def _record(
        result: DownloadResult,
        sheet: str,
        fetch: SheetFetch | None,
        status: str,
        hints: tuple[str, ...] = (),
        message: str = "",
    ) -> None:
        """Accumulate the outcome of a leaf in one returned result."""
        if status in ("completed", "skipped") and fetch is not None:
            if status == "skipped":
                result.skipped.append(sheet)
            else:
                result.succeeded.append(fetch.path)
            if fetch.downloaded or fetch.reused:
                result.campaign_files[sheet] = fetch.downloaded + fetch.reused
                result.reused_campaign_files[sheet] = fetch.reused
            getattr(result, fetch.status).append(sheet)
            if fetch.unverified is not None:
                result.unverified[sheet] = fetch.unverified
            if fetch.better_coverage is not None:
                result.better_coverage[sheet] = fetch.better_coverage
            if fetch.link_outside_range is not None:
                result.link_outside_range[sheet] = fetch.link_outside_range
            if fetch.full_link is not None:
                result.full_links[sheet] = fetch.full_link
            if fetch.full_link_outside_range is not None:
                result.full_link_outside_range[sheet] = fetch.full_link_outside_range
            if fetch.no_full_flight:
                result.without_full.append(sheet)
            if fetch.newer is not None:
                result.newer[sheet] = fetch.newer
            if fetch.files:
                result.files[sheet] = fetch.files
        elif status == "incomplete":
            result.incomplete[sheet] = message
        elif status in _FAILED:
            result.failed.append(sheet)
            result.errors[sheet] = message
            if status == "resolution_mismatch":
                result.resolution_mismatch.append(sheet)
            if status == "broken_version":
                result.broken_version.append(sheet)
            if status == "no_coverage":
                result.no_coverage.append(sheet)
                if hints:
                    result.no_coverage_hints[sheet] = hints

    def _finish_result(
        self, result: DownloadResult, *, single: bool = False
    ) -> DownloadResult:
        """Emit data notices once and return them together with the outcomes."""
        sink = NoticeSink(self._on_notice)
        if result.unverified:
            sheets = list(result.unverified)
            if single:
                sheet = sheets[0]
                text = message(
                    "campaigns.index_unavailable_unverified",
                    sheet=sheet,
                    unverified_reason=result.unverified[sheet],
                )
            else:
                shown = ", ".join(sheets[:10]) + (" ..." if len(sheets) > 10 else "")
                text = message(
                    "campaigns.index_unavailable_many_sheets",
                    sheets_count=len(sheets),
                    shown=shown,
                    unverified_reason=result.unverified[sheets[0]],
                )
            sink.emit(
                "warning",
                CHECK_FAILED,
                ascii_text(text, "backslashreplace"),
            )
        if result.newer:
            sheets = list(result.newer)
            shown = ", ".join(sheets[:10]) + (" ..." if len(sheets) > 10 else "")
            sink.emit(
                "info",
                NEWER_AVAILABLE,
                message(
                    "campaigns.newer_campaign_available",
                    sheets_count=len(sheets),
                    shown=shown,
                ),
            )
        result.notices = (*self._drain_file_notices(), *sink.notices)
        return result

    @staticmethod
    def _emit(
        on_progress: ProgressCallback | None,
        current: int,
        total: int,
        sheet: str,
        status: str,
        message: str = "",
    ) -> None:
        """Build ``DownloadProgress`` for both modes (the single place).

        A sheet of a grid of another cell size than its record declares is
        ``failed`` to the progress (its own kind is in the result).
        """
        if on_progress:
            on_progress(
                DownloadProgress(
                    current=current,
                    total=total,
                    sheet=sheet,
                    status="failed" if status in _STATES else status,
                    message=message,
                )
            )

    def _download_many(
        self,
        sheets: list[str],
        update: UpdateMode | None,
        on_progress: ProgressCallback | None,
        workers: int,
    ) -> DownloadResult:
        """Download a list of sheets (``workers <= 1`` sequential, otherwise a pool).

        Both modes call ``_download_single_sheet_task`` and report via
        ``_emit``/``_record``. Sequential additionally reports ``"downloading"``
        before each download and lets exceptions other than ``DownloadError``
        through; parallel counts them as ``"failed"``. Progress follows the
        completion order; the result (and its notices) the order of ``sheets``,
        so the same request always gives the same report.
        """
        plain = self._campaign_aware and self._is_plain()
        check = (
            self._checked_range(sheets, workers, update, plain=plain)
            if (self._has_range or plain)
            else None
        )
        if plain or not self._campaign_aware:
            self._preflight_plain(sheets, check)
        result = DownloadResult()
        total = len(sheets)

        if workers <= 1:
            for i, sheet in enumerate(sheets, 1):

                def started(i: int = i, sheet: str = sheet) -> None:
                    self._emit(on_progress, i, total, sheet, "downloading")

                _, fetch, status, message, hints = self._download_single_sheet_task(
                    sheet,
                    update,
                    on_download=started,
                    check=check,
                    on_progress=on_progress,
                )
                self._record(result, sheet, fetch, status, hints, message)
                self._emit(on_progress, i, total, sheet, status, message)
        else:
            outcomes: dict[str, tuple[Any, ...]] = {}

            def task(
                sheet: str,
            ) -> tuple[str, SheetFetch | None, str, str, tuple[Any, ...]]:
                try:
                    return self._download_single_sheet_task(
                        sheet, update, check=check, on_progress=on_progress
                    )
                except Exception as e:
                    logger.debug("Unexpected error downloading %s: %s", sheet, e)
                    return sheet, None, "failed", reason(e), ()

            def finished(
                ended: int,
                _sheet: str,
                outcome: tuple[str, SheetFetch | None, str, str, tuple[Any, ...]],
            ) -> None:
                sheet, fetch, status, message, hints = outcome
                outcomes[sheet] = (fetch, status, hints, message)
                self._emit(on_progress, ended, total, sheet, status, message)

            run_parallel(task, sheets, workers=workers, on_done=finished)
            for sheet in sheets:
                self._record(result, sheet, *outcomes[sheet])

        logger.info(
            f"Hierarchy download complete: {len(result.succeeded)} downloaded, "
            f"{len(result.skipped)} skipped, {len(result.failed)} failed (of {total})"
        )
        return self._finish_result(result)

    # =========================================================================
    # Utility methods
    # =========================================================================

    def get_missing_sheets(
        self,
        sheet: str,
        target_scale: str,
    ) -> list[str]:
        """
        Get list of sheets that haven't been downloaded yet.

        Parameters
        ----------
        sheet : str
            Starting map sheet identifier
        target_scale : str
            Target scale to check

        Returns
        -------
        list[str]
            List of sheet code identifiers for missing sheets
        """
        parser = SheetParser(sheet)
        descendants = parser.get_all_descendants(target_scale)

        missing = []
        for descendant in descendants:
            if not self._storage.exists(descendant.sheet, self._default_ext):
                missing.append(descendant.sheet)

        return missing

    def count_sheets(self, sheet: str, target_scale: str) -> int:
        """
        Count total number of sheets in hierarchy.

        Parameters
        ----------
        sheet : str
            Starting map sheet identifier
        target_scale : str
            Target scale to count

        Returns
        -------
        int
            Number of sheets
        """
        parser = SheetParser(sheet)
        descendants = parser.get_all_descendants(target_scale)
        return len(descendants)

    def _write_sidecar(
        self,
        data_path: Path,
        request: dict[str, Any],
        *,
        extra_override: dict[str, Any] | None = None,
        digest: ContentDigest | None = None,
        version: VersionRef | None = None,
        published: bool = True,
    ) -> None:
        """Write the .meta.json sidecar; best-effort without ``version``.

        For a request with ``sheet`` it adds ``extra.source`` — the file origin
        per ``provider.source_info`` (GUGiK index record: URL, layer,
        acquisition date; D5). Only a ``dict`` goes into the sidecar: a
        provider without origin returns ``None``, and ``Mock(spec=...)`` — a
        ``Mock``. ``extra_override`` (campaign sidecar) replaces
        ``source_info``: its fields are merged into ``extra`` after
        ``sidecar_extra``. With ``version`` it is the mandatory VERSION
        sidecar (spec 3.3): ``extra.version``, ``extra.coverage`` when
        measured, sha256 from ``digest`` (D20), written exclusively —
        ``FileExistsError`` propagates (another writer was first), any other
        failure is a ``DownloadError``. ``published``: the file is as the provider
        serves it (every sheet but one written from a list of points).
        """
        from kartograf.sources.sidecar import emit_sidecar

        extra = dict(self._sidecar_extra) if self._sidecar_extra else {}
        if extra_override is not None:
            extra.update(extra_override)
        else:
            sheet = request.get("sheet")
            source_info = getattr(self._provider, "source_info", None)
            if sheet is not None and callable(source_info):
                source = source_info(sheet)
                if isinstance(source, dict):
                    extra["source"] = source
        if version is not None and digest is not None and digest.coverage is not None:
            extra["coverage"] = digest.coverage
        emit_sidecar(
            getattr(self._provider, "descriptor_key", None),
            data_path,
            request=request,
            vertical_crs=getattr(self._provider, "vertical_crs", None),
            extra=extra or None,
            digest=(digest.sha256, digest.size_bytes) if digest is not None else None,
            version=version.to_extra() if version is not None else None,
            exclusive=version is not None,
            published=published,
        )

    def _write_campaign_sidecar(
        self,
        path: Path,
        sheet: str,
        record: SkorowidzRecord,
        ref: CampaignRef,
        *,
        available: tuple[int, ...] | None = None,
        built: dict[str, Any] | None = None,
        digest: ContentDigest,
        version: VersionRef,
    ) -> None:
        """MANDATORY version sidecar of a campaign file (errata 2 N-1, spec 3.3).

        ``request`` describes the resolved strategy, supplied year bounds and
        ``full_sheet: true`` when that flag is set (ADR-033);
        ``extra`` includes the source and campaign identity of THIS record
        (R13), plus all available years for range-checked requests; ``built`` are the
        fields of a sheet written from a list of points (``_fetch_record``). Failure
        is a campaign ``DownloadError`` (the commit removes the data file);
        ``FileExistsError`` = another writer published it (``commit_version``).
        """
        request: dict[str, Any] = {
            "sheet": sheet,
            "campaigns": "all" if self._all_campaigns else "newest",
        }
        if self._full_sheet:  # describes the request, not this flight
            request["full_sheet"] = True
        if self._min_year is not None:
            request["min_year"] = self._min_year
        if self._max_year is not None:
            request["max_year"] = self._max_year
        if self._min_year is not None and self._min_year == self._max_year:
            request["year"] = self._min_year
        try:
            source = self._campaign_provider.record_source(record)
        except Exception as e:  # noqa: BLE001 — mandatory sidecar: campaign failure
            raise DownloadError(
                message(
                    "campaigns.campaign_sidecar_failed",
                    dirname=ref.dirname,
                    error=reason(e),
                ),
                sheet=sheet,
            ) from e
        extra: dict[str, Any] = {"source": source, "campaign": ref.to_extra()}
        if available is not None:
            extra["available_years"] = list(available)
        if built is not None:
            extra.update(built)
        self._write_sidecar(
            path,
            request,
            extra_override=extra,
            digest=digest,
            version=version,
            published=built is None,
        )

    def __repr__(self) -> str:
        """Return string representation."""
        return (
            f"DownloadManager(provider={self._provider.name}, "
            f"root='{self._storage.root}', "
            f"resolution='{self._resolution}', "
            f"workers={self._workers})"
        )
