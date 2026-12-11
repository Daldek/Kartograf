"""``validate_sea_request``: the choice of ``sea download`` checked without network
(ADR-067). The product, one selection the product takes, the vertical reference, the
format, the release and the area of a cutout: each refusal is a ``ValidationError``
naming the argument (``option``, or ``options`` of a choice among them) and the values
it takes (``allowed``); a valid choice is the one file of the request."""

import json
from fractions import Fraction

import pytest

from kartograf.core.bbox import BBox, transform_bbox
from kartograf.download.sea import (
    CUTOUT_CELLS,
    sea_product_choices,
    validate_sea_request,
)
from kartograf.exceptions import ValidationError
from kartograf.messages import message
from kartograf.sources.sea import DTM_RELEASES
from tests.support.sea import CUTOUT_BBOX, CUTOUT_EDGES, CUTOUT_URL

DROGDEN = BBox(12.55, 55.45, 12.85, 55.65, "EPSG:4326")
PRODUCTS = ("bathymetry", "coastline")
AREA = ("bbox", "geometry", "tile")
TILES = DTM_RELEASES[0].tiles
CELL = 1 / 960  # a cell of the DTM grid, in degrees

_REFUSALS = [
    pytest.param(
        {},
        ("product", None, PRODUCTS),
        message("sea.product_required", choices=sea_product_choices()),
        id="no-product",
    ),
    pytest.param(
        {"product": "basins"},
        ("product", None, PRODUCTS),
        message("sea.unknown_product", product="basins", choices=sea_product_choices()),
        id="unknown-product",
    ),
    pytest.param(
        {"product": "bathymetry", "vertical_crs": "LAT"},
        (None, AREA, None),
        message(
            "sea.one_selection",
            flags="--bbox, --geometry, --tile",
            product="bathymetry",
        ),
        id="no-selection",
    ),
    pytest.param(
        {"product": "bathymetry", "bbox": DROGDEN, "tile": "D5", "vertical_crs": "LAT"},
        (None, ("bbox", "tile"), None),
        message(
            "sea.one_selection",
            flags="--bbox, --geometry, --tile",
            product="bathymetry",
        ),
        id="two-selections",
    ),
    pytest.param(
        {"product": "coastline", "tile": "D5", "vertical_crs": "MSL"},
        ("tile", None, ("region",)),
        message(
            "sea.selection_not_for_product",
            flag="--tile",
            product="coastline",
            flags="--region",
        ),
        id="tile-of-the-coastline",
    ),
    pytest.param(
        {"product": "bathymetry", "region": "europe", "vertical_crs": "LAT"},
        ("region", None, AREA),
        message(
            "sea.selection_not_for_product",
            flag="--region",
            product="bathymetry",
            flags="--bbox, --geometry, --tile",
        ),
        id="region-of-the-dtm",
    ),
    pytest.param(
        {
            "product": "coastline",
            "region": "europe",
            "vertical_crs": "MSL",
            "format": "ASC",
        },
        ("format", None, None),
        message("sea.format_not_for_product", product="coastline"),
        id="format-of-the-coastline",
    ),
    pytest.param(
        # the Caribbean grid of EMODnet is another grid, not a tile of this one
        {
            "product": "bathymetry",
            "bbox": BBox(-70, 15, -60, 20, "EPSG:4326"),
            "vertical_crs": "LAT",
        },
        ("bbox", None, None),
        message(
            "sea.outside_extent",
            west="-70.0000",
            south="15.0000",
            east="-60.0000",
            north="20.0000",
        ),
        id="area-outside-the-grid",
    ),
    pytest.param(
        {"product": "bathymetry", "bbox": DROGDEN, "vertical_crs": "MSL"},
        ("vertical_crs", None, ("LAT",)),
        message("sea.cutout_lat_only", value="MSL"),
        id="cutout-in-msl",
    ),
    pytest.param(
        {
            "product": "bathymetry",
            "bbox": DROGDEN,
            "vertical_crs": "LAT",
            "format": "TIFF",
        },
        ("format", None, ("NETCDF",)),
        message("sea.cutout_format", value="TIFF"),
        id="cutout-in-tiff",
    ),
    pytest.param(
        {"product": "bathymetry", "tile": "D5", "vertical_crs": "LAT"},
        ("format", None, ("NETCDF", "TIFF", "ASC")),
        message(
            "sea.tile_format_required", vertical_crs="LAT", formats="NETCDF, TIFF, ASC"
        ),
        id="lat-tile-without-format",
    ),
    pytest.param(
        {
            "product": "bathymetry",
            "tile": "D6",
            "vertical_crs": "MSL",
            "format": "TIFF",
        },
        ("format", None, ("ASC",)),
        message("sea.unknown_format", value="TIFF", vertical_crs="MSL", formats="ASC"),
        id="msl-tile-in-tiff",
    ),
    pytest.param(
        # a cell of the grid that holds no published tile
        {
            "product": "bathymetry",
            "tile": "D8",
            "vertical_crs": "LAT",
            "format": "NETCDF",
        },
        ("tile", None, TILES),
        message("sea.unknown_tile", value="D8", version="2024", tiles=", ".join(TILES)),
        id="unpublished-tile",
    ),
    pytest.param(
        {"product": "coastline", "region": "baltic", "vertical_crs": "MSL"},
        ("region", None, ("europe",)),
        message("sea.unknown_region", value="baltic", version="2022", regions="europe"),
        id="unknown-region",
    ),
    pytest.param(
        {"product": "coastline", "region": "europe"},
        ("vertical_crs", None, ("LAT", "MSL", "HAT")),
        message(
            "sea.vertical_crs_required", product="coastline", values="LAT, MSL, HAT"
        ),
        id="no-vertical-crs",
    ),
    pytest.param(
        {
            "product": "coastline",
            "region": "europe",
            "vertical_crs": "MSL",
            "version": "2024",
        },
        ("version", None, ("2022",)),
        message(
            "sea.refused_version",
            version="2024",
            dataset=message("sea.dataset_coastline"),
            doi="10.12770/be8828f0-9390-4e5d-8f30-6831463d4d4b",
            refusal=message("sea.coastline_2024_refusal"),
            versions="2022",
        ),
        id="coastline-2024-refused-with-its-reason",
    ),
    pytest.param(
        {
            "product": "bathymetry",
            "bbox": DROGDEN,
            "vertical_crs": "LAT",
            "version": "2030",
        },
        ("version", None, ("2024",)),
        message(
            "sea.unknown_version",
            version="2030",
            dataset=message("sea.dataset_bathymetry"),
            product="bathymetry",
            versions="2024",
        ),
        id="unknown-version",
    ),
]


