"""
One policy for files without campaigns on the version store (spec 4.2).

LAZ tiles, CZ sheets, bbox cutouts (PL WCS, CZ), the PL sheet flow without
campaigns, land cover and HSG share it: the newest local version, the check
of the channel's freshness signal (``index``/``metadata``/``http``/``none``),
the download into ``<segment>/versions/.incoming/`` (D19), ``commit_version``
and the hardlink at the standard path. ``fetch_version`` downloads (modes
``None``/``"upgrade"``/``"force"``) as ``use_local`` (decision without
downloading data) + download + ``store_file`` (the staged file becomes a
version); callers storing several files of one download use the two parts
directly. ``inspect_version`` builds the update plan position WITHOUT
downloading (``--check``).
"""

import functools
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from kartograf.attribution import add_lines, file_lines, merge_lines
from kartograf.download.arguments import require_bool
from kartograf.download.links import ensure_link
from kartograf.download.plan import Fetch, ItemStatus, PlanItem, Track, fetch_fields
from kartograf.download.versions import (
    ContentDigest,
    LocalVersion,
    VersionCommit,
    VersionRef,
    commit_version,
    current_version,
    examine_version,
    http_signal_of,
    new_incoming_dir,
    newest_or_broken,
    read_content,
    read_version,
    same_http_signal,
    scan_versions,
    version_key,
)
from kartograf.exceptions import BrokenVersionError, DownloadError, ValidationError
from kartograf.marker import lenient_store, prepare_store
from kartograf.messages import message, reason
from kartograf.notices import CHECK_FAILED, UNVERIFIED_LOCAL, NoticeSink
from kartograf.output import FileResult, plain_of
from kartograf.sources.descriptor import SignalKind
from kartograf.sources.edition import Edition
from kartograf.sources.sidecar import built_sidecars

logger = logging.getLogger(__name__)

# Download modes (spec 4.2); ``None`` = default: local versions, missing
# ones downloaded, newer content only reported (D5).
UpdateMode = Literal["check", "upgrade", "force"]
_UPDATE_VALUES = ("upgrade", "force")  # the modes a caller names
_UPDATE_MODES = (None, *_UPDATE_VALUES)

# ``written`` and ``replaced``: the files of a plain write (DEV-19.19).
FileStatus = Literal[
    "new", "unchanged", "relabeled", "local", "reused", "written", "replaced"
]

# Download into the staged path; returns the HTTP signal of the response
# (``response_signal``) or ``None`` for a channel without one.
Download = Callable[[Path], dict[str, Any] | None]
# Current HTTP signal of the source file (``HEAD``); raises ``DownloadError``.
Probe = Callable[[], dict[str, Any]]
# Current edition of the source (signal ``metadata``, D29/D30); raises
# ``DownloadError``. Memoized by the caller: one request per job (spec 4.1).
EditionLookup = Callable[[], Edition]
WriteSidecar = Callable[[Path, VersionRef, ContentDigest, dict[str, Any] | None], None]


def update_mode(upgrade: bool, force: bool) -> UpdateMode | None:
    """Return the update mode of ``--upgrade`` and ``--force`` (``None``: neither).

    Raises
    ------
    ValidationError
        Both are given (``exclusive_options``), or one is no ``bool``.
    """
    require_bool(upgrade, "--upgrade")
    require_bool(force, "--force")
    if upgrade and force:
        raise ValidationError(
            message("download.upgrade_force_exclusive"),
            option="force",
            options=("upgrade", "force"),
            reason="exclusive_options",
        )
    return "upgrade" if upgrade else "force" if force else None


def validate_update(update: object, *, check: str | None = None) -> None:
    """``update`` of the download functions: None, "upgrade" or "force".

    ``check``: name of the matching plan function of the caller's track
    (e.g. ``"check_landcover"``), named in the message of ``"check"``;
    public download functions pass it, internal steps reached after them
    leave the generic text.

    Raises
    ------
    ValidationError
        ``"check"`` (checking never downloads — the ``check_*`` functions
        build the plan) or an unknown mode.
    """
    if update == "check":
        hint = (
            message("download.check_function_hint", check=check)
            if check
            else message("download.generic_check_hint")
        )
        raise ValidationError(
            message("download.update_check_downloads_nothing", hint=hint),
            option="update",
            allowed=_UPDATE_VALUES,
        )
    if update not in _UPDATE_MODES:
        raise ValidationError(
            message("download.unknown_update_mode", update=update),
            option="update",
            allowed=_UPDATE_VALUES,
        )


