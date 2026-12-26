"""
Custom exceptions for Kartograf.

This module defines the core custom exceptions of the Kartograf package
(coordinate transformation errors live in ``kartograf.transform.crs``:
``TransformError``, ``TransformUnavailableError``). All of them inherit from
KartografError for easy catching of package-specific errors.

Every class carries machine-readable facts next to its message (ERR §3, AGI-4.3):
a ``code`` from the shared Nogat error registry (defined in the ``__dict__`` of
EVERY class, never inherited silently), the project-specific ``reason`` that
refines it (``details.reason``, snake_case English), the ``exit_code`` the registry
gives the code, an optional ``hint`` set where the error is raised and the
``details`` of the attributes listed in ``DETAIL_FIELDS``.
``kartograf.error_report.error_report`` turns an exception into the
``kartograf-error/1`` document.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, ClassVar

from kartograf._errors import BY_CODE
from kartograf._install import install_command
from kartograf.messages import Lang, localize, message
from kartograf.serialization import encode


def registry_exit_code(code: str) -> int | None:
    """Return the exit code the Nogat error registry gives ``code``.

    ``None`` for a code of the REST interface alone (``rate_limited``,
    ``method_not_allowed``): only ``kartograf server`` answers it, and no command
    line ends with it.

    Raises
    ------
    ValueError
        The code is not in the registry.
    """
    entry = BY_CODE.get(code)
    if entry is None:
        raise ValueError(f"{code!r} is not a code of the error registry")
    return entry.exit_code


class KartografError(Exception):
    """
    Base exception for all Kartograf errors.

    All custom exceptions in this package inherit from this class,
    allowing users to catch all Kartograf-specific errors with a single except clause.

    Attributes
    ----------
    code : str
        Registry code (``validation_error``, ``no_data``, ...); class attribute,
        defined by every class itself.
    reason : str, optional
        Project-specific refinement of ``code`` (``invalid_sheet_code``,
        ``no_coverage``), reported as ``details.reason``: a class attribute of a
        class that has one reason, the ``reason`` argument of a class that has
        several (``ConflictError``).
    exit_code : int or None
        Exit code of the CLI for this error: the registry's exit code of ``code``
        (set when the class is created); ``None`` for a code of the REST interface
        alone (``rate_limited``, ``method_not_allowed``).
    DETAIL_FIELDS : tuple[str, ...]
        Names of the instance attributes reported by ``details()``.
    DEFAULT_HINT : str, optional
        Hint of the class when the instance has none.
    hint : str, optional
        Hint set where the error is raised (ASCII, one line).

    Examples
    --------
    >>> try:
    ...     # some kartograf operation
    ...     pass
    ... except KartografError as e:
    ...     print(f"Kartograf error: {e}")
    """

    code: ClassVar[str] = "internal_error"
    reason: str | None = None
    exit_code: ClassVar[int | None] = registry_exit_code("internal_error")
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ()
    DEFAULT_HINT: ClassVar[str | None] = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Give the class the exit code of its registry ``code``."""
        super().__init_subclass__(**kwargs)
        cls.exit_code = registry_exit_code(cls.code)

    def __init__(
        self,
        *args: object,
        hint: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(*args)
        self.hint = hint
        if reason is not None:
            self.reason = reason

    def localized(self, lang: Lang) -> str:
        """Return the text of the exception in ``lang``.

        Parameters
        ----------
        lang : {"en", "pl"}
            The language of the person who reads it (``--lang`` of the CLI).

        Returns
        -------
        str
            The message of the catalog (``kartograf.messages``) the exception was
            raised with, rendered in ``lang``; any other text as it is.
        """
        first = self.args[0] if len(self.args) == 1 else None
        return localize(first, lang) if isinstance(first, str) else str(self)

    def details(self) -> dict[str, object]:
        """Return ``reason`` and the attributes of ``DETAIL_FIELDS`` as JSON values.

        Empty values (``None``, empty text or collection) are left out;
        the others go through the encoder of ``kartograf.serialization``
        (tuples to lists, paths to absolute strings). ``reason`` comes first.
        """
        details: dict[str, object] = {}
        if self.reason is not None:
            details["reason"] = self.reason
        for name in self.DETAIL_FIELDS:
            value = getattr(self, name, None)
            empty = value is None or (
                isinstance(value, str | tuple | list | dict | frozenset | set)
                and not value
            )
            if not empty:
                details[name] = encode(value)
        return details


def _names(value: Sequence[str] | None, argument: str) -> tuple[str, ...] | None:
    """Return a sequence of names as a tuple (a bare string is a mistake)."""
    if value is None:
        return None
    if isinstance(value, str):
        raise TypeError(f"{argument} must be a sequence of names, not a str")
    return tuple(value)


class ValidationError(KartografError):
    """
    Error validating input data.

    Raised when input data fails validation checks,
    such as invalid coordinate system or unsupported scale.

    Attributes
    ----------
    option : str, optional
        Name of the API argument the error is about (``vertical_crs``; the
        argument name, not the CLI flag).
    options : tuple[str, ...], optional
        Arguments in conflict or from which one is required
        (``("sheet", "bbox")``).
    allowed : tuple[str, ...], optional
        Allowed values of ``option``.
    reason : str
        ``invalid_input`` unless the raising code names another one for the
        instance (``exclusive_options``, ``store_only_option``; ADR-054);
        ``not_allowed`` for an ``option`` with its ``allowed`` values.

    Examples
    --------
    >>> raise ValidationError("Invalid sheet system: '1965'. Must be '1992' or '2000'")
    >>> raise ValidationError(
    ...     "wrong sheet system", option="sheet_system", allowed=("1992", "2000")
    ... )
    """

    code = "validation_error"
    reason = "invalid_input"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("option", "options", "allowed")

    def __init__(
        self,
        message: str,
        *,
        option: str | None = None,
        options: Sequence[str] | None = None,
        allowed: Sequence[str] | None = None,
        hint: str | None = None,
        reason: str | None = None,
    ) -> None:
        if reason is None and option is not None and allowed is not None:
            # a class with a reason of its own keeps it
            reason = "not_allowed" if self.reason == "invalid_input" else None
        super().__init__(message, hint=hint, reason=reason)
        self.option = option
        self.options = _names(options, "options")
        self.allowed = _names(allowed, "allowed")


class UsageError(ValidationError):
    """Wrong use of a command.

    An unknown command or flag, a flag given twice, a value outside the allowed
    choices: ``reason`` says which (``unknown_command``, ``unknown_option``,
    ``repeated_option``, ``wrong_type``, ``out_of_range``, ``not_allowed``,
    ``exclusive_options``, else ``usage``).

    Raised by the parser of the command catalog (``parse_command``, the CLI in
    the ``--json`` mode). A subclass of ``ValidationError``: wrong use is
    invalid input, so ``except ValidationError`` catches it too.

    Attributes
    ----------
    command : str, optional
        Catalog id of the command whose line was wrong (``elevation download``),
        when the line named one that the parser knows: ``error_report`` takes
        the example of the hint from it.
    flag : str, optional
        The flag as it is typed (``--vertical-crs``).
    """

    code = "validation_error"
    reason = "usage"
    DETAIL_FIELDS = (*ValidationError.DETAIL_FIELDS, "flag")
    DEFAULT_HINT = message("errors.usage_default_hint")

    def __init__(
        self,
        message: str,
        *,
        command: str | None = None,
        option: str | None = None,
        options: Sequence[str] | None = None,
        allowed: Sequence[str] | None = None,
        hint: str | None = None,
        flag: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(
            message,
            option=option,
            options=options,
            allowed=allowed,
            hint=hint,
            reason=reason,
        )
        self.command = command
        self.flag = flag


class ParseError(ValidationError):
    """
    Error parsing sheet code string.

    Raised when a sheet code string cannot be parsed due to invalid format,
    unknown scale, a value outside the nomenclature range, or other parsing
    issues. A subclass of ``ValidationError`` (0.7.1): a bad sheet code is
    invalid input, so ``except ValidationError`` catches it too.

    Examples
    --------
    >>> raise ParseError("Invalid sheet code format: 'ABC-123'")
    """

    code = "validation_error"
    reason = "invalid_sheet_code"
    DEFAULT_HINT = message("errors.parse_default_hint")


class ConfigError(ValidationError):
    """
    The user settings cannot be used (DEV-18.1).

    Raised by ``kartograf.config.check_config`` for a ``nogat.toml`` that is
    unreadable, not UTF-8 text, not valid TOML or has a section that is not a
    table (or that ``NOGAT_CONFIG`` names but is missing), and for a setting
    whose value is not valid (``lang`` other than ``pl`` or ``en``), and for a
    credential that stands in the environment or in a key file that cannot be
    used (DEV-13.1). A subclass of ``ValidationError``: settings that cannot be
    used are invalid input, so ``except ValidationError`` catches it too.
    ``kartograf config show`` reports a problem of ``nogat.toml`` without raising.

    Attributes
    ----------
    reason : str
        ``invalid_config``; of a key file the reason Tuga gives
        (``credential_in_environment``, ``key_file_open``, ``key_file_malformed``, ...).
    path : Path, optional
        The settings file, or the key file, that cannot be used.
    value : str, optional
        The value of ``option`` that is not valid; never a key.

    Examples
    --------
    >>> raise ConfigError("nogat.toml is not UTF-8 text", option="NOGAT_CONFIG")
    """

    code = "validation_error"
    reason = "invalid_config"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("option", "value", "allowed", "path")
    DEFAULT_HINT = message("errors.config_default_hint")

    def __init__(
        self,
        message: str,
        *,
        option: str | None = None,
        path: Path | None = None,
        value: str | None = None,
        allowed: Sequence[str] | None = None,
        hint: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(message, option=option, allowed=allowed, hint=hint)
        self.path = path
        self.value = value
        if reason is not None:
            self.reason = reason


class DownloadError(KartografError):
    """
    Error downloading data from provider.

    Raised when data cannot be downloaded from the provider service,
    including network errors, HTTP errors, and timeout errors.

    Attributes
    ----------
    sheet : str, optional
        The sheet code that was being downloaded when the error occurred.
    status_code : int, optional
        HTTP status code if applicable.

    Examples
    --------
    >>> raise DownloadError("Failed to download N-34-130-D: Connection timeout")
    """

    code = "source_unavailable"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("sheet", "status_code")

    def __init__(
        self,
        message: str,
        sheet: str | None = None,
        status_code: int | None = None,
        *,
        hint: str | None = None,
        reason: str | None = None,
    ):
        super().__init__(message, hint=hint, reason=reason)
        self.sheet = sheet
        self.status_code = status_code


class NoCoverageError(DownloadError):
    """
    The source has no data for the requested sheet.

    Raised when every index (skorowidz) layer answered and none of them
    contains the sheet — a state of the data, not a transport failure:
    retrying will not help. Raster builders (PL cutout, ADR-027 errata 1,
    2026-09-28) treat it as nodata; every other DownloadError stays fatal.

    Attributes
    ----------
    hints : tuple[str, ...]
        User-facing hints (e.g. ``use --scale 1:2000``), the same texts the
        message contains after the period; empty when there are none.
    reason : str
        ``no_coverage``; ``skipped_incomplete`` when the sheets of a plain write
        (``output_dir``) all lack a full flight in the year range (ADR-054 decision 5).
    """

    code = "no_data"
    reason = "no_coverage"
    DETAIL_FIELDS = ("sheet", "status_code", "hints")

    def __init__(
        self,
        message: str,
        sheet: str | None = None,
        status_code: int | None = None,
        hints: tuple[str, ...] = (),
        *,
        hint: str | None = None,
        reason: str | None = None,
    ):
        super().__init__(
            message, sheet=sheet, status_code=status_code, hint=hint, reason=reason
        )
        self.hints = tuple(hints)


class YearRangeError(DownloadError):
    """
    Data exists, but not in the requested year range — raised before any download.

    Attributes
    ----------
    sheets : dict[str, tuple[int, ...]]
        Sheet code (LAZ: tile sheet code) -> every year the source has for it
        (ascending); only the conflicting sheets. Empty when the whole LAZ service
        has no such year: the message lists the years it has.
    min_year, max_year : int or None
        The requested range (closed; ``None`` = open side).
    hints : tuple[str, ...]
        Flag suggestions, the same texts as the message's ``Podpowiedz:`` line;
        empty when none applies.
    """

    code = "no_data"
    reason = "year_out_of_range"
    DETAIL_FIELDS = ("sheets", "min_year", "max_year", "hints")

    def __init__(
        self,
        message: str,
        *,
        sheets: Mapping[str, tuple[int, ...]],
        min_year: int | None,
        max_year: int | None,
        hints: tuple[str, ...] = (),
        hint: str | None = None,
    ):
        super().__init__(message, hint=hint)
        self.sheets = dict(sheets)
        self.min_year = min_year
        self.max_year = max_year
        self.hints = tuple(hints)


class ResolutionMismatchError(DownloadError):
    """The downloaded grid has another cell size than its index record declares.

    Raised before the file enters the store or the output directory (ADR-060):
    the ``.asc`` header (``cellsize``, or ``dx``/``dy``) or the GeoTIFF transform
    gives the cell size, and it differs from ``resolution_m`` of the index record
    by more than 1 mm (GUGiK serves 1 m grids under records of the NMT 5 m index).
    Nothing is written for the flight: no version, no link, no sidecar, no plain
    file. A data state of the source, so ``data_error``, not ``source_unavailable``:
    retrying the same flight does not help, another flight (``--year``,
    ``--max-year``) does. A PL cutout (``--cutout``) raises it too, when the heights
    of GUGiK's WCS repeat a coarser grid than the one asked for: ``declared_m`` is the
    grid asked for, and the sheets of the area are the way to it.

    Attributes
    ----------
    sheet : str or None
        The sheet code of the file; ``None`` for a cutout.
    campaign : str or None
        The flight as the store names it (``<date>_<id>``); ``None`` when the record
        does not give it.
    url : str
        The URL of the file.
    declared_m : float
        ``resolution_m`` of the index record.
    found_m : float
        The cell size of the file that differs from it.
    """

    code = "data_error"
    reason = "resolution_mismatch"
    DETAIL_FIELDS = ("sheet", "campaign", "url", "declared_m", "found_m")

    def __init__(
        self,
        message: str,
        *,
        sheet: str | None,
        campaign: str | None,
        url: str,
        declared_m: float,
        found_m: float,
        hint: str | None = None,
    ):
        super().__init__(message, sheet=sheet, hint=hint)
        self.campaign = campaign
        self.url = url
        self.declared_m = declared_m
        self.found_m = found_m


class ReleaseLayoutError(DownloadError):
    """The ZIP of a release of a published data set is not what the registry knows.

    Raised before anything is written (ADR-062): the ZIP has another length, a file
    of the release is not found by its path pattern exactly once, or its member has
    another size, CRC, compression method or SHA-256 than the registry pins for that
    release (``ReleaseFilesParams``). A data state of the source, so ``data_error``,
    not ``source_unavailable``: retrying does not help; a Kartograf release that
    checked the new layout does.

    Attributes
    ----------
    version : str
        The release (``2.1.0``).
    record : str
        The record of the release (Zenodo).
    url : str
        The ZIP of the release.
    member : str or None
        The file the difference concerns (its path pattern or its member), ``None``
        for the ZIP itself.
    """

    code = "data_error"
    reason = "release_layout"
    DETAIL_FIELDS = ("version", "record", "url", "member")

    def __init__(
        self,
        message: str,
        *,
        version: str,
        record: str,
        url: str,
        member: str | None = None,
        hint: str | None = None,
    ):
        super().__init__(message, hint=hint)
        self.version = version
        self.record = record
        self.url = url
        self.member = member


class BrokenVersionError(DownloadError):
    """The current version of a file of the store is broken (Nogat DAT-8.2).

    Its data file or its sidecar is missing or damaged, and an older version is never
    given in its place without a word. Raised before any request; nothing is written.

    Attributes
    ----------
    path : pathlib.Path
        The directory of the version, ``<segment>/versions/<...>/<label>_<sha8>``.
    problem : str
        ``no_data``, ``no_sidecar``, ``invalid_sidecar``, ``sha256_mismatch`` (the
        sidecar is that of other bytes) or ``size_mismatch`` (the file has another size
        than its sidecar says).
    """

    code = "data_error"
    reason = "broken_version"
    DETAIL_FIELDS = ("path", "problem")

    def __init__(self, message: str, *, path: Path, problem: str, hint: str):
        super().__init__(message, hint=hint)
        self.path = path
        self.problem = problem


class NoTrueAreaError(KartografError):
    """The cells of a raster have no true area on the Earth (``hsg_statistics``).

    The raster has no CRS or one that does not place it on the Earth (a local or a
    geocentric system, another celestial body), reaches beyond the domain of its
    projection, or is rotated in a geographic CRS (ADR-068).

    Attributes
    ----------
    path : Path
        The raster.
    """

    code = "data_error"
    reason = "no_true_area"
    DETAIL_FIELDS = ("path",)
    DEFAULT_HINT = message("errors.no_true_area_default_hint")

    def __init__(self, message: str, *, path: Path, hint: str | None = None) -> None:
        super().__init__(message, hint=hint)
        self.path = path


class CacheError(KartografError):
    """
    The metadata cache cannot be used (``MetadataCache(strict=True)``).

    Without ``strict`` an SQLite error disables the cache and the work goes
    on without it (``on_disabled``); in strict mode the same state raises
    this exception on the failing call and on every later one.
    """

    code = "store_unavailable"
    reason = "cache"
    DEFAULT_HINT = message("errors.cache_default_hint")


class InvalidSidecarError(KartografError):
    """A ``kartograf-meta/1`` sidecar that cannot be read (``read_sidecar``, ADR-045).

    Missing, not a JSON object, or another schema; or, for ``command_for_file``, a
    field the command of the file is read from has a value of a wrong form.

    ``iter_store`` never raises it: the store scan reports such a file as an
    entry with ``problem`` ``missing_sidecar``/``invalid_sidecar``.

    Attributes
    ----------
    path : Path or None
        The sidecar path (``<file>.meta.json``); ``None`` for a sidecar given as
        read (``command_for_file`` takes a ``Sidecar``, not its path).
    field : str or None
        The field of a wrong form (``request.bbox``), when one is.
    """

    code = "data_error"
    reason = "invalid_sidecar"
    DETAIL_FIELDS = ("path", "field")
    DEFAULT_HINT = message("errors.sidecar_default_hint")

    def __init__(
        self,
        message: str,
        *,
        path: Path | None = None,
        field: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.path = path
        self.field = field


class CommandNotRebuildableError(KartografError):
    """No command of the catalog selects a stored file again (``command_for_file``).

    The sidecar of the file does not record what a command would need to choose
    the same file (KB-6 of Archiwista, ADR-057): the file stays usable, its
    "check for updates" and "restore" are not.

    Attributes
    ----------
    family : str
        What the file is: ``sheet``, ``cutout``, ``laz``, ``unit``, ``area``,
        ``hsg`` or ``unknown`` (ADR-057, "KB-6").
    field : str or None
        The sidecar field the command needs and the sidecar lacks, when one is
        (``extra.source.acquisition_year``).
    """

    code = "unsupported"
    reason = "command_not_rebuildable"
    DETAIL_FIELDS = ("family", "field")
    DEFAULT_HINT = message("errors.command_not_rebuildable_hint")

    def __init__(
        self,
        message: str,
        *,
        family: str,
        field: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.family = family
        self.field = field


class UnsupportedError(KartografError):
    """
    A valid request Kartograf does not do (ERR registry ``unsupported``).

    The request is well formed, but this combination is outside what Kartograf
    supports; ``reason`` says which (``details.reason``): ``script generate`` cannot pin
    a development version whose commit is not known (``development_version``), no file
    of the plan has a URL a direct script can download (``no_direct_files``; ADR-063
    decision 5), or the product of ``whole_country`` is not offered for a whole country
    (``no_whole_country``;
    ADR-071).

    Attributes
    ----------
    option : str, optional
        The argument of the call that asked for it (``direct``, ``whole_country``).
    options : tuple[str, ...], optional
        The arguments that select what is supported instead (``no_whole_country``: the
        areas and units the product takes).
    version : str, optional
        The version that cannot be pinned (``development_version``).
    files : tuple, optional
        The files a direct script leaves out, each with its ``name``, ``unit`` and
        ``reason`` (``no_direct_files``).

    Examples
    --------
    >>> raise UnsupportedError(
    ...     "Kartograf 0.10.0.dev0 is no release",
    ...     reason="development_version",
    ...     version="0.10.0.dev0",
    ... )
    """

    code = "unsupported"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("option", "options", "version", "files")

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        option: str | None = None,
        options: Sequence[str] | None = None,
        version: str | None = None,
        files: Sequence[object] = (),
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.option = option
        self.options = _names(options, "options")
        self.version = version
        self.files = tuple(files)


class ForbiddenError(KartografError):
    """
    A call the server refuses (AGI-5.8, AGI-6.1, ERR registry ``forbidden``).

    Raised by the MCP server before anything is read or written: a path outside the
    directories the server allows (``--allow-dir``), or a write on a server that does
    not write (``--allow-writes``). Raised by ``kartograf server`` before anything is
    read (ADR-063 decision 7): the run of a data command (``writes_disabled``, or
    ``public_read_only`` on a server with a file of its clients' keys), an option with
    a ``path_role`` (``path_option``), a command the server does not serve
    (``not_served``), an option that asks a source again (``force_option``) or, on a
    public server, the plan of every package of a country (``whole_country_plan``).
    Raised by the library before any request when the credentials of a data provider
    are missing (``missing_credentials``) or cannot be used (``invalid_credentials``):
    the GeoTIFF of CORINE.

    Attributes
    ----------
    option : str, optional
        Name of the argument that was refused (``root``, ``update``).
    path : Path, optional
        The resolved path that lies outside the allowed directories.
    allowed : tuple[str, ...], optional
        The directories the server allows.

    Examples
    --------
    >>> raise ForbiddenError(
    ...     "root lies outside the allowed directories",
    ...     option="root",
    ...     path=Path("/tmp/x"),
    ...     allowed=["/srv/data"],
    ... )
    """

    code = "forbidden"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("option", "path", "allowed")

    def __init__(
        self,
        message: str,
        *,
        option: str | None = None,
        path: Path | None = None,
        allowed: Sequence[str] | None = None,
        hint: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.option = option
        self.path = path
        self.allowed = _names(allowed, "allowed")


class NotFoundError(KartografError):
    """
    What a request names does not exist (ERR registry ``not_found``).

    A file given to a call, or the store it reads (``path_missing``: a geometry, a plan)
    or, of ``kartograf server``, a route (``unknown_route``).

    Attributes
    ----------
    reason : str
        ``path_missing`` or ``unknown_route`` (``details.reason``).
    route : str, optional
        The path of the request, without its query.
    path : pathlib.Path, optional
        The file that does not exist.
    option : str, optional
        The API argument that named the file (``geometry``).

    Examples
    --------
    >>> raise NotFoundError(
    ...     "no route /api/v1/elevation/fetch", reason="unknown_route",
    ...     route="/api/v1/elevation/fetch",
    ... )
    """

    code = "not_found"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("option", "path", "route")

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        route: str | None = None,
        path: Path | None = None,
        option: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.route = route
        self.path = path
        self.option = option


def missing_file(path: Path, option: str | None = None) -> NotFoundError:
    """Return the error of a file given to a call that does not exist."""
    return NotFoundError(
        message("errors.path_missing", path=path),
        reason="path_missing",
        path=path,
        option=option,
    )


class MethodNotAllowedError(KartografError):
    """
    A route of ``kartograf server`` asked with a method it does not answer.

    ERR registry ``method_not_allowed`` (``405``, REST only: no exit code); the
    answer carries ``Allow``. The library functions never raise it.

    Attributes
    ----------
    method : str
        The method of the request.
    allowed : tuple[str, ...]
        The methods the route answers (``GET``, ``POST``).

    Examples
    --------
    >>> raise MethodNotAllowedError(
    ...     "GET is not a method of /api/v1/elevation/download", method="GET",
    ...     allowed=["POST"],
    ... )
    """

    code = "method_not_allowed"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("method", "allowed")

    def __init__(
        self,
        message: str,
        *,
        method: str,
        allowed: Sequence[str],
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.method = method
        self.allowed = _names(allowed, "allowed")


class RateLimitedError(KartografError):
    """
    A client of ``kartograf server`` asked more than its limit (ADR-063 decision 8).

    ERR registry ``rate_limited`` (``429``, REST only: no exit code), answered with
    ``Retry-After``: ``request_limit`` requests per ``request_window`` (DEV-15.9,
    reason ``request_limit``), or ``plan_limit`` plans (reason ``plan_limit``) or
    ``availability_limit`` availability reports (reason ``availability_limit``) per
    ``plan_window``. The library functions never raise it.

    Attributes
    ----------
    reason : str
        ``request_limit``, ``plan_limit`` or ``availability_limit``
        (``details.reason``).
    retry_after_s : int
        Seconds until the client's window ends (``Retry-After``).
    limit : int
        What one client may ask in a window.
    window_s : int
        The window [s].

    Examples
    --------
    >>> raise RateLimitedError(
    ...     "20 plans in 600 s", reason="plan_limit", retry_after_s=42, limit=20,
    ...     window_s=600,
    ... )
    """

    code = "rate_limited"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("retry_after_s", "limit", "window_s")

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        retry_after_s: int,
        limit: int,
        window_s: int,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.retry_after_s = retry_after_s
        self.limit = limit
        self.window_s = window_s


class MissingDependencyError(KartografError):
    """
    An optional extra is not installed (DEV-6.5).

    Raised where a feature needs a package that only an extra brings (the MCP server
    needs ``kartograf[mcp]``). The hint names the command that installs the extra.

    Attributes
    ----------
    extra : str, optional
        Name of the extra (``mcp``); without a ``hint`` the hint is the command that
        installs it from the release tag of this version.

    Examples
    --------
    >>> raise MissingDependencyError("the MCP server needs mcp", extra="mcp")
    """

    code = "missing_dependency"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("extra",)

    def __init__(
        self, message: str, *, extra: str | None = None, hint: str | None = None
    ) -> None:
        if hint is None and extra is not None:
            hint = install_command(extra)
        super().__init__(message, hint=hint)
        self.extra = extra


class ConflictError(KartografError):
    """
    The state of the target forbids the write (ERR registry ``conflict``, ADR-054).

    Raised before the first byte of a write: an output file that exists (``--force``
    replaces it), two targets of one name, a plain directory that is or lies in a
    store, a store inside another store, a store root that is not empty or is a
    read-only copy. A plan (``--check``) does not raise it: it lists the conflict.

    Attributes
    ----------
    reason : str
        ``output_exists``, ``duplicate_output_name``, ``output_in_store``,
        ``nested_store``, ``not_empty`` or ``replica`` (``details.reason``).
    path : Path, optional
        The directory or root the error is about.
    paths : tuple[str, ...], optional
        Every target that is in conflict, not only the first.

    Examples
    --------
    >>> raise ConflictError(
    ...     "2 targets exist",
    ...     reason="output_exists",
    ...     paths=["out/a.asc", "out/b.asc"],
    ... )
    """

    code = "conflict"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("path", "paths")

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        path: Path | None = None,
        paths: Sequence[str] | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.path = path
        self.paths = _names(paths, "paths")


class StoreUnavailableError(KartografError):
    """
    A store root that cannot be written as it is (ERR registry ``store_unavailable``).

    Raised for a root that has the layout of a store but no marker
    (``kartograf-store.json``): ``kartograf store init`` verifies the layout and
    writes the marker.

    Attributes
    ----------
    reason : str
        ``no_marker`` (``details.reason``).
    path : Path, optional
        The store root.

    Examples
    --------
    >>> raise StoreUnavailableError(
    ...     "data has the layout of a store but no kartograf-store.json",
    ...     reason="no_marker",
    ...     path=Path("data"),
    ... )
    """

    code = "store_unavailable"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("path",)

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        path: Path | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint, reason=reason)
        self.path = path


class InvalidLayoutError(KartografError):
    """
    A root that is not the layout of a Kartograf store (``kartograf store init``).

    Raised when a root without a marker is verified before one is written, and when a
    marker is not a ``kartograf-store/1`` document.

    Attributes
    ----------
    path : Path
        The store root.
    problems : tuple[str, ...]
        What is wrong, at most 20 entries.

    Examples
    --------
    >>> raise InvalidLayoutError(
    ...     "data is not a Kartograf store: 1 problem",
    ...     path=Path("data"),
    ...     problems=["unexpected entry 'notes.txt' at the top level"],
    ... )
    """

    code = "data_error"
    reason = "invalid_layout"
    DETAIL_FIELDS: ClassVar[tuple[str, ...]] = ("path", "problems")

    def __init__(
        self,
        message: str,
        *,
        path: Path,
        problems: Sequence[str],
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.path = path
        self.problems = _names(problems, "problems")
