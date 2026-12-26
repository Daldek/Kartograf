"""
Versioned store core (spec 3, 3.1; D17-D23).

Every downloaded file lives as an immutable version in
``<segment>/versions/<hierarchy>/<label>_<sha8>/<name>`` next to its version
sidecar ``<name>.meta.json``. Versions are published exclusively: the data
file by ``os.link`` (never overwrites, D18) and the sidecar by the caller's
exclusive writer, so concurrent writers of the same content (also from other
hosts on a shared volume) end in one version directory without locks. The
staging directory ``.incoming/<host>_<pid>_<token>/`` lies on the same file
system; leftovers older than ``STALE_AFTER_S`` are removed (D19).
"""

import contextlib
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import socket
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from kartograf import _clock
from kartograf.download.campaigns import AscCoverage, measure_coverage
from kartograf.exceptions import BrokenVersionError, DownloadError
from kartograf.interrupt import check_stop
from kartograf.messages import message, reason
from kartograf.sources.sidecar import file_digest
from kartograf.stored_names import moment_key

logger = logging.getLogger(__name__)

VERSIONS_DIR = "versions"
INCOMING_DIR = ".incoming"
STALE_AFTER_S = 24 * 3600

LabelSource = Literal["campaign", "edition", "downloaded"]
CommitStatus = Literal["new", "unchanged", "relabeled"]
VersionProblem = Literal[
    "no_data", "no_sidecar", "invalid_sidecar", "sha256_mismatch", "size_mismatch"
]

_READ_CHUNK = 1_048_576
_WRITING_S = 60  # how long the data file of a new version may wait for its sidecar
_MKDIR_ATTEMPTS = 5
_MKDIR_PAUSE_S = 0.005  # before the second attempt of ensure_dir, then doubled
_VERSION_DIR = re.compile(r".+_([0-9a-f]{8})")
_LABEL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# os.link failures meaning "this file system cannot hardlink" (D22).
_NO_HARDLINK = frozenset(
    code
    for code in (
        errno.EPERM,
        errno.EOPNOTSUPP,
        getattr(errno, "ENOTSUP", errno.EOPNOTSUPP),
        errno.EXDEV,
        errno.EMLINK,
    )
)

_warned: set[Path] = set()
_warned_lock = threading.Lock()


@dataclass(frozen=True)
class VersionRef:
    """Human label of a version and where it comes from (spec 3)."""

    label: str
    label_source: LabelSource

    def to_extra(self) -> dict[str, Any]:
        """``extra.version`` of the version sidecar."""
        return {"label": self.label, "label_source": self.label_source}

    @staticmethod
    def downloaded(now: datetime | None = None) -> "VersionRef":
        """Label of a source without a campaign or edition: UTC download date."""
        moment = (now or _clock.now()).astimezone(UTC)
        return VersionRef(moment.date().isoformat(), "downloaded")


@dataclass(frozen=True)
class ContentDigest:
    """Identity of a staged file from its single read (D20)."""

    sha256: str
    size_bytes: int
    coverage: float | None = None


@dataclass(frozen=True)
class Companion:
    """A file of a version that makes one whole with its data file (ADR-076).

    The ``.dbf`` of a shapefile: it stands beside the data file, has no sidecar of its
    own and is named, with its size and SHA-256, in ``extra.companions`` of the data
    file's.
    """

    name: str
    size_bytes: int
    sha256: str


def companions_of(meta: Mapping[str, Any]) -> tuple[Companion, ...]:
    """Return the companions a sidecar names; none in most.

    Raises
    ------
    ValueError, KeyError, TypeError
        ``extra.companions`` is not a list of files beside the data file.
    """
    rows = (meta.get("extra") or {}).get("companions") or ()
    found = tuple(Companion(r["name"], r["size_bytes"], r["sha256"]) for r in rows)
    if any(os.path.basename(item.name) != item.name for item in found):
        raise ValueError("a companion outside the directory of its data file")
    return found


@dataclass(frozen=True)
class LocalVersion:
    """A valid local version: data file plus a readable version sidecar."""

    path: Path
    label: str
    label_source: str
    sha256: str
    meta: dict[str, Any]

    @property
    def size_bytes(self) -> int:
        """Size of the data file: ``size_bytes`` of the sidecar, else the file's."""
        size = self.meta.get("size_bytes")
        if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
            return size
        return self.path.stat().st_size

    @property
    def companions(self) -> tuple[Companion, ...]:
        """The files that stand beside the data file and belong to it."""
        return companions_of(self.meta)


