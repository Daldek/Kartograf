"""
GUGiK campaign identity (ADR-030) — a PL-ONLY mechanism.

A campaign is one GUGiK data delivery (an index (skorowidz) record). Its
version label is ``<acquisition date>_<id>``, where ``id`` is the first
numeric segment of the file name in the URL. File validation reads ASC
headers, TIFF signatures and the signatures of the archive formats (ZIP,
Intergraph, DXF); ``measure_coverage`` additionally streams ASC pixels or
reads GeoTIFF mask windows from an already downloaded file.
``verify_record_vertical_crs`` checks the vertical datum declared by the
record (no IO).
"""

import contextlib
import hashlib
import logging
import re
import zipfile
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Protocol
from urllib.parse import urlparse

from kartograf.core.sheet_parser import SheetParser
from kartograf.exceptions import (
    DownloadError,
    ResolutionMismatchError,
    ValidationError,
    YearRangeError,
)
from kartograf.messages import message, reason
from kartograf.notices import years_text
from kartograf.sources.sidecar import read_asc_header
from kartograf.sources.variants import FORMATS

logger = logging.getLogger(__name__)

# Second link to the newest local flight declared full in the index (ADR-033).
FULL_SHEET_DIR = "full_sheet"

# record `format` field -> canonical extension (errata 2 N-2): every format of
# the variant registry (ASC grids and the archive formats, ADR-041)
FILE_FORMATS: Mapping[str, str] = {f.index_name: f.extension for f in FORMATS}

# Extensions whose valid-pixel share can be measured (``measure_coverage``).
RASTER_EXTENSIONS = (".asc", ".tif")

_ID = re.compile(r"(\d+)_")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# AAIGrid header keys per GDAL AAIGrid Identify
_AAIGRID_KEYS = (
    "ncols",
    "nrows",
    "xllcorner",
    "yllcorner",
    "xllcenter",
    "yllcenter",
    "cellsize",
    "dx",
    "dy",
)
_TIFF_SIGNATURES = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_FORMAT_NAMES = {
    ".asc": "AAIGrid (ARC/INFO ASCII GRID)",
    ".tif": "TIFF",
    ".zip": message("campaigns.format_zip"),
    ".ttn": "Intergraph TTN",
    ".grd": "Intergraph GRD",
    ".dxf": "DXF",
    ".dgn": "DGN",
}
# Compound endings of GUGiK archive file names before the sheet code test
# (B4): `<id>_<n>_<sheet>.xyz.zip`, `.zip.zip`, `_asc.zip`, `_tin.zip`.
_ARCHIVE_ENDINGS = (".zip.zip", ".xyz.zip", "_asc.zip", "_tin.zip")

# Share of the file extent that must lie inside the sheet frame (B4): a
# partial sheet lies inside, a neighbour or a file of another place does not.
MIN_FRAME_OVERLAP = 0.5

# Largest difference between the cell size of a downloaded grid and the
# ``resolution_m`` of its index record (ADR-060): the headers write 5, 5.0, 5.00.
CELL_SIZE_TOLERANCE_M = 1e-3

# Limit peak memory when counting pixels of large AAIGrid campaign files.
_COVERAGE_CHUNK = 8 * 1024 * 1024
# Read of ``has_no_value``: nearly always the only one of a grid.
_FIRST_VALUE_CHUNK = 64 * 1024
_AAIGRID_HEADER_KEYS = frozenset(
    key.encode("ascii") for key in (*_AAIGRID_KEYS, "nodata_value")
)


def campaign_id_from_url(url: str) -> str:
    """'83233' from '.../83233_1744736_<sheet>.asc'.

    Without a leading '<digits>_' in the file name: 'u' + 8 hex chars of
    sha1(url).
    """
    name = PurePosixPath(urlparse(url).path).name
    m = _ID.match(name)
    if m:
        return m.group(1)
    return "u" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]


YEAR_MIN, YEAR_MAX = 1900, 2100
"""The years a request may name."""