@pytest.mark.parametrize(("choice", "named", "text"), _REFUSALS)
def test_validate_sea_request_refusal_names_the_option_and_its_values(
    choice, named, text
):
    with pytest.raises(ValidationError) as raised:
        validate_sea_request(**{"product": None, **choice})

    error = raised.value
    assert (error.option, error.options, error.allowed) == named
    assert str(error) == text


def test_validate_sea_request_area_over_the_limit_names_its_tiles():
    """10 to 14 E, 54 to 57 N: 3,840 x 2,880 cells, more than ``CUTOUT_CELLS``; the
    text names the tiles that hold the area (columns 5 and 6 of row D)."""
    area = BBox(10, 54, 14, 57, "EPSG:4326")

    with pytest.raises(ValidationError) as raised:
        validate_sea_request(product="bathymetry", bbox=area, vertical_crs="LAT")

    assert (raised.value.option, raised.value.allowed) == ("bbox", None)
    assert "A cutout of 11059200 cells" in str(raised.value)
    assert str(raised.value).endswith("--tile (D5, D6)")


def _cells(columns: int, rows: int) -> BBox:
    """A box of ``columns`` x ``rows`` cells from the cell edge 10 E, 54 N."""
    east = float(10 + Fraction(columns, 960))
    north = float(54 + Fraction(rows, 960))
    return BBox(10.0, 54.0, east, north, "EPSG:4326")


def test_validate_sea_request_takes_an_area_of_exactly_the_cell_limit():
    """4,000 x 2,500 cells are the limit itself; one more column is over it."""
    limit = validate_sea_request(
        product="bathymetry", bbox=_cells(4000, 2500), vertical_crs="LAT"
    )

    with pytest.raises(ValidationError) as over:
        validate_sea_request(
            product="bathymetry", bbox=_cells(4001, 2500), vertical_crs="LAT"
        )

    assert limit.cells is not None
    assert limit.cells.count == CUTOUT_CELLS == 10_000_000
    assert over.value.option == "bbox"


