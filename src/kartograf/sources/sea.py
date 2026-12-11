"""
The releases of the products of ``sea download`` as the registry pins them (ADR-067).

``bathymetry`` is EMODnet Bathymetry's Digital Terrain Model of the European seas
(``DtmRelease``): a cutout of an area from the release's grid on EMODnet's ERDDAP
(every layer of the DTM, LAT), or a whole published tile in a format and vertical
reference EMODnet publishes it in. ``coastline`` is EMODnet's satellite-derived
coastline of Europe (``CoastlineRelease``): the archive of one vertical level, a stored
member of the release's ZIP read by range requests. Each table was read from the
provider on 2026-12-10 (ADR-067, ``tests/fixtures/sea/README.md``). A release is a row,
added once its layout is checked; one the registry cannot read carries a ``refusal``
instead, a catalog message that says why. The releases of a product are listed oldest
first: the newest one read is the default of ``version`` (as for CAMELS-PL, ADR-062).
Pure data and functions, no IO.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction

from kartograf.messages import message

# The registry keys of the sources of ``sea download``.
BATHYMETRY_KEY = "eu.emodnet.bathymetry"
COASTLINE_KEY = "eu.emodnet.coastline"

# The tile grid of the EMODnet DTM over the European seas: eight columns of 9.875
# degrees from 36 W and eight rows of 9.375 degrees from 90 N, rows A to H and columns
# 1 to 8 (``emodnet:download_tiles`` of https://ows.emodnet-bathymetry.eu/wfs, read on
# 2026-12-10: 58 of the 64 cells hold a tile; the WFS draws row A to 88 N, the grid
# reaches 90 N).
_GRID_WEST = -36.0
_GRID_NORTH = 90.0
_COLUMN = 9.875
_ROW = 9.375
_ROWS = "ABCDEFGH"
# The extent of the European grid (west, south, east, north; EPSG:4326): the cell
# edges of the axes of the release's ERDDAP grid (``actual_range`` of ``longitude``
# and ``latitude`` half a cell inside), "a Lat Lon box with 36W,15N; 43E,90N".
DTM_EXTENT = (-36.0, 15.0, 43.0, 90.0)
# The cells of one degree: the DTM's grid is 1/16 arc minute (about 115 m).
DTM_CELLS_PER_DEGREE = 960
# A cell edge given in a float within this share of a cell is that edge (a box
# rebuilt from the edges of a grid selects that grid again).
_EDGE = 1e-6


@dataclass(frozen=True)
class DtmFile:
    """A file of a published DTM tile: its vertical reference and format.

    ``suffix`` is the part of the published name that names them
    (``<tile>_<release>.<suffix>.zip``): ``nc``, ``tif`` and ``asc`` are LAT, ``msl``
    the ESRI ASCII grid that EMODnet converted to MSL with Deltares' GTSM tide model.
    """

    vertical_crs: str
    format: str
    suffix: str


@dataclass(frozen=True)
class DtmRelease:
    """A release of the EMODnet DTM of the European seas.

    ``erddap`` is the id of its grid on EMODnet's ERDDAP and ``layers`` the variables
    of that grid a cutout holds (LAT); ``tile_url`` the address of a published tile
    (``{tile}`` and ``{suffix}``), ``tiles`` the codes of its tiles and ``files`` what
    each tile is published as. ``lines`` are the lines its files carry: the citation
    EMODnet asks for and the acknowledgement of its data products.
    """

    version: str
    published: str
    record: str
    doi: str
    erddap: str
    layers: tuple[str, ...]
    tile_url: str
    tiles: tuple[str, ...]
    files: tuple[DtmFile, ...]
    lines: tuple[str, ...]
    refusal: str | None = None

    def file(self, vertical_crs: str, format: str) -> DtmFile | None:
        """Return the published file of a vertical reference and a format, or None."""
        return next(
            (
                f
                for f in self.files
                if (f.vertical_crs, f.format) == (vertical_crs, format)
            ),
            None,
        )

    def formats(self, vertical_crs: str) -> tuple[str, ...]:
        """Return the formats a tile of ``vertical_crs`` is published in."""
        return tuple(f.format for f in self.files if f.vertical_crs == vertical_crs)

    def tile_address(self, tile: str, file: DtmFile) -> str:
        """Return the URL of the published ZIP of ``tile`` as ``file``."""
        return self.tile_url.format(tile=tile, suffix=file.suffix)


@dataclass(frozen=True)
class CoastlineMember:
    """The archive of one vertical level in the ZIP of a coastline release.

    ``path`` is its name in the ZIP, ``size`` and ``crc32`` those of its bytes as the
    central directory gives them (a stored member: the bytes are the archive itself,
    a shapefile of the coastline at that level).
    """

    vertical_crs: str
    path: str
    size: int
    crc32: str


@dataclass(frozen=True)
class CoastlineRelease:
    """A release of EMODnet's coastlines: its ZIP and the members Kartograf reads.

    ``regions`` are the values of ``region`` whose coastline the members are.
    """

    version: str
    published: str
    record: str
    doi: str
    url: str
    size: int
    regions: tuple[str, ...]
    members: tuple[CoastlineMember, ...]
    lines: tuple[str, ...]
    refusal: str | None = None

    def member(self, vertical_crs: str) -> CoastlineMember | None:
        """Return the member of a vertical level, or None."""
        return next((m for m in self.members if m.vertical_crs == vertical_crs), None)


@dataclass(frozen=True)
class DtmCells:
    """The cells of the DTM grid a cutout holds: inclusive column and row indices.

    Column 0 is the westernmost of the grid (36 W), row 0 the southernmost (15 N).
    """

    first_column: int
    last_column: int
    first_row: int
    last_row: int

    @property
    def columns(self) -> int:
        """Return the number of columns."""
        return self.last_column - self.first_column + 1

    @property
    def rows(self) -> int:
        """Return the number of rows."""
        return self.last_row - self.first_row + 1

    @property
    def count(self) -> int:
        """Return the number of cells."""
        return self.columns * self.rows

    @property
    def extent(self) -> tuple[float, float, float, float]:
        """Return the cell edges around the cells (west, south, east, north)."""
        west, south = DTM_EXTENT[0], DTM_EXTENT[1]
        return (
            _edge(west, self.first_column),
            _edge(south, self.first_row),
            _edge(west, self.last_column + 1),
            _edge(south, self.last_row + 1),
        )

    @property
    def centres(self) -> tuple[float, float, float, float]:
        """Return the centres of the corner cells (west, south, east, north)."""
        west, south = DTM_EXTENT[0], DTM_EXTENT[1]
        half = Fraction(1, 2)
        return (
            _edge(west, self.first_column + half),
            _edge(south, self.first_row + half),
            _edge(west, self.last_column + half),
            _edge(south, self.last_row + half),
        )


def _edge(origin: float, cells: int | Fraction) -> float:
    """Return the coordinate ``cells`` cells from ``origin``, rounded once."""
    return float(Fraction(origin) + Fraction(cells) / DTM_CELLS_PER_DEGREE)


def dtm_cells(area: tuple[float, float, float, float]) -> DtmCells:
    """Return the cells of the grid that an area (EPSG:4326) overlaps.

    ``area`` is ``(west, south, east, north)`` within ``DTM_EXTENT``; an edge within
    ``_EDGE`` of a cell edge is taken as that edge, so the extent of a cutout selects
    the same cells again. A point or a line still holds the cell it lies in.
    """
    west, south, east, north = area
    x0, y0 = DTM_EXTENT[0], DTM_EXTENT[1]
    first_column = math.floor((west - x0) * DTM_CELLS_PER_DEGREE + _EDGE)
    last_column = math.ceil((east - x0) * DTM_CELLS_PER_DEGREE - _EDGE) - 1
    first_row = math.floor((south - y0) * DTM_CELLS_PER_DEGREE + _EDGE)
    last_row = math.ceil((north - y0) * DTM_CELLS_PER_DEGREE - _EDGE) - 1
    return DtmCells(
        first_column,
        max(first_column, last_column),
        first_row,
        max(first_row, last_row),
    )


def within_extent(area: tuple[float, float, float, float]) -> bool:
    """Say whether an area (EPSG:4326) lies within the grid of the DTM."""
    west, south, east, north = area
    x0, y0, x1, y1 = DTM_EXTENT
    return x0 <= west and y0 <= south and east <= x1 and north <= y1


def dtm_tile_bbox(code: str) -> tuple[float, float, float, float]:
    """Return the extent of a DTM tile in EPSG:4326 (west, south, east, north).

    Raises
    ------
    ValueError
        ``code`` is no cell of the grid (``A1`` to ``H8``).
    """
    if len(code) != 2 or code[0] not in _ROWS or code[1] not in "12345678":
        raise ValueError(f"no tile of the EMODnet grid: {code!r}")
    row, column = _ROWS.index(code[0]), int(code[1]) - 1
    west = _GRID_WEST + column * _COLUMN
    north = _GRID_NORTH - row * _ROW
    return (west, north - _ROW, west + _COLUMN, north)


def dtm_tiles_of(
    release: DtmRelease, area: tuple[float, float, float, float]
) -> tuple[str, ...]:
    """Return the tiles of ``release`` that an area (EPSG:4326) overlaps, in order."""
    west, south, east, north = area
    found = []
    for code in release.tiles:
        x0, y0, x1, y1 = dtm_tile_bbox(code)
        if x0 < east and west < x1 and y0 < north and south < y1:
            found.append(code)
    return tuple(found)


# EMODnet asks every user of a data product for this acknowledgement (its terms of use,
# "How to acknowledge EMODnet services and data originators", read on 2026-12-10).
_EMODNET_PRODUCT = (
    "This data product was created by EMODnet (https://emodnet.ec.europa.eu/en/), and "
    "is owned by the EU and licensed under the Creative Commons Attribution 4.0 "
    "International (CC BY 4.0) license."
)
# The citations of "How to cite EMODnet Bathymetry products"
# (https://emodnet.ec.europa.eu/en/bathymetry, read on 2026-12-10), each break of the
# page a space.
_DTM_2024_CITATION = (
    "EMODnet Digital Bathymetry (DTM 2024). EMODnet Bathymetry Consortium "
    "https://doi.org/10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1"
)
_COASTLINE_2022_CITATION = (
    "EMODnet Bathymetry - World Coastline version 2022. Deltares (2023): EMODnet "
    "Bathymetry consortium https://doi.org/10.12770/36821cff-56db-4e96-8426-ddfe68240c4b"
)

# The European tiles of DTM 2024 (``emodnet:download_tiles``, ``dtm_release`` 2024):
# the 58 cells of the grid that hold one. The 59th tile, ``caribbean``, is another
# grid (70 W to 60 W) with a citation of its own, not a tile of this one.
_DTM_2024_TILES = (
    *(f"A{c}" for c in range(1, 9)),
    *(f"B{c}" for c in range(1, 9)),
    *(f"C{c}" for c in range(1, 9)),
    *(f"D{c}" for c in range(1, 8)),
    *(f"E{c}" for c in range(1, 9)),
    *(f"F{c}" for c in range(1, 9)),
    "G1",
    "G2",
    "G3",
    "G5",
    "G6",
    "G7",
    "G8",
    "H1",
    "H2",
    "H3",
    "H8",
)

DTM_RELEASES: tuple[DtmRelease, ...] = (
    DtmRelease(
        version="2024",
        published="2024-12-31",
        record="cf51df64-56f9-4a99-b1aa-36b8d7b743a1",
        doi="10.12770/cf51df64-56f9-4a99-b1aa-36b8d7b743a1",
        erddap="bathymetry_dtm_2024",
        # the order of the variables of the grid (its DAS)
        layers=(
            "elevation",
            "value_count",
            "cdi_index",
            "interpolation_flag",
            "elevation_max",
            "elevation_min",
            "stdev",
        ),
        tile_url="https://downloads.emodnet-bathymetry.eu/v12/{tile}_2024.{suffix}.zip",
        tiles=_DTM_2024_TILES,
        files=(
            DtmFile("LAT", "NETCDF", "nc"),
            DtmFile("LAT", "TIFF", "tif"),
            DtmFile("LAT", "ASC", "asc"),
            DtmFile("MSL", "ASC", "msl"),
        ),
        lines=(_DTM_2024_CITATION, _EMODNET_PRODUCT),
    ),
)

COASTLINE_RELEASES: tuple[CoastlineRelease, ...] = (
    CoastlineRelease(
        version="2022",
        published="2023-03-15",
        record="36821cff-56db-4e96-8426-ddfe68240c4b",
        doi="10.12770/36821cff-56db-4e96-8426-ddfe68240c4b",
        url="https://downloads.emodnet-bathymetry.eu/v11/EMODnet_Bathymetry_2022_coastlines.zip",
        size=812964074,
        regions=("europe",),
        members=(
            CoastlineMember(
                "LAT", "Europe_2022_satellite_coastline_LAT.zip", 199598963, "870c762b"
            ),
            CoastlineMember(
                "MSL", "Europe_2022_satellite_coastline_MSL.zip", 189202822, "18d89959"
            ),
            CoastlineMember(
                "HAT", "Europe_2022_satellite_coastline_HAT.zip", 190548863, "a6774da7"
            ),
        ),
        lines=(_COASTLINE_2022_CITATION, _EMODNET_PRODUCT),
    ),
    CoastlineRelease(
        version="2024",
        published="2024-01-31",
        record="be8828f0-9390-4e5d-8f30-6831463d4d4b",
        doi="10.12770/be8828f0-9390-4e5d-8f30-6831463d4d4b",
        url="https://downloads.emodnet-bathymetry.eu/v12/EMODnet_Bathymetry_2024_coastlines.zip",
        size=2555020792,
        regions=(),
        members=(),
        lines=(),
        refusal=message("sea.coastline_2024_refusal"),
    ),
)


def read_releases[R: DtmRelease | CoastlineRelease](
    releases: Sequence[R],
) -> tuple[R, ...]:
    """Return the releases that are read, oldest first (the last is the default)."""
    return tuple(release for release in releases if release.refusal is None)


def release_lines(key: str, version: str | None) -> tuple[str, ...] | None:
    """Return the lines of the release ``version`` of the sea source ``key``.

    ``None`` for a source that is not one of ``sea download`` (the caller reads its
    own); ``()`` for a version the registry does not read.
    """
    releases: Sequence[DtmRelease | CoastlineRelease]
    if key == BATHYMETRY_KEY:
        releases = DTM_RELEASES
    elif key == COASTLINE_KEY:
        releases = COASTLINE_RELEASES
    else:
        return None
    for release in releases:
        if release.version == version and release.refusal is None:
            return release.lines
    return ()


def segment_tokens(key: str) -> tuple[tuple[str, ...], ...]:
    """Return the content tokens of the segments a sea source is stored in.

    ``<vertical reference>_<format>`` of a DTM file (``lat_netcdf``), the vertical
    level of a coastline (``msl``); none for another source.
    """
    found: Iterable[tuple[str, ...]]
    if key == BATHYMETRY_KEY:
        found = (
            (file.vertical_crs.lower(), file.format.lower())
            for release in read_releases(DTM_RELEASES)
            for file in release.files
        )
    elif key == COASTLINE_KEY:
        found = (
            (member.vertical_crs.lower(),)
            for release in read_releases(COASTLINE_RELEASES)
            for member in release.members
        )
    else:
        return ()
    return tuple(dict.fromkeys(found))