def validate_year_bounds(
    min_year: int | None,
    max_year: int | None,
) -> None:
    """Validate inclusive acquisition-year bounds of a library call."""
    for name, year in (("min_year", min_year), ("max_year", max_year)):
        if year is not None and (
            not isinstance(year, int)
            or isinstance(year, bool)
            or not YEAR_MIN <= year <= YEAR_MAX
        ):
            raise ValidationError(
                message("campaigns.year_not_integer", name=name, year=year),
                option=name,
            )
    if min_year is not None and max_year is not None and min_year > max_year:
        raise ValidationError(
            message(
                "campaigns.min_year_exceeds_max",
                min_name="min_year",
                min_year=min_year,
                max_name="max_year",
                max_year=max_year,
            ),
            options=("min_year", "max_year"),
        )


_SPAN = re.compile(r"(?P<year>[0-9]{4})|(?P<low>[0-9]{4})?-(?P<high>[0-9]{4})?")


def _span(text: str) -> tuple[int, int] | None:
    """Return the years of one entry of ``--years`` (open: the whole range)."""
    match = _SPAN.fullmatch(text)
    if match is None or text == "-":
        return None
    low = int(match["year"] or match["low"] or YEAR_MIN)
    high = int(match["year"] or match["high"] or YEAR_MAX)
    return (low, high) if YEAR_MIN <= low <= high <= YEAR_MAX else None


def parse_years(years: object) -> tuple[int | None, int | None]:
    """Return the bounds of ``--years`` (AGI-3.13); ``None`` is an open end.

    ``years`` is a year (``2022``), a range (``2018-2022``), a range open at one end
    (``2018-``, ``-2022``) or a list of them that leaves no year out between them: the
    index is asked for one range.

    Raises
    ------
    ValidationError
        Any other value (``option`` ``years``).
    """
    if years is None:
        return None, None
    entries = years.split(",") if isinstance(years, str) else ()
    spans = [span for text in entries if (span := _span(text.strip())) is not None]
    spans.sort()
    if not spans or len(spans) != len(entries):
        raise _years_error(years)
    low, high = spans[0]
    for start, end in spans[1:]:
        if start > high + 1:
            raise _years_error(years)
        high = max(high, end)
    return None if low == YEAR_MIN else low, None if high == YEAR_MAX else high


def _years_error(years: object) -> ValidationError:
    return ValidationError(
        message("campaigns.years_invalid", years=years), option="years"
    )


def record_year(record: "IndexRecord") -> int | None:
    """Year from ``aktualnoscRok``, else ``aktualnosc[:4]``; non-digit -> None."""
    year = record.raw.get("aktualnoscRok") or record.aktualnosc[:4]
    return int(year) if year.isdigit() else None


def in_year_range(year: int | None, min_year: int | None, max_year: int | None) -> bool:
    """Whether a known year lies within the closed, optionally open range."""
    return (
        year is not None
        and (min_year is None or year >= min_year)
        and (max_year is None or year <= max_year)
    )


def year_range_label(min_year: int | None, max_year: int | None) -> str:
    """Label of a single year, lower bound, upper bound or closed range."""
    if min_year is not None and max_year is not None:
        return (
            message("campaigns.year_label_single", min_year=min_year)
            if min_year == max_year
            else message(
                "campaigns.year_label_range", min_year=min_year, max_year=max_year
            )
        )
    if min_year is not None:
        return message("campaigns.year_label_from", min_year=min_year)
    if max_year is not None:
        return message("campaigns.year_label_until", max_year=max_year)
    raise ValueError("year_range_label requires at least one bound")


def year_range_hints(
    conflicts: Mapping[str, Sequence[int]], min_year: int | None, max_year: int | None
) -> tuple[str, ...]:
    """Suggest a bound that admits every conflicting sheet (6.2).

    A hint always changes what the call gave. A range moves the bound that is in the
    way to the nearest year all conflicting sheets have: the lower one down when every
    sheet has an older year, the upper one up when every sheet has a newer one. One
    year is opened at one end: from it on (newer data) or up to it (older data).
    """
    if not conflicts:
        return ()
    newer = (
        [{year for year in years if year > max_year} for years in conflicts.values()]
        if max_year is not None
        else []
    )
    older = (
        [{year for year in years if year < min_year} for years in conflicts.values()]
        if min_year is not None
        else []
    )
    one_year = min_year is not None and min_year == max_year
    ranges: list[tuple[int | None, int | None]] = []
    if newer and all(newer):
        upper = max(min(years) for years in newer)
        ranges.append((min_year, None if one_year else upper))
    if older and all(older):
        lower = min(max(years) for years in older)
        ranges.append((None if one_year else lower, max_year))
    return tuple(
        message(
            "campaigns.years_hint",
            years=years_text(low, high),
            year_range=year_range_label(low, high),
        )
        for low, high in ranges
    )


