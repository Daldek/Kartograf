"""Tests of source descriptors and the registry (kartograf.sources).

PL NMT/NMPT sheets: one descriptor per (product, format, resolution) of the
variant registry (ADR-041), sheet records from the GUGiK WFS index.
"""

import dataclasses
import itertools
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from kartograf.core.sheet_parser import BBox
from kartograf.download.collections import _capability
from kartograf.download.options import ELEVATION_PRODUCTS, IMAGERY_PRODUCTS
from kartograf.download.releases import choose_release
from kartograf.exceptions import ValidationError
from kartograf.landcover.store import hsg_segment
from kartograf.providers.corine import CorineProvider
from kartograf.providers.pl.gugik_orto import (
    cutout_resolution_labels,
    wcs_cutout_channels,
)
from kartograf.providers.soilgrids import SoilGridsProvider
from kartograf.source_info import SOURCE_GROUPS
from kartograf.sources.descriptor import (
    PACKAGE_URL_TOKENS,
    AccessChannel,
    ArchiveLayersParams,
    AtomFilesParams,
    FeatureBBoxParams,
    LicenseInfo,
    ReleaseFilesParams,
    ReleaseMember,
    SheetIndexParams,
    SourceDescriptor,
    TransportKind,
    UnitPackageParams,
    WcsCutoutParams,
)
from kartograf.sources.registry import (
    all_countries,
    all_sources,
    channel_for,
    channel_signal,
    get_country,
    get_source,
    horizontal_crs_for_sheet,
    horizontal_crs_for_system,
    resolve_vertical_crs,
    sources_for,
    vertical_crs_code,
)
from kartograf.sources.sidecar import _select_channel_by_capability
from kartograf.sources.variants import ProductVariant, resolution_label, variants
from kartograf.transport.atom import atom_segment_tokens

# Sidecar `dataset` keys of the PL NMT/NMPT sheet sources (ADR-041): ASC grids
# (`pl.gugik.nmt_1m`, `pl.gugik.nmt_5m` and `pl.gugik.nmpt` = NMPT 1 m keep the
# keys of existing sidecars) and archives downloaded as source files.
PL_GRID_KEYS = (
    "pl.gugik.nmt_0_15m",
    "pl.gugik.nmt_0_5m",
    "pl.gugik.nmt_0_6m",
    "pl.gugik.nmt_1m",
    "pl.gugik.nmt_5m",
    "pl.gugik.nmt_10m",
    "pl.gugik.nmpt_0_5m",
    "pl.gugik.nmpt_0_6m",
    "pl.gugik.nmpt",
)
PL_ARCHIVE_KEYS = (
    "pl.gugik.nmt_xyz_1m",
    "pl.gugik.nmt_xyz_5m",
    "pl.gugik.nmt_ascii_nmt_0_5m",
    "pl.gugik.nmt_ascii_nmt_1m",
    "pl.gugik.nmt_ascii_nmt_5m",
    "pl.gugik.nmt_ascii_nmt_10m",
    "pl.gugik.nmt_tbd_1m",
    "pl.gugik.nmt_tbd_5m",
    "pl.gugik.nmt_tbd_10m",
    "pl.gugik.nmt_tbd_15m",
    "pl.gugik.nmt_tbd_20m",
    "pl.gugik.nmt_tbd_25m",
    "pl.gugik.nmt_tbd_30m",
    "pl.gugik.nmt_tbd_40m",
    "pl.gugik.nmt_tbd_50m",
    "pl.gugik.nmt_tin",
    "pl.gugik.nmt_ttn",
    "pl.gugik.nmt_grd_5m",
    "pl.gugik.nmt_dxf_25m",
    "pl.gugik.nmt_dgn_25m",
    "pl.gugik.nmpt_xyz_0_5m",
    "pl.gugik.nmpt_xyz_1m",
)
PL_SHEET_KEYS = PL_GRID_KEYS + PL_ARCHIVE_KEYS
# Grids with a WCS cutout channel (1 m only)
PL_WCS_KEYS = ("pl.gugik.nmt_1m", "pl.gugik.nmpt")
# PL elevation variants without a sheet index: the voivodeship files of the
# GUGiK ATOM feed (plan E1, NMT 100 m; collection engine, no provider)
PL_FILE_KEYS = ("pl.gugik.nmt_100m",)

# CUZK sources (plan B): rasters of four models and the LAZ of each model.
CZ_MODEL_KEYS = ("dmr5g", "dmr4g", "dmp1g", "dmpok")
CZ_KEYS = (
    *(f"cz.cuzk.{model}" for model in CZ_MODEL_KEYS),
    *(f"cz.cuzk.{model}_laz" for model in CZ_MODEL_KEYS),
)
# key -> (product, resolution, openzu directory, ImageServer service); the
# recorded publication of 2026-10-15 (tests/fixtures/cuzk/real_2026_10_15), the
# service ``dmp`` of 2026-12-26
_CZ_PUBLICATION = {
    "cz.cuzk.dmr5g": ("nmt", "2m", None, "dmr5g"),
    "cz.cuzk.dmr4g": ("nmt", "5m", "DMR4G-TIFF", "dmr4g"),
    "cz.cuzk.dmp1g": ("nmpt", "2m", None, "dmp1g"),
    "cz.cuzk.dmpok": ("nmpt", "0.5m", "DMPOK-TIFF", "dmp"),
    "cz.cuzk.dmr5g_laz": ("laz", None, "DMR5G", None),
    "cz.cuzk.dmr4g_laz": ("laz", None, "DMR4G", None),
    "cz.cuzk.dmp1g_laz": ("laz", None, "DMP1G", None),
    "cz.cuzk.dmpok_laz": ("laz", None, "DMPOK-LAZ", None),
}
_CUZK_FIXTURES = Path(__file__).parent.parent / "fixtures" / "cuzk" / "real_2026_10_15"
_OPENZU_HEAD = {
    response["url"]: response["status"]
    for response in json.loads(
        (_CUZK_FIXTURES / "openzu_head.json").read_text(encoding="utf-8")
    )["responses"]
}
# The only spatial file of the IIaPGW publication (ADR-059, recorded 2026-11-06).
_PGW_FIXTURE = Path(__file__).parent.parent / "fixtures" / "pl" / "pgw" / "archive.json"
_PGW_RECORDED = json.loads(_PGW_FIXTURE.read_text(encoding="utf-8"))
# The record of the newest CAMELS-PL release and the answer to a range of its ZIP
# (ADR-062, recorded 2026-11-23).
_CAMELS_FIXTURES = Path(__file__).parent.parent / "fixtures" / "pl" / "camels"
_CAMELS_ANSWERS = json.loads(
    (_CAMELS_FIXTURES / "answers.json").read_text(encoding="utf-8")
)
_CAMELS_RECORD = json.loads(
    (_CAMELS_FIXTURES / "record_24725254.json").read_text(encoding="utf-8")
)
_CAMELS_CZ_RECORD = json.loads(
    (_CAMELS_FIXTURES.parents[1] / "cz/camels/record_17769325.json").read_text(
        encoding="utf-8"
    )
)


