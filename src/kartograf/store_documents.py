"""
The store readers as JSON documents (ADR-045, spec 5.4.10).

``describe_store`` (``kartograf-store-overview/1``), ``list_store_entries``
(``kartograf-store-entries/1``) and ``read_store_sidecar``
(``kartograf-store-sidecar/1``) wrap the streaming readers of
``kartograf.store`` (``list_segments``, ``iter_store``, ``read_sidecar``,
unchanged) in documents for callers that need one JSON answer, e.g. an agent
over MCP. Nothing is written and no data file is opened.

The listing of entries is bounded: ``segment`` and ``limit`` are required, and
the document says whether more entries followed (``truncated``). A full scan of
a store with tens of thousands of versions is an answer for a program (use
``iter_store``), not for a model.

Raises
------
ValidationError
    A wrong argument (``option``: ``segment``, ``units``, ``limit``).
NotFoundError
    ``root`` does not exist (a missing store is not an empty one).
OSError
    ``root`` cannot be listed.
InvalidSidecarError
    ``read_store_sidecar``: the sidecar is missing, unreadable or of another
    schema (``path`` attribute).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from kartograf.config import resolve_root
from kartograf.download.arguments import require_int
from kartograf.exceptions import NotFoundError, ValidationError, missing_file
from kartograf.marker import MARKER, is_replica
from kartograf.messages import message
from kartograf.notices import NOT_A_STORE, Notice
from kartograf.serialization import Document, EncodeContext
from kartograf.store import (
    SegmentInfo,
    Sidecar,
    StoreEntry,
    describe_segment,
    iter_store,
    list_segments,
    read_sidecar,
    sidecar_path,
    with_current,
)


@dataclass(frozen=True)
class StoreOverview(Document):
    """The segments of a store (``kartograf-store-overview/1``).

    Attributes
    ----------
    root : Path
        The ``data/`` directory that was listed (absolute in JSON).
    segments : tuple of SegmentInfo
        Every ``<product>/<variant>`` directory, sorted, with the registered
        source and a human name (``known=False`` for a directory no
        descriptor produces).
    replica : bool
        ``True`` for a read-only copy of a store (``kartograf-replica.json`` in its
        root): nothing writes to it.
    notices : tuple of Notice
        ``not_a_store``: the directory has files of something else.
    """

    SCHEMA = "kartograf-store-overview/1"

    root: Path
    segments: tuple[SegmentInfo, ...]
    replica: bool
    notices: tuple[Notice, ...] = ()


@dataclass(frozen=True)
class StoreEntries(Document):
    """The first ``limit`` entries of one segment (``kartograf-store-entries/1``).

    Attributes
    ----------
    root : Path
        The ``data/`` directory that was read (absolute in JSON).
    segment : str
        The ``<product>/<variant>`` segment.
    units : tuple of str, optional
        The units asked for (``iter_store(units=...)``); ``None`` = the whole
        segment.
    limit : int
        The most entries returned.
    truncated : bool
        ``True`` when the segment (or the units) had entries beyond ``limit``.
    entries : tuple of StoreEntry
        Files and problems in the order of ``iter_store``, each saying whether it is
        the current version of its file (``current``); their ``sidecar`` has no
        ``raw`` in JSON (``read_store_sidecar`` returns the whole sidecar of one
        file).
    """

    SCHEMA = "kartograf-store-entries/1"

    root: Path
    segment: str
    units: tuple[str, ...] | None
    limit: int
    truncated: bool
    entries: tuple[StoreEntry, ...]

    def prepare_context(self, ctx: EncodeContext) -> None:
        """Omit the raw sidecar from the encoded document."""
        ctx.omit = ctx.omit | {("Sidecar", "raw")}


@dataclass(frozen=True)
class StoreSidecar(Document):
    """The metadata of one store file (``kartograf-store-sidecar/1``).

    Attributes
    ----------
    path : Path
        The path that was read, as given (absolute in JSON).
    sidecar : Sidecar
        All fields, with ``raw``; ``sidecar.schema`` is always
        ``kartograf-meta/1``.
    """

    SCHEMA = "kartograf-store-sidecar/1"

    path: Path
    sidecar: Sidecar


def describe_store(root: str | Path | None = None) -> StoreOverview:
    """List the segments of the store with their registered sources.

    Parameters
    ----------
    root : str or Path, optional
        The store root (not its parent). Default: the store root of the settings
        (``store_root()``, DEV-19.2).

    Returns
    -------
    StoreOverview
        One ``SegmentInfo`` per segment; an empty store has no segments. A directory
        without a marker none of whose segments Kartograf knows is answered with the
        notice ``not_a_store``: its ``<a>/<b>`` directories are no data of a store.

    Raises
    ------
    NotFoundError
        ``root`` does not exist.
    OSError
        ``root`` cannot be listed.
    """
    store = _existing(resolve_root(root))
    segments = tuple(describe_segment(name) for name in list_segments(store))
    replica = is_replica(store)
    notices: tuple[Notice, ...] = ()
    if (
        segments
        and not replica
        and not any(info.known for info in segments)
        and not (store / MARKER).is_file()
    ):
        text = message("store.not_a_store", root=store, marker=MARKER)
        notices = (Notice("warning", NOT_A_STORE, text),)
    return StoreOverview(store, segments, replica, notices)


def _existing(root: Path) -> Path:
    """Return the store root, which has to exist."""
    if not root.exists():
        raise NotFoundError(
            message("store.root_missing", root=root),
            reason="path_missing",
            path=root,
            option="root",
            hint=message("store.root_missing_hint"),
        )
    return root


def list_store_entries(
    root: str | Path | None = None,
    *,
    segment: str,
    units: Iterable[str] | None = None,
    limit: int,
) -> StoreEntries:
    """Read the first ``limit`` entries of one segment of the store.

    Parameters
    ----------
    root : str or Path, optional
        The store root (not its parent). Default: the store root of the settings.
    segment : str
        ``<product>/<variant>`` (``describe_store`` lists them); required.
    units : iterable of str, optional
        Only these units of ``segment``: exact names as in
        ``iter_store(units=...)`` (a sheet code, ``teryt/<code>``,
        ``country/<code>``, the ``sidecar.unit`` of an entry...), not prefixes.
    limit : int
        The most entries to return, at least 1; required.

    Returns
    -------
    StoreEntries
        At most ``limit`` entries; ``truncated`` tells whether more followed
        (one more entry is read to know, nothing beyond it).

    Raises
    ------
    ValidationError
        ``segment`` or ``limit`` missing, ``segment`` not a ``<product>/<variant>``
        string, ``units`` a string, a malformed or reserved unit, ``limit`` not an
        integer >= 1.
    NotFoundError
        ``root`` does not exist.
    OSError
        ``root`` cannot be listed.
    """
    missing = [
        name
        for name, value in (("segment", segment), ("limit", limit))
        if value is None
    ]
    if missing:
        raise ValidationError(
            message("store.list_options_required", options=missing),
            option=missing[0] if len(missing) == 1 else None,
            options=missing if len(missing) > 1 else None,
            reason="missing_option",
        )
    require_int(limit, "limit")
    if limit < 1:
        raise ValidationError(
            message("store.limit_at_least_one", limit=limit), option="limit"
        )
    if not isinstance(segment, str):
        raise ValidationError(
            message("store.segment_required", segment=segment),
            option="segment",
            reason="missing_option",
        )
    # A string is passed through unchanged: iter_store rejects it by name.
    scoped = units if units is None or isinstance(units, str) else tuple(units)
    store = _existing(resolve_root(root))
    found = tuple(islice(iter_store(store, segment=segment, units=scoped), limit + 1))
    return StoreEntries(
        store,
        segment,
        None if scoped is None else tuple(scoped),
        limit,
        len(found) > limit,
        with_current(store, found[:limit]),
    )


def read_store_sidecar(data_file: str | Path) -> StoreSidecar:
    """Read the sidecar of one store file (all fields, with the raw JSON).

    Parameters
    ----------
    data_file : str or Path
        A data file (its ``<name>.meta.json`` is read) or the sidecar itself.

    Returns
    -------
    StoreSidecar
        The typed ``Sidecar`` as ``kartograf.read_sidecar`` returns it.

    Raises
    ------
    NotFoundError
        Neither ``data_file`` nor its sidecar exists.
    InvalidSidecarError
        The sidecar is missing, unreadable or of another schema (``path``).
    """
    path = Path(data_file)
    # the sidecar outlives its data file: it is what remains of a deleted version
    if not path.exists() and not sidecar_path(path).exists():
        raise missing_file(path, "data_file")
    return StoreSidecar(path, read_sidecar(path))
