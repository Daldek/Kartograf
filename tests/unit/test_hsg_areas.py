"""True areas of the soil groups (ADR-068): Hydrolog's numbers, or no areas at all."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from rasterio.transform import from_origin

from kartograf.exceptions import NoTrueAreaError
from kartograf.hydrology.hsg import hsg_statistics

FROZEN = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "hydrolog" / "hsg_areas.json").read_text(
        encoding="utf-8"
    )
)


def _write(path: Path, crs: str | None, transform: Any, codes: np.ndarray) -> Path:
    import rasterio

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        dtype="uint8",
        count=1,
        width=codes.shape[1],
        height=codes.shape[0],
        crs=crs,
        nodata=0,
        transform=transform,
    ) as dst:
        dst.write(codes.astype("uint8"), 1)
    return path


def _codes() -> np.ndarray:
    row, col = np.indices((FROZEN["raster"]["rows"], FROZEN["raster"]["cols"]))
    codes: np.ndarray = (row // 7 + 2 * (col // 9)) % 5
    return codes


@pytest.mark.parametrize("area", ["whole", "bbox"])
@pytest.mark.parametrize("case", FROZEN["cases"], ids=lambda case: str(case["crs"]))
def test_areas_equal_those_of_hydrolog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: dict[str, Any], area: str
) -> None:
    from rasterio.transform import from_origin

    # blocks smaller than the raster: the rows of a block have their own areas
    monkeypatch.setattr("kartograf.hydrology.hsg._MAX_BLOCK_CELLS", 1000)
    monkeypatch.setattr("kartograf.hydrology.areas._MAX_BLOCK_SUBCELLS", 20_000)
    path = _write(
        tmp_path / "hsg.tif",
        case["crs"],
        from_origin(case["west"], case["north"], case["cell"], case["cell"]),
        _codes(),
    )
    if area == "bbox":
        request = {"bbox": case["bbox_2180"], "bbox_crs": "EPSG:2180"}
        Path(f"{path}.meta.json").write_text(json.dumps({"request": request}))

    stats = hsg_statistics(path)

    assert {g: s["count"] for g, s in stats.items()} == {
        g: count for g, (count, _) in case[area].items()
    }
    for group, (_, area_m2) in case[area].items():
        assert stats[group]["area_m2"] == pytest.approx(area_m2, rel=1e-9), group


def test_areas_of_an_area_beside_the_raster_are_zero(tmp_path: Path) -> None:
    from rasterio.transform import from_origin

    path = _write(
        tmp_path / "hsg.tif", "EPSG:2180", from_origin(5e5, 5e5, 100, 100), _codes()
    )
    request = {"bbox": [600000, 600000, 601000, 601000], "bbox_crs": "EPSG:2180"}
    Path(f"{path}.meta.json").write_text(json.dumps({"request": request}))

    stats = hsg_statistics(path)

    assert {(s["count"], s["area_m2"], s["percent"]) for s in stats.values()} == {
        (0, 0.0, 0.0)
    }


@pytest.mark.parametrize(
    ("crs", "origin", "text"),
    [
        (None, (0, 0, 100), "it has no CRS"),
        ('LOCAL_CS["site",UNIT["metre",1]]', (0, 0, 100), "does not say where"),
        ("+proj=longlat +a=1737400 +b=1737400 +type=crs", (10, 10, 0.1), "of the Eart"),
        ("EPSG:3035", (2.0e7, 2.0e7, 1000), "outside the domain"),
    ],
    ids=["none", "local", "moon", "domain"],
)
def test_a_raster_without_true_areas_is_refused(
    tmp_path: Path, crs: str | None, origin: tuple[float, float, float], text: str
) -> None:
    from rasterio.transform import from_origin

    west, north, cell = origin
    path = _write(
        tmp_path / "hsg.tif", crs, from_origin(west, north, cell, cell), _codes()
    )

    with pytest.raises(NoTrueAreaError, match=text) as caught:
        hsg_statistics(path)

    assert (caught.value.code, caught.value.reason) == ("data_error", "no_true_area")
    assert caught.value.details()["path"] == path.as_posix()


def test_a_rotated_geographic_raster_is_refused(tmp_path: Path) -> None:
    from rasterio.transform import Affine

    turned = Affine(0.01, 0.002, 19.0, 0.002, -0.01, 52.0)
    path = _write(tmp_path / "hsg.tif", "EPSG:4326", turned, _codes())

    with pytest.raises(NoTrueAreaError, match="rotated"):
        hsg_statistics(path)


def test_a_latitude_beyond_the_poles_is_refused(tmp_path: Path) -> None:
    """Metres of EPSG:2180 called degrees gave areas of NaN and shares of 0 %."""
    path = _write(
        tmp_path / "a.tif", "EPSG:4326", from_origin(5e5, 5.5e5, 250, 250), _codes()
    )
    with pytest.raises(NoTrueAreaError):
        hsg_statistics(path)