def year_range_error(
    conflicts: Mapping[str, Sequence[int]],
    min_year: int | None,
    max_year: int | None,
    *,
    total: int,
    unit: str = message("cli.unit_sheets"),
    subject: str = message("campaigns.default_subject"),
    labels: Mapping[str, str] | None = None,
    partial_years: Mapping[str, AbstractSet[int]] | None = None,
) -> YearRangeError:
    """Build the conflict message and retain every sheet's available years.

    ``subject`` and optional per-sheet ``labels`` let LAZ report reference
    tile vintages without duplicating the year-range formatting and hints;
    years in ``partial_years[sheet]`` (LAZ: only partial sheets there) are
    marked in the message.
    """
    sheets = {
        sheet: tuple(sorted(set(years))) for sheet, years in sorted(conflicts.items())
    }
    hints = year_range_hints(sheets, min_year, max_year)
    lines = [
        message(
            "campaigns.year_range_no_data",
            subject=subject,
            year_range_label=year_range_label(min_year, max_year),
            sheets_count=len(sheets),
            total=total,
            unit=unit,
        )
    ]

    def year_text(sheet: str, year: int) -> str:
        if partial_years and year in partial_years.get(sheet, ()):
            return message("campaigns.year_partial_sheets", year=year)
        return str(year)

    lines.extend(
        message(
            "campaigns.sheet_available_vintages",
            sheet=sheet,
            label_suffix=" " + labels[sheet] if labels and sheet in labels else "",
            year_texts=[year_text(sheet, y) for y in years],
        )
        for sheet, years in list(sheets.items())[:20]
    )
    if len(sheets) > 20:
        lines.append(message("campaigns.sheets_more_count", remaining=len(sheets) - 20))
    if hints:
        lines.append(message("campaigns.year_range_hint", hints=hints))
    return YearRangeError(
        message("notices.lines", lines=lines),
        sheets=sheets,
        min_year=min_year,
        max_year=max_year,
        hints=hints,
    )


class IndexRecord(Protocol):
    """Describe an index (skorowidz) record read by ``CampaignRef``.

    Structural type of an index (skorowidz) record read by
    ``CampaignRef.from_record`` (``SkorowidzRecord`` satisfies it).
    """

    @property
    def url(self) -> str:
        """Return the URL of the record file."""

    @property
    def sheet(self) -> str:
        """Return the sheet code of the record."""

    @property
    def aktualnosc(self) -> str:
        """Return the currency date of the record."""

    @property
    def dt_pzgik(self) -> str | None:
        """Return the PZGiK date of the record."""

    @property
    def full_sheet(self) -> bool | None:
        """Return whether the record declares a full sheet."""

    @property
    def raw(self) -> Mapping[str, str]:
        """Return the raw attributes of the record."""