# Signal inventory (2026-10-12;
# NMT/NMPT sheets: WFS index since ADR-041, a new index record = new data).
CHANNEL_SIGNALS = [
    *((key, TransportKind.WFS, "index") for key in PL_SHEET_KEYS),
    *((key, TransportKind.WCS, "none") for key in PL_WCS_KEYS),
    ("pl.gugik.orto", TransportKind.WMS_SHEET_INDEX, "index"),
    ("pl.gugik.orto", TransportKind.WCS, "none"),
    ("pl.gugik.laz", TransportKind.WFS, "index"),
    ("pl.gugik.bdot10k", TransportKind.DIRECT_FILES, "none"),
    ("eu.clms.corine", TransportKind.CLMS_API, "metadata"),
    ("eu.clms.corine", TransportKind.WMS, "none"),
    ("global.isric.soilgrids", TransportKind.WCS, "metadata"),
    ("cz.cuzk.dmr5g", TransportKind.ARCGIS_IMAGE, "none"),
    ("cz.cuzk.dmr4g", TransportKind.DIRECT_FILES, "http"),
    ("cz.cuzk.dmr4g", TransportKind.ARCGIS_IMAGE, "none"),
    ("cz.cuzk.dmp1g", TransportKind.ARCGIS_IMAGE, "none"),
    ("cz.cuzk.dmpok", TransportKind.DIRECT_FILES, "http"),
    ("cz.cuzk.dmpok", TransportKind.ARCGIS_IMAGE, "none"),
    *(
        (f"cz.cuzk.{model}_laz", TransportKind.DIRECT_FILES, "http")
        for model in CZ_MODEL_KEYS
    ),
    ("pl.gugik.prg", TransportKind.WFS, "none"),
    ("pl.gugik.prg", TransportKind.DIRECT_FILES, "none"),
    ("pl.gugik.egib", TransportKind.DIRECT_FILES, "none"),
    ("pl.gugik.egib", TransportKind.WFS, "none"),
    ("pl.gugik.buildings", TransportKind.DIRECT_FILES, "none"),
    ("cz.cuzk.zabaged", TransportKind.ARCGIS_QUERY, "none"),
    ("cz.cuzk.zabaged", TransportKind.DIRECT_FILES, "metadata"),
    ("cz.cuzk.ruian", TransportKind.ARCGIS_QUERY, "none"),
    ("cz.cuzk.ruian", TransportKind.DIRECT_FILES, "http"),
    ("cz.cuzk.hynet", TransportKind.WFS, "none"),
    ("cz.cuzk.hynet", TransportKind.DIRECT_FILES, "http"),
    ("cz.cuzk.orto", TransportKind.DIRECT_FILES, "metadata"),
    ("pl.gugik.nmt_100m", TransportKind.DIRECT_FILES, "metadata"),
    ("pl.pgw.pgw", TransportKind.DIRECT_FILES, "none"),
    ("pl.camels.camels", TransportKind.DIRECT_FILES, "metadata"),
    # ADR-066: the national files of the state territories (recorded 2026-12-08,
    # tests/fixtures/borders): ETag files, the WFS answer and the file without one.
    ("ee.maru.ehak", TransportKind.DIRECT_FILES, "http"),
    ("fi.mml.inspire_au", TransportKind.DIRECT_FILES, "none"),
    ("lt.rc.address_register", TransportKind.DIRECT_FILES, "none"),
    ("lv.vzd.address_register", TransportKind.DIRECT_FILES, "http"),
    ("sk.gku.inspire_au", TransportKind.DIRECT_FILES, "http"),
    # ADR-067: the releases of EMODnet are pinned in the registry
    # (kartograf.sources.sea): the ERDDAP grid and the files of a release.
    ("eu.emodnet.bathymetry", TransportKind.ERDDAP, "metadata"),
    ("eu.emodnet.bathymetry", TransportKind.DIRECT_FILES, "metadata"),
    ("eu.emodnet.coastline", TransportKind.DIRECT_FILES, "metadata"),
]


PL_VARIANTS = variants(country="PL")
# Variants a provider serves (sheet or tile index of the WFS); the voivodeship
# files of the ATOM feed go through the collection engine (test_nmt_100m.py).
PROVIDER_VARIANTS = tuple(v for v in PL_VARIANTS if v.index_ref is not None)


def _variant_id(v: ProductVariant) -> str:
    return f"{v.product}-{v.format}-{v.label}-{v.vertical_crs}"


def _provider_for(variant: ProductVariant):
    """The provider a CLI/API choice of ``variant`` builds (a variant of an
    index always has a height system)."""
    from kartograf import GugikLazProvider, GugikNmptProvider, GugikProvider

    assert variant.vertical_crs is not None
    if variant.product == "laz":
        return GugikLazProvider(vertical_crs=variant.vertical_crs)
    cls = GugikNmptProvider if variant.product == "nmpt" else GugikProvider
    return cls(
        vertical_crs=variant.vertical_crs,
        resolution=variant.label,
        format=variant.format,
    )


@pytest.mark.parametrize(("key", "transport", "signal"), CHANNEL_SIGNALS)
def test_channel_signals_match_inventory(key, transport, signal):
    assert channel_signal(key, transport) == signal


def _collection_channels():
    """Channels of the collection engines (the WCS cutout channels and the
    WMS sheet indexes of the images carry provider configuration, ADR-042
    D14, plan E1)."""
    return [
        (d, ch)
        for d in sources_for()
        for ch in d.channels
        if ch.params is not None
        and not isinstance(ch.params, WcsCutoutParams | SheetIndexParams)
    ]


def _sidecar_crs(channel: AccessChannel) -> tuple:
    """CRSs a collection file sidecar takes from its channel: the horizontal
    CRS of the file (native CRS of a feature service) and the vertical one."""
    params = channel.params
    horizontal = (
        params.native_crs
        if isinstance(params, FeatureBBoxParams)
        else channel.horizontal_crs
    )
    return horizontal, channel.vertical_crs_options, channel.vertical_source


@pytest.mark.parametrize(
    ("key", "transport"),
    [("xx.none.zadne", TransportKind.WCS), ("pl.gugik.nmt_5m", TransportKind.WCS)],
)
def test_unknown_channel_signal_is_error(key, transport):
    with pytest.raises(ValidationError):
        channel_signal(key, transport)