def refreshes_cache(update: UpdateMode | None) -> bool:
    """Return whether a download mode refreshes the metadata cache, not reads it.

    ``"upgrade"`` and ``"force"`` ask the source like ``--check`` (a flight
    published within the cache TTL is seen); the default mode reads it (TTL 7 days).
    """
    return update in ("upgrade", "force")


@dataclass(frozen=True)
class FileSlot:
    """Where one file of a track lives in the store.

    ``std`` is the standard (link) path, ``versions_base`` the segment's
    ``versions/`` directory (staging ``.incoming/``), ``versions_root`` the
    hierarchy directory holding ``<label>_<sha8>/`` versions.
    ``related_roots``: hierarchy directories of related slots (other
    editions of the same product, format and unit, ADR-042 D7) - content
    already stored there becomes a ``relabeled`` hardlink, not a copy.
    """

    root: Path
    std: Path
    versions_base: Path
    versions_root: Path
    ext: str
    related_roots: tuple[Path, ...] = ()

    @property
    def name(self) -> str:
        """File name of every version (= name of the standard path)."""
        return self.std.name

    @property
    def segment(self) -> str:
        """Segment relative to the output directory (plan position)."""
        return self.versions_base.parent.relative_to(self.root).as_posix()

    @property
    def hierarchy(self) -> str:
        """Hierarchy below the segment (plan position)."""
        return self.versions_root.relative_to(self.versions_base).as_posix()


@dataclass(frozen=True)
class VersionedFile:
    """Outcome for one file of a track.

    ``status``: ``new`` (new version), ``unchanged`` (downloaded content
    equal to an existing version), ``relabeled`` (same content, new label,
    D23), ``local`` (no download) or ``reused`` (a derived file whose inputs
    match an existing version, nothing computed, D33). ``newer``: the
    source signal differs from the local version (ETag or Last-Modified of
    the source, or the newer edition; the default mode knows it only from
    an index record asked for the selection). ``unverified``: the local
    version was used without a comparison — ``"unchecked"`` (the default
    mode asks no source for the freshness of a local version: ADR-036
    erratum 3, ``--check``/``--upgrade`` compare it), ``"none"`` (no
    cheap or comparable signal) or ``"check_failed: <error>"``. ``same_as``: for
    ``relabeled``, the label of the newest existing version with identical
    content; otherwise ``None``. ``size_bytes``: the size of the file in bytes
    (``files[].size_bytes`` of the report, DEV-19.19). ``lines``: the provider
    lines of the file (``kartograf.attribution.file_lines`` of its sidecar, or of the
    sidecar a plain file would have had; DEV §20), which the reports carry merged in
    their ``attribution`` and ``terms_notice``; not a key of ``files[]``.
    """

    path: Path
    status: FileStatus
    label: str
    sha256: str
    size_bytes: int
    version_path: Path
    newer: str | None = None
    unverified: str | None = None
    same_as: str | None = None
    lines: tuple[str, ...] = field(default=(), metadata={"json": False})


def local_file(
    path: Path,
    version: LocalVersion,
    *,
    status: FileStatus = "local",
    version_path: Path | None = None,
    newer: str | None = None,
    unverified: str | None = None,
) -> VersionedFile:
    """Return the outcome that uses an existing version without a download.

    ``path`` is the standard path of the file; ``version_path`` is the file of
    ``version`` unless the caller names another one.
    """
    return VersionedFile(
        path,
        status,
        version.label,
        version.sha256,
        version.size_bytes,
        version.path if version_path is None else version_path,
        newer=newer,
        unverified=unverified,
        lines=file_lines(version.meta),
    )