@dataclass(frozen=True)
class BrokenVersion:
    """A version directory whose data file or sidecar is missing or damaged."""

    directory: Path
    problem: VersionProblem

    @property
    def date(self) -> str:
        """The date its label begins with; ``""`` without one."""
        date = _LABEL_DATE.match(self.directory.name)
        return date.group(0) if date else ""

    @property
    def label(self) -> str:
        """The label in the name of the directory (``<label>_<sha8>``)."""
        return self.directory.name.rpartition("_")[0]


@dataclass(frozen=True)
class VersionCommit:
    """Outcome of ``commit_version``; ``path`` is the version data file.

    ``same_as``: for ``relabeled``, the label of the newest existing version
    with the same content (``version_key``); otherwise ``None``.
    """

    status: CommitStatus
    path: Path
    sha256: str
    size_bytes: int
    label: str
    same_as: str | None = None


def read_content(path: Path, *, ext: str, coverage: bool) -> ContentDigest:
    """sha256, size and optionally the valid-cell share of a staged file.

    D20: one read. ASC coverage is counted from the same chunks that feed the
    hash. A GeoTIFF is hashed first and its mask read by ``rasterio`` right
    after (the bytes are in the page cache). A measurement failure is not a
    download failure (spec 6): ``coverage`` is ``None`` and a warning logged.
    """
    digest = hashlib.sha256()
    size = 0
    counter = AscCoverage(path.name) if coverage and ext == ".asc" else None
    with open(path, "rb") as stream:
        while chunk := stream.read(_READ_CHUNK):
            digest.update(chunk)
            size += len(chunk)
            if counter is not None:
                counter.feed(chunk)
    share: float | None = None
    if coverage:
        try:
            share = (
                counter.result() if counter is not None else measure_coverage(path, ext)
            )
        except DownloadError as e:
            logger.warning(
                message(
                    "download.coverage_not_measured", name=path.name, error=reason(e)
                )
            )
    return ContentDigest(digest.hexdigest(), size, share)


def _host() -> str:
    return re.sub(r"[^A-Za-z0-9-]", "-", socket.gethostname()) or "host"


def ensure_dir(path: Path, *, exist_ok: bool = True) -> None:
    """``mkdir(parents=True)`` tolerating a concurrent cleanup.

    A failed first download removes the empty ``versions/.incoming`` tree
    up to the output directory (``fetch.py``); another worker creating a
    directory below the same parents may see a parent vanish between two
    ``mkdir`` calls (``FileNotFoundError``), on macOS be refused with ``EINVAL``
    while a parent is being removed (``OSError``, Invalid argument), or, on
    Windows, find it still being removed: a directory stays "delete pending"
    until its last handle closes, and creating it or a directory in it is denied
    meanwhile (``PermissionError``). The creation is retried after a pause that
    doubles each time (5 to 40 ms) — the cleanup only removes EMPTY directories,
    so it cannot win twice in a row against a writer that just created a child.
    A denial that lasts is raised by the last attempt.
    """
    for attempt in range(_MKDIR_ATTEMPTS):
        try:
            path.mkdir(parents=True, exist_ok=exist_ok)
            return
        except OSError as err:
            # FileExistsError: pathlib saw a parent created by another worker
            # and removed by the cleanup before its is_dir() check
            raced = isinstance(
                err, (FileNotFoundError, FileExistsError, PermissionError)
            )
            if not (raced or err.errno == errno.EINVAL):
                raise
            if attempt == _MKDIR_ATTEMPTS - 1:
                raise
            time.sleep(_MKDIR_PAUSE_S * 2**attempt)


def new_incoming_dir(versions_root: Path) -> Path:
    """Private staging directory ``<versions_root>/.incoming/<host>_<pid>_<token>``."""
    path = (
        Path(versions_root)
        / INCOMING_DIR
        / f"{_host()}_{os.getpid()}_{secrets.token_hex(4)}"
    )
    ensure_dir(path, exist_ok=False)
    return path


