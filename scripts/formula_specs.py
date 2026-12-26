"""The conventions of the providers' data that Kartograf implements (Nogat CMP-1.8).

``TIER_B`` has one ``TierBSpec`` per family of files, or per rule, where Kartograf
decides on a number. Its ``convention`` has four parts in a fixed order: ``Day`` (the
day of a value and its zone), ``Gaps`` (codes of missing values), ``Sums`` (sums, means
and conversions) and ``Order`` (which of two sources wins); ``none`` where a part does
not apply. ``DELEGATED`` has the computations left to a library (CMP-1.2).

Every other product is a file as its provider writes it, so nothing is decided there:
vectors (BDOT10k, PRG, ZABAGED, RUIAN), orthophotos, point clouds, the EMODnet terrain
of the sea, CORINE and CAMELS-PL.

``python -m scripts.generate_formulas`` writes ``docs/FORMULAS.md`` from both, and
``tests/unit/test_cmp.py`` runs the control case of each spec
(``tests/fixtures/control/<name>/``). The program itself reads neither.
"""

from typing import Final

from scripts.nogat_formulas import Constant, Delegated, Source, TierBSpec

_ADR: Final = "https://github.com/Daldek/Kartograf/blob/main/docs/DECISIONS.md"
_TESTS: Final = "tests/unit/test_cmp.py"


def _convention(*, day: str, gaps: str, sums: str, order: str) -> str:
    """Return the four parts of a convention, in their fixed order."""
    return f"Day: {day}; Gaps: {gaps}; Sums: {sums}; Order: {order}"


def _decision(number: str, locator: str) -> Source:
    return Source(citation=f"Kartograf, {number}", locator=locator, url=_ADR)


_GUGIK: Final = Source(
    citation="GUGiK, sheet indexes of the terrain and surface models (WFS)",
    locator="the fields aktualnosc, dt_pzgik, char_przestrz and url",
    url="https://mapy.geoportal.gov.pl/wss/service/PZGIK/NumerycznyModelTerenuEVRF2007/"
    "WFS/Skorowidze",
)
_ASC: Final = Source(
    citation="GDAL documentation, AAIGrid: Arc/Info ASCII Grid",
    locator="the header of the file",
    url="https://gdal.org/en/stable/drivers/raster/aaigrid.html",
)
_ISRIC: Final = Source(
    citation="ISRIC, SoilGrids 2.0: frequently asked questions",
    locator="the table of mapped units and conversion factors",
    url="https://docs.isric.org/globaldata/soilgrids/SoilGrids_faqs_01.html",
)
_BPV_TO_EVRF: Final = Source(
    citation="EPSG Geodetic Parameter Dataset, Baltic 1957 height to EVRF2007 "
    "height (1)",
    locator="vertical offset 0.13 m, inclination in latitude 0.026 arc-second, "
    "evaluation point 49 deg 55 min N, 15 deg 15 min E",
    url="https://epsg.org/",
)