def _version_lines(path: Path) -> tuple[str, ...]:
    """Return the lines of the version file ``path`` from its sidecar; none unread."""
    version = read_version(path.parent, path.name)
    return () if version is None else file_lines(version.meta)


def committed_file(path: Path, commit: VersionCommit) -> VersionedFile:
    """Return the outcome of a file that ``commit_version`` published."""
    return VersionedFile(
        path,
        commit.status,
        commit.label,
        commit.sha256,
        commit.size_bytes,
        commit.path,
        same_as=commit.same_as,
        lines=_version_lines(commit.path),
    )


def plain_file(result: FileResult, lines: tuple[str, ...] = ()) -> VersionedFile:
    """Return the outcome of a file a plain write put in place (DEV-19.19).

    A plain file has no version: its ``label`` is empty and its ``version_path``
    is its ``path``; ``lines`` are those of the sidecar it would have had.
    """
    return VersionedFile(
        result.path,
        result.status,
        "",
        result.sha256,
        result.size_bytes,
        result.path,
        lines=lines,
    )


def link_version(std: Path, version: LocalVersion, *, refresh: bool) -> None:
    """``ensure_link`` of the standard path; ``OSError`` -> ``DownloadError``."""
    try:
        ensure_link(
            std,
            version.path,
            version_key(version),
            refresh=refresh,
            companions=[item.name for item in version.companions],
        )
    except OSError as e:
        raise DownloadError(
            message("download.link_version_failed", std=std, error=reason(e))
        ) from e


def local_version(slot: FileSlot) -> LocalVersion | None:
    """Return the current local version of the slot (``None``: none).

    Raises
    ------
    BrokenVersionError
        The current version is broken.
    """
    return current_version(slot.versions_root, slot.name)


def has_local(slot: FileSlot) -> bool:
    """Say whether the slot has a version, a broken one too: nothing is fetched then."""
    return newest_or_broken(*scan_versions(slot.versions_root, slot.name)) is not None


def local_only(
    slot: FileSlot, *, unverified: str | None = None
) -> VersionedFile | None:
    """Return the newest local version of the slot, linked; never a request.

    The outcome of a file that keeps its local version without asking the
    source: a position left out of the plan, or (``unverified="unchecked"``) a
    unit the default mode did not ask. ``None``: the slot has no local version.

    Raises
    ------
    DownloadError
        Link failure.
    """
    local = local_version(slot)
    if local is None:
        return None
    link_version(slot.std, local, refresh=False)
    return local_file(slot.std, local, unverified=unverified)


def _prune_empty(start: Path, stop: Path) -> None:
    """Remove ``start`` and its parents while empty, never ``stop``.

    A failed first download leaves no empty ``versions/.incoming`` tree.
    """
    current = start
    while current != stop and stop in current.parents:
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def new_staging(slot: FileSlot) -> Path:
    """Private staging path of one download of the slot (D19).

    The root is checked before the first byte (``lenient_store``: a nested store, the
    layout of a store without its marker, a root that holds other files, ADR-054);
    the marker is written when the first version is published (``store_file``), so
    a download that fails leaves no marker behind. A plain write (``output_dir``)
    stages the file in the staging directory of its output directory, under the name
    of the slot.
    """
    plain = plain_of(slot.root)
    if plain is not None:
        return plain.stage_path(slot.name)
    lenient_store(slot.root)
    return new_incoming_dir(slot.versions_base) / slot.name


def discard_staging(staged: Path, slot: FileSlot) -> None:
    """Remove a staging directory and the empty ``.incoming`` tree above it."""
    plain = plain_of(slot.root)
    if plain is not None:
        plain.discard(staged)
        return
    shutil.rmtree(staged.parent, ignore_errors=True)
    _prune_empty(staged.parent.parent, slot.root)


def _signal_label(signal: dict[str, Any]) -> str:
    return str(signal.get("etag") or signal.get("last_modified") or "?")