def _sidecar(data: Path) -> Path:
    return data.parent / f"{data.name}.meta.json"


def _warn_once(directory: Path, message: str) -> None:
    with _warned_lock:
        if directory in _warned:
            return
        _warned.add(directory)
    logger.warning(message)


def examine_version(
    directory: Path, name: str
) -> "LocalVersion | BrokenVersion | None":
    """Return what ``directory`` holds of ``name``: a version, a broken one, or none."""
    match = _VERSION_DIR.fullmatch(directory.name)
    if match is None:
        return None
    data, sidecar = directory / name, _sidecar(directory / name)
    # Asked before the data, which a writer publishes first: a version published in
    # between is then being written, never one without its data.
    described = sidecar.is_file()
    try:
        found = data.stat()
        size = found.st_size if stat.S_ISREG(found.st_mode) else None
    except OSError:
        size = None
    there = size is not None
    if not described:
        # The data of a version come first: without a sidecar it is being written now.
        writing = there and time.time() - directory.stat().st_mtime < _WRITING_S
        return BrokenVersion(directory, "no_sidecar") if there and not writing else None
    try:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        sha256 = meta["sha256"]
        version = meta["extra"]["version"]
        label, label_source = version["label"], version["label_source"]
        companions = companions_of(meta)
    except (OSError, ValueError, KeyError, TypeError):
        return BrokenVersion(directory, "invalid_sidecar")
    if not isinstance(sha256, str) or not sha256.startswith(match.group(1)):
        return BrokenVersion(directory, "sha256_mismatch")
    if not there:
        return BrokenVersion(directory, "no_data")
    if isinstance(meta.get("size_bytes"), int) and meta["size_bytes"] != size:
        return BrokenVersion(directory, "size_mismatch")
    for companion in companions:
        try:
            held = (directory / companion.name).stat().st_size
        except OSError:
            return BrokenVersion(directory, "no_data")
        if held != companion.size_bytes:
            return BrokenVersion(directory, "size_mismatch")
    return LocalVersion(data, str(label), str(label_source), sha256, meta)


def read_version(directory: Path, name: str) -> LocalVersion | None:
    """Return the version ``directory/name`` when valid (see ``scan_versions``)."""
    found = examine_version(directory, name)
    return found if isinstance(found, LocalVersion) else None


def scan_versions(
    versions_root: Path, name: str
) -> tuple[list[LocalVersion], list[BrokenVersion]]:
    """List the versions of ``name`` in one hierarchy directory, and the broken ones.

    A directory is a version only with both the data file and a readable version sidecar
    whose sha256 matches the ``_<sha8>`` suffix and whose size is that of the file, its
    companions there too with their sizes; one with either of them alone, or with a
    sidecar that does not fit, is broken. The bytes of the file are not read. Both by
    directory name.
    """
    root = Path(versions_root)
    try:
        entries = sorted(p for p in root.iterdir() if p.is_dir())
    except FileNotFoundError:
        return [], []
    valid: list[LocalVersion] = []
    broken: list[BrokenVersion] = []
    for directory in entries:
        found = examine_version(directory, name)
        if isinstance(found, LocalVersion):
            valid.append(found)
        elif found is not None:
            broken.append(found)
    return valid, broken


def list_versions(versions_root: Path, name: str) -> list[LocalVersion]:
    """List valid versions of ``name`` in one hierarchy directory, by directory name.

    A broken one is skipped (with one warning, `scan_versions`): which version is the
    current one says `current_version`.
    """
    valid, broken = scan_versions(versions_root, name)
    for version in broken:
        _warn_once(
            version.directory,
            message(
                "download.skipped_version",
                directory=version.directory,
                problem=version.problem,
            ),
        )
    return valid


def newest_or_broken(
    valid: Iterable[LocalVersion], broken: Iterable[BrokenVersion]
) -> LocalVersion | BrokenVersion | None:
    """Return the current one of the versions of a file, which may be a broken one.

    The newest valid version, unless a broken one may be newer: nobody can read when it
    was downloaded, so the date of its label decides, and one of the same day counts.
    """
    newest = newest_version(valid)
    suspects = sorted(broken, key=lambda version: version.date)
    if suspects and (newest is None or suspects[-1].date >= version_key(newest)[0]):
        return suspects[-1]
    return newest


