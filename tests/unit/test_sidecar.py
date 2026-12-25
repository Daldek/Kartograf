"""Tests of the metadata sidecar (kartograf.sources.sidecar)."""

import hashlib
import json
import logging
from pathlib import Path

import pytest

from kartograf.sources.descriptor import TransportKind
from kartograf.sources.registry import get_source, horizontal_crs_for_system
from kartograf.sources.sidecar import (
    ResultMetadata,
    _select_channel_by_capability,
    build_metadata,
    emit_sidecar,
    file_digest,
    pl_sheet_horizontal_crs,
    read_asc_nodata,
    write_sidecar,
)


def _asc(path, xllcorner: float, key: str = "xllcorner") -> None:
    path.write_text(
        f"ncols 10\nnrows 10\n{key} {xllcorner}\nyllcorner 500000\n"
        "cellsize 1\nNODATA_value -9999\n"
    )


class TestPlSheetHorizontalCrs:
    """N8: a PL-2000 sheet sidecar describes the zone (EPSG:2176-2179), not 2180."""

    def test_pl2000_sheet_sidecar_carries_zone_crs(self, tmp_path):
        asc = tmp_path / "6.179.12.20.asc"
        _asc(asc, 6_500_000.0)
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={"sheet": "6.179.12.20"},
            vertical_crs="EVRF2007",
            data_path=asc,
        )
        assert meta.horizontal_crs == "EPSG:2177"
        assert meta.nodata == -9999.0

    @pytest.mark.parametrize(
        ("sheet", "expected"),
        [
            ("5.176.14", "EPSG:2176"),
            ("7.124.07.24", "EPSG:2178"),
            ("8.170.10", "EPSG:2179"),
            ("N-34-130-D-d-2-4", "EPSG:2180"),
        ],
    )
    def test_without_file_zone_comes_from_sheet(self, sheet, expected):
        meta = build_metadata(get_source("pl.gugik.orto"), request={"sheet": sheet})
        assert meta.horizontal_crs == expected
        assert pl_sheet_horizontal_crs(None, sheet) == expected

    def test_pl1992_sheet_with_pl1992_coordinates_stays_2180(self, tmp_path):
        asc = tmp_path / "M-34-76-A-a-2-4.asc"
        _asc(asc, 542_560.30, key="xllcenter")
        assert pl_sheet_horizontal_crs(asc, "M-34-76-A-a-2-4") == "EPSG:2180"

    def test_file_in_other_system_wins(self, tmp_path, caplog):
        """K4: a PL-1992 file under a PL-2000 code (pre-0.7.0 cache) - the file CRS.
        The mismatch is reported once, as the ``SHEET_CRS_MISMATCH`` notice of the
        download result; the library does not log it as a warning as well."""
        asc = tmp_path / "7.123.8.asc"
        _asc(asc, 542_560.30)
        with caplog.at_level(logging.WARNING):
            meta = build_metadata(
                get_source("pl.gugik.nmt_1m"),
                request={"sheet": "7.123.8"},
                vertical_crs="EVRF2007",
                data_path=asc,
            )
        assert meta.horizontal_crs == "EPSG:2180"
        assert caplog.text == ""

    def test_unreadable_file_falls_back_to_sheet(self, tmp_path):
        missing = tmp_path / "6.179.12.20.asc"
        assert pl_sheet_horizontal_crs(missing, "6.179.12.20") == "EPSG:2177"

    def test_pl2000_tif_is_checked_with_rasterio(self, tmp_path):
        import rasterio
        from rasterio.transform import from_origin

        tif = tmp_path / "7.124.07.24.tif"
        with rasterio.open(
            tif,
            "w",
            driver="GTiff",
            width=2,
            height=2,
            count=1,
            dtype="uint8",
            transform=from_origin(7_540_000.0, 5_530_000.0, 0.25, 0.25),
        ):
            pass  # empty raster: only georeferencing matters
        meta = build_metadata(
            get_source("pl.gugik.orto"),
            request={"sheet": "7.124.07.24"},
            data_path=tif,
        )
        assert meta.horizontal_crs == "EPSG:2178"

        # the same TIF under a PL-1992 sheet code = a mismatch: the file CRS wins
        assert pl_sheet_horizontal_crs(tif, "M-34-76-A-a-1-1") == "EPSG:2178"

    def test_explicit_horizontal_crs_overrides_channel_and_sheet(self, tmp_path):
        asc = tmp_path / "6.179.12.20.asc"
        _asc(asc, 6_500_000.0)
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={"sheet": "6.179.12.20"},
            data_path=asc,
            horizontal_crs="EPSG:5514",
        )
        assert meta.horizontal_crs == "EPSG:5514"

    def test_laz_tile_crs_from_system_xy(self):
        """LAZ tile: hyphenated sheet code, data in PL-2000:S6 - CRS from uklad_xy."""
        meta = build_metadata(
            get_source("pl.gugik.laz"),
            request={"bbox": [530500, 382500, 531000, 383000], "bbox_crs": "EPSG:2180"},
            vertical_crs="EVRF2007",
            extra={"tile_sheet": "N-33-131-B-a-1-1-4"},
            horizontal_crs=horizontal_crs_for_system("PL-2000:S6"),
        )
        assert meta.horizontal_crs == "EPSG:2177"

    def test_non_sheet_pl_product_keeps_channel_crs(self):
        """BDOT10k via PL-2000 code: GPKG in EPSG:2180; the code only picks the area."""
        meta = build_metadata(
            get_source("pl.gugik.bdot10k"), request={"sheet": "6.179.12"}
        )
        assert meta.horizontal_crs == "EPSG:2180"

    def test_cz_sheet_request_keeps_channel_crs(self):
        meta = build_metadata(get_source("cz.cuzk.dmr4g"), request={"sheet": "CTES96"})
        assert meta.horizontal_crs == "EPSG:5514"


