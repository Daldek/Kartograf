"""
Unit tests for the gugik_orto provider module.

GugikOrtoProvider consumes the shared index (skorowidz) module (K5, D4, D5):
- download → WFS index (every year in one answer) → OpenData (TIF)
- file selection: the sheet code as a whole token, CRS from the sheet code
  format, colour variant (RGB by default) as a hard filter, then the newest
  `aktualnosc` (acquisition date)
- download_bbox(bbox) → WCS (GeoTIFF/PNG/JPEG)

Samples in ``tests/fixtures/gugik_skorowidz/``: the records of ``orto_2024.html``
(CIR before RGB) and ``orto_starsze.html`` (records ascending by date, PL-1992 and
PL-2000 sheet codes, a parent sheet) as answers of the WFS index
(``orto_wfs_answer``); ``tests/fixtures/gugik_wfs/orto_2026_12_25/``: one sheet as
both indexes give it.
"""

import gzip
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from kartograf.cache.metadata import MetadataCache
from kartograf.core.sheet_parser import BBox
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.providers.pl.gugik_orto import GugikOrtoProvider
from kartograf.providers.pl.skorowidz import parse_skorowidz_records
from kartograf.providers.pl.skorowidz_wfs import parse_feature_types
from kartograf.sources.registry import ORTO_INDEX
from tests.conftest import ORTO_TYPES, orto_wfs_answer, orto_wfs_body, wfs_requests

FIXTURES = Path(__file__).parent.parent / "fixtures" / "gugik_skorowidz"
RECORDED = FIXTURES.parent / "gugik_wfs" / "orto_2026_12_25"
SHEET = "M-34-76-A-a-1-1"
RGB_2024 = "https://opendata.geoportal.gov.pl/ortofotomapa/81423/81423_1371958_M-34-76-A-a-1-1.tif"
CIR_2024 = "https://opendata.geoportal.gov.pl/ortofotomapa/81422/81422_1368112_M-34-76-A-a-1-1.tif"
SESSION_FACTORY = "kartograf.transport.http.make_gugik_session"