def broken_error(version: BrokenVersion) -> BrokenVersionError:
    """Return the error of a command that needs the broken ``version`` (ADR-075)."""
    return BrokenVersionError(
        message(
            "download.broken_version",
            directory=version.directory,
            problem=version.problem,
        ),
        path=version.directory,
        problem=version.problem,
        hint=message("download.broken_version_hint", directory=version.directory),
    )


def pick_current(
    valid: Iterable[LocalVersion], broken: Iterable[BrokenVersion]
) -> LocalVersion | None:
    """Return the current version of a file (Nogat DAT-8.2); ``None`` without one.

    Raises
    ------
    BrokenVersionError
        The current version is broken: never an older one in its place.
    """
    current = newest_or_broken(valid, broken)
    if isinstance(current, BrokenVersion):
        raise broken_error(current)
    return current


def current_version(versions_root: Path, name: str) -> LocalVersion | None:
    """Return the current version of ``name`` in one hierarchy directory.

    Raises
    ------
    BrokenVersionError
        As ``pick_current``.
    """
    return pick_current(*scan_versions(versions_root, name))


def version_key(v: LocalVersion) -> tuple[str, str, str]:
    """Ordering of versions of one file ("newest").

    Campaign: ``(date, pzgik_date or "", source url)`` (ADR-028/030). Others:
    ``(date from the label or "", downloaded_at, sha256)``.
    """
    extra = v.meta.get("extra") or {}
    campaign = extra.get("campaign")
    if v.label_source == "campaign" and isinstance(campaign, dict):
        source = extra.get("source") or {}
        return (
            str(campaign.get("date") or ""),
            str(campaign.get("pzgik_date") or ""),
            str(source.get("url") or "") if isinstance(source, dict) else "",
        )
    date = _LABEL_DATE.match(v.label)
    return (
        date.group(0) if date else "",
        moment_key(v.meta.get("downloaded_at")),
        v.sha256,
    )


def newest_version(versions: Iterable[LocalVersion]) -> LocalVersion | None:
    """Return the newest version by ``version_key``; ``None`` for no versions.

    Equal keys (new content of the same campaign) — the later download wins.
    """
    return max(
        versions,
        key=lambda v: (version_key(v), moment_key(v.meta.get("downloaded_at"))),
        default=None,
    )


def _newest_mtime(path: Path) -> float:
    newest = path.stat().st_mtime
    for child in path.rglob("*"):
        newest = max(newest, child.lstat().st_mtime)
    return newest