@dataclass(frozen=True)
class CampaignRef:
    """Describe one acquisition campaign of a sheet."""

    id: str  # digits or 'u'+8 hex — path-safe
    date: str  # acquisition date, YYYY-MM-DD (validated)
    dt_pzgik: str | None
    url: str
    survey_work_id: str | None  # numerZgloszeniaPracy
    source: str | None  # zrDanych / zrodloDanych
    full_sheet: bool | None
    file_format: str | None  # record `format` field; None = no field (orto, old cache)

    @classmethod
    def from_record(cls, record: IndexRecord) -> "CampaignRef":
        """Build a campaign reference from an index record.

        Build from an index record (duck typing: url, sheet, aktualnosc,
        dt_pzgik, full_sheet, raw). An aktualnosc outside YYYY-MM-DD raises
        DownloadError — the server value ends up in a path.
        """
        date = record.aktualnosc
        if not isinstance(date, str) or not _DATE.fullmatch(date):
            raise DownloadError(
                message("campaigns.record_invalid_freshness", date=date),
                sheet=getattr(record, "sheet", None),
            )
        raw = record.raw or {}
        return cls(
            id=campaign_id_from_url(record.url),
            date=date,
            dt_pzgik=record.dt_pzgik,
            url=record.url,
            survey_work_id=raw.get("numerZgloszeniaPracy"),
            source=raw.get("zrDanych") or raw.get("zrodloDanych"),
            full_sheet=record.full_sheet,
            file_format=raw.get("format"),
        )

    @classmethod
    def from_sidecar(cls, meta: dict[str, Any]) -> "CampaignRef | None":
        """Rebuild a campaign reference from a version sidecar.

        Rebuild from a version sidecar (``extra.campaign`` +
        ``extra.source.url``); ``None`` when it describes no campaign.
        """
        extra = meta.get("extra")
        campaign = extra.get("campaign") if isinstance(extra, dict) else None
        source = extra.get("source") if isinstance(extra, dict) else None
        if not isinstance(campaign, dict) or not isinstance(source, dict):
            return None
        date, url = campaign.get("date"), source.get("url")
        if not isinstance(date, str) or not _DATE.fullmatch(date) or not url:
            return None
        return cls(
            id=str(campaign.get("id") or campaign_id_from_url(str(url))),
            date=date,
            dt_pzgik=campaign.get("pzgik_date"),
            url=str(url),
            survey_work_id=campaign.get("survey_work_id"),
            source=campaign.get("source"),
            full_sheet=campaign.get("full_sheet"),
            file_format=None,
        )

    @property
    def dirname(self) -> str:
        """Return the version directory name of the campaign."""
        return f"{self.date}_{self.id}"

    @property
    def year(self) -> int:
        """Return the year of the acquisition date."""
        return int(self.date[:4])

    @property
    def sort_key(self) -> tuple[str, str, str]:
        """(aktualnosc, dt_pzgik, url) — ADR-028 ordering."""
        return (self.date, self.dt_pzgik or "", self.url)

    def to_extra(self) -> dict[str, Any]:
        """``extra.campaign`` of the campaign sidecar (English keys, ADR-031)."""
        return {
            "id": self.id,
            "date": self.date,
            "survey_work_id": self.survey_work_id,
            "source": self.source,
            "full_sheet": self.full_sheet,
            "pzgik_date": self.dt_pzgik,
        }


# Value of the record field ``ukladWspolrzednychPionowych`` per requested
# vertical CRS (``vertical_crs`` of GugikProvider/GugikNmptProvider). Measured
# on raw index responses (tests/fixtures/gugik_skorowidz/real_2026_10_06/):
# KRON86 endpoints give only "PL-KRON86-NH"; EVRF2007 endpoints (NMT 1 m,
# NMT 5 m, NMPT) only "PL-EVRF2007-NH".
RECORD_VERTICAL_CRS: Mapping[str, str] = {
    "KRON86": "PL-KRON86-NH",
    "EVRF2007": "PL-EVRF2007-NH",
}


def verify_record_vertical_crs(
    record: "IndexRecord", vertical_crs: str | None, sheet: str
) -> None:
    """Verify that the record declares the requested vertical datum.

    The datum is chosen only by the endpoint (one WMS index per datum); the
    record field ``ukladWspolrzednychPionowych`` is the check that the
    endpoint served what it should. No field (or empty) = cannot verify:
    accepted with a debug log. ``vertical_crs`` ``None`` (orto) or outside
    ``RECORD_VERTICAL_CRS`` = nothing to compare. Duck typing: ``url`` and
    optional ``raw``.

    Raises
    ------
    DownloadError
        The record declares another datum (before any download).
    """
    expected = RECORD_VERTICAL_CRS.get(vertical_crs) if vertical_crs else None
    if expected is None:
        return
    raw = getattr(record, "raw", None) or {}
    declared = (raw.get("ukladWspolrzednychPionowych") or "").strip()
    if not declared:
        logger.debug(
            "%s: sheet index record without ukladWspolrzednychPionowych "
            "- vertical CRS not checked (%s)",
            sheet,
            record.url,
        )
        return
    if declared.upper() != expected:
        raise DownloadError(
            message(
                "campaigns.record_vertical_crs_mismatch",
                sheet=sheet,
                declared=declared,
                vertical_crs=vertical_crs,
                expected=expected,
                url=record.url,
            ),
            sheet=sheet,
        )