def sample(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


ORTO_2024 = orto_wfs_answer(sample("orto_2024.html"))
ORTO_ALL = orto_wfs_answer(sample("orto_2024.html"), sample("orto_starsze.html"))


def recorded(name: str) -> str:
    return gzip.decompress((RECORDED / name).read_bytes()).decode("utf-8")


def orto_record(
    sheet: str = SHEET,
    *,
    kolor: str = "RGB",
    aktualnosc: str = "2024-06-21",
    system: str = "PL-1992",
    url: str | None = None,
    **fields: str,
) -> dict:
    """Orto index record with fields as in the GUGiK response (2026-09-29)."""
    record = {
        "url": url
        or f"https://opendata.geoportal.gov.pl/ortofotomapa/81423/81423_1_{sheet}.tif",
        "godlo": sheet,
        "aktualnosc": aktualnosc,
        "wielkoscPiksela": "0.25",
        "ukladWspolrzednych": system,
        "calyArkuszWyeplnionyTrescia": "TAK",
        "modulArchiwizacji": "1:5000",
        "rozmiarPlikuMB": "41",
        "zrodloDanych": "Zdj. cyfrowe",
        "kolor": kolor,
        "numerZgloszeniaPracy": "DFT.7201.014.2024",
        "aktualnoscRok": aktualnosc[:4],
        "dt_pzgik": "2025-04-14",
    }
    record.update(fields)
    return record


def index_response(body: str) -> Mock:
    """Fake HTTP 200 response of the index."""
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.text = body
    response.content = body.encode("utf-8")
    response.raise_for_status = Mock()
    return response


def file_response(chunks: list[bytes] | None = None) -> Mock:
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.raise_for_status = Mock()
    response.headers = {"Content-Type": "image/tiff"}
    response.iter_content = Mock(
        return_value=chunks or [b"II*\x00TIFF header data\x00"]
    )
    return response


class TestGugikOrtoProviderProperties:
    """Tests of GugikOrtoProvider properties."""

    def test_name(self):
        """Test the provider name."""
        provider = GugikOrtoProvider(color="RGB")
        assert provider.name == "GUGiK Ortofotomapa"

    def test_base_url(self):
        """Test the geoportal base URL."""
        provider = GugikOrtoProvider(color="RGB")
        assert provider.base_url == "https://mapy.geoportal.gov.pl"

    def test_default_extension(self):
        """Test the default file extension."""
        provider = GugikOrtoProvider(color="RGB")
        assert provider.default_extension == ".tif"

    def test_repr(self):
        """Test the __repr__ method - contains the class name."""
        provider = GugikOrtoProvider(color="RGB")
        repr_str = repr(provider)
        assert "GugikOrtoProvider" in repr_str

    def test_str(self):
        """Test the __str__ method - contains the provider name."""
        provider = GugikOrtoProvider(color="RGB")
        str_repr = str(provider)
        assert "GUGiK Ortofotomapa" in str_repr


class TestGugikOrtoProviderDownload:
    """Tests of download by sheet code (index → OpenData)."""

    @pytest.fixture
    def session(self):
        """Session: the index has the sheet (CIR before RGB), then the file."""
        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=[index_response(ORTO_2024), file_response()])
        return session

    def test_download_success(self, tmp_path, session):
        """download queries the index, fetches the RGB URL and saves the file."""
        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "sheet.tif"

        result = provider.download(SHEET, output_path)

        assert result == output_path
        assert output_path.exists()
        first_call_url = session.get.call_args_list[0][0][0]
        assert first_call_url.startswith(ORTO_INDEX.endpoint)
        assert session.get.call_args_list[1][0][0] == RGB_2024

    def test_download_creates_directory(self, tmp_path, session):
        """The target directory is created only when the file is written."""
        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "subdir" / "nested" / "sheet.tif"

        result = provider.download(SHEET, output_path)

        assert result == output_path
        assert output_path.parent.exists()

    def test_download_saves_content(self, tmp_path, session):
        """Test that download writes the file content to disk."""
        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "sheet.tif"

        provider.download(SHEET, output_path)

        assert b"TIFF header data" in output_path.read_bytes()

    def test_no_coverage_leaves_no_directory(self, tmp_path):
        """N1: a sheet without data leaves no empty directory."""
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(orto_wfs_body([])))
        output = tmp_path / "not-created" / "sheet.tif"

        with pytest.raises(NoCoverageError):
            GugikOrtoProvider(session=session, color="RGB").download(SHEET, output)

        assert not output.parent.exists()