class TestBuildMetadata:
    def test_sheet_request_nmt(self, tmp_path):
        asc = tmp_path / "N-34-130-D-d-2-4.asc"
        asc.write_text(
            "ncols 10\nnrows 10\nxllcorner 0\nyllcorner 0\n"
            "cellsize 1\nNODATA_value -9999\n"
        )
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={"sheet": "N-34-130-D-d-2-4"},
            vertical_crs="EVRF2007",
            data_path=asc,
        )
        assert meta.schema == "kartograf-meta/1"
        assert meta.dataset == "pl.gugik.nmt_1m"
        assert meta.country == "PL"
        assert meta.product == "nmt"
        assert meta.provider == "GUGiK"
        assert meta.horizontal_crs == "EPSG:2180"
        assert meta.vertical_crs == "EPSG:9651"
        assert meta.vertical_source == "native"
        assert meta.resolution == "1m"
        assert meta.nodata == -9999.0
        assert meta.request == {"sheet": "N-34-130-D-d-2-4"}
        assert meta.license["id"] == "PL-PGiK-40a"
        assert meta.transform is None
        assert meta.downloaded_at.endswith("+00:00")
        assert meta.kartograf_version

    def test_bbox_request_selects_bbox_channel(self):
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={
                "bbox": [530000.0, 382000.0, 533000.0, 386000.0],
                "bbox_crs": "EPSG:2180",
            },
            vertical_crs="EVRF2007",
        )
        assert meta.horizontal_crs == "EPSG:2180"
        assert meta.nodata is None
        assert meta.request["bbox_crs"] == "EPSG:2180"

    def test_no_vertical_for_orto(self):
        meta = build_metadata(
            get_source("pl.gugik.orto"), request={"sheet": "N-34-130-D-d-2-4"}
        )
        assert meta.vertical_crs is None
        assert meta.resolution is None

    def test_extra_fields(self):
        meta = build_metadata(
            get_source("pl.gugik.laz"),
            request={"bbox": [1, 2, 3, 4], "bbox_crs": "EPSG:2180"},
            vertical_crs="KRON86",
            extra={"tile_sheet": "N-33-131-B-a-1-1-4", "year": 2024},
        )
        assert meta.vertical_crs == "EPSG:9650"
        assert meta.extra["year"] == 2024


