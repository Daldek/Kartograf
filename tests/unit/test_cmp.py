"""The conventions of the providers' data against pieces of their files (Nogat CMP-1.8).

``scripts/formula_specs.py`` declares each convention; its control case is
``tests/fixtures/control/<name>/case.json`` (further ones ``case_<what>.json``): a piece
of a provider's real file, where it comes from, the arguments of the function and the
result expected, worked out by hand from the provider's file and description and never
recorded from the function.
"""

import importlib
import json
import math
import re
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import rasterio
from jsonschema import Draft202012Validator
from pyproj import Transformer
from rasterio.transform import from_origin

from kartograf.core.bbox import BBox
from kartograf.hydrology.hsg import HSG_VALUES
from kartograf.providers.cuzk import create_cz_raster_provider
from kartograf.providers.cuzk.raster import CUZK_NODATA
from kartograf.providers.pl.prg import fetch_land_mask
from kartograf.providers.pl.skorowidz import SkorowidzRecord, horizontal_crs_of, metres
from kartograf.providers.soilgrids import PROPERTY_UNITS
from kartograf.transform.crs import (
    CONTENT_POLICY,
    TransformPolicy,
    build_pinned_transform,
)
from kartograf.transform.raster import warp_to_grid
from scripts.formula_specs import DELEGATED, TIER_B
from scripts.generate_formulas import DOCUMENT, document
from scripts.nogat_formulas import convert
from tests.conftest import RecordedIndex

ROOT = Path(__file__).resolve().parents[2]
CONTROL = ROOT / "tests" / "fixtures" / "control"
CASES = sorted(CONTROL.glob("*/case*.json"))
SPECS = {spec.name: spec for spec in TIER_B}
_PARTS = re.compile(r"Day: .+; Gaps: .+; Sums: .+; Order: .+")


# --- how the functions that take the program's own types are called -----------------


def _raster(path: Path, values: Any, crs: str, transform: Any, **tags: Any) -> Path:
    data = np.asarray(values, dtype="float32")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        dtype="float32",
        count=1,
        height=data.shape[0],
        width=data.shape[1],
        crs=crs,
        transform=transform,
        **tags,
    ) as target:
        target.write(data, 1)
    return path


def _values(path: Path) -> list[list[float]]:
    with rasterio.open(path) as source:
        found: list[list[float]] = source.read(1).tolist()
    return found


def _newest_flight(
    function: Callable[..., Any], folder: Path, *, records: Any, **asked: Any
) -> str:
    def record(raw: dict[str, str]) -> SkorowidzRecord:
        system, zone = horizontal_crs_of(raw["uklad_xy"])
        return SkorowidzRecord(
            url=raw["url"],
            sheet=asked["sheet"],
            aktualnosc=raw["aktualnosc"],
            dt_pzgik=raw["dt_pzgik"],
            layer="",
            system=system,
            zone=zone,
            resolution_m=metres(raw["char_przestrz"]),
            full_sheet=None,
            raw=raw,
        )

    url: str = function([record(raw) for raw in records], **asked).url
    return url


def _land_mask(
    function: Callable[..., Any],
    folder: Path,
    *,
    west: float,
    north: float,
    cell_m: float,
    values: Any,
) -> dict[str, Any]:
    path = _raster(
        folder / "cutout.tif",
        values,
        "EPSG:2180",
        from_origin(west, north, cell_m, cell_m),
    )
    area = BBox(465000, 735000, 490000, 765000, "EPSG:2180")
    mask = fetch_land_mask(area, session=RecordedIndex({}, coast=True))  # type: ignore[arg-type]
    masked, zero_on_land = function(mask, path, -9999.0)
    return {"values": _values(path), "masked": masked, "zero_on_land": zero_on_land}


def _czech_heights(
    function: Callable[..., Any],
    folder: Path,
    *,
    crs: str,
    west: float,
    north: float,
    cell_m: float,
    values: Any,
) -> list[list[float]]:
    path = _raster(
        folder / "dmr.tif",
        values,
        crs,
        from_origin(west, north, cell_m, cell_m),
        nodata=CUZK_NODATA,
    )
    provider = create_cz_raster_provider(
        "nmt", resolution="5m", vertical_crs="EVRF2007"
    )
    policy = TransformPolicy(min_accuracy_m=0.2)
    function(provider, path, build_pinned_transform("EPSG:8357", "EPSG:5621", policy))
    return _values(path)