class TestGugikOrtoProviderSelection:
    """K5: RGB + newest campaign, code as a whole token, CRS from the code."""

    @staticmethod
    def provider_with(*bodies: str) -> tuple[GugikOrtoProvider, Mock]:
        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=[index_response(body) for body in bodies])
        return GugikOrtoProvider(session=session, color="RGB"), session

    def test_picks_rgb_not_first_record(self):
        """A raw GUGiK response (CIR before RGB) -> the RGB URL, not the first one."""
        provider, session = self.provider_with(ORTO_2024)

        assert provider._resolve_sheet(SHEET).url == RGB_2024
        assert session.get.call_count == 1

    def test_source_info_carries_color_and_campaign(self):
        """extra.source (D5): url, layer, acquisition date, pixel and file colour."""
        provider, _ = self.provider_with(ORTO_2024)
        provider._resolve_sheet(SHEET)

        source = provider.source_info(SHEET)
        assert source["url"] == RGB_2024
        assert source["color"] == "RGB"
        assert source["acquisition_date"] == "2024-06-21"
        assert source["layer"] == "SkorowidzOrtofomapy2024"
        assert source["resolution_m"] == 0.25
        assert source["declared_crs"] == "PL-1992"
        assert source["index_url"] == ORTO_INDEX.endpoint
        assert source["survey_work_id"] == "DFT.7201.014.2024"

    def test_picks_newest_rgb_not_oldest(self):
        """Records ascending by date -> the newest RGB, not 1997/2003 B-W."""
        provider, _ = self.provider_with(orto_wfs_answer(sample("orto_starsze.html")))

        url = provider._resolve_sheet(SHEET).url

        assert url.endswith("76530_1087101_M-34-76-A-a-1-1.tif")
        assert provider.source_info(SHEET)["acquisition_date"] == "2022-06-03"

    def test_newest_flight_beyond_the_20_records_of_the_wms_index(self):
        """Poznan 2026-12-25: the WMS index gives 20 records of the point, all
        before 2023; the sheet has a flight of 2023 (Kartograf took 2017)."""
        sheet = "6.177.11.10"
        cut = parse_skorowidz_records(
            recorded(f"{sheet}_wms_older.html.gz"), "Skorowidze"
        )
        assert len(cut) == 20
        assert max(r.aktualnosc for r in cut if r.sheet == sheet)[:4] == "2017"
        provider, session = self.provider_with(recorded(f"{sheet}.xml.gz"))

        record = provider._resolve_sheet(sheet)

        assert record.url.endswith("79084_1314117_6.177.11.10.tif")
        assert (record.aktualnosc[:4], record.resolution_m) == ("2023", 0.2)
        (asked,) = wfs_requests(session, ORTO_INDEX.endpoint)
        assert asked["TYPENAMES"].split(",") == list(ORTO_TYPES)

    def test_types_of_the_recorded_capabilities(self):
        root = ET.fromstring(recorded("caps.xml.gz"))
        types = parse_feature_types(root, ORTO_INDEX.layer_prefix)

        years = [int(name[-4:]) for name in types]
        assert (years[0], years[-1], len(years)) == (2026, 1957, 49)

    def test_pl2000_sheet_gets_pl2000_record(self):
        """A PL-2000 code gets a PL-2000 record, not the newer PL-1992 CIR."""
        provider, _ = self.provider_with(ORTO_ALL)

        url = provider._resolve_sheet("7.124.07.24").url

        assert url.endswith("64878_364829_7.124.07.24.tif")
        assert provider.source_info("7.124.07.24")["declared_crs"] == "PL-2000:S7"

    def test_pl1992_sheet_never_takes_pl2000_or_parent_sheet(self):
        """A parent sheet (M-34-76-A-a-1) or a PL-2000 record never stands in."""
        body = orto_wfs_body(
            [
                orto_record(
                    "M-34-76-A-a-1",
                    aktualnosc="1997-01-01",
                    url="https://opendata.geoportal.gov.pl/ortofotomapa/77300/77300_1185016_M-34-76-A-a-1.tif",
                ),
                orto_record(
                    "7.124.07.24",
                    system="PL-2000:S7",
                    aktualnosc="2015-04-23",
                    url="https://opendata.geoportal.gov.pl/ortofotomapa/64878/64878_364829_7.124.07.24.tif",
                ),
            ]
        )
        provider, _ = self.provider_with(body)

        with pytest.raises(NoCoverageError) as exc:
            provider._resolve_sheet(SHEET)

        message = str(exc.value)
        assert "No RGB orthophoto for M-34-76-A-a-1-1" in message
        assert "PL-2000: 7.124.07.24" in message

    def test_only_cir_and_bw_raises_no_coverage_with_variants(self):
        """Only CIR/B-W = NoCoverageError with a list of variants (colour + date)."""
        body = orto_wfs_body(
            [
                orto_record(kolor="B/W", aktualnosc="2003-01-01"),
                orto_record(kolor="CIR", aktualnosc="2024-06-21", url=CIR_2024),
            ]
        )
        provider, _ = self.provider_with(body)

        with pytest.raises(NoCoverageError, match="Available variants") as exc:
            provider._resolve_sheet(SHEET)

        message = str(exc.value)
        assert "B/W 2003-01-01, CIR 2024-06-21" in message
        assert exc.value.sheet == SHEET

    def test_color_kwarg_selects_other_variant(self):
        """color="CIR" downloads CIR - colour is a hard filter, not a preference."""
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))

        provider = GugikOrtoProvider(session=session, color="CIR")

        assert provider._resolve_sheet(SHEET).url == CIR_2024
        assert provider.source_info(SHEET)["color"] == "CIR"

    def test_newer_flight_of_another_colour_does_not_hide_rgb(self):
        rgb_2025 = orto_record(aktualnosc="2025-07-02")
        provider, _ = self.provider_with(
            orto_wfs_body([orto_record(kolor="CIR", aktualnosc="2026-05-01"), rgb_2025])
        )

        assert provider._resolve_sheet(SHEET).url == rgb_2025["url"]

    def test_empty_answer_is_no_coverage(self):
        provider, _ = self.provider_with(orto_wfs_body([]))

        with pytest.raises(NoCoverageError, match="No RGB orthophoto"):
            provider._resolve_sheet(SHEET)

    def test_ogc_exception_is_error_not_no_coverage(self):
        """An OGC exception report (e.g. a wrong type) is not a lack of coverage."""
        report = (
            '<ExceptionReport xmlns="http://www.opengis.net/ows/1.1"><Exception>'
            "<ExceptionText>wrong type</ExceptionText></Exception></ExceptionReport>"
        )
        provider, session = self.provider_with(report)

        with pytest.raises(DownloadError, match="wrong type") as exc:
            provider._resolve_sheet(SHEET)

        assert not isinstance(exc.value, NoCoverageError)
        assert session.get.call_count == 1


