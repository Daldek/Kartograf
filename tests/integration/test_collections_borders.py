"""The state territories of national registers (ADR-066) on recorded answers.

Fixtures: ``tests/fixtures/borders`` (README there), recorded on 2026-12-08: the
``HEAD`` headers and ZIP member names of the Estonian, Latvian and Slovak files, the
GetFeature answers of the Finnish INSPIRE WFS (the state unit and an unknown unit) and
the Lithuanian county file reduced to one county.
"""

import gzip
import json
from pathlib import Path

import pyogrio
import pytest

from kartograf.core.bbox import BBox
from kartograf.download import collections as col
from kartograf.download.collections import (
    check_collection,
    download_collection,
    validate_collection_request,
)
from kartograf.exceptions import ValidationError
from kartograf.notices import WHOLE_COUNTRY_SIZE
from tests.support.fake_packages import FakePackageSession, zip_bytes

BORDERS = Path(__file__).parent.parent / "fixtures" / "borders"
PACKAGES = json.loads((BORDERS / "packages.json").read_text(encoding="utf-8"))
FI = json.loads((BORDERS / "fi_country.gml.headers.json").read_text(encoding="utf-8"))
LT_URL = "https://www.registrucentras.lt/aduomenys/?byla=adr_gra_apskritys.json"
# GDAL reads a GML without writing a .gfs beside it and without fetching its schema.
GML_OPEN = {"WRITE_GFS": "NO", "DOWNLOAD_SCHEMA": "NO"}


def _meta(path: Path) -> dict:
    return json.loads(Path(f"{path}.meta.json").read_text(encoding="utf-8"))


def _run(monkeypatch, session, country: str, root: Path, *, check: bool = False):
    monkeypatch.setattr(col, "_session", lambda: session)
    run = check_collection if check else download_collection
    return run(
        product="admin", country=country, whole_country=True, root=root, cache=False
    )


@pytest.mark.parametrize(
    ("country", "stored", "crs", "dataset", "licence"),
    [
        (
            "ee",
            "boundaries/ee_ehak_shp/country/ee.zip",
            "EPSG:3301",
            "ee.maru.ehak",
            "EE-MTP-open-data",
        ),
        (
            "lv",
            "boundaries/lv_address-register_shp/country/lv.zip",
            "EPSG:10306",
            "lv.vzd.address_register",
            "CC-BY-4.0",
        ),
        (
            "sk",
            "boundaries/sk_inspire-au_gpkg/country/sk.zip",
            "EPSG:4258",
            "sk.gku.inspire_au",
            "CC-BY-4.0",
        ),
    ],
)
def test_state_zip_stored_as_published_with_its_register(
    tmp_path, monkeypatch, country, stored, crs, dataset, licence
):
    """The ZIP of a register is stored 1:1 after its size notice; the sidecar names
    the register's dataset, CRS, licence and URL; ``--check`` asks one ``HEAD``."""
    entry = PACKAGES[f"{country}_country"]
    url, head = entry["url"], entry["headers"]
    body = zip_bytes(entry["members"])
    session = FakePackageSession(
        {url: (200, {**head, "Content-Length": str(len(body))}, body)},
        heads={url: head},
    )

    report = _run(monkeypatch, session, country, tmp_path)

    assert report.ok, report.failed
    (item,) = report.files
    assert item.file.path == tmp_path / stored
    assert item.file.path.read_bytes() == body
    assert [notice.code for notice in report.notices] == [WHOLE_COUNTRY_SIZE]
    assert head["Content-Length"] in report.notices[0].message
    meta = _meta(item.file.version_path)
    assert (meta["dataset"], meta["country"]) == (dataset, country.upper())
    assert (meta["product"], meta["horizontal_crs"]) == ("admin", crs)
    assert meta["license"]["id"] == licence
    assert meta["extra"]["source"]["url"] == url
    assert meta["extra"]["http"]["etag"] == head["ETag"]

    session.calls.clear()
    (current,) = _run(monkeypatch, session, country, tmp_path, check=True).items
    assert current.status == "current"
    assert session.calls == [("HEAD", url)]


def test_state_zip_without_the_layer_of_the_state_is_no_data(tmp_path, monkeypatch):
    """The Latvian state is Novadi and Pilsetas: a ZIP without Pilsetas is no
    version (a changed layout fails loudly)."""
    entry = PACKAGES["lv_country"]
    body = zip_bytes([m for m in entry["members"] if not m.startswith("Pilsetas.")])
    session = FakePackageSession(
        {entry["url"]: (200, {"Content-Length": str(len(body))}, body)}
    )

    report = _run(monkeypatch, session, "lv", tmp_path)

    assert not report.ok
    (failure,) = report.failed
    assert "Pilsetas.shp" in failure.error
    assert not (tmp_path / "boundaries/lv_address-register_shp").exists()