def _check_label_args(
    signal: SignalKind, version: VersionRef | None, edition: EditionLookup | None
) -> None:
    """Check the label arguments against the freshness signal.

    ``metadata``: the edition labels the version; ``index``: ``version`` (the caller
    selected the file by its record, LAZ) or ``edition`` (the label of the unit's
    index record, compared like an edition, ADR-043); other signals: ``version``.
    """
    if signal == "metadata":
        if edition is None or version is not None:
            raise ValidationError(message("download.metadata_signal_edition_label"))
    elif signal == "index":
        if (version is None) == (edition is None):
            raise ValidationError(message("download.index_signal_label"))
    elif version is None or edition is not None:
        raise ValidationError(message("download.signal_label_required", signal=signal))


def _keep_local(
    local: LocalVersion,
    update: UpdateMode | None,
    signal: SignalKind,
    probe: Probe | None,
    edition: EditionLookup | None,
) -> tuple[bool, str | None, str | None]:
    """``(keep_local, newer, unverified)`` for an existing local version.

    The default mode asks no source (no ``HEAD``, no edition lookup) and
    keeps the local version ``"unchecked"`` (ADR-036 erratum 3); the label
    of an index record (signal ``index``) was already asked for the
    selection and is still compared.
    """
    if update is None and (
        (signal == "http" and probe is not None)
        or (signal == "metadata" and edition is not None)
    ):
        return True, None, "unchecked"
    if signal == "http" and probe is not None:
        try:
            remote = probe()
        except DownloadError as e:
            if update == "upgrade":
                raise
            return True, None, f"check_failed: {e}"
        same = same_http_signal(http_signal_of(local), remote)
        if same is None:
            return True, None, "none"
        if same:
            return True, None, None
        if update == "upgrade":
            return False, None, None
        return True, _signal_label(remote), None
    if signal in ("metadata", "index") and edition is not None:
        if local.label_source != "edition":
            return True, None, "none"  # not from an edition: not comparable
        try:
            current = edition().id
        except DownloadError as e:
            if update == "upgrade":
                raise
            return True, None, f"check_failed: {e}"
        if local.label == current:
            return True, None, None
        if update == "upgrade":
            return False, None, None
        return True, current, None
    if signal in ("none", "http"):  # http without a probe: no cheap signal
        return True, None, "none"
    return True, None, None  # index without a record label: the caller selected


def use_local(
    slot: FileSlot,
    update: UpdateMode | None,
    *,
    signal: SignalKind,
    probe: Probe | None = None,
    edition: EditionLookup | None = None,
) -> VersionedFile | None:
    """Return the local version to use, or ``None`` when the file must be downloaded.

    Spec 4.2 table (plan 2/3 4, plan 3/3 decision 2). Without ``"force"``
    an existing local version is used. The default mode asks no source for
    it: ``http`` + ``probe`` and ``metadata`` + ``edition`` give
    ``unverified="unchecked"`` without a request (ADR-036 erratum 3).
    ``"upgrade"``: ``http`` + ``probe``: one ``HEAD`` compares it with the
    source — equal = local, different = a download, not comparable =
    ``unverified="none"``, a probe failure = the ``DownloadError``.
    ``metadata`` + ``edition``: a version labelled by an edition is compared
    with the current edition the same way; a version with another label
    source is not comparable. ``index`` + ``edition`` (the label of the
    unit's index record, ADR-043, known without a request) is compared in
    every mode: different = local with ``newer`` (default) or a download
    (``"upgrade"``). ``none`` (and ``http`` without a probe) = local with
    ``unverified="none"``; ``index`` without an edition = local (the caller
    selected the file by its record). A used local version gets the
    standard path linked.

    Raises
    ------
    ValidationError
        ``update="check"`` or an unknown mode.
    DownloadError
        Link failure; with ``"upgrade"`` also a failed probe or edition.
    """
    validate_update(update)
    if plain_of(slot.root) is not None:
        return (
            None  # a plain write has no local version: the preflight judged its targets
        )
    if update == "force":
        return None
    try:
        local = local_version(slot)
    except BrokenVersionError:
        if update is None:
            raise
        return None  # "upgrade" asks the provider for the file again
    if local is None:
        return None
    keep, newer, unverified = _keep_local(local, update, signal, probe, edition)
    if not keep:
        return None
    link_version(slot.std, local, refresh=False)
    return local_file(slot.std, local, newer=newer, unverified=unverified)