class TestDescriptorDataclasses:
    def _channel(self) -> AccessChannel:
        return AccessChannel(
            transport=TransportKind.WCS,
            horizontal_crs="EPSG:2180",
            vertical_crs_options=("EPSG:9650", "EPSG:9651"),
            capabilities=frozenset({"bbox_raster"}),
        )

    def test_transport_kind_values(self):
        assert TransportKind.WCS == "wcs"
        assert TransportKind.WMS_SHEET_INDEX == "wms_sheet_index"
        assert TransportKind.WFS == "wfs"
        assert TransportKind.DIRECT_FILES == "direct_files"
        assert TransportKind.CLMS_API == "clms_api"
        assert TransportKind.ARCGIS_IMAGE == "arcgis_image"
        assert TransportKind.ARCGIS_QUERY == "arcgis_query"
        assert TransportKind.OGC_API_FEATURES == "ogc_api_features"
        assert TransportKind.ERDDAP == "erddap"

    def test_access_channel_defaults(self):
        ch = self._channel()
        assert ch.vertical_source == "native"
        assert ch.notes == ""
        assert ch.endpoint == ""

    def test_descriptor_frozen(self):
        desc = SourceDescriptor(
            key="pl.gugik.nmt_1m",
            country="PL",
            product="nmt",
            name="NMT 1m",
            provider_name="GUGiK",
            channels=(self._channel(),),
            storage_subdir="nmt/pl_{system}_1m_{vcrs}",
            default_extension=".asc",
            license=LicenseInfo(id="PL-PGiK-40a", attribution="GUGiK"),
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            desc.key = "x"  # type: ignore[misc]
        assert desc.resolution is None
        assert desc.auth == "none"


class TestRegistry:
    def test_get_source_unknown_key_lists_available(self):
        with pytest.raises(KeyError) as exc:
            get_source("xx.none.zadne")
        assert "pl.gugik.nmt_1m" in str(exc.value)

    def test_sources_for_filters(self):
        nmt = sources_for(country="PL", product="nmt")
        assert {d.key for d in nmt} == {
            k for k in (*PL_SHEET_KEYS, *PL_FILE_KEYS) if k.startswith("pl.gugik.nmt_")
        }
        nmpt = sources_for(country="PL", product="nmpt")
        assert {d.key for d in nmpt} == {
            k for k in PL_SHEET_KEYS if k.startswith("pl.gugik.nmpt")
        }
        assert {d.key for d in sources_for(country="CZ", product="nmpt")} == {
            "cz.cuzk.dmp1g",
            "cz.cuzk.dmpok",
        }

    def test_country_pl(self):
        pl = get_country("PL")
        assert pl.code == "PL"
        assert pl.extent_wgs84.crs == "EPSG:4326"
        with pytest.raises(KeyError):
            get_country("XX")

    def test_vertical_crs_code(self):
        assert vertical_crs_code("KRON86") == "EPSG:9650"
        assert vertical_crs_code("EVRF2007") == "EPSG:5621"
        assert vertical_crs_code("EVRF2007-PL") == "EPSG:9651"
        assert vertical_crs_code("Bpv") == "EPSG:8357"
        assert vertical_crs_code("EPSG:9651") == "EPSG:9651"
        with pytest.raises(KeyError):
            vertical_crs_code("Kronsztad")

    def test_resolve_vertical_crs(self):
        # EVRF2007 family -> PL realization, when the channel offers it
        assert (
            resolve_vertical_crs("EVRF2007", ("EPSG:9650", "EPSG:9651")) == "EPSG:9651"
        )
        # CZ channel (Bpv) has no realization -> family code (transformation target)
        assert resolve_vertical_crs("EVRF2007", ("EPSG:8357",)) == "EPSG:5621"
        assert resolve_vertical_crs("Bpv", ("EPSG:8357",)) == "EPSG:8357"
        assert resolve_vertical_crs("KRON86", ("EPSG:9650", "EPSG:9651")) == "EPSG:9650"
        assert (
            resolve_vertical_crs("EVRF2007-PL", ("EPSG:9650", "EPSG:9651"))
            == "EPSG:9651"
        )

    def test_horizontal_crs_for_sheet(self):
        """N8: strefa PL-2000 z sheets; PL-1992 = EPSG:2180."""
        assert horizontal_crs_for_sheet("5.176.14") == "EPSG:2176"
        assert horizontal_crs_for_sheet("6.179.12.20") == "EPSG:2177"
        assert horizontal_crs_for_sheet("7.124.07.24") == "EPSG:2178"
        assert horizontal_crs_for_sheet("8.170.10") == "EPSG:2179"
        assert horizontal_crs_for_sheet("N-34-130-D-d-2-4") == "EPSG:2180"

    def test_horizontal_crs_for_system(self):
        """GUGiK CRS names (uklad_xy of a LAZ tile, index) -> EPSG code."""
        assert horizontal_crs_for_system("PL-2000:S6") == "EPSG:2177"
        assert horizontal_crs_for_system(" PL-2000:S8 ") == "EPSG:2179"
        assert horizontal_crs_for_system("PL-1992") == "EPSG:2180"
        assert horizontal_crs_for_system("PL-2000:S9") is None
        assert horizontal_crs_for_system("") is None
        assert horizontal_crs_for_system(None) is None

    @pytest.mark.parametrize(
        ("key", "segment", "extension"),
        [
            # segments of existing data stay unchanged
            ("pl.gugik.nmt_1m", "nmt/pl_{system}_1m_{vcrs}", ".asc"),
            ("pl.gugik.nmt_5m", "nmt/pl_{system}_5m_{vcrs}", ".asc"),
            ("pl.gugik.nmpt", "nmpt/pl_{system}_1m_{vcrs}", ".asc"),
            # new grids: label K2 in the segment
            ("pl.gugik.nmt_0_15m", "nmt/pl_{system}_0.15m_{vcrs}", ".asc"),
            ("pl.gugik.nmt_0_5m", "nmt/pl_{system}_0.5m_{vcrs}", ".asc"),
            ("pl.gugik.nmt_10m", "nmt/pl_{system}_10m_{vcrs}", ".asc"),
            ("pl.gugik.nmpt_0_6m", "nmpt/pl_{system}_0.6m_{vcrs}", ".asc"),
            # archives: format token before the label, extension from the format
            ("pl.gugik.nmt_xyz_1m", "nmt/pl_{system}_xyz_1m_{vcrs}", ".zip"),
            ("pl.gugik.nmt_tbd_25m", "nmt/pl_{system}_tbd_25m_{vcrs}", ".zip"),
            (
                "pl.gugik.nmt_ascii_nmt_5m",
                "nmt/pl_{system}_ascii-nmt_5m_{vcrs}",
                ".zip",
            ),
            ("pl.gugik.nmt_tin", "nmt/pl_{system}_tin_{vcrs}", ".zip"),
            ("pl.gugik.nmt_ttn", "nmt/pl_{system}_ttn_{vcrs}", ".ttn"),
            ("pl.gugik.nmt_grd_5m", "nmt/pl_{system}_grd_5m_{vcrs}", ".grd"),
            ("pl.gugik.nmt_dxf_25m", "nmt/pl_{system}_dxf_25m_{vcrs}", ".dxf"),
            ("pl.gugik.nmt_dgn_25m", "nmt/pl_{system}_dgn_25m_{vcrs}", ".dgn"),
            ("pl.gugik.nmpt_xyz_0_5m", "nmpt/pl_{system}_xyz_0.5m_{vcrs}", ".zip"),
        ],
    )
    def test_pl_sheet_segments(self, key, segment, extension):
        d = get_source(key)
        assert d.storage_subdir == segment
        assert d.default_extension == extension

    @pytest.mark.parametrize("key", PL_SHEET_KEYS)
    def test_pl_sheet_channel_capabilities(self, key):
        """Sheet files from the WFS index; the WCS channel (1 m) serves bboxes."""
        capabilities = {
            ch.transport: ch.capabilities for ch in get_source(key).channels
        }
        assert capabilities[TransportKind.WFS] == frozenset({"sheet_files"})
        if key in PL_WCS_KEYS:
            assert capabilities[TransportKind.WCS] == frozenset({"bbox_raster"})

    def test_no_vertical_for_orto_and_landcover(self):
        for key in (
            "pl.gugik.orto",
            "cz.cuzk.orto",
            "pl.gugik.bdot10k",
            "eu.clms.corine",
            "global.isric.soilgrids",
        ):
            for ch in get_source(key).channels:
                assert ch.vertical_crs_options == ()

    def test_country_cz(self):
        cz = get_country("CZ")
        assert cz.code == "CZ"
        assert cz.extent_wgs84 == BBox(12.09, 48.55, 18.86, 51.06, "EPSG:4326")

    def test_all_countries(self):
        codes = [c.code for c in all_countries()]
        assert codes == ["CZ", "PL"]

    @pytest.mark.parametrize("key", CZ_KEYS)
    def test_cz_entry_matches_publication(self, key):
        """Endpoints, CRSs and signals of the CUZK channels = the recorded
        publication (openzu HEAD, ImageServer metadata, 2026-10-15)."""
        product, resolution, files, service = _CZ_PUBLICATION[key]
        d = get_source(key)
        model = key.removeprefix("cz.cuzk.").removesuffix("_laz")
        assert (d.country, d.product, d.resolution) == ("CZ", product, resolution)
        assert d.storage_subdir == f"{product}/cz_{model}_{{vcrs}}"
        assert d.default_extension == (".laz" if product == "laz" else ".tif")
        assert d.license.id == "CC-BY-4.0"
        expected = set()
        if files is not None:
            for epsg, vertical, sheet in (
                ("5514", "EPSG:8357", "CTES96"),
                ("3045", "EPSG:5621", "760_5518"),
            ):
                ch = channel_for(key, TransportKind.DIRECT_FILES, f"EPSG:{epsg}")
                url = f"https://openzu.cuzk.gov.cz/opendata/{files}/epsg-{epsg}/"
                assert ch.endpoint == url + "{sheet}.zip"
                assert _OPENZU_HEAD[ch.endpoint.format(sheet=sheet)] == 200
                assert ch.vertical_crs_options == (vertical,)
                assert (ch.update_signal, ch.capabilities) == (
                    "http",
                    frozenset({"sheet_files"}),
                )
                expected.add((TransportKind.DIRECT_FILES, f"EPSG:{epsg}"))
        if service is not None:
            ch = channel_for(key, TransportKind.ARCGIS_IMAGE)
            assert ch.endpoint == (
                f"https://ags.cuzk.gov.cz/arcgis2/rest/services/{service}/ImageServer"
            )
            # ADR-024: requests only in the native EPSG:5514 + Bpv of the service
            assert (ch.horizontal_crs, ch.vertical_crs_options) == (
                "EPSG:5514",
                ("EPSG:8357",),
            )
            assert "ADR-024" in ch.notes
            assert (ch.update_signal, ch.capabilities) == (
                "none",
                frozenset({"bbox_raster"}),
            )
            published = json.loads(
                (_CUZK_FIXTURES / f"imageserver_{service}.json").read_text(
                    encoding="utf-8"
                )
            )
            pixel = resolution_label(Decimal(str(published["pixelSizeX"])))
            assert pixel == resolution
            assert published["spatialReference"]["latestWkid"] == 5514
            assert published["spatialReference"]["vcsWkid"] == 8357
            expected.add((TransportKind.ARCGIS_IMAGE, "EPSG:5514"))
        assert {(c.transport, c.horizontal_crs) for c in d.channels} == expected

    @pytest.mark.parametrize("directory", ["DMR5G-TIFF", "DMP1G-TIFF"])
    def test_cz_models_without_raster_files(self, directory):
        """DMR 5G and DMP 1G have no raster files (404): ImageServer only."""
        for url, status in _OPENZU_HEAD.items():
            if f"/opendata/{directory}/" in url:
                assert status == 404
        endpoints = {c.endpoint for d in sources_for(country="CZ") for c in d.channels}
        assert not any(directory in endpoint for endpoint in endpoints)

    def test_channel_for_by_crs(self):
        files = "https://openzu.cuzk.gov.cz/opendata/DMR4G-TIFF"
        key = "cz.cuzk.dmr4g"
        tm33 = channel_for(key, TransportKind.DIRECT_FILES, "EPSG:3045")
        assert tm33.endpoint == f"{files}/epsg-3045/{{sheet}}.zip"
        sm5 = channel_for(key, TransportKind.DIRECT_FILES, "EPSG:5514")
        assert sm5.endpoint == f"{files}/epsg-5514/{{sheet}}.zip"
        assert channel_for(key, TransportKind.ARCGIS_IMAGE).endpoint.endswith(
            "/dmr4g/ImageServer"
        )
        # two file channels: the CRS chooses; none in a CRS: error
        with pytest.raises(ValidationError, match="has several"):
            channel_for(key, TransportKind.DIRECT_FILES)
        with pytest.raises(ValidationError, match="has no"):
            channel_for(key, TransportKind.DIRECT_FILES, "EPSG:2180")
        with pytest.raises(ValidationError, match="has no"):
            channel_for("cz.cuzk.dmr5g", TransportKind.DIRECT_FILES, "EPSG:5514")

    def test_channel_signal_by_crs(self):
        key = "cz.cuzk.dmpok"
        assert channel_signal(key, TransportKind.DIRECT_FILES, "EPSG:3045") == "http"
        assert channel_signal(key, TransportKind.DIRECT_FILES, "EPSG:5514") == "http"
        assert channel_signal(key, TransportKind.ARCGIS_IMAGE, "EPSG:5514") == "none"
        # channels of one transport with the same signal need no CRS
        assert channel_signal(key, TransportKind.DIRECT_FILES) == "http"
        with pytest.raises(ValidationError, match="has no 'arcgis_image' channel"):
            channel_signal(key, TransportKind.ARCGIS_IMAGE, "EPSG:3045")


class TestDescriptorProviderConsistency:
    """Spec 6.12: the descriptor must agree with the provider's actual state."""

    @pytest.mark.parametrize("variant", PROVIDER_VARIANTS, ids=_variant_id)
    def test_variant_matches_provider(self, variant, tmp_path):
        """Segment, extension and channels of a variant agree with the provider
        built from that variant (CLI/API choice -> files of the descriptor)."""
        from kartograf import FileStorage
        from kartograf.download.storage import storage_for_provider

        d = get_source(variant.source)
        provider = _provider_for(variant)
        assert provider.descriptor_key == variant.source
        assert provider.default_extension == d.default_extension

        segment = d.resolve_subdir(vertical_crs=variant.vertical_crs)
        storage = storage_for_provider(
            tmp_path,
            provider,
            resolution=variant.label,
            vertical_crs=variant.vertical_crs,
        )
        assert storage._subdir == segment
        # the store opened for the same choice without a provider: same segment
        assert (
            FileStorage(
                tmp_path,
                resolution=variant.label,
                vertical_crs=variant.vertical_crs,
                product=variant.product,
                format=variant.format,
            )._subdir
            == segment
        )
        assert segment.endswith(f"_{variant.vertical_crs.lower()}")
        if variant.label is not None:
            assert f"_{variant.label}_" in segment

        if variant.product != "laz":
            has_wcs = any(ch.transport == TransportKind.WCS for ch in d.channels)
            assert provider.has_wcs() is has_wcs
            assert provider.is_wcs_available() is has_wcs

    @pytest.mark.parametrize("key", (*PL_SHEET_KEYS, "pl.gugik.laz"))
    def test_channel_vertical_crs_matches_providers(self, key):
        """Each channel declares exactly the height systems for which the
        provider of a variant has a working source (WCS: is_wcs_available)."""
        d = get_source(key)
        assert d.variants
        for ch in d.channels:
            working = [
                v
                for v in d.variants
                if ch.transport != TransportKind.WCS
                or _provider_for(v).is_wcs_available()
            ]
            codes = {
                resolve_vertical_crs(v.vertical_crs, ch.vertical_crs_options)
                for v in working
            }
            assert set(ch.vertical_crs_options) == codes, (key, ch.transport)

    def test_orto(self, tmp_path):
        from kartograf import FileStorage, GugikOrtoProvider

        d = get_source("pl.gugik.orto")
        provider = GugikOrtoProvider(color="RGB")
        assert d.default_extension == provider.default_extension
        assert (
            d.resolve_subdir()
            == FileStorage(
                tmp_path, resolution=None, vertical_crs=None, product="orto"
            )._subdir
        )
        assert d.channels[0].vertical_crs_options == ()

    def test_landcover_and_soil(self):
        from kartograf import Bdot10kProvider, CorineProvider, SoilGridsProvider

        cases = [
            ("pl.gugik.bdot10k", Bdot10kProvider(), "GPKG"),
            ("eu.clms.corine", CorineProvider(use_proxy=False), "GTiff"),
            ("global.isric.soilgrids", SoilGridsProvider(), "GTiff"),
        ]
        for key, provider, fmt in cases:
            d = get_source(key)
            assert d.default_extension == provider.get_file_extension(fmt)
            assert d.provider_name != ""
            assert d.license.attribution != ""

    def test_landcover_storage_prefixes(self):
        """Spec 3.4: land cover segments = prefix + content tokens, no placeholders."""
        assert {
            key: get_source(key).storage_subdir
            for key in ("pl.gugik.bdot10k", "eu.clms.corine", "global.isric.soilgrids")
        } == {
            "pl.gugik.bdot10k": "landcover/pl_bdot10k",
            "eu.clms.corine": "landcover/eu_corine",
            "global.isric.soilgrids": "soil/global_soilgrids",
        }

    def test_global_sources_have_published_crs(self):
        """Global land-cover and soil channels preserve their service CRSs."""
        # CORINE: EPSG:3035 is the CLMS GeoTIFF channel; the WMS preview channel
        # is EPSG:3857 (1990 DLR: EPSG:4326, set by LandCoverManager per file)
        assert get_source("eu.clms.corine").channels[0].horizontal_crs == "EPSG:3035"
        assert get_source("eu.clms.corine").channels[1].horizontal_crs == "EPSG:3857"
        assert (
            get_source("global.isric.soilgrids").channels[0].horizontal_crs
            == "EPSG:4326"
        )

    def test_descriptor_keys_bound(self):
        from kartograf import (
            Bdot10kProvider,
            CorineProvider,
            GugikLazProvider,
            GugikNmptProvider,
            GugikOrtoProvider,
            GugikProvider,
            SoilGridsProvider,
        )

        expected = {
            # keys of existing sidecars stay (NMPT 1 m = `pl.gugik.nmpt`)
            GugikProvider(resolution="1m", vertical_crs="EVRF2007"): "pl.gugik.nmt_1m",
            GugikProvider(resolution="5m", vertical_crs="EVRF2007"): "pl.gugik.nmt_5m",
            GugikNmptProvider(
                resolution="1m", vertical_crs="EVRF2007"
            ): "pl.gugik.nmpt",
            GugikProvider(resolution="0.5m", vertical_crs="KRON86"): (
                "pl.gugik.nmt_0_5m"
            ),
            GugikNmptProvider(resolution="0.5m", vertical_crs="EVRF2007"): (
                "pl.gugik.nmpt_0_5m"
            ),
            GugikProvider(resolution="25m", vertical_crs="KRON86", format="TBD"): (
                "pl.gugik.nmt_tbd_25m"
            ),
            GugikOrtoProvider(color="RGB"): "pl.gugik.orto",
            GugikLazProvider(vertical_crs="EVRF2007"): "pl.gugik.laz",
            Bdot10kProvider(): "pl.gugik.bdot10k",
            CorineProvider(use_proxy=False): "eu.clms.corine",
            SoilGridsProvider(): "global.isric.soilgrids",
        }
        for provider, key in expected.items():
            assert provider.descriptor_key == key
            get_source(key)  # the key exists in the registry


class TestResolveSubdir:
    """ADR-026: storage_subdir is a template; resolve_subdir fills it in."""

    def _descriptor(self, subdir):
        from kartograf.sources.descriptor import (
            AccessChannel,
            LicenseInfo,
            SourceDescriptor,
            TransportKind,
        )

        return SourceDescriptor(
            key="test.key",
            country="PL",
            product="nmt",
            name="Test",
            provider_name="Test",
            channels=(
                AccessChannel(transport=TransportKind.WCS, horizontal_crs="EPSG:2180"),
            ),
            storage_subdir=subdir,
            default_extension=".asc",
            license=LicenseInfo(id="X", attribution="X"),
        )

    def test_full_fill(self):
        d = self._descriptor("nmt/pl_{system}_1m_{vcrs}")
        assert (
            d.resolve_subdir(system="1992", vertical_crs="EVRF2007")
            == "nmt/pl_1992_1m_evrf2007"
        )

    def test_partial_fill_leaves_system(self):
        d = self._descriptor("nmt/pl_{system}_1m_{vcrs}")
        assert d.resolve_subdir(vertical_crs="KRON86") == "nmt/pl_{system}_1m_kron86"

    def test_vcrs_lowercased(self):
        d = self._descriptor("nmt/cz_dmr5g_{vcrs}")
        assert d.resolve_subdir(vertical_crs="Bpv") == "nmt/cz_dmr5g_bpv"

    def test_unknown_dimension_is_noop(self):
        """Ortho has no {vcrs} - passing vertical_crs breaks nothing."""
        d = self._descriptor("orto/pl_{system}")
        assert (
            d.resolve_subdir(system="1992", vertical_crs="EVRF2007") == "orto/pl_1992"
        )

    def test_no_args_returns_template(self):
        d = self._descriptor("laz/pl_{system}_{vcrs}")
        assert d.resolve_subdir() == "laz/pl_{system}_{vcrs}"

    @pytest.mark.parametrize(
        "kwargs", [{"vertical_crs": ""}, {"vertical_crs": "  "}, {"system": ""}]
    )
    def test_empty_dimension_raises(self, kwargs):
        """Finding 7: an empty string is a caller error, not a missing dimension - so
        far it gave a silent segment `nmt/pl_{system}_1m_` (FileStorage closes the
        same trap with a falsy check)."""
        from kartograf.exceptions import ValidationError

        d = self._descriptor("nmt/pl_{system}_1m_{vcrs}")
        with pytest.raises(ValidationError, match="Empty storage segment dimension"):
            d.resolve_subdir(**kwargs)


# A segment token (ADR-044 D7): lowercase letters and digits, "-" between the
# words of one token (ascii-nmt, 0-5cm, ptwp-swrs), "." in a number (0.5m).
_SEGMENT_TOKEN = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
# The Polish letters written without diacritics: the GeoPackage names of the
# layers of a geodatabase (ADR-059 decision 6).
_PL_ASCII = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")


class TestCollectionChannels:
    """ADR-042 D1: collection channels carry typed engine parameters."""

    def test_collection_channels_are_typed(self):
        channels = _collection_channels()
        assert channels
        for d, ch in channels:
            if ch.transport == TransportKind.DIRECT_FILES:
                assert isinstance(
                    ch.params,
                    UnitPackageParams
                    | AtomFilesParams
                    | ArchiveLayersParams
                    | ReleaseFilesParams,
                ), d.key
                if isinstance(ch.params, AtomFilesParams):
                    assert ch.params.service_feed == ch.endpoint, d.key
                    assert ch.endpoint.startswith("https://"), d.key
                    assert ch.update_signal == "metadata", d.key
            else:
                assert isinstance(ch.params, FeatureBBoxParams), d.key
                expected = {
                    TransportKind.WFS: "wfs",
                    TransportKind.ARCGIS_QUERY: "arcgis",
                    TransportKind.OGC_API_FEATURES: "ogcapi",
                }
                assert ch.params.protocol == expected[ch.transport], d.key
                assert ch.endpoint.startswith("https://"), d.key

    def test_sidecar_channel_describes_collection_channel(self):
        """The sidecar reads the CRSs of a file from the first channel of the
        capability that names its channel (ADR-043: channels of one kind - one
        WFS service per network - share a capability), so that channel must
        declare the same CRSs."""
        for d, ch in _collection_channels():
            named = _select_channel_by_capability(d, _capability(d, ch))
            assert _sidecar_crs(named) == _sidecar_crs(ch), (d.key, ch.endpoint)

    def test_url_templates_use_known_tokens(self):
        for d, ch in _collection_channels():
            if not isinstance(ch.params, UnitPackageParams):
                continue
            keys = {tuple(k for k, _ in v.choice) for v in ch.params.variants}
            assert len(keys) == 1, d.key  # one set of choice keys per channel
            choices = [v.choice for v in ch.params.variants]
            assert len(set(choices)) == len(choices), d.key
            for v in ch.params.variants:
                if v.url_template is not None:
                    tokens = set(re.findall(r"{([^}]*)}", v.url_template))
                    assert tokens <= set(PACKAGE_URL_TOKENS), (d.key, v.url_template)
                    assert v.url_template.startswith("https://"), d.key
                for token in (*v.segment_tokens, *([v.edition] if v.edition else [])):
                    assert _SEGMENT_TOKEN.fullmatch(token), (d.key, token)

    def test_unit_package_variants_addressable(self):
        """Every variant of a unit package channel gets a URL for each unit
        (ADR-043): a template filled only by tokens of its unit (a theme in
        every template of a product of several themes), else the URL of an
        index record."""
        unit_tokens = {
            "powiat": {"teryt", "woj"},
            "woj": {"teryt", "woj"},
            "country": set(),
            "sheet": {"sheet"},
            "tile": set(),
            "ku": {"ku"},
        }
        for d, ch in _collection_channels():
            params = ch.params
            if not isinstance(params, UnitPackageParams):
                continue
            allowed = unit_tokens[params.unit] | ({"theme"} if params.themes else set())
            for v in params.variants:
                if v.url_template is None:
                    assert params.index is not None, (d.key, v.choice)
                    continue
                tokens = set(re.findall(r"{([^}]*)}", v.url_template))
                assert tokens <= allowed, (d.key, params.unit, v.url_template)
                if params.themes:
                    assert "theme" in tokens, (d.key, v.url_template)

    def test_unit_sources_complete(self):
        """Sheets, tiles and cadastral areas of an area are found from the
        channel configuration alone (ADR-043): a sheet grid per variant, an
        index layer per variant of an indexed channel, the RUIAN layer."""
        for d, ch in _collection_channels():
            params = ch.params
            if not isinstance(params, UnitPackageParams):
                continue
            index = params.index
            if params.unit == "tile":
                assert index is not None and index.kind == "wfs", d.key
            if params.unit == "ku":
                assert params.ku_layer is not None, d.key
            if index is not None:
                assert params.unit in ("sheet", "tile"), d.key
                if index.kind == "wms_gfi":
                    assert index.parser == "map_links", d.key
                else:
                    assert index.url_field is not None, d.key
            for v in params.variants:
                if index is not None:
                    assert v.index_layer, (d.key, v.choice)
                grid = v.sheet_grid
                if params.unit != "sheet":
                    assert grid is None, (d.key, v.choice)
                    continue
                assert grid is not None, (d.key, v.choice)
                if grid.system == "cuzk":
                    assert grid.layer is not None and grid.crs, (d.key, v.choice)
                else:
                    assert grid.parts in range(2, 8), (d.key, v.choice)

    def test_checked_layers_only_with_one_geopackage(self):
        """``unpack_layers`` are tables of the ONE GeoPackage unpacked from
        the package (RCN); without ``unpack=".gpkg"`` the package would be
        stored unchecked."""
        for d, ch in _collection_channels():
            params = ch.params
            if isinstance(params, UnitPackageParams) and params.unpack_layers:
                assert params.unpack == ".gpkg", d.key
                layers = params.unpack_layers
                assert len(set(layers)) == len(layers), d.key

    def test_class_choice_only_on_teryt_or_country_packages(self):
        """``classes`` of a variant (``layers``, BDOO) are found by the
        channel's ``class_pattern`` in the members of a package kept as a ZIP
        (no ``unpack``); only the jobs of TERYT units and national files carry
        the chosen classes - on a sheet, tile or cadastral area channel the
        choice would be ignored."""
        for d, ch in _collection_channels():
            params = ch.params
            if not isinstance(params, UnitPackageParams):
                continue
            if any(variant.classes for variant in params.variants):
                assert params.class_pattern is not None, d.key
                assert re.compile(params.class_pattern).groupindex.keys() == {"code"}
                assert params.unpack is None, d.key
                assert params.unit in ("powiat", "woj", "country"), d.key
                for variant in params.variants:  # segment tokens of a choice
                    assert all(
                        _SEGMENT_TOKEN.fullmatch(c.lower()) for c in variant.classes
                    )

    def test_index_signal_only_with_index(self):
        """Signal ``index`` compares the label of the unit's index record
        (ADR-043): a collection channel has it exactly when it has an index."""
        for d, ch in _collection_channels():
            indexed = isinstance(ch.params, UnitPackageParams) and (
                ch.params.index is not None
            )
            assert (ch.update_signal == "index") == indexed, (d.key, ch.endpoint)

    def test_feature_layers_unique(self):
        """Every source layer once, under its own GeoPackage name; a code is
        unique unless it is a choice of ``selection_key`` - one choice may name
        several layers (ADR-043: CZ survey control network = its layers)."""
        for d, ch in _collection_channels():
            if not isinstance(ch.params, FeatureBBoxParams):
                continue
            layers = ch.params.layers
            assert layers, d.key
            assert ch.params.page_size > 0, d.key
            level = ch.params.selection == "level"
            for attribute in (
                ("name", "source") if level else ("code", "name", "source")
            ):
                values = [getattr(layer, attribute) for layer in layers]
                assert len(set(values)) == len(values), (d.key, attribute)
            if level:
                for layer in layers:
                    assert _SEGMENT_TOKEN.fullmatch(layer.code), (d.key, layer.code)

    def test_archive_layers_read_one_national_archive(self):
        """An area read from a national archive (ADR-059): the descriptor has
        exactly one national file of one variant, published in the CRS the
        layers are written in, and the same freshness signal; every layer once,
        under the source name in lowercase ASCII, and a code that makes a
        segment token."""
        archives = [
            (d, ch)
            for d, ch in _collection_channels()
            if isinstance(ch.params, ArchiveLayersParams)
        ]
        assert [d.key for d, _ in archives] == ["pl.pgw.pgw"]
        for d, ch in archives:
            assert isinstance(ch.params, ArchiveLayersParams)
            (national,) = (
                c
                for c in d.channels
                if isinstance(c.params, UnitPackageParams)
                and c.params.unit == "country"
            )
            assert isinstance(national.params, UnitPackageParams)
            assert len(national.params.variants) == 1, d.key
            assert national.horizontal_crs == ch.horizontal_crs == ch.params.native_crs
            assert national.update_signal == ch.update_signal, d.key
            layers = ch.params.layers
            for attribute in ("name", "source"):
                values = [getattr(layer, attribute) for layer in layers]
                assert len(set(values)) == len(values), (d.key, attribute)
            for layer in layers:
                assert layer.name == layer.source.translate(_PL_ASCII).lower()
                token = layer.code.lower().replace("_", "-")
                assert _SEGMENT_TOKEN.fullmatch(token), (d.key, layer.code)

    def test_new_sources_registered(self):
        pl = {d.key: d for d in sources_for(country="PL")}
        expected = {
            "pl.gugik.prg": ("admin", "boundaries/pl_prg"),
            "pl.gugik.egib": ("map", "cadastre/pl_egib"),
            "pl.gugik.buildings": ("buildings", "models3d/pl_buildings"),
        }
        for key, (product, subdir) in expected.items():
            d = pl[key]
            assert (d.product, d.storage_subdir) == (product, subdir)
            assert d.license == pl["pl.gugik.bdot10k"].license
            assert all(ch.horizontal_crs == "EPSG:2180" for ch in d.channels)

    def test_pgw_archive_is_the_recorded_publication(self):
        """The national channel of PGW (ADR-059): the recorded URL, the version
        label = the edition date of the published file name, and one required
        member that only an archive of that edition holds (its geodatabase
        marker)."""
        d = get_source("pl.pgw.pgw")
        (national,) = (
            ch
            for ch in d.channels
            if isinstance(ch.params, UnitPackageParams) and ch.params.unit == "country"
        )
        assert isinstance(national.params, UnitPackageParams)
        (variant,) = national.params.variants
        assert variant.url_template == _PGW_RECORDED["url"]
        disposition = _PGW_RECORDED["head"]["headers"]["Content-Disposition"]
        stamp = re.search(r"_ver_(\d{4})(\d{2})(\d{2})\.gdb\.zip$", disposition)
        assert stamp is not None
        assert variant.edition == "-".join(stamp.groups())
        (marker,) = variant.members
        matched = [
            name
            for name in _PGW_RECORDED["members"]
            if name.lower().endswith(marker.lower())
        ]
        assert matched == ["Geobaza_2aPGW_ver_20230915.gdb/gdb"]
        assert d.license.url == _PGW_RECORDED["page"]

    def test_camels_releases_are_the_checked_ones(self):
        """CAMELS-PL (ADR-062): the releases checked on 2026-11-23 from the central
        directories of their ZIPs (2.2.0 on 2026-12-25) - 1.0.0 refused, 2.0.0, 2.1.0
        and 2.2.0 with the same two members below their roots, the newest the
        default - and the recorded record of 2.2.0, which names its ZIP, its
        size and the concept DOI."""
        d = get_source("pl.camels.camels")
        (channel,) = d.channels
        params = channel.params
        assert isinstance(params, ReleaseFilesParams)
        assert (d.provider_name, d.product, d.storage_subdir) == (
            "CAMELS-PL",
            "camels",
            "hydro/pl_camels",
        )
        assert (channel.transport, channel.update_signal, channel.horizontal_crs) == (
            TransportKind.DIRECT_FILES,
            "metadata",
            "EPSG:2180",
        )
        assert (d.license.id, d.license.url) == (
            "CC-BY-4.0",
            "https://creativecommons.org/licenses/by/4.0/",
        )
        records = "https://zenodo.org/api/records"
        assert [
            (r.version, r.record, r.doi, r.published, r.url, r.size)
            for r in params.releases
        ] == [
            (
                "1.0.0",
                "20133183",
                "10.5281/zenodo.20133183",
                "2026-05-29",
                f"{records}/20133183/files/CAMELS-PL.zip/content",
                780_566_205,
            ),
            (
                "2.0.0",
                "23102156",
                "10.5281/zenodo.23102156",
                "2026-10-07",
                f"{records}/23102156/files/CAMELS_PL_2.0.zip/content",
                1_654_474_228,
            ),
            (
                "2.1.0",
                "23275336",
                "10.5281/zenodo.23275336",
                "2026-10-11",
                f"{records}/23275336/files/CAMELS_PL_2.1.zip/content",
                1_670_805_350,
            ),
            (
                "2.2.0",
                "24725254",
                "10.5281/zenodo.24725254",
                "2026-12-01",
                f"{records}/24725254/files/CAMELS_PL_2.2.0.zip/content",
                1_550_532_098,
            ),
        ]
        refused, *supported = params.releases
        assert (refused.refusal is not None, refused.members) == (True, ())
        for release, root in zip(
            supported,
            ("CAMELS_PL_2.0", "CAMELS_PL_2.1", "CAMELS_PL_2.2.0"),
            strict=True,
        ):
            assert release.refusal is None
            assert release.members == (
                ReleaseMember(
                    "catchments",
                    f"{root}/CAMELS_PL_catchment_boundaries/catchments/"
                    "CAMELS_PL_catchments.gpkg",
                    95_703_040,
                    "2ff1251b",
                    "dadc37e02febc0f188683c0df18b2380767a4396e7948213b73617ff4746d6b9",
                ),
                ReleaseMember(
                    "gauging-stations",
                    f"{root}/CAMELS_PL_catchment_boundaries/gauging_stations/"
                    "CAMELS_PL_gauging_stations.gpkg",
                    196_608,
                    "6addfeba",
                    "a0616fc6eef89b1a3e84de3688e35a87c54ffb2517dc1a54ddcc3af4579d8c14",
                ),
            )
            for file in params.files:
                matched = [
                    m.path for m in release.members if re.search(file.pattern, m.path)
                ]
                assert matched == [release.member(file.theme).path]
        assert (params.concept, params.concept_doi, params.lines) == (
            f"{records}/20133182",
            "10.5281/zenodo.20133182",
            ("S", "P", "L", "RD"),
        )
        assert choose_release(params, None, product="camels").version == "2.2.0"
        with pytest.raises(ValidationError) as raised:
            choose_release(params, "1.0.0", product="camels")
        assert (raised.value.option, raised.value.allowed) == (
            "release",
            ("2.0.0", "2.1.0", "2.2.0"),
        )
        newest = params.releases[-1]
        record = _CAMELS_RECORD
        (archive,) = [f for f in record["files"] if f["key"].endswith(".zip")]
        assert (str(record["id"]), record["doi"], record["conceptdoi"]) == (
            newest.record,
            newest.doi,
            params.concept_doi,
        )
        metadata = record["metadata"]
        assert (metadata["version"], metadata["publication_date"]) == (
            newest.version,
            newest.published,
        )
        assert metadata["license"]["id"] == d.license.id.lower()
        assert (archive["links"]["self"], archive["size"]) == (newest.url, newest.size)
        concept = _CAMELS_ANSWERS["concept"]
        assert concept["url"] == params.concept
        assert concept["headers"]["location"] == f"/api/records/{newest.record}"
        content_range = _CAMELS_ANSWERS["range"]["headers"]["content-range"]
        assert _CAMELS_ANSWERS["range"]["url"] == newest.url
        assert content_range.endswith(f"/{newest.size}")

    def test_camels_cz_release_is_the_recorded_one(self):
        """CAMELS-CZ (ADR-076): the release of the recorded record, whose shapefile is
        one member with four companions; record 1.1, a ``.tgz``, is refused."""
        d = get_source("cz.camelschmu.camels")
        (channel,) = d.channels
        params = channel.params
        assert isinstance(params, ReleaseFilesParams)
        assert (d.provider, d.license.id, channel.horizontal_crs) == (
            "CAMELSCHMU",
            "CC-BY-NC-4.0",
            "EPSG:4326",
        )
        refused, release = params.releases
        assert (refused.version, refused.refusal is None) == ("17593968", False)
        record = _CAMELS_CZ_RECORD
        (archive,) = [f for f in record["files"] if f["key"] == "CAMELS-CZ.zip"]
        assert (
            str(record["id"]),
            record["doi"],
            record["conceptdoi"],
            record["metadata"]["publication_date"],
            archive["links"]["self"],
            archive["size"],
        ) == (
            release.version,
            release.doi,
            params.concept_doi,
            release.published,
            release.url,
            release.size,
        )
        (main,) = release.members
        root = "CAMELS-CZ/shapefiles/camelscz/camelscz_basin_shapes"
        assert re.search(params.files[0].pattern, main.path)
        assert [m.path for m in (main, *main.companions)] == [
            f"{root}{extension}"
            for extension in (".shp", ".shx", ".dbf", ".prj", ".cpg")
        ]
        assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in main.digests)

    def test_bdot10k_archive_is_channel_of_bdot10k(self):
        d = get_source("pl.gugik.bdot10k")
        files = [ch for ch in d.channels if ch.transport == TransportKind.DIRECT_FILES]
        assert len(files) == 2
        current, archive = files
        assert current.params is None  # current packages: Bdot10kProvider
        assert isinstance(archive.params, UnitPackageParams)
        assert archive.params.unit == "powiat"
        # land cover sources: product = their --product (and sidecar product)
        assert {
            d.key: d.product
            for d in sources_for()
            if d.storage_subdir.startswith("landcover/")
        } == {
            "pl.gugik.bdot10k": "bdot10k",
            "pl.gugik.bdoo": "bdoo",
            "eu.clms.corine": "corine",
            "cz.cuzk.zabaged": "zabaged",
            "cz.cuzk.data50": "data50",
            "cz.cuzk.data250": "data250",
        }
        published = {dict(v.choice)["year"] for v in archive.params.variants}
        assert published == {str(year) for year in range(2014, 2026)}
        for v in archive.params.variants:
            choice = dict(v.choice)
            assert v.edition == choice["year"]
            assert v.members == ({"GML": ".xml", "SHP": ".shp"}[choice["format"]],)

    def test_buildings_variants_declare_vertical_crs(self):
        """Every release declares the vertical CRS measured in its GML (srsName)."""
        (channel,) = get_source("pl.gugik.buildings").channels
        assert isinstance(channel.params, UnitPackageParams)
        measured = {
            (dict(v.choice)["lod"], dict(v.choice)["year"]): v.vertical_crs
            for v in channel.params.variants
        }
        assert measured == {
            ("1", "2019"): "EPSG:9650",
            ("1", "2021"): "EPSG:9651",
            ("1", "2022"): "EPSG:9651",
            ("1", "2024"): "EPSG:9651",
            ("2", "2017"): "EPSG:9650",
        }
        assert set(measured.values()) <= set(channel.vertical_crs_options)