def campaign_extension(ref: CampaignRef, default_ext: str) -> str:
    """Campaign file extension from the record `format` field (not the URL).

    No field -> default_ext (orto, old cache entries); a known format
    matching the product -> default_ext; otherwise DownloadError BEFORE
    the download.
    """
    fmt = ref.file_format
    if fmt is None:
        return default_ext
    known = FILE_FORMATS.get(fmt)
    if known is not None and known.lower() == default_ext.lower():
        return default_ext
    raise DownloadError(
        message(
            "campaigns.campaign_format_unsupported",
            dirname=ref.dirname,
            fmt=fmt,
            default_ext=default_ext,
        )
    )


def _intergraph(head: bytes) -> bool:
    """Check the IGDS header element (type 9) of Intergraph DGN v7/GRD.

    IGDS header element (type 9) of Intergraph DGN v7/GRD: level byte
    ``0x08`` with optional flags, type ``0x09``.
    """
    return len(head) >= 2 and head[0] & 0x3F == 0x08 and head[1] == 0x09


def verify_file_format(path: Path, ext: str) -> None:
    """Verify the file content after download.

    '.asc' -> AAIGrid header, '.tif' -> TIFF/BigTIFF signature, archives
    (ADR-041): '.zip' -> a complete ZIP (central directory readable, so a
    truncated transfer fails), '.ttn' -> ``TTN`` signature, '.grd'/'.dgn' ->
    Intergraph header (DGN v8: OLE signature), '.dxf' -> ``SECTION`` in the
    first group codes. A mismatch, another extension or a read error
    (``OSError``) raises DownloadError.
    """
    if ext not in _FORMAT_NAMES:
        raise DownloadError(
            message("campaigns.no_format_verification", name=path.name, ext=ext)
        )
    try:
        with path.open("rb") as fh:
            head = fh.read(64)
        if ext == ".zip":
            ok = zipfile.is_zipfile(path)
        elif ext == ".asc":
            words = head.lstrip().lower().split(None, 1)
            ok = bool(words) and words[0].decode("ascii", "ignore") in _AAIGRID_KEYS
        elif ext == ".tif":
            ok = head.startswith(_TIFF_SIGNATURES)
        elif ext == ".ttn":
            ok = head.startswith(b"TTN")
        elif ext == ".dxf":
            ok = b"SECTION" in head.upper() and head.lstrip()[:1] == b"0"
        elif ext == ".dgn":
            ok = _intergraph(head) or head.startswith(b"\xd0\xcf\x11\xe0")
        else:  # .grd
            ok = _intergraph(head)
    except OSError as e:
        raise DownloadError(
            message(
                "campaigns.format_verify_read_failed", name=path.name, error=reason(e)
            )
        ) from e
    if not ok:
        raise DownloadError(
            message(
                "campaigns.file_format_mismatch",
                name=path.name,
                format_name=_FORMAT_NAMES[ext],
                head_bytes=head[:16],
            )
        )