class TestWriteSidecar:
    def _meta(self) -> ResultMetadata:
        return build_metadata(
            get_source("pl.gugik.orto"), request={"sheet": "N-34-130-D-d-2-4"}
        )

    def test_writes_full_filename_meta_json(self, tmp_path):
        data = tmp_path / "N-34-130-D-d-2-4.tif"
        data.write_bytes(b"x")
        out = write_sidecar(data, self._meta())
        assert out == tmp_path / "N-34-130-D-d-2-4.tif.meta.json"
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["schema"] == "kartograf-meta/1"
        assert payload["dataset"] == "pl.gugik.orto"
        assert payload["license"]["id"] == "PL-PGiK-40a"

    def test_write_failure_warns_and_does_not_raise(self, tmp_path, caplog):
        # Spec section 8: IO exceptions in write_sidecar are caught and logged as
        # a warning - the download (the caller) gets its result normally.
        data = tmp_path / "missing-dir" / "x.tif"
        with caplog.at_level(logging.WARNING):
            out = write_sidecar(data, self._meta())
        assert not out.exists()
        assert "sidecar" in caplog.text.lower()


class TestSelectChannelByCapability:
    # dmr4g (Task 3) has two channels with the SAME horizontal_crs (EPSG:5514) -
    # ResultMetadata carries no transport field, so assertions on ResultMetadata
    # alone do not distinguish correct selection from a heuristic/ignoring
    # `capability=`. So we test `_select_channel_by_capability` directly on the
    # returned channel (transport + capabilities) - see R5 in the task brief.
    def test_sheet_files_returns_direct_files_channel(self):
        d = get_source("cz.cuzk.dmr4g")
        ch = _select_channel_by_capability(d, "sheet_files")
        assert ch.transport == TransportKind.DIRECT_FILES
        assert "sheet_files" in ch.capabilities

    def test_bbox_raster_returns_arcgis_image_channel(self):
        d = get_source("cz.cuzk.dmr4g")
        ch = _select_channel_by_capability(d, "bbox_raster")
        assert ch.transport == TransportKind.ARCGIS_IMAGE
        assert "bbox_raster" in ch.capabilities

    def test_unknown_capability_raises_keyerror(self):
        d = get_source("pl.gugik.orto")
        with pytest.raises(KeyError):
            _select_channel_by_capability(d, "area_files")


class TestBuildMetadataCapabilityAndNodata:
    def test_capability_selects_named_channel(self):
        # Smoke test from the brief: both dmr4g channels have EPSG:5514, so this
        # assertion alone does not prove correct selection (see
        # TestSelectChannelByCapability above for the real proof).
        d = get_source("cz.cuzk.dmr4g")
        meta_files = build_metadata(
            d, request={"sheet": "CTES96"}, capability="sheet_files"
        )
        assert meta_files.horizontal_crs == "EPSG:5514"
        meta_bbox = build_metadata(
            d, request={"sheet": "CTES96"}, capability="bbox_raster"
        )
        # both dmr4g channels have 5514; the transport tells them apart - we check
        # that selection did not use the bbox heuristic (request sheet +
        # capability bbox)
        assert meta_bbox.horizontal_crs == "EPSG:5514"

    def test_capability_unknown_raises_keyerror(self):
        d = get_source("pl.gugik.orto")
        with pytest.raises(KeyError):
            build_metadata(d, request={"sheet": "X"}, capability="area_files")

    def test_nodata_param_takes_precedence_over_asc_sniff(self, tmp_path):
        asc = tmp_path / "x.asc"
        asc.write_text(
            "ncols 1\nnrows 1\nxllcorner 0\nyllcorner 0\n"
            "cellsize 1\nNODATA_value -9999\n"
        )
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={"sheet": "N-34-130-D-d-2-4"},
            data_path=asc,
            nodata=-8888.0,
        )
        assert meta.nodata == -8888.0

    def test_nodata_param_for_tif(self, tmp_path):
        meta = build_metadata(
            get_source("cz.cuzk.dmr5g"),
            request={"bbox": [1.0, 2.0, 3.0, 4.0], "bbox_crs": "EPSG:5514"},
            nodata=-9999.0,
        )
        assert meta.nodata == -9999.0
        assert meta.dataset == "cz.cuzk.dmr5g"
        assert meta.license["id"] == "CC-BY-4.0"


class TestReadAscNodata:
    def test_reads_nodata(self, tmp_path):
        p = tmp_path / "a.asc"
        p.write_text("ncols 2\nnrows 2\nNODATA_value -9999\n1 2\n3 4\n")
        assert read_asc_nodata(p) == -9999.0
        p.write_text(
            "ncols 2\nnrows 1\nxllcorner 0\nyllcorner 0\ndx 1\ndy 2\n"
            "NODATA_value -9999\n1 2\n"
        )
        assert read_asc_nodata(p) == -9999.0

    def test_missing_header_or_file(self, tmp_path):
        p = tmp_path / "b.asc"
        p.write_text("ncols 2\nnrows 2\n1 2\n3 4\n")
        assert read_asc_nodata(p) is None
        assert read_asc_nodata(tmp_path / "nie-ma.asc") is None