def test_validate_sea_request_snaps_the_area_out_to_the_cell_edges():
    """The recorded area: the request holds the edges of the 4 x 3 cells it overlaps,
    the URL is the one ERDDAP answered, and the edges select those cells again."""
    job = validate_sea_request(
        product="bathymetry", bbox=CUTOUT_BBOX, vertical_crs="LAT"
    )

    again = validate_sea_request(
        product="bathymetry",
        bbox=BBox(*CUTOUT_EDGES, "EPSG:4326"),
        vertical_crs="LAT",
    )

    assert job.cells is not None
    assert (job.cells.columns, job.cells.rows) == (4, 3)
    assert job.request == {
        "bbox": CUTOUT_EDGES,
        "bbox_crs": "EPSG:4326",
        "vertical_crs": "LAT",
        "format": "NETCDF",
        "version": "2024",
    }
    assert job.url == CUTOUT_URL
    assert (again.cells, again.url, again.request) == (job.cells, job.url, job.request)


def test_validate_sea_request_corners_on_cell_edges_hold_the_cells_between_them():
    """Narva Bay, 28.1 to 28.15 E, 59.5 to 59.55 N: corners on cell edges, though the
    floats of 28.1 and 28.15 lie a hair inside the cells beyond them; the cutout is
    the 48 x 48 cells between the corners."""
    area = BBox(28.1, 59.5, 28.15, 59.55, "EPSG:4326")

    job = validate_sea_request(product="bathymetry", bbox=area, vertical_crs="LAT")

    assert job.cells is not None
    assert (job.cells.columns, job.cells.rows) == (48, 48)
    assert job.request["bbox"] == [28.1, 59.5, 28.15, 59.55]


def test_validate_sea_request_geometry_selects_the_cells_of_its_envelope(tmp_path):
    """A triangle whose envelope is the recorded area: the cells, the URL and the
    request of that area; the parent request is the envelope."""
    path = tmp_path / "area.geojson"
    ring = [
        [12.7001, 55.5501],
        [12.7039, 55.5501],
        [12.702, 55.5529],
        [12.7001, 55.5501],
    ]
    feature = {
        "type": "Feature",
        "properties": {},
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))

    job = validate_sea_request(product="bathymetry", geometry=path, vertical_crs="LAT")

    assert (job.url, job.request["bbox"]) == (CUTOUT_URL, CUTOUT_EDGES)
    assert job.parent == {
        "bbox": [12.7001, 55.5501, 12.7039, 55.5529],
        "bbox_crs": "EPSG:4326",
        "countries": ["EU"],
    }


def test_validate_sea_request_bbox_in_metres_is_cut_from_its_envelope_in_degrees():
    """A box in PL-1992 over the Szczecin Lagoon: the cells of its envelope in
    EPSG:4326, each edge at most a cell outside it; the parent request is the box as
    asked."""
    asked = BBox(200000, 640000, 230000, 660000, "EPSG:2180")
    envelope = transform_bbox(asked, "EPSG:4326")

    job = validate_sea_request(product="bathymetry", bbox=asked, vertical_crs="LAT")

    west, south, east, north = job.request["bbox"]
    assert job.request["bbox_crs"] == "EPSG:4326"
    assert 0 <= envelope.min_x - west < CELL and 0 <= envelope.min_y - south < CELL
    assert 0 <= east - envelope.max_x < CELL and 0 <= north - envelope.max_y < CELL
    assert job.parent == {
        "bbox": [200000.0, 640000.0, 230000.0, 660000.0],
        "bbox_crs": "EPSG:2180",
        "countries": ["EU"],
    }


def test_validate_sea_request_reads_the_newest_release_without_version():
    """The DTM of 2024; the coastline of 2022, the newest release the registry reads
    (its 2024 release is refused)."""
    dtm = validate_sea_request(product="bathymetry", bbox=DROGDEN, vertical_crs="LAT")
    coast = validate_sea_request(
        product="coastline", region="europe", vertical_crs="MSL"
    )

    assert (dtm.request["version"], dtm.label) == ("2024", "2024-12-31")
    assert (coast.request["version"], coast.label) == ("2022", "2023-03-15")


def test_validate_sea_request_takes_the_choices_in_any_letter_case():
    tile = validate_sea_request(
        product="bathymetry", tile="d5", vertical_crs="lat", format="netcdf"
    )
    coast = validate_sea_request(
        product="coastline", region="Europe", vertical_crs="msl"
    )

    assert tile.request == {
        "tile": "D5",
        "vertical_crs": "LAT",
        "format": "NETCDF",
        "version": "2024",
    }
    assert tile.url == "https://downloads.emodnet-bathymetry.eu/v12/D5_2024.nc.zip"
    assert coast.request == {
        "region": "europe",
        "vertical_crs": "MSL",
        "version": "2022",
    }