# ADR-044 D7 (ARCHITECTURE 3.3, rule 10): a source key is
# <country>.<provider>.<name>, the name in words joined by "_".
_KEY = re.compile(
    r"(?P<country>[a-z]+)\.(?P<provider>[a-z]+)\.(?P<name>[a-z0-9]+(?:_[a-z0-9]+)*)"
)
# Values of the placeholders of a segment template (resolve_subdir).
_FILLED = {"{system}": ("1992", "2000"), "{vcrs}": ("kron86", "evrf2007", "bpv")}
# Land cover and soil choices whose values are the content tokens (rule 8).
_CHOICE_TOKENS: dict[str, list[tuple[str, ...]]] = {
    "eu.clms.corine": [
        tokens
        for year in CorineProvider.AVAILABLE_YEARS
        for tokens in ((str(year),), (str(year), "preview"))
    ],
    "global.isric.soilgrids": [tuple(layer) for layer in SoilGridsProvider.layers()],
}


def _content_tokens(d: SourceDescriptor) -> list[tuple[str, ...]]:
    """Content tokens of every variant ``d`` declares (none: the prefix):
    unit package variants (with the classes of a release), the EPSG of each
    CRS of an ATOM file, feature choices and levels, each choice of the layer
    groups of an archive area, the WCS cutout variant and pixel, the land cover
    and soil choices."""
    found: list[tuple[str, ...]] = [(), *_CHOICE_TOKENS.get(d.key, ())]
    cutouts = wcs_cutout_channels(d.key)
    for channel in d.channels:
        params = channel.params
        if isinstance(params, UnitPackageParams):
            for v in params.variants:
                found.append(v.segment_tokens)
                if v.classes:
                    found.append((*v.segment_tokens, "-".join(v.classes)))
        elif isinstance(params, AtomFilesParams):
            found.extend(
                atom_segment_tokens(params, crs) for crs in params.crs or (None,)
            )
        elif isinstance(params, FeatureBBoxParams):
            chosen = tuple(value for _, value in params.choice)
            if params.selection == "level":
                found.extend((*chosen, layer.code) for layer in params.layers)
            else:
                found.append(chosen)
        elif isinstance(params, ArchiveLayersParams):
            codes = sorted(
                {layer.code.lower().replace("_", "-") for layer in params.layers}
            )
            found.extend(
                ("-".join(chosen),)
                for size in range(1, len(codes) + 1)
                for chosen in itertools.combinations(codes, size)
            )
        elif isinstance(params, WcsCutoutParams):
            coverage = params.variant if len(cutouts) > 1 else None
            found.extend(
                (label,) if coverage is None else (coverage, label)
                for label in cutout_resolution_labels(d.key, coverage)
            )
    return found