def _soil_units(
    function: Callable[..., Any], folder: Path, *, property: str, value: int
) -> dict[str, Any]:
    units = PROPERTY_UNITS[property]
    return {**function(units), "value": value / units.divisor}


def _soil_groups(
    function: Callable[..., Any], folder: Path, **fractions: list[int]
) -> list[str]:
    cells = [np.array(fractions[name], np.int16) for name in ("clay", "sand", "silt")]
    names = {0: "gap", **{code: group for group, code in HSG_VALUES.items()}}
    return [names[int(code)] for code in function(*cells, (None, None, None))]


def _cell_area(
    function: Callable[..., Any],
    folder: Path,
    *,
    crs: str,
    west: float,
    north: float,
    cell_x: float,
    cell_y: float,
    rows: int,
    columns: int,
) -> dict[str, float]:
    path = _raster(
        folder / "clay.tif",
        np.zeros((rows, columns)),
        crs,
        from_origin(west, north, cell_x, cell_y),
    )
    with rasterio.open(path) as source:
        areas = function(source, (0, rows, 0, columns), path)(0, rows)
    return {"first_m2": float(areas[0, 0]), "last_m2": float(areas[-1, 0])}


CALLS: dict[str, Callable[..., Any]] = {
    "gugik_newest_flight": _newest_flight,
    "pl_land_mask": _land_mask,
    "cuzk_heights": _czech_heights,
    "soilgrids_units": _soil_units,
    "soilgrids_fractions": _soil_groups,
    "cell_area": _cell_area,
}
TOLERANCE = {"cuzk_heights": {"abs": 1e-3}, "cell_area": {"rel": 1e-6}}


def _function(path: str) -> Callable[..., Any]:
    """The function of an import path, ``module.function`` or a method."""
    parts = path.split(".")
    for end in range(len(parts) - 1, 0, -1):
        try:
            found: Any = importlib.import_module(".".join(parts[:end]))
        except ModuleNotFoundError:
            continue
        for name in parts[end:]:
            found = getattr(found, name)
        return found  # type: ignore[no-any-return]
    raise AssertionError(f"{path} cannot be imported")


def _near(found: Any, expected: Any, tolerance: dict[str, float]) -> bool:
    if isinstance(expected, dict):
        return found.keys() == expected.keys() and all(
            _near(found[key], expected[key], tolerance) for key in expected
        )
    if isinstance(expected, list):
        return len(found) == len(expected) and all(
            _near(a, b, tolerance) for a, b in zip(found, expected, strict=True)
        )
    if isinstance(expected, float):
        return math.isclose(
            found,
            expected,
            rel_tol=tolerance.get("rel", 1e-12),
            abs_tol=tolerance.get("abs", 0.0),
        )
    return bool(found == expected)


# --- the declarations and their cases -------------------------------------------------


@pytest.mark.parametrize("path", CASES, ids=lambda p: f"{p.parent.name}-{p.stem}")
def test_a_piece_of_a_provider_s_file_gives_the_expected_result(path, tmp_path):
    case = json.loads(path.read_text(encoding="utf-8"))
    name = case["spec"]
    function = _function(case["function"])
    arguments = {
        key: path.parent / value["file"] if isinstance(value, dict) else value
        for key, value in case["arguments"].items()
    }

    if name in CALLS:
        found = CALLS[name](function, tmp_path, **arguments)
    else:
        found = function(**arguments)
    found = list(found) if isinstance(found, tuple) else found

    assert path.parent.name == name
    assert SPECS[name].function == case["function"]
    assert {"url", "retrieved", "piece"} <= case["source"].keys()
    assert _near(found, case["expected"], TOLERANCE.get(name, {})), found


def test_every_declaration_has_a_case_and_its_four_parts():
    assert {path.parent.name for path in CASES} == set(SPECS)
    assert len(SPECS) == len(TIER_B)
    for spec in TIER_B:
        assert _PARTS.fullmatch(spec.convention), spec.name


def test_the_document_of_the_formulas_is_fresh():
    assert DOCUMENT.read_text(encoding="utf-8") == document()


def test_the_copied_card_schema_is_a_schema():
    path = ROOT / "schemas" / "nogat" / "card-1.schema.json"

    Draft202012Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))