class TestGugikOrtoProviderCache:
    """MetadataCache: key (orto-wfs, <colour>, none, sheet); source/no_coverage."""

    @pytest.fixture
    def cache(self, tmp_path):
        cache = MetadataCache(db_path=tmp_path / "cache.db")
        yield cache
        cache.close()

    @pytest.fixture
    def source(self):
        provider = GugikOrtoProvider(
            session=Mock(get=Mock(return_value=index_response(ORTO_2024))),
            color="RGB",
        )
        provider._resolve_sheet(SHEET)
        return provider.source_info(SHEET)

    def test_cache_hit_source_skips_network(self, cache, source):
        """A `source` hit = no network; URL and source_info from the payload."""
        cache.set_record("orto-wfs", "RGB", "none", SHEET, {"source": source})
        session = Mock(spec=requests.Session)
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        assert provider._resolve_sheet(SHEET).url == RGB_2024
        session.get.assert_not_called()
        assert provider.source_info(SHEET) == source

    def test_cache_hit_no_coverage_raises_without_network(self, cache):
        cache.set_record("orto-wfs", "RGB", "none", SHEET, {"no_coverage": True})
        session = Mock(spec=requests.Session)
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        with pytest.raises(NoCoverageError, match=SHEET):
            provider._resolve_sheet(SHEET)
        session.get.assert_not_called()

    @pytest.mark.parametrize(
        "hint",
        [
            "Dostepny potomek 5.167.25.13 \u2014 uzyj --scale 1:2000",
            "Skorowidz ma ten obszar w PL-1992: M-34-63-A-c-2-1 (1:10000) - uzyj "
            "tego godla lub --system 1992",
        ],
        ids=["em-dash", "renamed-flag"],
    )
    def test_pre_080_no_coverage_entry_with_stale_hint_is_a_miss(self, cache, hint):
        """Live 2026-10-13: a 0.7.x entry (hint with an em dash) crashed the
        CLI with 'Tekst komunikatu musi byc zapisany w ASCII' (Notice); a hint
        naming a flag renamed in 0.8.0 (ADR-038) would point to a removed
        option. Such an entry is refreshed from the index; its texts never
        surface."""
        old = {"no_coverage": True, "message": "Brak danych", "hints": [hint]}
        cache.set_record("orto-wfs", "RGB", "none", SHEET, old)
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        assert provider._resolve_sheet(SHEET).url == RGB_2024
        session.get.assert_called()
        assert cache.get_record("orto-wfs", "RGB", "none", SHEET)["source"]["url"] == (
            RGB_2024
        )

    def test_negative_cache_preserves_variant_hint(self, cache):
        body = orto_wfs_body(
            [orto_record(kolor="CIR", aktualnosc="2024-06-21", url=CIR_2024)]
        )
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(body))
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        with pytest.raises(NoCoverageError) as first:
            provider._resolve_sheet(SHEET)
        calls = session.get.call_count
        with pytest.raises(NoCoverageError) as cached:
            provider._resolve_sheet(SHEET)
        assert session.get.call_count == calls
        assert str(cached.value) == str(first.value)
        assert "CIR 2024-06-21" in str(cached.value)

    def test_cache_miss_stores_source_with_color(self, cache):
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        assert provider._resolve_sheet(SHEET).url == RGB_2024

        cached = cache.get_record("orto-wfs", "RGB", "none", SHEET)
        assert cached["source"]["url"] == RGB_2024
        assert cached["source"]["color"] == "RGB"
        assert cached["source"]["layer"] == "SkorowidzOrtofomapy2024"
        assert provider.source_info(SHEET) == cached["source"]

    def test_cache_key_distinguishes_color(self, cache, source):
        """An RGB entry does not serve a CIR provider - other file, other key."""
        cache.set_record("orto-wfs", "RGB", "none", SHEET, {"source": source})
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))
        provider = GugikOrtoProvider(session=session, cache=cache, color="CIR")

        assert provider._resolve_sheet(SHEET).url == CIR_2024

        assert session.get.call_count == 1
        assert cache.get_record("orto-wfs", "CIR", "none", SHEET)["source"]["url"] == (
            CIR_2024
        )
        assert cache.get_record("orto-wfs", "RGB", "none", SHEET) == {"source": source}

    def test_empty_answer_stores_no_coverage(self, cache):
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(orto_wfs_body([])))
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        with pytest.raises(NoCoverageError) as exc:
            provider._resolve_sheet(SHEET)

        assert cache.get_record("orto-wfs", "RGB", "none", SHEET) == {
            "no_coverage": True,
            "message": str(exc.value),
        }

    def test_query_failure_is_not_cached(self, cache):
        """K3-safe: network failure = DownloadError, the cache stays empty."""
        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=[requests.ConnectionError("boom")] * 3)
        provider = GugikOrtoProvider(session=session, cache=cache, color="RGB")

        with patch("time.sleep"), pytest.raises(DownloadError):
            provider._resolve_sheet(SHEET)

        assert cache.get_record("orto-wfs", "RGB", "none", SHEET) is None

    def test_no_cache_backward_compat(self):
        """cache=None: the same resolution, without writing."""
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))

        assert (
            GugikOrtoProvider(session=session, color="RGB")._resolve_sheet(SHEET).url
            == RGB_2024
        )