def _segments(d: SourceDescriptor) -> set[str]:
    """Every ``<directory>/<segment>`` of ``d``: its template with each system
    and height system, completed by each content of ``_content_tokens``."""
    subdirs = [d.storage_subdir]
    for placeholder, values in _FILLED.items():
        if placeholder in d.storage_subdir:
            subdirs = [s.replace(placeholder, v) for s in subdirs for v in values]
    return {
        "_".join([subdir, *(str(t).lower() for t in tokens)])
        for subdir in subdirs
        for tokens in _content_tokens(d)
    }


def _key_tokens(d: SourceDescriptor) -> frozenset[str]:
    """Words a key may name: the directory and the segment tokens after the
    country (no placeholders), ``-`` and ``.`` written as ``_``."""
    directory, segment = d.storage_subdir.split("/")
    return frozenset(
        re.sub(r"[.-]", "_", token)
        for token in (directory, *segment.split("_")[1:])
        if not token.startswith("{")
    )


def _composed(name: str, tokens: frozenset[str]) -> bool:
    """``name`` = distinct whole ``tokens`` joined by ``_``, in any order."""
    return any(
        name == token
        or (
            name.startswith(f"{token}_")
            and _composed(name[len(token) + 1 :], tokens - {token})
        )
        for token in tokens
    )