def emit_file_notices(
    sink: NoticeSink,
    unit: str,
    file: VersionedFile,
    update: UpdateMode | None,
    *,
    check_failure: bool = True,
    unverified_local: bool = True,
) -> None:
    """Notices of one store file of a request result (one text for every track).

    ``CHECK_FAILED`` (warning): the local version was used because the
    source check failed (skipped with ``check_failure=False`` when the
    caller already reported it); ``UNVERIFIED_LOCAL`` (info): ``"upgrade"``
    kept a local version of a source without a cheap signal (skipped with
    ``unverified_local=False`` when the track already reported the file,
    e.g. a CZ sheet file whose local version has no HTTP signal).
    """
    unverified = file.unverified or ""
    if unverified.startswith("check_failed") and check_failure:
        error = unverified.split(":", 1)[1].strip()
        sink.emit(
            "warning",
            CHECK_FAILED,
            message(
                "download.source_check_failed",
                unit=unit,
                error=error,
                file_label=file.label,
            ),
        )
    if (
        unverified_local
        and file.status == "local"
        and unverified == "none"
        and update == "upgrade"
    ):
        sink.emit(
            "info",
            UNVERIFIED_LOCAL,
            message(
                "download.local_version_unverified", unit=unit, file_label=file.label
            ),
        )


def built_lines(build: Callable[[], object]) -> tuple[str, ...]:
    """Return the provider lines of the sidecars ``build`` writes, writing none.

    A plain file has no sidecar, yet it carries the lines its sidecar would carry
    (DEV-20.5, ADR-064): ``build`` runs the track's sidecar writer on the staged file
    and `kartograf.sources.sidecar.built_sidecars` keeps what it would write.
    """
    with built_sidecars() as built:
        build()
    return merge_lines(*(file_lines(meta) for meta in built))


def store_plain_file(
    slot: FileSlot,
    staged: Path,
    *,
    lines: tuple[str, ...] = (),
    digest: ContentDigest | None = None,
) -> VersionedFile:
    """Move the staged file of a plain write to its name in the output directory.

    ``os.replace``, size and SHA-256 from one chunked read (``digest`` when the
    caller read the file already); the staging directory of the file is removed in
    every case. Once the file is in place its provider ``lines`` are merged into
    ``ATTRIBUTION.txt`` of the directory (`kartograf.attribution.add_lines`).

    Raises
    ------
    ConflictError
        The target, or a path at ``ATTRIBUTION.txt`` that is no readable UTF-8 file,
        appeared after the preflight and the write is not forced.
    """
    plain = plain_of(slot.root)
    assert plain is not None  # the slot is built on the handle root of a plain write
    try:
        result = plain.commit(
            staged,
            plain.target(slot.name),
            size_bytes=None if digest is None else digest.size_bytes,
            sha256=None if digest is None else digest.sha256,
        )
    finally:
        plain.discard(staged)
    add_lines(plain, lines)
    return plain_file(result, lines)