@pytest.mark.real_wfs_types
def test_failed_capabilities_are_an_error_with_the_provider_timeout():
    """GetCapabilities fails after 3 attempts (60 s each) = no "no coverage"."""
    session = Mock(spec=requests.Session)
    session.get = Mock(side_effect=requests.ConnectionError("reset"))
    provider = GugikOrtoProvider(session=session, color="RGB")

    with patch("time.sleep"), pytest.raises(DownloadError) as exc:
        provider._resolve_sheet(SHEET)

    assert not isinstance(exc.value, NoCoverageError)
    assert [call.kwargs["timeout"] for call in session.get.call_args_list] == [60] * 3
    assert wfs_requests(session) == []


class TestGugikOrtoProviderSession:
    """An injected session serves everything; without it, one session per thread."""

    def test_uses_provided_session_for_index_and_file(self, tmp_path):
        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=[index_response(ORTO_2024), file_response()])

        with patch(SESSION_FACTORY) as factory:
            GugikOrtoProvider(session=session, color="RGB").download(
                SHEET, tmp_path / "s.tif"
            )

        factory.assert_not_called()
        assert session.get.call_count == 2
        assert session.get.call_args_list[1].kwargs["stream"] is True

    def test_one_session_per_thread(self):
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=index_response(ORTO_2024))

        with patch(SESSION_FACTORY, return_value=session) as factory:
            provider = GugikOrtoProvider(color="RGB")
            provider._resolve_sheet(SHEET)
            provider._resolve_sheet(SHEET)

        factory.assert_called_once()
        assert session.get.call_count == 2

    def test_separate_session_per_thread(self) -> None:
        sessions: list[Mock] = []
        results: list[str] = []
        errors: list[Exception] = []

        def new_session():
            session = Mock(spec=requests.Session)
            session.get = Mock(return_value=index_response(ORTO_2024))
            sessions.append(session)
            return session

        with patch(SESSION_FACTORY, side_effect=new_session) as factory:
            provider = GugikOrtoProvider(color="RGB")

            def worker():
                try:
                    results.append(provider._resolve_sheet(SHEET).url)
                except Exception as exc:  # noqa: BLE001 — collected for the assertion
                    errors.append(exc)

            threads = [threading.Thread(target=worker) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        assert errors == []
        assert factory.call_count == 2
        assert [session.get.call_count for session in sessions] == [1, 1]
        assert results == [RGB_2024] * 2


class TestGugikOrtoProviderDownloadBbox:
    """Tests of download by bbox (WCS)."""

    @pytest.fixture
    def mock_wcs_response(self):
        """Mock WCS response."""
        return file_response([b"TIFF data..."])

    @pytest.fixture
    def sample_bbox(self):
        """Sample bbox in EPSG:2180."""
        return BBox(
            min_x=450000, min_y=550000, max_x=460000, max_y=560000, crs="EPSG:2180"
        )

    def test_download_bbox_success(self, tmp_path, mock_wcs_response, sample_bbox):
        """Test that download_bbox fetches data through WCS."""
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=mock_wcs_response)

        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "area.tif"

        result = provider.download_bbox(sample_bbox, output_path)

        assert result == output_path
        assert output_path.exists()

        # Orto has no declared source grid: one request with the bbox as given,
        # even above the NMT chunk budget (100 Mpx at 1 m)
        assert session.get.call_count == 1
        call_url = session.get.call_args[0][0]
        assert "WCS" in call_url
        assert "SUBSET=x(450000.00,460000.00)" in call_url
        assert "SUBSET=y(550000.00,560000.00)" in call_url

    def test_download_bbox_url_contains_coverage_id(
        self, tmp_path, mock_wcs_response, sample_bbox
    ):
        """Test that the WCS URL contains COVERAGEID=Orthoimagery_StandardResolution."""
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=mock_wcs_response)

        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "nested" / "area.tif"

        provider.download_bbox(sample_bbox, output_path)

        call_url = session.get.call_args[0][0]
        assert "Orthoimagery_StandardResolution" in call_url
        assert output_path.exists()

    def test_download_bbox_rejects_exception_report(self, tmp_path, sample_bbox):
        """An OGC ExceptionReport with HTTP 200 is a DownloadError, not a file."""
        response = Mock(spec=requests.Response)
        response.status_code = 200
        response.headers = {"Content-Type": "text/xml"}
        response.text = (
            "<ows:ExceptionReport>InvalidParameterValue</ows:ExceptionReport>"
        )
        session = Mock(spec=requests.Session)
        session.get = Mock(return_value=response)
        output_path = tmp_path / "err.tif"

        with pytest.raises(DownloadError, match="ExceptionReport"):
            GugikOrtoProvider(session=session, color="RGB").download_bbox(
                sample_bbox, output_path
            )
        assert not output_path.exists()

    def test_download_bbox_invalid_crs(self, tmp_path):
        """Test the error for a bbox with an invalid CRS (not EPSG:2180)."""
        provider = GugikOrtoProvider(color="RGB")
        output_path = tmp_path / "area.tif"

        wrong_crs_bbox = BBox(
            min_x=18.0, min_y=52.0, max_x=19.0, max_y=53.0, crs="EPSG:4326"
        )

        with pytest.raises(ValidationError, match="EPSG:2180"):
            provider.download_bbox(wrong_crs_bbox, output_path)

    def test_download_bbox_invalid_format(self, tmp_path, sample_bbox):
        """Test the error for an unsupported WCS format."""
        provider = GugikOrtoProvider(color="RGB")
        output_path = tmp_path / "area.xyz"

        with pytest.raises(ValidationError, match="Unsupported WCS format"):
            provider.download_bbox(sample_bbox, output_path, format="InvalidFormat")


