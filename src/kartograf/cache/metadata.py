"""
Metadata cache using SQLite for Kartograf.

This module provides the MetadataCache class that caches:
- Index (skorowidz) records (product/resolution/vertical CRS/sheet code -> metadata or
no coverage)
- TERYT code lookups (point -> TERYT, ``teryt_cache``) for BDOT10k provider
- Powiat TERYT codes of an EPSG:2180 area (``teryt_bbox_cache``, PRG WFS
  discovery; also an empty list = sea/abroad)
- Sheet index lookups (system + sheet code -> payload) for CUZK sheet providers
  (sheet_cache, fixed TTL of 30 days)
- Index areas of the availability report (``index_area_cache``: key built by
  the caller -> JSON payload: WFS index records with footprints, feature
  types, PRG land masks)
- Indexes of CUZK ATOM service feeds (``atom_cache``: feed key -> the
  ``ETag`` of the feed and its entries; ADR-042 D12) and the file a dataset
  feed named last (a key of its own -> the file; ADR-063 erratum 2)

The cache uses SQLite with WAL mode for concurrent access support and
supports time-based TTL for cache expiration. All reads and writes on the
shared Connection are serialized through a single threading.Lock: WAL mode
buys concurrency across separate processes/connections, not across threads
sharing one Connection (CPython caches prepared statements per Connection,
so unlocked concurrent reads on the same SQL text can return another key's
row - see the comment in MetadataCache.get_record()).

The database is opened lazily: constructing a MetadataCache, reading from
or querying stats of a missing database, clear() and close() never create
the file - only the first write (``set_*``) does.

The cache is only an accelerator, so its failure never blocks a download:
any ``sqlite3.Error`` while opening, reading or writing (a corrupted or
truncated file, no read permission, a lock held too long by another
process) switches the instance into a disabled state for the rest of its
life - reads are misses, writes are no-ops - and reports it exactly once
(``logger.warning`` or the ``on_disabled`` callback). With
``MetadataCache(strict=True)`` the same state raises ``CacheError`` instead
(on the failing call and on every later one).
"""

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from kartograf.exceptions import CacheError
from kartograf.messages import message

if TYPE_CHECKING:
    from kartograf.core.bbox import BBox

logger = logging.getLogger(__name__)

# Default TTL: 7 days in seconds
DEFAULT_TTL_SECONDS = 7 * 24 * 3600

# TTL for sheet_cache (the CZ sheet index is practically constant): 30 days.
SHEET_TTL_SECONDS = 30 * 24 * 3600


def is_lock_error(error: BaseException) -> bool:
    """Return True when ``error`` is SQLite's "database is locked" (busy) error.

    A lock is not damage: the file is fine, another process holds it longer
    than the connection timeout. The cache is disabled the same way, but the
    message does not suggest deleting the file.
    """
    return isinstance(error, sqlite3.OperationalError) and "locked" in str(error)


def is_unwritable_error(error: BaseException, path: Path) -> bool:
    """Return True when SQLite could not open, create or write the cache file.

    The cause is not damage of the file ``path``: a read-only directory or file,
    a full disk, a directory in place of the file, a file that cannot be created,
    a directory that cannot be made (the error then has the ``OSError`` as its
    cause). (A file that exists and cannot be opened, e.g. no read permission, is
    the unreadable one that ``cache clear`` removes.)
    """
    if not isinstance(error, sqlite3.OperationalError):
        return False
    if isinstance(error.__cause__, OSError):
        return True
    name = getattr(error, "sqlite_errorname", None) or ""
    if name.startswith("SQLITE_CANTOPEN"):
        return path.is_dir() or not path.exists()
    return name.startswith(("SQLITE_READONLY", "SQLITE_PERM", "SQLITE_FULL"))