class AscCoverage:
    """Valid-cell share of an AAIGrid fed as consecutive raw byte chunks.

    One streaming pass serves both ``measure_coverage`` and the version store
    commit, which hashes the same chunks (D20). The header ends at the first
    line whose first word is not an AAIGrid header key; a missing
    ``NODATA_value`` means -9999. Tokens split across chunks are carried over.
    """

    def __init__(self, name: str):
        self._name = name
        self._header: dict[str, float] = {}
        self._in_header = True
        self._carry = b""
        self._nodata = -9999.0
        self._count = 0
        self._valid = 0
        self._error: ValueError | None = None

    def feed(self, chunk: bytes) -> None:
        """Consume the next chunk of the file."""
        if self._error is not None:
            return
        data = self._carry + chunk
        if self._in_header:
            data = self._consume_header(data, final=False)
            if self._in_header:
                self._carry = data
                return
        cut = max(data.rfind(sep) for sep in (b" ", b"\n", b"\r", b"\t"))
        if cut < 0:
            self._carry = data
            return
        self._count_values(data[:cut])
        self._carry = data[cut + 1 :]

    @property
    def any_valid(self) -> bool:
        """Whether a cell read so far has a value."""
        return self._valid > 0

    def result(self) -> float:
        """Return the valid share rounded to 4 places; raise when malformed."""
        if self._error is None:
            data, self._carry = self._carry, b""
            if self._in_header:
                data = self._consume_header(data, final=True)
            self._count_values(data)
        try:
            if self._error is not None:
                raise self._error
            cols, rows = self._header["ncols"], self._header["nrows"]
            if cols <= 0 or rows <= 0 or not cols.is_integer() or not rows.is_integer():
                raise ValueError("invalid grid dimensions")
        except (ValueError, KeyError) as e:
            raise DownloadError(
                message(
                    "campaigns.coverage_measure_failed",
                    name=self._name,
                    error=reason(e),
                )
            ) from e
        expected = int(cols * rows)
        if self._count != expected:
            raise DownloadError(
                message(
                    "campaigns.asc_cell_count_mismatch",
                    name=self._name,
                    count=self._count,
                    expected=expected,
                )
            )
        return round(self._valid / expected, 4)

    def _consume_header(self, data: bytes, *, final: bool) -> bytes:
        """Parse complete header lines; return the unconsumed rest."""
        while True:
            end = data.find(b"\n")
            if end < 0 and not final:
                return data
            line = data if end < 0 else data[: end + 1]
            parts = line.split()
            if not parts or parts[0].lower() not in _AAIGRID_HEADER_KEYS:
                self._in_header = False
                self._nodata = self._header.get("nodata_value", -9999.0)
                return data
            if len(parts) == 2:
                with contextlib.suppress(ValueError):
                    self._header[parts[0].lower().decode("ascii")] = float(parts[1])
            data = b"" if end < 0 else data[end + 1 :]

    def _count_values(self, data: bytes) -> None:
        nodata = self._nodata
        try:
            for value in data.split():
                self._count += 1
                self._valid += float(value) != nodata
        except ValueError as e:
            self._error = e


def has_no_value(path: Path, ext: str) -> bool:
    """Whether every cell of a downloaded grid is nodata (GUGiK serves such sheets).

    Reading stops at the first value, so a sheet with data costs one chunk. A grid
    that cannot be read to its end is not called empty.
    """
    if ext == ".asc":
        counter = AscCoverage(path.name)
        try:
            with path.open("rb") as stream:
                while chunk := stream.read(_FIRST_VALUE_CHUNK):
                    counter.feed(chunk)
                    if counter.any_valid:
                        return False
            counter.result()
        except (OSError, DownloadError) as e:
            logger.debug("%s: not checked for values: %s", path.name, e)
            return False
        return not counter.any_valid
    import rasterio

    from kartograf.transport.mosaic import has_valid_pixels

    try:
        with rasterio.open(path) as dataset:
            nodata = dataset.nodata
        return not has_valid_pixels(path, nodata)
    except (OSError, ValueError, rasterio.errors.RasterioError) as e:
        logger.debug("%s: not checked for values: %s", path.name, e)
        return False


def measure_coverage(path: Path, ext: str) -> float | None:
    """Return valid-pixel share of an ASC/GeoTIFF, or None without a TIFF mask.

    ASC values are streamed in bounded chunks; an incomplete or malformed
    raster raises DownloadError rather than reporting a misleading share.
    """
    if ext == ".asc":
        counter = AscCoverage(path.name)
        try:
            with path.open("rb") as stream:
                while chunk := stream.read(_COVERAGE_CHUNK):
                    counter.feed(chunk)
        except OSError as e:
            raise DownloadError(
                message(
                    "campaigns.coverage_measure_failed", name=path.name, error=reason(e)
                )
            ) from e
        return counter.result()
    if ext == ".tif":
        import numpy as np
        import rasterio
        from rasterio.enums import ColorInterp, MaskFlags

        try:
            with rasterio.open(path) as dataset:
                if dataset.nodata is None and (
                    MaskFlags.alpha not in dataset.mask_flag_enums[0]
                    and ColorInterp.alpha not in dataset.colorinterp
                ):
                    return None
                valid = total = 0
                for _, window in dataset.block_windows(1):
                    mask = dataset.read_masks(1, window=window)
                    valid += int(np.count_nonzero(mask))
                    total += mask.size
                return round(valid / total, 4)
        except (OSError, ValueError, rasterio.errors.RasterioError) as e:
            raise DownloadError(
                message(
                    "campaigns.coverage_measure_failed", name=path.name, error=reason(e)
                )
            ) from e
    raise DownloadError(
        message("campaigns.no_coverage_measurement", name=path.name, ext=ext)
    )