class TestPl2000SheetPublishedIn2180:
    """E17 (E2E-A C6b/C6h): GUGiK publishes some zone-7 PL-2000 sheets
    in EPSG:2180 coordinates with a non-integer ``cellsize``.

    Fixture: a header + 2 rows of the raw GUGiK file
    ``77912_1384976_7.125.11.19.asc`` (record ``PL-2000:S7``, 2023-03-17;
    ``xllcenter 567975.95``, ``cellsize 0.9993671653521061``). Expected:
    sidecar ``horizontal_crs`` = the FILE CRS (EPSG:2180),
    ``extra.source.system`` = the record's declaration, a warning, the path
    segment by sheet code (``pl_2000_...``, ADR-026).
    """

    SHEET = "7.125.11.19"
    URL = (
        "https://opendata.geoportal.gov.pl/NumDaneWys/NMT/77912/"
        "77912_1384976_7.125.11.19.asc"
    )
    FIXTURE = (
        Path(__file__).parent.parent
        / "fixtures"
        / "gugik_asc"
        / "77912_1384976_7.125.11.19.head.asc"
    )

    def test_sidecar_describes_file_not_record(self, tmp_path):
        from unittest.mock import Mock, patch

        import requests

        from kartograf.download.manager import DownloadManager
        from kartograf.providers.pl.gugik import GugikProvider
        from tests.conftest import render_wfs_body, wfs_record

        body = render_wfs_body(
            [
                wfs_record(
                    self.SHEET,
                    system="PL-2000:S7",
                    akt_data="2023-03-17",
                    url=self.URL,
                )
            ]
        )
        raw = self.FIXTURE.read_bytes()

        def get(url, **kwargs):
            response = Mock(spec=requests.Response)
            response.status_code = 200
            response.raise_for_status = Mock()
            response.text = body
            response.iter_content = Mock(return_value=[raw])
            response.headers = {}
            return response

        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=get)
        with patch(
            "kartograf.transport.http.make_gugik_session",
            return_value=session,
        ):
            manager = DownloadManager(
                root=tmp_path,
                provider=GugikProvider(vertical_crs="EVRF2007", resolution="1m"),
            )
            path = manager.download_sheet(self.SHEET).succeeded[0]

        assert path.relative_to(tmp_path).parts[:2] == ("nmt", "pl_2000_1m_evrf2007")
        assert session.get.call_args_list[-1][0][0] == self.URL
        meta = json.loads(path.with_name(path.name + ".meta.json").read_text("utf-8"))
        assert meta["horizontal_crs"] == "EPSG:2180"
        assert meta["extra"]["source"]["declared_crs"] == "PL-2000:S7"
        assert meta["nodata"] == -9999


class TestPlCutoutDescriptor:
    """ADR-041: a PL cutout comes from the WCS channel of the product's 1 m
    grid variant, so its sidecar names that variant's descriptor (the variant
    registry, no key of its own); a cutout without ``resolution`` is 1 m.

    WCS answers: the recorded 20 x 20 m windows of ``tests/fixtures/gugik_wcs/
    real_2026_10_11/`` (the request lies inside them), PRG mask: all land.
    """

    BBOX = (567580.6, 243664.7, 567600.4, 243684.3)

    @pytest.mark.parametrize(
        ("product", "recording"),
        [
            ("nmt", "nmt_evrf2007_20x20.mime"),
            ("nmpt", "nmpt_evrf2007_20x20_sf05.mime"),
        ],
    )
    def test_cutout_descriptor_from_registry(self, tmp_path, product, recording):
        from unittest.mock import Mock, patch

        import requests

        from kartograf.core.sheet_parser import BBox
        from kartograf.download.data import download_data
        from kartograf.providers.pl.prg import LandMask
        from kartograf.sources.variants import variants
        from tests.conftest import WCS_FIXTURES, recorded_response

        session = Mock(spec=requests.Session)
        session.get = Mock(
            side_effect=lambda url, **kwargs: recorded_response(
                WCS_FIXTURES / recording
            )
        )
        land = LandMask(
            (
                {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1e6, 0], [1e6, 1e6], [0, 1e6], [0, 0]]],
                },
            ),
            (),
        )
        with (
            patch("kartograf.transport.http.make_gugik_session", return_value=session),
            patch("kartograf.providers.pl.prg.fetch_land_mask", return_value=land),
        ):
            report = download_data(
                product=product,
                root=tmp_path,
                bbox=BBox(*self.BBOX, "EPSG:2180"),
                country="pl",
                vertical_crs="EVRF2007",
                cutout=True,
                horizontal_crs="EPSG:2180",
                cache=False,
            )

        assert report.ok, report.failed
        (unit,) = report.files
        path = unit.file.path
        meta = json.loads(path.with_name(path.name + ".meta.json").read_text("utf-8"))
        (grid_1m,) = variants(
            product=product,
            country="PL",
            vertical_crs="EVRF2007",
            resolution="1m",
            format="ASC",
        )
        assert meta["dataset"] == grid_1m.source
        assert meta["resolution"] == "1m"
        assert TransportKind.WCS in {
            channel.transport for channel in get_source(grid_1m.source).channels
        }
        session.get.assert_called_once()