class TestNamingConvention:
    """ADR-044 D7: one convention of source keys and ``data/`` names, kept by
    every descriptor (ARCHITECTURE 3.3, rule 10)."""

    def test_keys_name_country_provider_and_storage_path(self):
        """``<country>.<provider>.<name>``: the country of the descriptor, a word
        of its provider or two joined (words split on whitespace, ``-`` and brackets:
        ``camels`` of ``CAMELS-PL``, ``camelschmu`` of ``CAMELS-CZ (CHMU)``), and a name
        made of whole words of its ``data/`` path - the directory or the dataset token,
        fixed tokens of the descriptor (``nmt_tbd_25m``, ``zabaged_contours_shp``) -
        never another name of the same data (``orto_true`` for ``true-orto/``,
        ``hy_net`` for
        ``cz_hynet``)."""
        for d in all_sources():
            match = _KEY.fullmatch(d.key)
            assert match is not None, d.key
            assert match["country"] == d.country.lower(), d.key
            words = re.findall(r"[^\s()-]+", d.provider_name.lower())
            pairs = ["".join(pair) for pair in itertools.combinations(words, 2)]
            assert match["provider"] in (*words, *pairs), d.key
            assert _composed(match["name"], _key_tokens(d)), (d.key, d.storage_subdir)

    def test_directory_is_product_or_group(self):
        """``elevation`` and ``imagery`` store a product in the directory of
        its ``--product`` (``true-orto/``), the other groups in the directory
        of the group (``geodesy/``)."""
        groups = set(SOURCE_GROUPS) - {"elevation", "imagery"}
        for d in all_sources():
            directory = d.storage_subdir.split("/")[0]
            if d.product in (*ELEVATION_PRODUCTS, *IMAGERY_PRODUCTS):
                assert directory == d.product, d.key
            else:
                assert directory in groups, d.key

    def test_every_segment_follows_convention(self):
        """Each segment a descriptor can produce: the country first, then
        tokens of lowercase letters and digits (``-`` between words of one
        token, ``.`` in a number) separated by ``_``; a PL product of
        ``elevation``/``imagery`` names its PL system next (``1992``/``2000``,
        rule 1)."""
        directories = (*ELEVATION_PRODUCTS, *IMAGERY_PRODUCTS)
        for d in all_sources():
            for path in sorted(_segments(d)):
                directory, segment = path.split("/")
                tokens = segment.split("_")
                assert tokens[0] == d.country.lower(), path
                assert all(_SEGMENT_TOKEN.fullmatch(t) for t in tokens[1:]), path
                if d.country == "PL" and directory in directories:
                    assert tokens[1] in ("1992", "2000"), path

    def test_hsg_segments_follow_convention(self):
        """HSG (no descriptor): ``hsg/global_soilgrids_<depth>_<stat>``."""
        for depth, stat in itertools.product(
            SoilGridsProvider.DEPTHS, SoilGridsProvider.STATS
        ):
            directory, segment = hsg_segment(depth, stat).split("/")
            assert directory == "hsg"
            assert segment.startswith("global_soilgrids_")
            assert all(_SEGMENT_TOKEN.fullmatch(t) for t in segment.split("_"))