def _clean_incoming(incoming: Path, limit: float, keep: Path | None = None) -> None:
    try:
        entries = list(incoming.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry == keep:
            continue
        try:
            if _newest_mtime(entry) >= limit:
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        except OSError:
            continue  # another process may be cleaning in parallel


def cleanup_stale(versions_root: Path, *, now: float | None = None) -> None:
    """Remove leftovers older than ``STALE_AFTER_S`` (D19).

    Staging entries in ``<versions_root>/.incoming/`` and EMPTY version
    directories in ``versions_root``; younger entries may belong to a live
    process on another host and are never touched.
    """
    root = Path(versions_root)
    limit = (time.time() if now is None else now) - STALE_AFTER_S
    _clean_incoming(root / INCOMING_DIR, limit)
    try:
        entries = list(root.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith(".") or _VERSION_DIR.fullmatch(entry.name) is None:
            continue
        try:
            empty = entry.is_dir() and not any(entry.iterdir())
            if empty and entry.stat().st_mtime < limit:
                entry.rmdir()
        except OSError:
            continue


def _discard(staged: Path) -> None:
    """Remove the staged file and its (now empty) private staging directory."""
    staged.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        staged.parent.rmdir()


def _fsync(path: Path) -> None:
    if sys.platform == "win32":
        # without O_BINARY Windows cuts a last byte 0x1A (Ctrl+Z), as every .dbf has
        flags = os.O_RDWR | os.O_BINARY
    else:
        flags = os.O_RDONLY
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def http_signal_of(v: LocalVersion) -> dict[str, Any] | None:
    """``extra.http`` of a version sidecar (``etag``, ``last_modified``, ...)."""
    extra = v.meta.get("extra")
    http = extra.get("http") if isinstance(extra, dict) else None
    return http if isinstance(http, dict) else None


def same_http_signal(
    local: dict[str, Any] | None, remote: dict[str, Any] | None
) -> bool | None:
    """Compare HTTP signals (plan 2/3 decision 2); ``None`` = not comparable.

    Both with ``etag``: equal ETags. Local without ``etag``: equal
    ``last_modified`` when both have it. ``content_length`` never counts
    (D28).
    """
    if not local or not remote:
        return None
    if local.get("etag") and remote.get("etag"):
        return bool(local["etag"] == remote["etag"])
    if (
        not local.get("etag")
        and local.get("last_modified")
        and remote.get("last_modified")
    ):
        return bool(local["last_modified"] == remote["last_modified"])
    return None


def _link_over(source: Path, target: Path) -> None:
    """Put a hardlink of ``source`` in place of the damaged file ``target``.

    In one step: another process that repairs the same version meets either file,
    never none.
    """
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
    os.link(source, tmp)
    try:
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)  # a rename onto the same file leaves it


def publish_companions(
    staged: Path, data: Path, companions: Iterable[Companion]
) -> list[Path]:
    """Link the companions from the staging directory beside the version file ``data``.

    Called before the sidecar is written, so a version with a sidecar has them all. A
    file already there with the wanted bytes stays; one with other bytes is of a broken
    version, whose repair this is, and is replaced. Returns the files this call created.
    """
    created: list[Path] = []
    try:
        for companion in companions:
            source, target = staged / companion.name, data.with_name(companion.name)
            _fsync(source)
            try:
                os.link(source, target)
            except FileExistsError:
                if file_digest(target)[0] == companion.sha256:
                    continue
                _link_over(source, target)
            created.append(target)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return created


def commit_version(
    staged: Path,
    versions_root: Path,
    name: str,
    version: VersionRef,
    digest: ContentDigest,
    write_sidecar: Callable[[Path, VersionRef, ContentDigest], None],
    *,
    signal: dict[str, Any] | None = None,
    related_roots: Iterable[Path] = (),
) -> VersionCommit:
    """Publish a staged file as a version of ``name`` (spec 3.1).

    Same sha256 as a valid version: ``unchanged`` when the label matches;
    a ``downloaded`` label is ``unchanged`` too when ``signal`` (the HTTP
    signal of this download) is ``None`` or equal to the ``extra.http`` of
    a version with that sha256 (``same_http_signal``). Otherwise — a new
    campaign/edition label or the same content under a new HTTP signal —
    the version gets its own directory hardlinked to the existing data,
    ``relabeled`` (D23; ``same_as`` = label of the newest such version).
    Without such a version in ``versions_root``, the hierarchy directories
    of related slots (``related_roots``: other editions of the same
    product, format and unit, ADR-042 D7) are searched the same way: a
    version of ``name`` with this sha256 there is linked, ``relabeled``
    with ``same_as`` = its label. New content: ``os.link`` publishes the data
    exclusively (D18); an existing target is compared by sha256:
    different = ``DownloadError``, equal with a sidecar = ``unchanged``
    (e.g. a second download on the same day), equal without = repair. A version stands
    for the staged bytes only when its files, read here, have those of its sidecar: a
    damaged file may keep its size. A target that is damaged so, or a broken version
    (``scan_versions``), is written again and ``new``: its file is replaced when its
    bytes are not those of the directory's name, then its sidecar (ADR-075). Until the
    new sidecar stands the version stays broken.

    ``write_sidecar(data, version, digest)`` must create ``<data>.meta.json``
    EXCLUSIVELY: ``FileExistsError`` means another writer published the
    sidecar first (``unchanged``); any other failure removes the data file
    created by this call and raises ``DownloadError``. The staged file is
    always removed. The caller puts ``signal`` into ``extra.http``.

    Raises
    ------
    DownloadError
        sha256 collision with an existing file, a file system without
        hardlinks (D22), or a failed sidecar.
    Stopped
        The thread belongs to a pool that is stopping (``kartograf.interrupt``):
        nothing is published and the staged file is left to the caller's cleanup.
    """
    check_stop()  # the point of no return: a stopping pool commits nothing
    root = Path(versions_root)
    limit = time.time() - STALE_AFTER_S
    cleanup_stale(root)
    if staged.parent.parent.name == INCOMING_DIR:
        _clean_incoming(staged.parent.parent, limit, keep=staged.parent)

    valid, broken = scan_versions(root, name)
    read: dict[tuple[int, int], str] = {}  # one read of a file and its hardlinks

    def altered(path: Path, sha256: str) -> bool:
        info = path.stat()
        key = (info.st_dev, info.st_ino)
        if key not in read:
            read[key] = file_digest(path)[0]
        return read[key] != sha256

    def damaged_file(version: LocalVersion) -> bool:
        if version.sha256 != digest.sha256:
            return False  # its bytes are not in hand: only its size is known
        return altered(version.path, version.sha256) or any(
            altered(version.path.with_name(item.name), item.sha256)
            for item in version.companions
        )

    current = newest_or_broken(valid, broken)
    same = [v for v in valid if v.sha256 == digest.sha256 and not damaged_file(v)]
    source = staged
    status: CommitStatus = "new"
    same_as: str | None = None
    if same:
        labelled = [v for v in same if v.label == version.label]
        if not labelled and version.label_source == "downloaded":
            labelled = [
                v
                for v in same
                if signal is None or same_http_signal(http_signal_of(v), signal)
            ]
        # a damaged current version: the file gets its own directory below
        if labelled and isinstance(current, LocalVersion) and not damaged_file(current):
            match = max(labelled, key=version_key)
            _discard(staged)
            return VersionCommit(
                "unchanged", match.path, digest.sha256, digest.size_bytes, match.label
            )
        identical = max(same, key=version_key)
        source, status, same_as = identical.path, "relabeled", identical.label
    else:
        related = [
            v
            for other in related_roots
            for v in list_versions(Path(other), name)
            if v.sha256 == digest.sha256 and not damaged_file(v)
        ]
        if related:
            identical = max(related, key=version_key)
            source, status, same_as = identical.path, "relabeled", identical.label
        else:
            _fsync(staged)

    vdir = root / f"{version.label}_{digest.sha256[:8]}"
    target = vdir / name
    created = False
    # data without a sidecar may be of another writer: its bytes are never replaced
    damaged = any(
        v.directory == vdir and v.problem != "no_sidecar" for v in broken
    ) or any(v.path == target and damaged_file(v) for v in valid)
    try:
        ensure_dir(vdir)
        if damaged and target.is_file():
            stored = file_digest(target)[0]
            if not stored.startswith(digest.sha256[:8]):
                _link_over(source, target)
        os.link(source, target)
        created = True
    except FileExistsError:
        existing = file_digest(target)[0]
        if existing != digest.sha256:
            _discard(staged)
            raise DownloadError(
                message(
                    "download.version_sha256_mismatch",
                    target=target,
                    existing_prefix=existing[:8],
                    downloaded_prefix=digest.sha256[:8],
                )
            ) from None
        if not damaged and _sidecar(target).exists():
            _discard(staged)
            return VersionCommit(
                "unchanged", target, digest.sha256, digest.size_bytes, version.label
            )
    except (OSError, NotImplementedError) as e:
        _discard(staged)
        with contextlib.suppress(OSError):
            vdir.rmdir()  # only when empty: created by this call
        if isinstance(e, NotImplementedError) or e.errno in _NO_HARDLINK:
            raise DownloadError(
                message(
                    "download.store_needs_hardlinks", target=target, error=reason(e)
                )
            ) from e
        raise DownloadError(
            message("download.version_save_failed", target=target, error=reason(e))
        ) from e
    _discard(staged)

    try:
        if damaged:
            _sidecar(target).unlink(missing_ok=True)
            created = False  # without a sidecar the version is broken, not gone
        write_sidecar(target, version, digest)
    except FileExistsError:
        return VersionCommit(
            "unchanged", target, digest.sha256, digest.size_bytes, version.label
        )
    except Exception as e:  # noqa: BLE001 — any failure invalidates the version
        if created:
            target.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                vdir.rmdir()
        if isinstance(e, DownloadError):
            raise
        raise DownloadError(
            message("download.sidecar_save_failed", target=target, error=reason(e))
        ) from e
    return VersionCommit(
        status, target, digest.sha256, digest.size_bytes, version.label, same_as
    )