class TestGugikOrtoProviderRetry:
    """Tests of retry and file download error handling."""

    @staticmethod
    def failing_response() -> Mock:
        response = Mock(spec=requests.Response)
        response.raise_for_status.side_effect = requests.RequestException("Error")
        return response

    def test_download_retry_on_failure(self, tmp_path):
        """Test retrying after an error - 1st failed, 2nd succeeded."""
        session = Mock(spec=requests.Session)
        session.get = Mock(
            side_effect=[
                index_response(ORTO_2024),
                self.failing_response(),
                file_response(),
            ]
        )
        provider = GugikOrtoProvider(session=session, color="RGB")
        output_path = tmp_path / "test.tif"

        with patch("time.sleep"):
            result = provider.download(SHEET, output_path)

        assert result == output_path
        assert session.get.call_count == 3

    def test_download_retry_exhausted(self, tmp_path):
        """Test the DownloadError after all attempts are exhausted."""
        session = Mock(spec=requests.Session)
        session.get = Mock(
            side_effect=[index_response(ORTO_2024)] + [self.failing_response()] * 3
        )
        provider = GugikOrtoProvider(session=session, color="RGB")

        with patch("time.sleep"), pytest.raises(DownloadError):
            provider.download(SHEET, tmp_path / "test.tif")

    def test_download_exponential_backoff(self, tmp_path):
        """Test exponential backoff — waits of [2, 4] seconds."""
        session = Mock(spec=requests.Session)
        session.get = Mock(
            side_effect=[index_response(ORTO_2024)] + [self.failing_response()] * 3
        )
        provider = GugikOrtoProvider(session=session, color="RGB")

        sleep_times = []
        with (
            patch("time.sleep", side_effect=lambda t: sleep_times.append(t)),
            pytest.raises(DownloadError),
        ):
            provider.download(SHEET, tmp_path / "test.tif")

        # Exponential backoff: 2^1=2, 2^2=4 seconds
        assert sleep_times == [2, 4]