class TestEmitSidecar:
    """D7: one best-effort wrapper for all paths."""

    def _data(self, tmp_path):
        path = tmp_path / "wynik.tif"
        path.write_bytes(b"II*\x00")
        return path

    def test_non_str_key_writes_nothing(self, tmp_path):
        from unittest.mock import Mock

        from kartograf.sources.sidecar import emit_sidecar

        data = self._data(tmp_path)
        assert emit_sidecar(Mock(), data, request={"sheet": "X"}) is None
        assert emit_sidecar(None, data, request={"sheet": "X"}) is None
        assert list(tmp_path.glob("*.meta.json")) == []

    def test_build_error_is_logged_not_raised(self, tmp_path, caplog):
        import logging

        from kartograf.sources.sidecar import emit_sidecar

        data = self._data(tmp_path)
        with caplog.at_level(logging.WARNING):
            result = emit_sidecar("brak.takiego.klucza", data, request={"bbox": [1]})
        assert result is None
        assert "Failed to write sidecar" in caplog.text

    def test_pinned_transforms_and_horizontal_override(self, tmp_path):
        from types import SimpleNamespace

        from kartograf.sources.sidecar import emit_sidecar

        data = self._data(tmp_path)
        pinned = SimpleNamespace(description="S-JTSK to ETRS89 (1)", accuracy_m=1.0)
        sidecar = emit_sidecar(
            "cz.cuzk.dmr5g",
            data,
            request={"bbox": [0, 0, 1, 1], "bbox_crs": "EPSG:2180"},
            vertical_crs="Bpv",
            horizontal_crs="EPSG:2180",
            pinned_transforms={"horizontal": pinned, "vertical": None},
            capability="bbox_raster",
            nodata=-9999.0,
        )
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        assert payload["transform"] == {
            "horizontal": "pinned: S-JTSK to ETRS89 (1) (1.0 m)"
        }
        assert payload["horizontal_crs"] == "EPSG:2180"
        assert payload["nodata"] == -9999.0

    def test_only_none_transforms_give_null(self, tmp_path):
        from kartograf.sources.sidecar import emit_sidecar

        data = self._data(tmp_path)
        sidecar = emit_sidecar(
            "cz.cuzk.dmr5g",
            data,
            request={"bbox": [0, 0, 1, 1], "bbox_crs": "EPSG:5514"},
            pinned_transforms={"horizontal": None},
        )
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        assert payload["transform"] is None

    @pytest.mark.parametrize("descriptor", ["cz.cuzk.dmr5g", None])
    def test_every_sidecar_names_its_producer_and_version(self, tmp_path, descriptor):
        """DEV-19.16: ``producer`` and ``producer_version`` also in the bare
        sidecar of a provider without a descriptor; ``kartograf_version`` stays."""
        from kartograf._version import build_version
        from kartograf.sources.sidecar import emit_sidecar

        data = self._data(tmp_path)
        sidecar = emit_sidecar(
            descriptor,
            data,
            request={"bbox": [0, 0, 1, 1], "bbox_crs": "EPSG:5514"},
            exclusive=descriptor is None,
        )
        assert sidecar is not None
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        assert payload["producer"] == "kartograf"
        assert payload["producer_version"] == payload["kartograf_version"]
        assert payload["producer_version"] == build_version()