def store_file(
    slot: FileSlot,
    staged: Path,
    *,
    version: VersionRef | None,
    write_sidecar: WriteSidecar,
    http: dict[str, Any] | None,
    signal: SignalKind,
    coverage: bool = False,
) -> VersionedFile:
    """Return the staged file (``new_staging``) as a version of the slot, linked.

    sha256 from one read (D20), ``commit_version`` and the hardlink of the
    standard path. ``http`` (headers of the download) is passed to
    ``write_sidecar`` (``extra.http``) and, ONLY for the ``http`` channel,
    to ``commit_version`` as the D23 signal — headers of a channel without
    a freshness signal never turn equal content into ``relabeled``. The
    staging directory is always removed; a failure leaves no version.

    A plain write (``output_dir``) moves the staged file to its name in the output
    directory (``os.replace``; size and SHA-256 from one chunked read) and writes no
    sidecar, link or version; ``write_sidecar`` builds the sidecar the file would
    have without writing it, for the provider lines of ``ATTRIBUTION.txt``
    (`built_lines`, with ``version``, else the download day as the label).

    Raises
    ------
    DownloadError
        Version, sidecar or link failure.
    ConflictError
        A plain target appeared after the preflight and the write is not forced.
    """
    if plain_of(slot.root) is not None:
        ref = version if version is not None else VersionRef.downloaded()
        try:
            digest = read_content(staged, ext=slot.ext, coverage=False)
            lines = built_lines(lambda: write_sidecar(staged, ref, digest, http))
        except BaseException:
            discard_staging(staged, slot)
            raise
        return store_plain_file(slot, staged, lines=lines, digest=digest)
    assert version is not None  # a store file is labelled
    try:
        prepare_store(slot.root)
        digest = read_content(staged, ext=slot.ext, coverage=coverage)
        commit = commit_version(
            staged,
            slot.versions_root,
            slot.name,
            version,
            digest,
            lambda data, ref, dg: write_sidecar(data, ref, dg, http),
            signal=http if signal == "http" else None,
            related_roots=slot.related_roots,
        )
    except BaseException:
        discard_staging(staged, slot)
        raise
    shutil.rmtree(staged.parent, ignore_errors=True)
    committed = examine_version(commit.path.parent, commit.path.name)
    if not isinstance(committed, LocalVersion):
        problem = "no_sidecar" if committed is None else committed.problem
        raise DownloadError(
            message("download.version_not_whole", path=commit.path, problem=problem)
        )
    link_version(slot.std, committed, refresh=commit.status != "unchanged")
    return committed_file(slot.std, commit)


def memoized_edition(edition: EditionLookup) -> EditionLookup:
    """``edition`` asked at most once (a failure is asked again)."""
    return functools.cache(edition)


def fetch_version(
    slot: FileSlot,
    update: UpdateMode | None,
    *,
    signal: SignalKind,
    fetch: Download,
    write_sidecar: WriteSidecar,
    version: VersionRef | None = None,
    probe: Probe | None = None,
    edition: EditionLookup | None = None,
    coverage: bool = False,
) -> VersionedFile:
    """Local version or download of one file: ``use_local`` + ``store_file``.

    ``signal="metadata"`` requires ``edition`` (the version label is
    ``VersionRef(edition().id, "edition")``, asked BEFORE the download: no
    version without an edition, D30); ``signal="index"`` takes ``version``
    or ``edition`` (the label of the unit's index record, labelled the same
    way, ADR-043); other signals require ``version``.
    A download goes into a private staging directory and becomes a version;
    a failure leaves no version and no staging directory. In a plain write
    (``output_dir``) it is the file in the output directory, with no label, no
    sidecar and no edition lookup: ``version``, ``edition``, ``probe`` and
    ``write_sidecar`` are not used.

    Raises
    ------
    ValidationError
        ``update="check"``, an unknown mode or a wrong ``version``/``edition``
        pair.
    DownloadError
        Download, edition, version or link failure; with ``"upgrade"`` also
        a failed probe or edition check.
    """
    validate_update(update)
    _check_label_args(signal, version, edition)
    lookup = memoized_edition(edition) if edition is not None else None
    local = use_local(slot, update, signal=signal, probe=probe, edition=lookup)
    if local is not None:
        return local
    if version is None and plain_of(slot.root) is None:
        assert lookup is not None  # _check_label_args
        version = VersionRef(lookup().id, "edition")
    staged = new_staging(slot)
    try:
        http = fetch(staged)
    except BaseException:
        discard_staging(staged, slot)
        raise
    return store_file(
        slot,
        staged,
        version=version,
        write_sidecar=write_sidecar,
        http=http,
        signal=signal,
        coverage=coverage,
    )