def test_finnish_state_unit_is_the_gml_answer_as_published(tmp_path, monkeypatch):
    """The real GetFeature answer of the state unit is stored byte for byte, GDAL
    reads one feature in EPSG:3067 from it, and ``--check`` (signal ``none``)
    asks nothing."""
    body = gzip.decompress((BORDERS / "fi_country.gml.gz").read_bytes())
    session = FakePackageSession(
        {FI["url"]: (200, {"Content-Type": FI["Content-Type"]}, body)}
    )

    report = _run(monkeypatch, session, "fi", tmp_path)

    assert report.ok, report.failed
    (item,) = report.files
    path = item.file.path
    assert path == tmp_path / "boundaries/fi_inspire-au_gml/country/fi.gml"
    assert path.read_bytes() == body
    info = pyogrio.read_info(path, layer="AdministrativeUnit", **GML_OPEN)
    assert (info["features"], info["crs"]) == (1, "EPSG:3067")
    assert info["total_bounds"] == pytest.approx(
        (61685.541, 6605838.894, 732907.700, 7776431.720)
    )
    meta = _meta(item.file.version_path)
    assert (meta["horizontal_crs"], meta["license"]["id"]) == ("EPSG:3067", "CC-BY-4.0")
    assert "National Land Survey of Finland" in meta["license"]["attribution"]

    session.calls.clear()
    (planned,) = _run(monkeypatch, session, "fi", tmp_path, check=True).items
    assert planned.status == "unverifiable"
    assert session.calls == []


def test_finnish_answer_without_the_unit_is_no_file(tmp_path, monkeypatch):
    """An answer that matches nothing (a resourceId the service no longer has) is
    a valid feature collection of 0 features: no version, a failed unit."""
    body = (BORDERS / "fi_no_unit.xml").read_bytes()
    session = FakePackageSession(
        {FI["url"]: (200, {"Content-Type": FI["Content-Type"]}, body)}
    )

    report = _run(monkeypatch, session, "fi", tmp_path)

    assert not report.ok
    (failure,) = report.failed
    assert "returns 0 of 0 features" in failure.error
    assert not (tmp_path / "boundaries/fi_inspire-au_gml").exists()


def test_lithuanian_counties_are_the_geojson_as_published(tmp_path, monkeypatch):
    """The county file (no validators, signal ``none``) is stored 1:1 and read by
    GDAL in EPSG:3346; an HTML page on HTTP 200 is no file."""
    body = gzip.decompress((BORDERS / "lt_country_one_county.geojson.gz").read_bytes())
    session = FakePackageSession(
        {LT_URL: (200, {"Content-Type": "application/json"}, body)}
    )

    report = _run(monkeypatch, session, "lt", tmp_path / "store")

    assert report.ok, report.failed
    path = tmp_path / "store/boundaries/lt_address-register_geojson/country/lt.geojson"
    assert path.read_bytes() == body
    info = pyogrio.read_info(path)
    assert (info["features"], info["crs"]) == (1, "EPSG:3346")
    assert _meta(path)["license"]["attribution"].startswith("VI Registru centras")

    page = FakePackageSession(
        {LT_URL: (200, {"Content-Type": "text/html; charset=UTF-8"}, b"<html></html>")}
    )
    monkeypatch.setattr(col, "_session", lambda: page)
    refused = download_collection(
        product="admin",
        country="lt",
        whole_country=True,
        root=tmp_path / "other",
        cache=False,
    )
    assert not refused.ok
    assert "text/html" in refused.failed[0].error


def test_a_country_of_national_files_has_no_area_and_no_auto(tmp_path):
    """``--country fi`` takes only ``--whole-country``; ``auto`` never splits an
    area into these countries (no envelope of theirs); a product without their
    file names its countries."""
    area = BBox(21.0, 54.0, 21.5, 54.3, "EPSG:4326")  # Warmia, east of Lithuania's
    with pytest.raises(ValidationError) as error:
        validate_collection_request(
            product="admin", country="fi", bbox=area, level="gmina", root=tmp_path
        )
    assert error.value.options == ("country", "bbox")
    assert "--whole-country" in str(error.value)

    request = validate_collection_request(
        product="admin", country="auto", bbox=area, level="gmina", root=tmp_path
    )
    assert [part.country for part in request.parts] == ["PL"]

    whole = validate_collection_request(
        product="admin", country="FI", whole_country=True, root=tmp_path
    )
    assert [part.segment for part in whole.parts] == ["boundaries/fi_inspire-au_gml"]

    with pytest.raises(ValidationError) as error:
        validate_collection_request(
            product="network", country="lt", whole_country=True, root=tmp_path
        )
    assert error.value.allowed == ("cz",)