class MetadataCache:
    """
    SQLite-based metadata cache for Kartograf.

    Caches lookup results to avoid repeated network requests for the same
    data. Tables: ``record_cache`` (skorowidz records), ``campaigns_cache``
    (campaign lists), ``teryt_cache`` (point -> powiat TERYT),
    ``teryt_bbox_cache`` (EPSG:2180 area -> powiat TERYT codes, PRG WFS),
    ``index_area_cache`` (availability report), ``atom_cache`` (ATOM service
    feed indexes with their ``ETag``, and the file a dataset feed named last) -
    all with the TTL (default 7 days) - and ``sheet_cache`` (CZ sheet index,
    SM5, fixed TTL of 30 days).
    ``refresh=True`` turns every read into a miss while writes still happen
    (CLI ``--force``), except for entries younger than ``refresh_ttl_seconds``.

    Parameters
    ----------
    db_path : str or Path
        Explicit path to the SQLite database file. The file and its directory
        are created by the first write, not by the constructor. The cache of
        the library and the CLI is ``kartograf.cache.defaults.default_cache_path()``,
        ``<cache_dir>/kartograf/metadata.db`` (DEV-18.2).
    ttl_seconds : int, optional
        Time-to-live for cache entries in seconds. Default is 7 days
        (604800 seconds). Entries older than TTL are considered stale.
        Does not apply to sheet_cache, which uses a separate fixed TTL of
        30 days (SHEET_TTL_SECONDS).
    refresh : bool, optional
        Refresh mode (E14, CLI ``--force``): every read
        (``get_record``/``get_campaigns``/``get_teryt``/
        ``get_teryts_for_bbox``/``get_sheet``/``get_index_area``/
        ``index_area_keys``/``get_atom_entries``) of an entry older than
        ``refresh_ttl_seconds`` is a miss, while writes
        work normally - a freshly fetched record (or a confirmed lack of
        coverage) replaces the old entry, so the next run WITHOUT ``--force``
        gets the new record. Default ``False``.
    on_disabled : callable, optional
        Called once with a user-facing message when the cache gets disabled
        by an SQLite error (see the module docstring). Default ``None`` =
        the message goes to ``logger.warning`` instead.
    strict : bool, optional
        Strict mode (A9): an SQLite error raises ``CacheError`` on the
        failing call and on every later call, instead of disabling the cache
        silently. ``on_disabled`` is still called once. Default ``False``.
        The management methods (``stats``, ``clear``, ``vacuum``,
        ``prune_expired``, ``close`` - it prunes first) raise too; the
        ``error`` property reports the state without raising.
        ``DownloadManager`` lets the ``CacheError`` through when downloading
        sequentially and records it as a failed sheet in the parallel pool.
    refresh_ttl_seconds : int, optional
        The TTL of refresh mode: an entry cached less than this many seconds
        ago is read even in refresh mode (``refresh=True`` and the connection
        ``open_cache`` opens for a check, an upgrade or a forced download),
        since asking the source again would give what it has just answered;
        an older entry is a miss there and stays for normal reads. For a
        caller that asks the source and acts on the answers right after with
        the same cache (``check_availability``, then ``check_command`` of one
        of its hints, ADR-056). Default ``0``: refresh mode reads nothing
        (``--check`` always asks the source).

    Examples
    --------
    >>> cache = MetadataCache("metadata.db")
    >>> cache.set_record("nmt", "1m", "EVRF2007", "N-34-130-D-d-2-4",
    ...                  {"no_coverage": True})
    >>> record = cache.get_record("nmt", "1m", "EVRF2007", "N-34-130-D-d-2-4")
    >>> cache.close()
    """

    def __init__(
        self,
        db_path: str | Path,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        refresh: bool = False,
        on_disabled: Callable[[str], None] | None = None,
        strict: bool = False,
        refresh_ttl_seconds: int = 0,
    ):
        self._refresh = refresh
        self._refresh_ttl_seconds = refresh_ttl_seconds
        self._on_disabled = on_disabled
        self._strict = strict
        # Message of the error that disabled the cache (for strict mode).
        self._error_message: str = ""
        # First SQLite error; once set, the cache is disabled (guarded by
        # _write_lock, so concurrent threads report it only once).
        self._error: sqlite3.Error | None = None
        self._db_path = Path(db_path)
        self._ttl_seconds = ttl_seconds
        self._write_lock = threading.Lock()
        # Opened lazily under _write_lock (see _connection()): constructing
        # the cache, reading a missing database, stats/clear/close never
        # create the file - only the first write does.
        self._conn: sqlite3.Connection | None = None

    @property
    def db_path(self) -> Path:
        """Path to the SQLite database file (it may not exist yet)."""
        return self._db_path

    @property
    def error(self) -> sqlite3.Error | None:
        """SQLite error that disabled the cache, or None while it works."""
        return self._error

    def _max_age(self, ttl: float) -> float:
        """Return the age below which an entry is read.

        The TTL of its table; in refresh mode at most ``refresh_ttl_seconds``
        (``0``: nothing is read).
        """
        return min(ttl, self._refresh_ttl_seconds) if self._refresh else ttl

    @contextmanager
    def _db_errors(self) -> Iterator[None]:
        """Turn an ``sqlite3.Error`` into the disabled state.

        Used inside ``_write_lock``; without ``strict`` the caller falls
        through to its "miss" return value after a suppressed error, in
        strict mode ``CacheError`` is raised.
        """
        try:
            yield
        except sqlite3.Error as e:
            message = self._disable(e)
            if self._strict:
                raise CacheError(message) from e

    def _disable(self, error: sqlite3.Error) -> str:
        """Disable the cache and report it once (caller holds ``_write_lock``).

        Returns the message describing why the cache is disabled.
        """
        if self._error is not None:
            return self._error_message
        self._error = error
        if self._conn is not None:
            with suppress(sqlite3.Error):
                self._conn.close()
            self._conn = None
        if is_lock_error(error):
            text = message("cache.cache_locked", db_path=self._db_path, error=error)
        elif is_unwritable_error(error, self._db_path):
            text = message(
                "cache.cache_unavailable", db_path=self._db_path, error=error
            )
        else:
            text = message("cache.cache_unreadable", db_path=self._db_path, error=error)
        self._error_message = text
        if self._on_disabled is not None:
            self._on_disabled(text)
        else:
            logger.warning(text)
        return text

    def _existing_connection(self) -> sqlite3.Connection | None:
        """Return the connection only if the database file already exists.

        Read and management paths (``get_*``, ``stats``, ``clear``,
        ``vacuum``, ``prune_expired``) use this: a missing file is not
        created and None is returned (a miss / an empty cache). The check is
        repeated on every call, so a file created later by another instance
        or process is picked up. Caller must hold ``_write_lock``.
        """
        if self._error is not None:
            if self._strict:
                raise CacheError(self._error_message)
            return None
        if self._conn is None and not self._db_path.exists():
            return None
        return self._connection()

    def _connection(self) -> sqlite3.Connection | None:
        """Return the shared connection, opening (and creating) it on first use.

        None when the cache is disabled; an open failure raises
        ``sqlite3.Error`` (turned into the disabled state by ``_db_errors``).

        Caller must hold ``_write_lock`` - this makes the check-and-open
        atomic, so two threads never open two connections. The directory of the
        file is made here (the default cache lives in the user cache directory,
        which need not exist yet); a directory that cannot be made is an
        ``sqlite3.OperationalError`` with the ``OSError`` as its cause, like a
        file that cannot be opened. Opening sets WAL mode and creates missing
        tables (also migrating an older database).
        """
        if self._error is not None:
            if self._strict:
                raise CacheError(self._error_message)
            return None
        if self._conn is not None:
            return self._conn
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise sqlite3.OperationalError(
                f"unable to open database file: {error}"
            ) from error
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        try:
            # Enable WAL mode for better concurrent read/write performance
            result = conn.execute("PRAGMA journal_mode=WAL").fetchone()
            if result is None or result[0].lower() != "wal":
                actual = result[0] if result else "unknown"
                logger.warning(f"Failed to enable WAL journal mode, got: {actual}")
            else:
                # A plan commits once a sheet and FULL syncs the disk each time (0.3 s
                # on a busy hard disk). In WAL mode NORMAL keeps the file whole; a
                # power cut may lose the last entries, which are asked for again.
                conn.execute("PRAGMA synchronous=NORMAL")
            self._create_tables(conn)
        except BaseException:
            conn.close()
            raise
        self._conn = conn
        logger.debug(f"MetadataCache opened at {self._db_path}")
        return conn

    @staticmethod
    def _create_tables(conn: sqlite3.Connection) -> None:
        """Create cache tables if they don't exist (caller holds the lock)."""
        conn.execute("DROP TABLE IF EXISTS url_cache")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS record_cache (
                godlo TEXT NOT NULL,
                resolution TEXT NOT NULL,
                vertical_crs TEXT NOT NULL,
                product TEXT NOT NULL,
                payload TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (godlo, resolution, vertical_crs, product)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS campaigns_cache (
                godlo TEXT NOT NULL,
                resolution TEXT NOT NULL,
                vertical_crs TEXT NOT NULL,
                product TEXT NOT NULL,
                payload TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (godlo, resolution, vertical_crs, product)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS teryt_cache (
                x REAL NOT NULL,
                y REAL NOT NULL,
                teryt TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (x, y)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS teryt_bbox_cache (
                min_x REAL NOT NULL,
                min_y REAL NOT NULL,
                max_x REAL NOT NULL,
                max_y REAL NOT NULL,
                teryts TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (min_x, min_y, max_x, max_y)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sheet_cache (
                system    TEXT NOT NULL,
                godlo     TEXT NOT NULL,
                payload   TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (system, godlo)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS index_area_cache (
                key       TEXT NOT NULL PRIMARY KEY,
                payload   TEXT NOT NULL,
                cached_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS atom_cache (
                feed      TEXT NOT NULL PRIMARY KEY,
                etag      TEXT,
                payload   TEXT NOT NULL,
                cached_at REAL NOT NULL
            )
            """
        )
        conn.commit()

    # =========================================================================
    # Record cache (for GugikProvider, GugikNmptProvider, GugikOrtoProvider)
    # =========================================================================

    def get_record(
        self,
        product: str,
        resolution: str,
        vertical_crs: str,
        sheet: str,
    ) -> dict[str, Any] | None:
        """Return the index record or None (missing/expired/refresh mode), 7-day TTL."""
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        # The lock also guards this read (not just writes): CPython caches a
        # prepared statement per Connection, keyed by SQL text, and reuses it
        # across threads. Two threads executing the same SQL text on this
        # shared `check_same_thread=False` connection concurrently can step
        # the same `sqlite3_stmt` and overwrite each other's bindings, which
        # returns another key's row (or raises). WAL mode only buys
        # concurrency across separate connections/processes, not across
        # threads sharing one connection. So execute+fetchone (and the
        # opportunistic DELETE below) must happen as a single critical
        # section, not just the writes.
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            cursor = conn.execute(
                """
                SELECT payload, cached_at FROM record_cache
                WHERE godlo=? AND resolution=? AND vertical_crs=? AND product=?
                """,
                (sheet, resolution, vertical_crs, product),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            payload, cached_at = row
            age = time.time() - cached_at
            if age >= self._ttl_seconds:
                logger.debug(f"Record cache expired for {sheet} ({product})")
                # Opportunistically delete the expired entry (same critical
                # section - threading.Lock is not reentrant).
                conn.execute(
                    """
                    DELETE FROM record_cache
                    WHERE godlo=? AND resolution=? AND vertical_crs=? AND product=?
                    """,
                    (sheet, resolution, vertical_crs, product),
                )
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds

            logger.debug(f"Record cache hit for {sheet} ({product})")
            result: dict[str, Any] = json.loads(payload)
            return result
        return None  # disabled by an SQLite error (_db_errors)

    def set_record(
        self,
        product: str,
        resolution: str,
        vertical_crs: str,
        sheet: str,
        payload: dict[str, Any],
    ) -> None:
        """Store the chosen record or confirmed no coverage after successful queries."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                """
                INSERT OR REPLACE INTO record_cache
                (godlo, resolution, vertical_crs, product, payload, cached_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    sheet,
                    resolution,
                    vertical_crs,
                    product,
                    json.dumps(payload, ensure_ascii=False),
                    time.time(),
                ),
            )
            conn.commit()
        logger.debug(f"Cached record for {sheet} ({product})")

    # =========================================================================
    # Campaigns cache (--all-campaigns, ADR-030 h)
    # =========================================================================

    def get_campaigns(
        self,
        product: str,
        resolution: str,
        vertical_crs: str,
        sheet: str,
    ) -> dict[str, Any] | None:
        """Return the sheet's campaigns or None (missing/expired/refresh mode).

        The cache entry lives 7 days.

        Key as in record_cache; `--min-year` is NOT part of the key.
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        # The lock covers the read too - see the comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            row = conn.execute(
                """
                SELECT payload, cached_at FROM campaigns_cache
                WHERE godlo=? AND resolution=? AND vertical_crs=? AND product=?
                """,
                (sheet, resolution, vertical_crs, product),
            ).fetchone()
            if row is None:
                return None

            payload, cached_at = row
            age = time.time() - cached_at
            if age >= self._ttl_seconds:
                logger.debug(f"Campaigns cache expired for {sheet} ({product})")
                conn.execute(
                    """
                    DELETE FROM campaigns_cache
                    WHERE godlo=? AND resolution=? AND vertical_crs=? AND product=?
                    """,
                    (sheet, resolution, vertical_crs, product),
                )
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds

            logger.debug(f"Campaigns cache hit for {sheet} ({product})")
            result: dict[str, Any] = json.loads(payload)
            return result
        return None  # disabled by an SQLite error (_db_errors)

    def set_campaigns(
        self,
        product: str,
        resolution: str,
        vertical_crs: str,
        sheet: str,
        payload: dict[str, Any],
    ) -> None:
        """Store the sheet's campaigns (newest first) or a confirmed no coverage."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                """
                INSERT OR REPLACE INTO campaigns_cache
                (godlo, resolution, vertical_crs, product, payload, cached_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    sheet,
                    resolution,
                    vertical_crs,
                    product,
                    json.dumps(payload, ensure_ascii=False),
                    time.time(),
                ),
            )
            conn.commit()
        logger.debug(f"Cached campaigns for {sheet} ({product})")

    # =========================================================================
    # TERYT cache (for Bdot10kProvider)
    # =========================================================================

    def get_teryt(self, x: float, y: float) -> str | None:
        """
        Get cached TERYT code for a point.

        Parameters
        ----------
        x : float
            X coordinate in EPSG:2180
        y : float
            Y coordinate in EPSG:2180

        Returns
        -------
        str or None
            Cached TERYT code if found and not expired, None otherwise
            (in ``refresh`` mode: None unless younger than ``refresh_ttl_seconds``)
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        # Lock guards the read too - see comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            cursor = conn.execute(
                "SELECT teryt, cached_at FROM teryt_cache WHERE x=? AND y=?",
                (x, y),
            )
            row = cursor.fetchone()
            if row is None:
                return None

            teryt, cached_at = row
            age = time.time() - cached_at
            if age >= self._ttl_seconds:
                logger.debug(f"TERYT cache expired for ({x}, {y})")
                # Opportunistically delete the expired entry (same critical
                # section - threading.Lock is not reentrant).
                conn.execute(
                    "DELETE FROM teryt_cache WHERE x=? AND y=?",
                    (x, y),
                )
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds

            logger.debug(f"TERYT cache hit for ({x}, {y}): {teryt}")
            found: str = teryt
            return found
        return None  # disabled by an SQLite error (_db_errors)

    def set_teryt(self, x: float, y: float, teryt: str) -> None:
        """
        Cache a TERYT code for a point.

        Parameters
        ----------
        x : float
            X coordinate in EPSG:2180
        y : float
            Y coordinate in EPSG:2180
        teryt : str
            TERYT code to cache
        """
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                """
                INSERT OR REPLACE INTO teryt_cache (x, y, teryt, cached_at)
                VALUES (?, ?, ?, ?)
                """,
                (x, y, teryt, time.time()),
            )
            conn.commit()
        logger.debug(f"Cached TERYT {teryt} for ({x}, {y})")

    def get_teryts_for_bbox(self, bbox: "BBox") -> list[str] | None:
        """Return the cached powiat TERYT codes of an EPSG:2180 area (or None).

        An empty list is a valid cached answer (no powiat: sea, abroad).
        In ``refresh`` mode None unless younger than ``refresh_ttl_seconds``.
        Lock guards the read too - see the comment in get_record().
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        key = (bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y)
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            row = conn.execute(
                "SELECT teryts, cached_at FROM teryt_bbox_cache "
                "WHERE min_x=? AND min_y=? AND max_x=? AND max_y=?",
                key,
            ).fetchone()
            if row is None:
                return None
            teryts, cached_at = row
            age = time.time() - cached_at
            if age >= self._ttl_seconds:
                logger.debug(f"TERYT area cache expired for {key}")
                # Same critical section - threading.Lock is not reentrant.
                conn.execute(
                    "DELETE FROM teryt_bbox_cache "
                    "WHERE min_x=? AND min_y=? AND max_x=? AND max_y=?",
                    key,
                )
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds
            logger.debug(f"TERYT area cache hit for {key}: {teryts}")
            return list(json.loads(teryts))
        return None  # disabled by an SQLite error (_db_errors)

    def set_teryts_for_bbox(self, bbox: "BBox", teryts: list[str]) -> None:
        """Cache the powiat TERYT codes of an EPSG:2180 area (also an empty list)."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                "INSERT OR REPLACE INTO teryt_bbox_cache "
                "(min_x, min_y, max_x, max_y, teryts, cached_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    bbox.min_x,
                    bbox.min_y,
                    bbox.max_x,
                    bbox.max_y,
                    json.dumps(list(teryts)),
                    time.time(),
                ),
            )
            conn.commit()
        logger.debug(f"Cached TERYT codes {teryts} for area {bbox}")

    # =========================================================================
    # Sheet cache (CZ sheet index: KladyMapovychListu)
    # =========================================================================

    def get_sheet(self, system: str, sheet: str) -> dict[str, Any] | None:
        """Return the decoded sheet payload or None (missing/expired).

        Lock guards the read too - see comment in get_record(). In
        ``refresh`` mode: None unless younger than ``refresh_ttl_seconds``.
        """
        max_age = self._max_age(SHEET_TTL_SECONDS)
        if self._refresh and max_age <= 0:
            return None
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            cursor = conn.execute(
                "SELECT payload, cached_at FROM sheet_cache WHERE system=? AND godlo=?",
                (system, sheet),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            payload, cached_at = row
            age = time.time() - cached_at
            if age >= SHEET_TTL_SECONDS:
                logger.debug(f"Sheet cache expired for {system}/{sheet}")
                # Same critical section - threading.Lock is not reentrant.
                conn.execute(
                    "DELETE FROM sheet_cache WHERE system=? AND godlo=?",
                    (system, sheet),
                )
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds
            logger.debug(f"Sheet cache hit for {system}/{sheet}")
            result: dict[str, Any] = json.loads(payload)
            return result
        return None  # disabled by an SQLite error (_db_errors)

    def set_sheet(self, system: str, sheet: str, payload: dict[str, Any]) -> None:
        """Store the sheet payload (JSON) under the key (system, sheet)."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                """
                INSERT OR REPLACE INTO sheet_cache
                (system, godlo, payload, cached_at) VALUES (?, ?, ?, ?)
                """,
                (system, sheet, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            conn.commit()
        logger.debug(f"Cached sheet {system}/{sheet}")

    # =========================================================================
    # Index area cache (availability report, ADR-041)
    # =========================================================================

    def get_index_area(self, key: str) -> object | None:
        """Return the cached payload of ``key`` or None (missing/expired/refresh).

        The caller builds the key (``"wfs|<endpoint>|<types>|<bbox in mm>"``
        -> the features of a WFS index answer, ``"wfs-types|<endpoint>"``,
        ``"prg-sea|<bbox in mm>"``); TTL as the records (``ttl_seconds``; in refresh
        mode ``refresh_ttl_seconds``).
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        # Lock guards the read too - see comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            row = conn.execute(
                "SELECT payload, cached_at FROM index_area_cache WHERE key=?", (key,)
            ).fetchone()
            if row is None:
                return None
            payload, cached_at = row
            age = time.time() - cached_at
            if age >= self._ttl_seconds:
                # Same critical section - threading.Lock is not reentrant.
                conn.execute("DELETE FROM index_area_cache WHERE key=?", (key,))
                conn.commit()
                return None
            if age >= max_age:
                return None  # refresh mode: older than refresh_ttl_seconds
            cached: object = json.loads(payload)
            return cached
        return None  # disabled by an SQLite error (_db_errors)

    def set_index_area(self, key: str, payload: object) -> None:
        """Store a JSON payload under ``key`` (replacing an older one)."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                "INSERT OR REPLACE INTO index_area_cache (key, payload, cached_at) "
                "VALUES (?, ?, ?)",
                (key, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            conn.commit()
        logger.debug(f"Cached index area {key[:80]}")

    def index_area_keys(self, prefix: str) -> list[str]:
        """Return the keys starting with ``prefix`` that ``get_index_area`` reads.

        Newest first, so a caller can find a cached answer that covers its own
        query (an area answer of a larger envelope) before asking the source.
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return []
        # Lock guards the read too - see comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return []
            rows = conn.execute(
                "SELECT key FROM index_area_cache WHERE substr(key, 1, ?) = ? "
                "AND cached_at > ? ORDER BY cached_at DESC",
                (len(prefix), prefix, time.time() - max_age),
            ).fetchall()
            return [str(key) for (key,) in rows]
        return []  # disabled by an SQLite error (_db_errors)

    # =========================================================================
    # ATOM feed cache (index of a CUZK ATOM service feed, ADR-042 D12; the file a
    # dataset feed named, ADR-063 erratum 2)
    # =========================================================================

    def get_atom_entries(
        self, feed: str
    ) -> tuple[str | None, dict[str, Any], bool] | None:
        """Return the stored index of a service feed: ``(etag, entries, fresh)``.

        ``fresh`` = younger than the TTL. An older index is returned too: its
        ``ETag`` revalidates it with a conditional GET (``304`` keeps it).
        ``None``: nothing stored, or in ``refresh`` mode an index older than
        ``refresh_ttl_seconds``.
        """
        max_age = self._max_age(self._ttl_seconds)
        if self._refresh and max_age <= 0:
            return None
        stored = self._atom_row(feed)
        if stored is None:
            return None
        etag, entries, age = stored
        if age >= max_age and self._refresh:
            return None
        return etag, entries, age < self._ttl_seconds

    def peek_atom_entries(
        self, feed: str
    ) -> tuple[str | None, dict[str, Any], bool] | None:
        """Return the stored entry of ``feed``, in refresh mode too.

        ``(etag, entries, fresh)`` as ``get_atom_entries``, ``fresh`` = younger than
        the TTL; ``None``: nothing stored. For a plan that may ask no source (the file
        of an ATOM feed in a plain check, ADR-063 erratum 2): it judges no version by
        the entry, it only names the URL the feed last gave.
        """
        stored = self._atom_row(feed)
        if stored is None:
            return None
        etag, entries, age = stored
        return etag, entries, age < self._ttl_seconds

    def _atom_row(self, feed: str) -> tuple[str | None, dict[str, Any], float] | None:
        """Return the ``ETag``, the entries and the age (s) of ``feed``, or None."""
        # Lock guards the read too - see comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return None
            row = conn.execute(
                "SELECT etag, payload, cached_at FROM atom_cache WHERE feed=?", (feed,)
            ).fetchone()
            if row is None:
                return None
            etag, payload, cached_at = row
            return etag, json.loads(payload), time.time() - cached_at
        return None  # disabled by an SQLite error (_db_errors)

    def set_atom_entries(
        self, feed: str, etag: str | None, entries: dict[str, Any]
    ) -> None:
        """Store the index of a service feed with its ``ETag`` (TTL from now)."""
        with self._write_lock, self._db_errors():
            conn = self._connection()
            if conn is None:
                return
            conn.execute(
                "INSERT OR REPLACE INTO atom_cache (feed, etag, payload, cached_at) "
                "VALUES (?, ?, ?, ?)",
                (feed, etag, json.dumps(entries, ensure_ascii=False), time.time()),
            )
            conn.commit()
        logger.debug(f"Cached ATOM feed index {feed[:80]} ({len(entries)} entries)")

    # =========================================================================
    # Management methods
    # =========================================================================

    def clear(self) -> None:
        """Delete all cached entries from all tables."""
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return
            conn.execute("DELETE FROM record_cache")
            conn.execute("DELETE FROM campaigns_cache")
            conn.execute("DELETE FROM teryt_cache")
            conn.execute("DELETE FROM teryt_bbox_cache")
            conn.execute("DELETE FROM sheet_cache")
            conn.execute("DELETE FROM index_area_cache")
            conn.execute("DELETE FROM atom_cache")
            conn.commit()
            logger.info("Cache cleared")

    def vacuum(self) -> None:
        """Reclaim unused space in the database file."""
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return
            conn.execute("VACUUM")
            logger.debug("Cache vacuumed")

    def stats(self) -> dict[str, Any]:
        """
        Return cache statistics.

        Returns
        -------
        dict
            Dictionary with keys:
            - record_count: number of cached index entries
            - campaign_count: number of cached campaign lists
            - teryt_count: number of cached TERYT entries: points
              (``teryt_cache``) and areas (``teryt_bbox_cache``)
            - sheet_count: number of cached sheet entries
            - index_area_count: number of cached index areas (availability
              report: index records, feature types, land masks)
            - atom_feed_count: number of cached ATOM feed entries (service feed
              indexes and the files dataset feeds named)
            - db_size_bytes: size of the database file in bytes
            - db_path: path to the database file
            - db_exists: whether the database file exists (it is created
              by the first write; until then all counts are 0)
            - error: ``str`` of the SQLite error that disabled the cache
              (counts are then 0), ``None`` while it works; without
              ``strict`` only - in strict mode the call raises
              ``CacheError`` instead
        """
        counts: tuple[int, ...] = (0, 0, 0, 0, 0, 0, 0)
        # Lock guards these reads too - see comment in get_record().
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                # Nothing cached yet - report zeros without creating the file.
                counts = (0, 0, 0, 0, 0, 0, 0)
            else:
                counts = tuple(
                    conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in (
                        "record_cache",
                        "campaigns_cache",
                        "teryt_cache",
                        "teryt_bbox_cache",
                        "sheet_cache",
                        "index_area_cache",
                        "atom_cache",
                    )
                )
        (
            record_count,
            campaign_count,
            teryt_points,
            teryt_areas,
            sheet_count,
            index_area_count,
            atom_feed_count,
        ) = counts
        teryt_count = teryt_points + teryt_areas

        db_exists = self._db_path.exists()
        db_size = self._db_path.stat().st_size if db_exists else 0

        return {
            "record_count": record_count,
            "campaign_count": campaign_count,
            "teryt_count": teryt_count,
            "sheet_count": sheet_count,
            "index_area_count": index_area_count,
            "atom_feed_count": atom_feed_count,
            "db_size_bytes": db_size,
            "db_path": str(self._db_path),
            "db_exists": db_exists,
            "error": None if self._error is None else str(self._error),
        }

    def prune_expired(self) -> int:
        """
        Delete all expired cache entries from all tables.

        Returns
        -------
        int
            Total number of entries deleted.
        """
        now = time.time()
        cutoff = now - self._ttl_seconds
        with self._write_lock, self._db_errors():
            conn = self._existing_connection()
            if conn is None:
                return 0
            conn.execute("DELETE FROM record_cache WHERE cached_at <= ?", (cutoff,))
            record_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DELETE FROM campaigns_cache WHERE cached_at <= ?", (cutoff,))
            campaign_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DELETE FROM teryt_cache WHERE cached_at <= ?", (cutoff,))
            teryt_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DELETE FROM teryt_bbox_cache WHERE cached_at <= ?", (cutoff,))
            teryt_deleted += conn.execute("SELECT changes()").fetchone()[0]
            sheet_cutoff = now - SHEET_TTL_SECONDS
            conn.execute(
                "DELETE FROM sheet_cache WHERE cached_at <= ?", (sheet_cutoff,)
            )
            sheet_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DELETE FROM index_area_cache WHERE cached_at <= ?", (cutoff,))
            area_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DELETE FROM atom_cache WHERE cached_at <= ?", (cutoff,))
            atom_deleted = conn.execute("SELECT changes()").fetchone()[0]
            conn.commit()
            total = (
                record_deleted
                + campaign_deleted
                + teryt_deleted
                + sheet_deleted
                + area_deleted
                + atom_deleted
            )
            if total > 0:
                logger.debug(
                    f"Pruned {total} expired entries ({record_deleted} Record, "
                    f"{campaign_deleted} Campaigns, {teryt_deleted} TERYT, "
                    f"{sheet_deleted} Sheet, {area_deleted} Index area, "
                    f"{atom_deleted} ATOM feed)"
                )
            deleted: int = total
            return deleted
        return 0  # disabled by an SQLite error (_db_errors)

    def close(self) -> None:
        """Close the database connection, pruning expired entries first."""
        if self._conn:
            self.prune_expired()
        # prune_expired() may have disabled the cache (connection closed).
        with self._write_lock:
            if self._conn is not None:
                with suppress(sqlite3.Error):
                    self._conn.close()
                self._conn = None
                logger.debug("MetadataCache closed")

    def __del__(self) -> None:
        """Ensure database connection is closed on garbage collection."""
        # No imports and no exceptions: at interpreter shutdown
        # sys.meta_path can be None (an import in __del__ raised ImportError).
        try:
            conn = getattr(self, "_conn", None)
            if conn is not None:
                conn.close()
        except Exception:  # noqa: BLE001, S110 - a finalizer must not raise
            pass

    def __repr__(self) -> str:
        """Return the constructor-like text of the cache."""
        return (
            f"MetadataCache(db_path={self._db_path!r}, ttl_seconds={self._ttl_seconds})"
        )
