"""BDOT10k of the whole of Poland in one command (ADR-071): the counties of PRG, one
package each, resumed by the next run. The answers of PRG and of the package server are
stubbed; ``all_counties.xml`` is a recorded one."""

import io
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kartograf import check_command, check_landcover, download_landcover
from kartograf.cli import main
from kartograf.core.bbox import BBox
from kartograf.download import collections
from kartograf.exceptions import ValidationError
from kartograf.landcover.manager import LandCoverManager
from kartograf.providers.pl.bdot10k import Bdot10kProvider
from kartograf.providers.pl.prg import PRG_WFS_ENDPOINT
from tests.support.fake_packages import FakeResponse, zip_bytes

pytestmark = pytest.mark.usefixtures("frozen_clock")

RECORDED = Path(__file__).parents[1] / "fixtures" / "gugik_prg" / "real_2026_12_24"
COUNTIES = ("0201", "1465", "3218")
COMMAND = ["landcover", "download", "--product", "bdot10k", "--whole-country"]


def _counties(codes) -> bytes:
    members = "".join(
        f"<wfs:member><ms:A><ms:JPT_KOD_JE>{code}</ms:JPT_KOD_JE></ms:A></wfs:member>"
        for code in codes
    )
    return (
        '<wfs:FeatureCollection xmlns:ms="http://mapserver.gis.umn.edu/mapserver" '
        'xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        f'numberMatched="{len(codes)}" numberReturned="{len(codes)}">{members}'
        "</wfs:FeatureCollection>"
    ).encode()


def _gpkg_package(tmp_path: Path) -> bytes:
    """A county package with one layer."""
    layer = tmp_path / "layer.gpkg"
    conn = sqlite3.connect(layer)
    conn.executescript(
        "CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT);"
        "CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT);"
        "CREATE TABLE OT_PTLZ_A (id INTEGER PRIMARY KEY, name TEXT);"
        "INSERT INTO gpkg_contents VALUES ('OT_PTLZ_A', 'features');"
    )
    conn.close()
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        archive.write(layer, "PL.PZGiK.337.BDOT10k.1465__OT_PTLZ_A.gpkg")
    return body.getvalue()


class Gugik:
    """PRG and the package server: the counties, the size and the ZIP of a package.

    ``missing``: counties whose package answers 404; ``unsized``: whose ``HEAD`` does;
    ``stop_at``: the county whose transfer is interrupted.
    """

    def __init__(self, counties: bytes, size: int = 10**6, body: bytes | None = None):
        self.counties, self.size, self.body = counties, size, body
        self.missing: set[str] = set()
        self.unsized: set[str] = set()
        self.stop_at: str | None = None
        self.calls: list[tuple[str, str]] = []

    @staticmethod
    def _code(url: str) -> str:
        return url.rsplit("/", 1)[1][:4]

    def get(self, url: str, **_kwargs) -> FakeResponse:
        if url == PRG_WFS_ENDPOINT:
            self.calls.append(("PRG", url))
            return FakeResponse(200, {"Content-Type": "text/xml"}, self.counties)
        code = self._code(url)
        self.calls.append(("GET", code))
        if code == self.stop_at:
            raise KeyboardInterrupt
        if code in self.missing:
            return FakeResponse(404, {}, b"")
        body = self.body or zip_bytes([f"{code}.shp"])
        headers = {"Content-Type": "application/zip", "Content-Length": str(len(body))}
        return FakeResponse(200, headers, body)

    def head(self, url: str, **_kwargs) -> FakeResponse:
        code = self._code(url)
        self.calls.append(("HEAD", code))
        if code in self.unsized:
            return FakeResponse(404, {}, b"")
        return FakeResponse(200, {"Content-Length": str(self.size)}, b"")

    def asked(self, method: str) -> list[str]:
        """The counties asked with ``method`` (``calls``), sorted."""
        return sorted(code for m, code in self.calls if m == method)


@pytest.fixture
def gugik(monkeypatch) -> Gugik:
    source = Gugik(_counties(COUNTIES))
    session: Any = source
    monkeypatch.setattr(
        LandCoverManager,
        "_get_provider_by_name",
        staticmethod(lambda name, cache=None: Bdot10kProvider(session, cache=cache)),
    )
    return source


def _free(monkeypatch, size: int) -> None:
    monkeypatch.setattr(
        shutil, "disk_usage", lambda path: SimpleNamespace(total=size, free=size)
    )