class TestDigest:
    """A3: every sidecar with a data file carries sha256 and size_bytes."""

    def test_build_metadata_has_sha256_and_size(self, tmp_path):
        data = tmp_path / "N-34-130-D-d-2-4.asc"
        body = b"ncols 1\nnrows 1\nxllcorner 0\nyllcorner 0\ncellsize 1\n0\n"
        data.write_bytes(body)
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"),
            request={"sheet": "N-34-130-D-d-2-4"},
            data_path=data,
        )
        assert meta.sha256 == hashlib.sha256(body).hexdigest()
        assert meta.size_bytes == len(body)

    def test_no_data_path_gives_none(self):
        meta = build_metadata(
            get_source("pl.gugik.nmt_1m"), request={"sheet": "N-34-130-D-d-2-4"}
        )
        assert meta.sha256 is None and meta.size_bytes is None

    def test_file_digest_streams_large_file(self, tmp_path):
        big = tmp_path / "big.bin"
        body = b"x" * (3 * 1024 * 1024 + 7)
        big.write_bytes(body)
        assert file_digest(big) == (hashlib.sha256(body).hexdigest(), len(body))

    def test_sidecar_json_has_top_level_keys(self, tmp_path):
        data = tmp_path / "a.asc"
        data.write_bytes(b"ncols 1\n")
        sidecar = emit_sidecar(
            "pl.gugik.nmt_1m", data, request={"sheet": "N-34-130-D-d-2-4"}
        )
        assert sidecar is not None
        payload = json.loads(sidecar.read_text())
        assert payload["sha256"] == hashlib.sha256(b"ncols 1\n").hexdigest()
        assert payload["size_bytes"] == 8


ASC_1X1 = "ncols 1\nnrows 1\nxllcorner 0\nyllcorner 0\ncellsize 1\n1\n"


def test_build_metadata_with_digest_does_not_read_file(tmp_path, monkeypatch):
    from kartograf.sources import sidecar as s

    data = tmp_path / "N-34-139-C-a-3-1.asc"
    data.write_text(ASC_1X1)
    monkeypatch.setattr(s, "file_digest", lambda p: pytest.fail("second read"))
    meta = build_metadata(
        get_source("pl.gugik.nmt_1m"),
        request={"sheet": "N-34-139-C-a-3-1"},
        data_path=data,
        digest=("ab" * 32, 7),
        version={"label": "2025-06-02_91234", "label_source": "campaign"},
    )
    assert (meta.sha256, meta.size_bytes) == ("ab" * 32, 7)
    assert meta.extra["version"] == {
        "label": "2025-06-02_91234",
        "label_source": "campaign",
    }


@pytest.mark.parametrize("mode", ["atomic", "exclusive"])
def test_mandatory_sidecar_is_fsynced_before_publish(tmp_path, monkeypatch, mode):
    from kartograf.sources import sidecar as s

    calls = []
    monkeypatch.setattr(s.os, "fsync", lambda fd: calls.append("fsync"))
    for name in ("replace", "link"):
        real = getattr(s.os, name)

        def spy(a, b, real=real, name=name):
            calls.append(name)
            return real(a, b)

        monkeypatch.setattr(s.os, name, spy)
    data = tmp_path / "x.asc"
    data.write_text(ASC_1X1)
    path = emit_sidecar(
        "pl.gugik.nmt_1m",
        data,
        request={"sheet": "N-34-139-C-a-3-1"},
        required=True,
        exclusive=mode == "exclusive",
    )
    published = "link" if mode == "exclusive" else "replace"
    assert calls[:2] == ["fsync", published]
    assert path is not None and json.loads(path.read_text())["dataset"]
    assert {p.name for p in tmp_path.iterdir()} == {"x.asc", path.name}  # no tmp left


def test_exclusive_sidecar_never_overwrites(tmp_path):
    data = tmp_path / "x.asc"
    data.write_text(ASC_1X1)
    sidecar = tmp_path / "x.asc.meta.json"
    sidecar.write_text("{}")
    with pytest.raises(FileExistsError):
        emit_sidecar(
            "pl.gugik.nmt_1m",
            data,
            request={"sheet": "N-34-139-C-a-3-1"},
            required=True,
            exclusive=True,
        )
    assert sidecar.read_text() == "{}"
    assert {p.name for p in tmp_path.iterdir()} == {"x.asc", "x.asc.meta.json"}