TIER_B: Final[tuple[TierBSpec, ...]] = (
    # --- GUGiK --------------------------------------------------------------------
    TierBSpec(
        name="gugik_grid_coverage",
        function="kartograf.download.campaigns.measure_coverage",
        definition="Share of the cells of a sheet of NMT or NMPT that have a height",
        convention=_convention(
            day="that of the flight, see gugik_newest_flight",
            gaps="the NODATA_value of the header, -9999 without one; in a GeoTIFF its "
            "nodata tag or alpha band",
            sums="cells with a value over all cells of the header, to 4 decimal places",
            order="none",
        ),
        source=_ASC,
        constants=(
            Constant(name="missing_height", value=-9999.0, unit="m", source=_ASC),
        ),
    ),
    TierBSpec(
        name="gugik_cell_size",
        function="kartograf.download.campaigns._cell_size",
        definition="Cell size of a grid of GUGiK, from its header [m]",
        convention=_convention(
            day="none",
            gaps="none",
            sums="metres as written, along x and y; the size may differ from that of "
            "the index by 1 mm, a larger difference refuses the file",
            order="dx and dy before cellsize; the file before the index",
        ),
        source=_ASC,
    ),
    TierBSpec(
        name="gugik_resolution",
        function="kartograf.providers.pl.skorowidz.metres",
        definition="Resolution of a sheet or a mean error, from the index [m]",
        convention=_convention(
            day="none",
            gaps="an empty field or another text is no value",
            sums="a number in metres, with a decimal point or comma, with or without m",
            order="none",
        ),
        source=_GUGIK,
    ),
    TierBSpec(
        name="gugik_newest_flight",
        function="kartograf.providers.pl.skorowidz.select_sheet_record",
        definition="The flight that gives a sheet when the index has several",
        convention=_convention(
            day="the date of the flight (aktualnosc), kept as the text of the index; "
            "GUGiK names no zone",
            gaps="a record without a system or a resolution is passed over",
            sums="none",
            order=(
                "among the records of the system, resolution and format asked for: "
                "the latest flight, then the latest date of the archive (dt_pzgik), "
                "then the last address by its text"
            ),
        ),
        source=_decision("ADR-028", "the choice of a campaign"),
    ),
    TierBSpec(
        name="pl_land_mask",
        function="kartograf.providers.pl.prg.LandMask.apply",
        definition="Heights of a cutout of NMT or NMPT outside the land of Poland",
        convention=_convention(
            day="none",
            gaps=(
                "the service writes 0 both abroad and at a height of 0 m; a cell "
                "whose centre is off the land of PRG becomes -9999, a 0 on land stays "
                "a height"
            ),
            sums="none",
            order="the boundary of PRG before the value of the service; the sea "
            "(W02, W03) before the country (A00), which holds it",
        ),
        source=_decision("ADR-035", "the land mask"),
    ),
    # --- CUZK ---------------------------------------------------------------------
    TierBSpec(
        name="cuzk_heights",
        function="kartograf.providers.cuzk.raster.CuzkRasterProvider._apply_vertical_shift",
        definition="Heights of the Czech terrain and surface models in EVRF2007 [m]",
        convention=_convention(
            day="none",
            gaps="the nodata tag of the file, -9999 without one; it is not shifted",
            sums="the height in Bpv plus the offset at the centre of the cell: 0.13 m "
            "and an inclination in latitude",
            order="none",
        ),
        source=_BPV_TO_EVRF,
    ),
    # --- ISRIC --------------------------------------------------------------------
    TierBSpec(
        name="soilgrids_units",
        function="kartograf.providers.soilgrids.SoilUnits.to_extra",
        definition="Unit of the integers of a SoilGrids file, and the usual unit",
        convention=_convention(
            day="none",
            gaps="0 where the land has no soil",
            sums="the file keeps the integers of ISRIC, the sidecar has the units and "
            "the divisor",
            order="none",
        ),
        source=_ISRIC,
    ),
    TierBSpec(
        name="soilgrids_fractions",
        function="kartograf.hydrology.hsg._classify_hsg",
        definition="Hydrologic soil group of a cell from its clay, sand and silt",
        convention=_convention(
            day="none",
            gaps=(
                "0 in all three, the nodata tag of a file or NaN in one of them: "
                "group 0; a negative value in another cell is refused"
            ),
            sums="the integers in g/kg as they are; a share is taken of the sum of the "
            "three, so no unit is converted and nothing is rounded",
            order=(
                "of several layers the one of the lowest conductivity, the shallowest "
                "of equal ones; a gap in one layer is a gap"
            ),
        ),
        source=_decision("ADR-025 and ADR-061", "the texture and the layers"),
    ),
    # --- rasters of any provider ----------------------------------------------------
    TierBSpec(
        name="cell_area",
        function="kartograf.hydrology.areas.cell_areas",
        definition="Area of a cell on the ellipsoid of its system [m2]",
        convention=_convention(
            day="none",
            gaps="a gap has an area too, reported apart",
            sums="in degrees the area between the meridians and parallels of the cell; "
            "on a plane its area over the areal scale of the projection there",
            order="none",
        ),
        source=_decision("ADR-068", "true areas"),
    ),
)

DELEGATED: Final[tuple[Delegated, ...]] = (
    Delegated(
        name="Change of a horizontal system",
        library="pyproj (PROJ)",
        versions="pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1)",
        smoke_case="52 deg N on the central meridian of EPSG:2180: easting 500000 m, "
        "northing from the arc of the meridian, within 1 mm",
        test=f"{_TESTS}::test_pyproj_puts_a_point_where_the_meridian_arc_says",
    ),
    Delegated(
        name="Change of a system of heights",
        library="pyproj (PROJ)",
        versions="pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1)",
        smoke_case=(
            "the control case cuzk_heights: Bpv to EVRF2007 by the parameters of "
            "EPSG, within 1 mm"
        ),
        test=f"{_TESTS}::test_a_piece_of_a_provider_s_file_gives_the_expected_result",
    ),
    Delegated(
        name="Area of a polygon on the ellipsoid",
        library="pyproj.Geod (GeographicLib)",
        versions="pyproj>=3.6 (3.8.0 locked, PROJ 9.8.1)",
        smoke_case=(
            "the control case cell_area: a cell of SoilGrids by the closed formula of "
            "the zone between two parallels, within 1e-6"
        ),
        test=f"{_TESTS}::test_a_piece_of_a_provider_s_file_gives_the_expected_result",
    ),
    Delegated(
        name="Resampling of a grid to another system",
        library="rasterio (GDAL warp, bilinear)",
        versions="rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2)",
        smoke_case="an inclined plane of EPSG:2180 on a grid of EPSG:5514 keeps its "
        "heights, within 5 mm",
        test=f"{_TESTS}::test_gdal_keeps_an_inclined_plane",
    ),
    Delegated(
        name="Cells inside an outline",
        library="rasterio.features (GDAL rasterize)",
        versions="rasterio>=1.3 (1.5.2 locked, GDAL 3.12.2)",
        smoke_case="the control case pl_land_mask: a cell belongs to the outline that "
        "holds its centre",
        test=f"{_TESTS}::test_a_piece_of_a_provider_s_file_gives_the_expected_result",
    ),
)
"""The computations Kartograf leaves to PROJ, GeographicLib and GDAL (CMP-1.2)."""