def _envelope(capsys, *arguments: object) -> tuple[int, dict]:
    code = main([*COMMAND, *map(str, arguments), "--json"])
    return code, json.loads(capsys.readouterr().out)


def _items(document: dict) -> dict[str, str]:
    return {item["id"]: item["status"] for item in document["items"]}


def _whole_country_text(notices) -> str:
    (notice,) = [n for n in notices if n.code == "whole_country_size"]
    return notice.message


def test_check_plans_every_county_with_the_size_and_downloads_nothing(gugik, tmp_path):
    gugik.counties = (RECORDED / "all_counties.xml").read_bytes()
    gugik.size = 50_000_000

    plan = check_landcover(product="bdot10k", whole_country=True, root=tmp_path)

    assert len(plan.items) == len({item.unit for item in plan.items}) == 380
    assert {item.status for item in plan.items} == {"missing"}
    assert _whole_country_text(plan.notices) == (
        "bdot10k: whole country: 380 packages to download, approx. 19.0 GB in total by "
        "HEAD; the files need approx. 57.0 GB of disk space"
    )
    assert len(gugik.asked("HEAD")) == 380 and gugik.asked("GET") == []
    assert not list(tmp_path.iterdir())


def test_a_detached_plan_gives_the_size_and_nothing_of_the_disk(gugik, monkeypatch):
    _free(monkeypatch, 0)
    plan = check_command(
        "landcover download",
        {"product": "bdot10k", "whole_country": True},
        detached=True,
    ).result

    assert plan is not None
    files = [item for item in plan.items if item.unit in COUNTIES]
    assert [item.action for item in files] == ["write"] * 3
    assert "need approx. 9 MB of disk space" in _whole_country_text(plan.notices)


def test_check_gives_the_size_of_a_package_stored_as_published(gugik, tmp_path):
    plan = check_landcover(
        product="bdot10k", whole_country=True, format="SHP", root=tmp_path
    )

    assert [item.fetch.size_bytes for item in plan.items] == [10**6] * 3
    assert "need approx. 3 MB of disk space" in _whole_country_text(plan.notices)


def test_a_failed_county_is_partial_and_a_re_run_fetches_only_it(
    gugik, tmp_path, capsys
):
    gugik.missing = {"1465"}
    code, document = _envelope(capsys, "--format", "SHP", "--root", tmp_path)

    assert (code, document["status"]) == (10, "partial")
    assert _items(document) == {"0201": "ok", "1465": "failed", "3218": "ok"}

    gugik.missing.clear()
    gugik.calls.clear()
    code, document = _envelope(capsys, "--format", "SHP", "--root", tmp_path)

    assert (code, document["status"]) == (0, "ok")
    assert _items(document) == dict.fromkeys(COUNTIES, "ok")
    assert gugik.asked("GET") == gugik.asked("HEAD") == ["1465"]

    gugik.calls.clear()
    code, document = _envelope(capsys, "--format", "SHP", "--root", tmp_path)

    assert code == 0 and _items(document) == dict.fromkeys(COUNTIES, "ok")
    assert gugik.asked("GET") == gugik.asked("HEAD") == []
    stored = tmp_path / "landcover" / "pl_bdot10k_shp" / "teryt"
    assert sorted(p.stem for p in stored.glob("*.zip")) == sorted(COUNTIES)


@pytest.mark.parametrize("workers", [1, 2])
def test_an_interrupted_run_goes_on_where_it_stopped(gugik, tmp_path, workers):
    choice = {"product": "bdot10k", "whole_country": True, "format": "SHP"}
    gugik.stop_at = "3218"
    with pytest.raises(KeyboardInterrupt):
        download_landcover(**choice, root=tmp_path, workers=workers)
    stored = tmp_path / "landcover" / "pl_bdot10k_shp" / "teryt"
    done = {path.stem for path in stored.glob("*.zip")}
    assert "3218" not in done

    gugik.stop_at = None
    gugik.calls.clear()
    report = download_landcover(**choice, root=tmp_path, workers=workers)

    assert report.ok and [f.unit for f in report.files] == list(COUNTIES)
    assert set(gugik.asked("GET")) == set(COUNTIES) - done


def test_the_volume_limits_hold_for_an_area_and_not_for_the_country(
    gugik, tmp_path, monkeypatch
):
    monkeypatch.setattr(collections, "VOLUME_FILES", 2)
    choice = {"product": "bdot10k", "format": "SHP", "root": tmp_path}
    area = BBox(200000, 200000, 800000, 700000, "EPSG:2180")
    with pytest.raises(ValidationError, match="the limit of one task"):
        download_landcover(**choice, bbox=area)

    assert download_landcover(**choice, whole_country=True).ok