# --- the units ---------------------------------------------------------------------

IN_BASE_UNITS = {
    "cg/cm3": Fraction(1, 100_000) / Fraction(1, 1_000_000),  # kg/m3
    "kg/dm3": Fraction(1000),
    "mmol(c)/kg": Fraction(1, 1000),  # mol/kg
    "cmol(c)/kg": Fraction(1, 100),
    "cm3/dm3": Fraction(1, 1000),  # m3/m3
    "cm3/100cm3": Fraction(1, 100),
    "g/kg": Fraction(1, 1000),  # kg/kg
    "dg/kg": Fraction(1, 10_000),
    "cg/kg": Fraction(1, 100_000),
    "%": Fraction(1, 100),
    "hg/m3": Fraction(1, 10),  # kg/m3
    "kg/m3": Fraction(1),
    "t/ha": Fraction(1000, 10_000),  # kg/m2
    "kg/m2": Fraction(1),
    "pH x 10": Fraction(1, 10),
    "pH": Fraction(1),
}
"""The units of ISRIC, most of which Nogat's table does not have, by the prefixes."""


@pytest.mark.parametrize("name", PROPERTY_UNITS)
def test_a_divisor_of_soilgrids_is_the_ratio_of_its_units(name):
    units = PROPERTY_UNITS[name]

    ratio = IN_BASE_UNITS[units.conventional] / IN_BASE_UNITS[units.mapped]

    assert ratio == units.divisor


def test_the_units_of_nogat_agree_with_those_of_the_test():
    assert convert(1.0, "ha", "m2") == 10_000
    assert convert(1.0, "%", "m/m") == float(IN_BASE_UNITS["%"])


# --- the computations left to a library (CMP-1.2) ------------------------------------


def test_every_delegated_computation_names_a_test_of_this_file():
    for entry in DELEGATED:
        file, _, name = entry.test.partition("::")
        assert ROOT / file == Path(__file__).resolve()
        assert callable(globals().get(name)), entry.name


def test_pyproj_puts_a_point_where_the_meridian_arc_says():
    """On the central meridian the northing is its arc times the scale."""
    a, f = 6_378_137.0, 1 / 298.257222101  # GRS 80
    e2, latitude, steps = f * (2 - f), math.radians(52), 2000
    width = latitude / steps

    def curvature(angle: float) -> float:
        return float(a * (1 - e2) / (1 - e2 * math.sin(angle) ** 2) ** 1.5)

    arc = math.fsum(  # Simpson
        (1 if i in (0, steps) else 4 if i % 2 else 2) * curvature(i * width)
        for i in range(steps + 1)
    )
    northing = 0.9993 * arc * width / 3 - 5_300_000

    x, y = Transformer.from_crs("EPSG:4258", "EPSG:2180", always_xy=True).transform(
        19, 52
    )

    assert (x, y) == pytest.approx((500_000, northing), abs=1e-3)


def test_gdal_keeps_an_inclined_plane(tmp_path):
    def height(east: Any, north: Any) -> Any:
        return 200 + 0.02 * (east - 500_000) - 0.01 * (north - 250_000)

    grid = np.arange(400)
    source = _raster(
        tmp_path / "plane.tif",
        height(500_000.5 + grid[np.newaxis, :], 250_399.5 - grid[:, np.newaxis]),
        "EPSG:2180",
        from_origin(500_000, 250_400, 1, 1),
        nodata=-9999.0,
    )
    pinned = build_pinned_transform("EPSG:2180", "EPSG:5514", CONTENT_POLICY)
    east, north = (round(float(v)) for v in pinned.transform(500_200, 250_200))
    box = BBox(east - 20, north - 20, east + 20, north + 20, "EPSG:5514")
    target = tmp_path / "warped.tif"

    warp_to_grid(source, target, box, 2.0, pinned, src_crs="EPSG:2180", nodata=-9999.0)

    x, y = np.meshgrid(
        east - 19 + 2.0 * np.arange(20), north + 19 - 2.0 * np.arange(20)
    )
    back = build_pinned_transform("EPSG:5514", "EPSG:2180", CONTENT_POLICY)
    np.testing.assert_allclose(
        _values(target), height(*back.transform(x, y)), atol=5e-3
    )