def inspect_version(
    slot: FileSlot,
    *,
    track: Track,
    unit: str,
    signal: SignalKind,
    source: str | None,
    fetch: Fetch | None,
    probe: Probe | None = None,
    edition: EditionLookup | None = None,
    available: tuple[str | None, dict[str, Any] | None] = (None, None),
) -> PlanItem:
    """Plan position of one file WITHOUT downloading (``--check``).

    ``missing`` without a local version; with a local version: ``http`` +
    ``probe`` -> ``current``/``newer`` (``unverifiable`` when the signals
    are not comparable), ``metadata`` -> ``current``/``newer`` by the
    edition (``unverifiable`` for a version not labelled by an edition),
    ``index`` + ``edition`` (the label of the unit's index record,
    ADR-043) -> the same comparison, ``index`` without an edition ->
    ``current`` (the caller selected the file by its record), ``none`` ->
    ``unverifiable``. A failed probe or edition, or a broken current version =
    ``check_failed``.
    ``available`` = ``(label, signal)`` of the source known to the caller
    (e.g. the LAZ tile record, the fields of an index record); with ``http``
    the signal is the probe's, with ``metadata`` ``(edition id, {"edition":
    id})``; with ``index`` + ``edition`` the label is the edition id.

    ``source`` is the registry key of the file's source and ``fetch`` what the caller
    knows of the URL whose bytes the file is, unchanged, ``None`` for a file Kartograf
    builds (`kartograf.download.plan.fetch_fields`); the ``Content-Length`` a probe
    read is the size of a ``fetch`` that has none. The position of a plain target asks
    nothing (no probe, no edition): it says what the caller knows.

    Raises
    ------
    ValidationError
        ``signal="metadata"`` without ``edition``.
    """
    if signal == "metadata" and edition is None:
        raise ValidationError(message("download.metadata_signal_needs_edition"))
    plain = plain_of(slot.root)
    if plain is not None:  # the position of a plain target: judged by `new_plan`
        file, why = fetch_fields(source, fetch)
        return PlanItem(
            track=track,
            segment="",
            hierarchy="",
            name=slot.name,
            unit=unit,
            local_label=None,
            local_sha256=None,
            available_label=None,
            available_signal=None,
            status="missing",
            action="write",
            path=plain.target(slot.name),
            source=source,
            fetch=file,
            fetch_reason=why,
        )
    lenient_store(slot.root)
    label, remote = available
    status: ItemStatus
    error: str | None = None
    local: LocalVersion | None = None
    try:
        local = local_version(slot)
        if signal == "http" and probe is not None:
            remote = probe()
            fetch = _sized(fetch, remote)
        elif signal == "metadata" and edition is not None:
            label = edition().id
            remote = {"edition": label}
        elif signal == "index" and edition is not None:
            label = edition().id
            remote = remote if remote is not None else {"edition": label}
    except DownloadError as e:  # a broken version too
        status, error = "check_failed", str(e)
    else:
        if local is None:
            status = "missing"
        elif signal == "http" and probe is not None:
            same = same_http_signal(http_signal_of(local), remote)
            status = "unverifiable" if same is None else "current" if same else "newer"
        elif signal == "metadata" or (signal == "index" and edition is not None):
            if local.label_source != "edition":
                status = "unverifiable"
            else:
                status = "current" if local.label == label else "newer"
        elif signal == "index":
            status = "current"
        else:
            status = "unverifiable"
    file, why = fetch_fields(source, fetch)
    return PlanItem(
        track=track,
        segment=slot.segment,
        hierarchy=slot.hierarchy,
        name=slot.name,
        unit=unit,
        local_label=local.label if local is not None else None,
        local_sha256=local.sha256 if local is not None else None,
        available_label=label,
        available_signal=remote,
        status=status,
        error=error,
        source=source,
        fetch=file,
        fetch_reason=why,
    )


def _sized(fetch: Fetch | None, signal: dict[str, Any] | None) -> Fetch | None:
    """Return ``fetch`` with the ``Content-Length`` of a probe when it has no size."""
    length = (signal or {}).get("content_length")
    if fetch is None or fetch.size_bytes is not None or not isinstance(length, int):
        return fetch
    return replace(fetch, size_bytes=length)