@pytest.mark.parametrize(
    ("options", "need"),
    [({"format": "SHP"}, 3_000_000), ({}, 9_000_000), ({"keep_raw": True}, 12_000_000)],
)
def test_too_little_disk_space_is_said_before_the_first_transfer(
    gugik, tmp_path, monkeypatch, options, need
):
    _free(monkeypatch, need - 1)
    root = tmp_path / "store"
    with pytest.raises(ValidationError, match="not enough disk space"):
        download_landcover(product="bdot10k", whole_country=True, root=root, **options)
    assert gugik.asked("GET") == [] and not root.exists()


@pytest.mark.parametrize(("workers", "need"), [(1, 6_000_000), (2, 12_000_000)])
def test_too_little_room_for_the_merges_is_said_before_the_first_transfer(
    gugik, tmp_path, monkeypatch, workers, need
):
    """Without it every county was downloaded whole and then failed."""
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(collections.tempfile, "gettempdir", lambda: str(work))
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda path: SimpleNamespace(free=need - 1 if path == work else 10**12),
    )
    choice = {"product": "bdot10k", "whole_country": True, "root": tmp_path / "store"}

    with pytest.raises(ValidationError, match="temporary files") as refused:
        download_landcover(**choice, workers=workers)

    assert str(work) in str(refused.value) and "TMPDIR" in str(refused.value)
    assert gugik.asked("GET") == []
    assert download_landcover(**choice, format="SHP", workers=workers).ok


def test_a_re_run_needs_the_space_of_the_missing_counties_only(
    gugik, tmp_path, monkeypatch
):
    choice = {"product": "bdot10k", "whole_country": True, "format": "SHP"}
    gugik.missing = {"1465"}
    download_landcover(**choice, root=tmp_path)
    gugik.missing.clear()
    _free(monkeypatch, 10**6)

    assert download_landcover(**choice, root=tmp_path).ok


def test_chosen_layers_have_an_upper_bound_of_the_size_and_no_refusal(
    gugik, tmp_path, monkeypatch
):
    gugik.body = _gpkg_package(tmp_path)
    _free(monkeypatch, 5)
    report = download_landcover(
        product="bdot10k", whole_country=True, layers=["PTLZ"], root=tmp_path / "store"
    )
    assert report.ok
    assert "need less than approx. 9 MB" in _whole_country_text(report.notices)


def test_a_package_without_a_size_counts_as_the_mean(gugik, tmp_path):
    gugik.unsized = {"0201"}
    plan = check_landcover(product="bdot10k", whole_country=True, root=tmp_path)
    assert _whole_country_text(plan.notices).endswith(
        "3 packages to download, at least approx. 2 MB (size known for 2 of 3 files); "
        "the files need approx. 9 MB of disk space"
    )


def test_a_county_file_is_stored_as_by_its_teryt_with_the_country_as_its_task(
    gugik, tmp_path
):
    gugik.body = _gpkg_package(tmp_path)
    root = tmp_path / "store"
    report = download_landcover(product="bdot10k", whole_country=True, root=root)

    file = report.files[1].file
    assert file.path == root / "landcover" / "pl_bdot10k_gpkg" / "teryt" / "1465.gpkg"
    sidecar = json.loads(Path(f"{file.path}.meta.json").read_text())
    assert sidecar["request"] == {"teryt": "1465", "format": "GPKG"}
    assert sidecar["extra"]["parent_request"] == {
        "whole_country": True,
        "countries": ["PL"],
    }

    gugik.calls.clear()
    again = download_landcover(product="bdot10k", teryt="1465", root=root)
    assert again.files[0].file.status == "local" and gugik.calls == []


def test_the_archive_of_a_year_is_offered_for_the_country(gugik, tmp_path):
    report = download_landcover(
        product="bdot10k", whole_country=True, year=2024, format="SHP", root=tmp_path
    )
    assert report.ok and {f.file.label for f in report.files} == {"2024"}
    assert "3 packages to download" in _whole_country_text(report.notices)


def test_whole_country_excludes_another_selection(gugik, tmp_path):
    with pytest.raises(ValidationError) as refused:
        download_landcover(
            product="bdot10k", whole_country=True, teryt="1465", root=tmp_path
        )
    assert refused.value.options == ("teryt", "whole_country")
    assert gugik.calls == []