class TestGugikOrtoProviderInfo:
    """Tests of the info methods."""

    def test_supported_formats(self):
        """Test the list of supported WCS formats."""
        provider = GugikOrtoProvider(color="RGB")
        formats = provider.get_supported_formats()

        assert formats == ["GTiff", "PNG", "JPEG"]

    def test_validate_valid_sheet(self):
        """Test validation of a valid sheet code - returns True."""
        provider = GugikOrtoProvider(color="RGB")

        assert provider.validate_sheet("N-34-130-D") is True
        assert provider.validate_sheet("N-34-130-D-d-2-4") is True
        assert provider.validate_sheet("M-33-A") is True

    def test_validate_invalid_sheet(self):
        """Test validation of an invalid sheet code - returns False."""
        provider = GugikOrtoProvider(color="RGB")

        assert provider.validate_sheet("INVALID") is False
        assert provider.validate_sheet("") is False
        assert provider.validate_sheet("123") is False


class TestOrtoVariantStorage:
    """E12 (E2E-B C12-f): the colour variant is part of the file identity."""

    @staticmethod
    def manager_for(tmp_path, color: str, content: bytes):
        from kartograf.download.manager import DownloadManager

        session = Mock(spec=requests.Session)
        session.get = Mock(
            side_effect=[
                index_response(ORTO_2024),
                file_response([content]),
            ]
        )
        provider = GugikOrtoProvider(session=session, color=color)
        return DownloadManager(root=tmp_path, provider=provider), session

    def test_cir_next_to_existing_rgb_is_downloaded_to_own_segment(self, tmp_path):
        """A CIR request with RGB present downloads CIR, not silently RGB."""
        import json

        rgb_manager, _ = self.manager_for(tmp_path, "RGB", b"II*\x00RGB")
        rgb_path = rgb_manager.download_sheet(SHEET).succeeded[0]

        cir_manager, cir_session = self.manager_for(tmp_path, "CIR", b"II*\x00CIR")
        cir_path = cir_manager.download_sheet(SHEET).succeeded[0]

        # RGB unchanged (no migration), CIR in its own variant segment.
        assert rgb_path.relative_to(tmp_path).parts[:2] == ("orto", "pl_1992")
        assert cir_path.relative_to(tmp_path).parts[:2] == ("orto", "pl_1992_cir")
        assert cir_path != rgb_path
        assert rgb_path.read_bytes() == b"II*\x00RGB"
        assert cir_path.read_bytes() == b"II*\x00CIR"
        assert cir_session.get.call_args_list[-1][0][0] == CIR_2024
        meta = json.loads(
            cir_path.with_name(cir_path.name + ".meta.json").read_text("utf-8")
        )
        assert meta["extra"]["source"]["color"] == "CIR"
        assert meta["extra"]["source"]["url"] == CIR_2024

    @pytest.mark.parametrize(
        ("color", "segment"),
        [
            ("RGB", "orto/pl_1992"),
            ("CIR", "orto/pl_1992_cir"),
            ("B/W", "orto/pl_1992_bw"),
        ],
    )
    def test_variant_segment(self, tmp_path, color, segment):
        """Each variant has its own segment; RGB stays in `orto/pl_<crs>`."""
        from kartograf.download.manager import DownloadManager

        manager = DownloadManager(
            root=tmp_path, provider=GugikOrtoProvider(color=color)
        )

        path = manager.storage.get_path(SHEET, ".tif")
        assert path.relative_to(tmp_path).as_posix().startswith(segment + "/M-34/")