def _alnum(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", text)


def verify_record_url(url: str, sheet: str, suffix: str = "") -> None:
    """Check that the record URL file name ends with the sheet code (B4).

    GUGiK names files ``<id>_<number>_<sheet>.<ext>``; a URL without the
    sheet code (or with another one) points to an unknown file. Both codes
    are compared in canonical form (``SheetParser.sheet``). Archive names
    (full WFS inventory 2026-10-15): compound endings (``.xyz.zip``,
    ``.zip.zip``, ``_asc.zip``, ``_tin.zip``), an ``NMT-`` prefix
    (``NMT-N-33-77-B-c-3-3.zip``) and the code without separators
    (``NMT-N34121Cb33.xyz.zip``) name the sheet too; a name of another
    sheet (2 archive records of the inventory) is still an error.
    ``suffix``: the file name ends with the sheet code followed by it,
    compared without case (a view direction of the oblique orthophotomap:
    ``_n`` for ``..._7.125.11.08_N.tif``).
    """
    name = PurePosixPath(urlparse(url).path).name
    lowered = name.lower()
    ending = next((e for e in _ARCHIVE_ENDINGS if lowered.endswith(e)), None)
    stem = name[: -len(ending)] if ending else PurePosixPath(name).stem
    if suffix:
        if not stem.lower().endswith(suffix.lower()):
            raise DownloadError(
                message(
                    "campaigns.url_suffix_mismatch", sheet=sheet, suffix=suffix, url=url
                ),
                sheet=sheet,
            )
        stem = stem[: -len(suffix)]
    token = stem.rsplit("_", 1)[-1]
    if token.upper().startswith("NMT-"):
        token = token[4:]
    expected = SheetParser(sheet).sheet
    try:
        named: str | None = SheetParser(token).sheet
    except ValidationError:
        named = None
    if named != expected and _alnum(token) != _alnum(expected):
        raise DownloadError(
            message("campaigns.url_missing_sheet_code", sheet=sheet, url=url),
            sheet=sheet,
        )


def verify_sheet_extent(path: Path, sheet: str, ext: str) -> None:
    """Check that the ASC header extent lies in the sheet frame (B4; '.asc' only).

    At least ``MIN_FRAME_OVERLAP`` of the file extent must lie inside the
    frame. The frame is taken in the FILE's CRS (the rule of
    ``sidecar.pl_sheet_horizontal_crs``): x < 1e6 means EPSG:2180 - also a
    PL-2000 sheet that GUGiK published in EPSG:2180 (E17); otherwise the
    native CRS of the sheet code (PL-2000 zone). The cell size is ``cellsize`` or
    ``dx``/``dy``. Other extensions are not checked; an unreadable or incomplete
    header raises DownloadError.
    """
    if ext != ".asc":
        return
    h = read_asc_header(path)
    try:
        cx = h["dx"] if "dx" in h else h["cellsize"]
        cy = h["dy"] if "dy" in h else h["cellsize"]
        x0 = h["xllcorner"] if "xllcorner" in h else h["xllcenter"] - cx / 2
        y0 = h["yllcorner"] if "yllcorner" in h else h["yllcenter"] - cy / 2
        x1, y1 = x0 + h["ncols"] * cx, y0 + h["nrows"] * cy
    except KeyError as e:
        raise DownloadError(
            message(
                "campaigns.asc_header_incomplete",
                name=path.name,
                error=reason(e),
                sheet=sheet,
            ),
            sheet=sheet,
        ) from e
    parser = SheetParser(sheet)
    frame = parser.get_bbox(crs="EPSG:2180") if x0 < 1e6 else parser.get_bbox()
    ix = max(0.0, min(x1, frame.max_x) - max(x0, frame.min_x))
    iy = max(0.0, min(y1, frame.max_y) - max(y0, frame.min_y))
    area = (x1 - x0) * (y1 - y0)
    if area <= 0 or ix * iy < MIN_FRAME_OVERLAP * area:
        raise DownloadError(
            message(
                "campaigns.sheet_extent_mismatch",
                name=path.name,
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                sheet=sheet,
                min_x=frame.min_x,
                min_y=frame.min_y,
                max_x=frame.max_x,
                max_y=frame.max_y,
                crs=frame.crs,
            ),
            sheet=sheet,
        )


def _cell_size(path: Path, ext: str) -> tuple[float, float]:
    """Return the (x, y) cell size of a grid in metres.

    ``.asc``: ``cellsize`` of the header (keys of any case, the value as any
    float text: ``5``, ``5.0``, ``5.00``), or ``dx`` and ``dy``; ``.tif``:
    ``abs(a)`` and ``abs(e)`` of the GeoTIFF transform.

    Raises
    ------
    KeyError
        The header has neither ``cellsize`` nor ``dx``/``dy``.
    OSError, ValueError
        The GeoTIFF cannot be read.
    """
    if ext == ".asc":
        h = read_asc_header(path)
        return (
            h["dx"] if "dx" in h else h["cellsize"],
            h["dy"] if "dy" in h else h["cellsize"],
        )
    import rasterio  # lazy: an ASC sheet does not need GDAL

    with rasterio.open(path) as dataset:
        transform = dataset.transform
        return abs(transform.a), abs(transform.e)


def failure_text(error: DownloadError) -> str:
    """Return the text of a failed sheet: the error, with its hint for a mismatch.

    A failed unit carries only a message, so the hint of a
    ``ResolutionMismatchError`` (the flags and years of another flight) goes into
    it; any other error is its ``reason``.
    """
    if isinstance(error, ResolutionMismatchError) and error.hint:
        return message("download.error_remedy", text=reason(error), remedy=error.hint)
    return reason(error)


def verify_cell_size(
    path: Path,
    ext: str,
    record: "IndexRecord",
    *,
    sheet: str,
    campaign: str,
    years: Sequence[int] | None = None,
) -> None:
    """Check the cell size of a downloaded grid against its index record (ADR-060).

    A grid (``RASTER_EXTENSIONS``) of a record that declares ``resolution_m``
    must have that cell size within ``CELL_SIZE_TOLERANCE_M`` on both axes
    (``_cell_size``); GUGiK serves 1 m grids under records of the NMT 5 m index.
    Neither the file size nor the flight date is a sign of it. Archives and
    records without ``resolution_m`` are not checked.

    Parameters
    ----------
    path : Path
        The downloaded (staged) file.
    ext : str
        Its extension (``.asc``, ``.tif``; others are not checked).
    record : IndexRecord
        The index record of the file (``url``, ``resolution_m``).
    sheet : str
        The sheet code.
    campaign : str
        The flight as the store names it (``<date>_<id>``).
    years : sequence of int, optional
        Every year the index lists for the sheet, when known: the hint names
        those other than the year of this flight.

    Raises
    ------
    ResolutionMismatchError
        The cell size differs from ``resolution_m``.
    DownloadError
        The cell size cannot be read.
    """
    declared = getattr(record, "resolution_m", None)
    if declared is None or ext not in RASTER_EXTENSIONS:
        return
    try:
        cell = _cell_size(path, ext)
    except (KeyError, OSError, ValueError) as e:
        raise DownloadError(
            message(
                "campaigns.cell_size_unreadable",
                name=path.name,
                error=reason(e),
                declared_m=declared,
                sheet=sheet,
            ),
            sheet=sheet,
        ) from e
    found = next(
        (size for size in cell if abs(size - declared) > CELL_SIZE_TOLERANCE_M), None
    )
    if found is None:
        return
    flight_year = record_year(record)
    others = sorted({y for y in years or () if y != flight_year})
    hint = (
        message("campaigns.resolution_mismatch_hint_years", years=others)
        if others
        else message("campaigns.resolution_mismatch_hint")
    )
    raise ResolutionMismatchError(
        message(
            "campaigns.resolution_mismatch",
            name=path.name,
            found_m=found,
            sheet=sheet,
            campaign=campaign,
            declared_m=declared,
            url=record.url,
        ),
        sheet=sheet,
        campaign=campaign,
        url=record.url,
        declared_m=declared,
        found_m=found,
        hint=hint,
    )