class TestForceRefreshesRecordCache:
    """E14 (E2E-B C15): ``--force`` bypasses READING the record cache but WRITES
    the freshly chosen record - the next run without ``--force`` gets the new one."""

    STALE = "https://opendata.geoportal.gov.pl/ortofotomapa/70000/70000_1_M-34-76-A-a-1-1.tif"

    def _run_cli(self, tmp_path, *extra):
        from kartograf.cli.commands import main

        session = Mock(spec=requests.Session)
        session.get = Mock(side_effect=[index_response(ORTO_2024), file_response()])
        with patch(SESSION_FACTORY, return_value=session):
            rc = main(
                [
                    "imagery",
                    "download",
                    "--sheet",
                    SHEET,
                    "--product",
                    "orto",
                    "--root",
                    str(tmp_path / "out"),
                ]
                + list(extra)
            )
        return rc, session

    def test_force_writes_fresh_record(self, tmp_path, monkeypatch):
        from kartograf.cache.defaults import open_cache

        monkeypatch.chdir(tmp_path)
        key = ("orto-wfs", "RGB", "none", SHEET)

        stale_source = {
            "url": self.STALE,
            "layer": "SkorowidzOrtofomapy2020",
            "sheet": SHEET,
            "acquisition_date": "2020-01-01",
            "color": "RGB",
        }
        with open_cache(True, force=False) as stale:
            assert stale is not None
            stale.set_record(*key, {"source": stale_source})

        rc, session = self._run_cli(tmp_path, "--force", "-q")

        assert rc == 0
        # read skipped: the index was queried, the current URL downloaded
        assert session.get.call_args_list[-1][0][0] == RGB_2024
        with open_cache(True, force=False) as cache:
            assert cache is not None
            assert cache.get_record(*key)["source"]["url"] == RGB_2024


def test_record_length_asks_for_the_file_without_a_content_coding():
    """The size of a record comes from a ``HEAD`` asking for ``identity``: a server
    that gzips its answers gives the coded 20 bytes otherwise (PGW, 2026-11-06)."""
    session = Mock()
    session.head.return_value = Mock(
        status_code=200,
        headers={"Content-Length": "41000000"},
        raise_for_status=Mock(),
    )
    provider = GugikOrtoProvider(session=session, color="RGB")
    (record,) = parse_skorowidz_records(
        "X.push({" + ", ".join(f'{k}: "{v}"' for k, v in orto_record().items()) + "})",
        "Skorowidze",
    )

    length = provider.record_length(record)

    assert length == 41_000_000
    assert session.head.call_args.kwargs["headers"] == {"Accept-Encoding": "identity"}
