"""
Registry of data sources and countries.

Descriptors are the source of truth for storage_subdir (segment templates,
ADR-026), default_extension, licenses, vertical options and capabilities
(consumed by: sidecar + consistency tests). Capabilities select the channel
in the sidecar; managers do not enforce them.
"""

import re
from decimal import Decimal
from typing import Literal

from kartograf.core.bbox import BBox
from kartograf.core.parser_2000 import ZONE_EPSG
from kartograf.core.sheet_parser import SheetParser
from kartograf.exceptions import ValidationError
from kartograf.messages import message
from kartograf.sources.descriptor import (
    FILE_SUFFIX,
    AccessChannel,
    ArchiveLayersParams,
    AtomFilesParams,
    CountryProfile,
    DatasetRelease,
    FeatureBBoxParams,
    FeatureLayer,
    IndexSource,
    LicenseInfo,
    PackageVariant,
    ReleaseFile,
    ReleaseFilesParams,
    ReleaseMember,
    SheetGrid,
    SheetIndexParams,
    SignalKind,
    SourceDescriptor,
    TransportKind,
    UnitPackageParams,
    WcsCutoutParams,
)
from kartograf.sources.variants import (
    IndexRef,
    ProductVariant,
    file_format,
    parse_resolution,
)

# The vertical CRS names of the CLI with their keys (DAT-5.2): EPSG codes, or a name.
_VERTICAL_CRS_CODES = {
    "KRON86": "EPSG:9650",  # PL-KRON86-NH (unchanged)
    "EVRF2007": "EPSG:5621",  # pan-European EVRF2007 (decision 2026-08-11)
    "EVRF2007-PL": "EPSG:9651",  # Polish realization PL-EVRF2007-NH
    "Bpv": "EPSG:8357",  # Baltic 1957 (CZ)
    # The vertical references EMODnet names (ADR-067), each by its key of DAT-5.2: EPSG
    # has LAT only as a depth, and MSL without the years that define it. EMODnet's grids
    # are elevations (positive up) relative to LAT or MSL, its coastlines the lines of
    # a level.
    "LAT": "LAT",
    "MSL": "MSL",
    "HAT": "EPSG:5872",
}

# Family -> national realizations; consumed when building the sidecar: if the family
# code is absent from the channel's vertical_crs_options but its realization is
# present, the sidecar records the realization code (fact, not wish).
_VERTICAL_FAMILY: dict[str, tuple[str, ...]] = {"EPSG:5621": ("EPSG:9651",)}

# Horizontal CRS of PL sources. Channels declare EPSG:2180 (the CRS of bbox/WCS
# queries and PL-1992 sheets); a PL-2000 sheet or tile file is in the CRS of ITS OWN
# zone (5..8 -> EPSG:2176..2179) - the sidecar takes it from horizontal_crs_for_*
# below, not from the channel (N8).
PL_1992_CRS = "EPSG:2180"

# The licences of GUGiK, ISRIC and CUZK name the line of Nogat DEV §20 their data
# carry (G, SG, Z; ADR-064): the sidecar of a file carries it filled, and its
# products are those of `_data/line_products.json`.
_GUGIK_LICENSE = LicenseInfo(
    id="PL-PGiK-40a",
    attribution=message("legal.gugik_attribution"),
    url="https://www.geoportal.gov.pl",
    line="G",
)

_CLMS_LICENSE = LicenseInfo(
    id="COPERNICUS-CLMS",
    attribution=(
        "(c) European Union, Copernicus Land Monitoring Service, "
        "European Environment Agency (EEA)"
    ),
    url="https://land.copernicus.eu/en/products/corine-land-cover",
)

_SOILGRIDS_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution="SoilGrids - ISRIC World Soil Information, CC BY 4.0",
    url="https://www.isric.org/explore/soilgrids",
    line="SG",
)

_CUZK_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution="Podklad: Cesky urad zememericky a katastralni (CUZK), CC BY 4.0",
    url="https://geoportal.cuzk.gov.cz",
    line="Z",
)

# The IIaPGW publication names no licence (its page, 2026-11-06): the id names the
# conditions of that publication, the attribution quotes its reservation (ADR-059).
_PGW_LICENSE = LicenseInfo(
    id="PL-APGW",
    attribution=message("legal.pgw_attribution"),
    url="https://apgw.gov.pl/pl/III-cykl-materialy-do-pobrania",
)

# CAMELS-PL: the record licence of releases 2.0.0 to 2.2.0 (ECO-086). The sidecar of
# a file carries the provider lines of its release instead (DEV-20.12, ADR-062).
_CAMELS_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.camels_attribution"),
    url="https://creativecommons.org/licenses/by/4.0/",
)

# ČHMÚ's CAMELS-CZ (ADR-076): the Zenodo record says CC BY 4.0, the licence file in the
# ZIP CC BY-NC 4.0; the stricter counts until its authors say otherwise.
_CAMELS_CZ_LICENSE = LicenseInfo(
    id="CC-BY-NC-4.0",
    attribution=message("legal.camels_cz_attribution"),
    url="https://creativecommons.org/licenses/by-nc/4.0/",
)

# EMODnet's data products are the EU's under CC BY 4.0 (its terms of use, read on
# 2026-12-10; ADR-067). No row of Nogat DEV §20 names them yet (``line`` None): the
# sidecar of a file carries the lines of its release (``kartograf.sources.sea``).
_EMODNET_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.emodnet_attribution"),
    url=(
        "https://emodnet.ec.europa.eu/en/"
        "terms-use-emodnet-online-services-data-and-data-products"
    ),
)

_PL_VERTICAL_BOTH = ("EPSG:9650", "EPSG:9651")

# --- Collection channels of GUGiK (ADR-042, plan C) ---------------------------
_OPENDATA = "https://opendata.geoportal.gov.pl"

# BDOT10k archive: yearly snapshots 2014-2025 (state at the start of the year)
# in GML and SHP, one ZIP per powiat (reconnaissance 2026-10-15: GPKG, 2013 and
# 2026 = 404). A GML package holds ``.xml`` files, a SHP package ``.shp``.
_BDOT10K_ARCHIVE = f"{_OPENDATA}/Archiwum/bdot10k"
_BDOT10K_ARCHIVE_YEARS = tuple(range(2014, 2026))
_BDOT10K_ARCHIVE_FORMATS = (("GML", ".xml"), ("SHP", ".shp"))


def _bdot10k_archive_variants() -> tuple[PackageVariant, ...]:
    return tuple(
        PackageVariant(
            choice=(("format", fmt), ("year", str(year))),
            url_template=(
                f"{_BDOT10K_ARCHIVE}/{year}/{fmt}/{{woj}}/{{teryt}}_{fmt}_{year}.zip"
            ),
            edition=str(year),
            segment_tokens=(fmt.lower(), str(year)),
            members=(member,),
        )
        for year in _BDOT10K_ARCHIVE_YEARS
        for fmt, member in _BDOT10K_ARCHIVE_FORMATS
    )


# 3D building models (CityGML, one ZIP per powiat): LoD1 yearly releases (2019
# with the ``_gml`` file name suffix) and the only LoD2 release, 2017. The
# vertical CRS is the one declared by ``srsName`` of the GML files (measured
# 2026-10-15 on powiat 0401: 2019 PL-KRON86-NH, 2021/2022 PL-EVRF2007-NH,
# 2024 EPSG::9651; LoD2 2017 PL-KRON86-NH).
_BUILDINGS_3D = f"{_OPENDATA}/InneDane/Budynki3D"
_BUILDINGS_3D_RELEASES = (
    ("1", "2019", f"{_BUILDINGS_3D}/LOD1/2019/{{woj}}/{{teryt}}_gml.zip", "EPSG:9650"),
    ("1", "2021", f"{_BUILDINGS_3D}/LOD1/2021/{{woj}}/{{teryt}}.zip", "EPSG:9651"),
    ("1", "2022", f"{_BUILDINGS_3D}/LOD1/2022/{{woj}}/{{teryt}}.zip", "EPSG:9651"),
    ("1", "2024", f"{_BUILDINGS_3D}/LOD1/2024/{{woj}}/{{teryt}}.zip", "EPSG:9651"),
    ("2", "2017", f"{_BUILDINGS_3D}/LOD2/{{teryt}}_gml.zip", "EPSG:9650"),
)


def _buildings_variants() -> tuple[PackageVariant, ...]:
    return tuple(
        PackageVariant(
            choice=(("lod", lod), ("year", year)),
            url_template=url,
            edition=year,
            segment_tokens=(f"lod{lod}", year),
            members=(".gml",),
            vertical_crs=vertical,
        )
        for lod, year, url, vertical in _BUILDINGS_3D_RELEASES
    )


# PRG WFS levels (--level -> type of AdministrativeBoundaries); the stable
# feature key is IIP_IDENTY (gml:id is a page position, reconnaissance 2026-10-15).
_PRG_LEVELS = (
    ("wojewodztwo", "A01_Granice_wojewodztw"),
    ("powiat", "A02_Granice_powiatow"),
    ("gmina", "A03_Granice_gmin"),
    ("jednostka-ewidencyjna", "A05_Granice_jednostek_ewidencyjnych"),
    ("obreb", "A06_Granice_obrebow_ewidencyjnych"),
)

# EPSG code of the PL vertical CRS names in the channel options (sidecar).
_PL_VERTICAL_OPTION = {"KRON86": "EPSG:9650", "EVRF2007": "EPSG:9651"}

_PZGIK = "https://mapy.geoportal.gov.pl/wss/service/PZGIK"


def _wfs_index(service: str, prefix: str) -> dict[str, IndexRef]:
    """WFS sheet index per height system: ``<service><VCRS>/WFS/Skorowidze``."""
    return {
        vertical_crs: IndexRef(
            f"{_PZGIK}/{service}{vertical_crs}/WFS/Skorowidze", prefix
        )
        for vertical_crs in ("EVRF2007", "KRON86")
    }


# Sheet indexes of the PL elevation products (inventory 2026-10-15): one service
# per height system.
_PL_INDEX = {
    "nmt": _wfs_index("NumerycznyModelTerenu", "SkorowidzNMT"),
    "nmpt": _wfs_index("NumerycznyModelPokryciaTerenu", "SkorowidzNMPT"),
    "laz": _wfs_index("DanePomiaroweLidar", "SkorowidzDanychPomiarowychLIDAR"),
}

_PRODUCT_NAMES = {
    "nmt": message("sources.product_name_nmt"),
    "nmpt": message("sources.product_name_nmpt"),
}

_NMT_WCS = AccessChannel(
    transport=TransportKind.WCS,
    update_signal="none",
    horizontal_crs="EPSG:2180",
    vertical_crs_options=_PL_VERTICAL_BOTH,
    capabilities=frozenset({"bbox_raster"}),
    notes=message("sources.nmt_wcs_notes"),
)
_NMPT_WCS = AccessChannel(
    transport=TransportKind.WCS,
    update_signal="none",
    horizontal_crs="EPSG:2180",
    vertical_crs_options=_PL_VERTICAL_BOTH,
    capabilities=frozenset({"bbox_raster"}),
    notes=message("sources.nmpt_wcs_notes"),
)


def _pl_sheet_source(
    product: str,
    resolution: str | None,
    vertical_crs: tuple[str, ...],
    *,
    format: str = "ASC",
    key: str | None = None,
    wcs: AccessChannel | None = None,
) -> SourceDescriptor:
    """Descriptor of one PL sheet variant set: (product, format, resolution).

    One variant per height system in ``vertical_crs`` (ADR-041), records
    from the WFS index of the product (``_PL_INDEX``). The key, the segment
    template and the extension follow from the format and the label:
    grids ``pl.gugik.nmt_0_5m`` / ``nmt/pl_{system}_0.5m_{vcrs}``, archives
    ``pl.gugik.nmt_tbd_25m`` / ``nmt/pl_{system}_tbd_25m_{vcrs}`` (format
    token before the resolution, ARCHITECTURE 3.3 rule 1). ``key`` keeps
    the keys of existing sidecars (``pl.gugik.nmpt`` = NMPT 1 m).
    """
    fmt = file_format(format)
    value = parse_resolution(resolution) if resolution is not None else None
    if resolution is not None and value is None:
        raise ValueError(f"resolution label outside K2: {resolution!r}")
    tokens = [format.lower()] if fmt.source_file else []
    if resolution is not None:
        tokens.append(resolution)
    if key is None:
        key_tokens = [t.replace("-", "_").replace(".", "_") for t in tokens]
        key = f"pl.gugik.{product}_{'_'.join(key_tokens)}"
    if fmt.source_file:
        name = message(
            "sources.sheet_source_name",
            product_name=_PRODUCT_NAMES[product],
            format=format,
            shown_suffix=(
                "" if value is None else message("sources.metres_suffix", metres=value)
            ),
            description=fmt.description,
        )
    else:
        name = message(
            "sources.sheet_asc_grid_name",
            product_name=_PRODUCT_NAMES[product],
            metres=value,
        )
    sheets = AccessChannel(
        transport=TransportKind.WFS,
        update_signal="index",
        horizontal_crs=PL_1992_CRS,  # PL-2000: zone from sheet code (N8)
        vertical_crs_options=tuple(
            code
            for code in _PL_VERTICAL_BOTH
            if code in {_PL_VERTICAL_OPTION[v] for v in vertical_crs}
        ),
        capabilities=frozenset({"sheet_files"}),
        notes=(
            message("sources.sheet_index_source_file")
            if fmt.source_file
            else message("sources.sheet_index_opendata")
        ),
    )
    return SourceDescriptor(
        key=key,
        country="PL",
        product=product,
        name=name,
        provider_name="GUGiK",
        channels=(sheets,) if wcs is None else (sheets, wcs),
        storage_subdir=f"{product}/pl_{{system}}_{'_'.join(tokens)}_{{vcrs}}",
        default_extension=fmt.extension,
        license=_GUGIK_LICENSE,
        resolution=resolution,
        variants=tuple(
            ProductVariant(
                source=key,
                product=product,
                country="PL",
                resolution_m=value,
                vertical_crs=name_vcrs,
                format=format,
                systems=("1992", "2000"),
                channel=TransportKind.WFS,
                index_ref=_PL_INDEX[product][name_vcrs],
            )
            for name_vcrs in vertical_crs
        ),
    )


_EVRF = ("EVRF2007",)
_KRON = ("KRON86",)
_BOTH = ("EVRF2007", "KRON86")

# PL sheet variants: every ASC grid of the WFS inventory 2026-10-15 and the
# archive formats downloaded as source files (decision 2026-10-15, ADR-041).
# ASCII NMT 10 m lies on 215 8-part sheets (in SheetParser since plan E1; the
# ZIP holds points every 0.5 m although the index declares 10 m - the record
# label names the variant, as for every archive).
_PL_SHEET_SOURCES = (
    _pl_sheet_source("nmt", "0.15m", _EVRF),
    _pl_sheet_source("nmt", "0.5m", _BOTH),
    _pl_sheet_source("nmt", "0.6m", _EVRF),
    _pl_sheet_source("nmt", "1m", _BOTH, wcs=_NMT_WCS),
    _pl_sheet_source("nmt", "5m", _EVRF),
    _pl_sheet_source("nmt", "10m", _EVRF),
    _pl_sheet_source("nmpt", "0.5m", _BOTH),
    _pl_sheet_source("nmpt", "0.6m", _EVRF),
    _pl_sheet_source("nmpt", "1m", _BOTH, key="pl.gugik.nmpt", wcs=_NMPT_WCS),
    _pl_sheet_source("nmt", "1m", _BOTH, format="XYZ"),
    _pl_sheet_source("nmt", "5m", _EVRF, format="XYZ"),
    _pl_sheet_source("nmt", "0.5m", _EVRF, format="ASCII-NMT"),
    _pl_sheet_source("nmt", "1m", _EVRF, format="ASCII-NMT"),
    _pl_sheet_source("nmt", "5m", _BOTH, format="ASCII-NMT"),
    _pl_sheet_source("nmt", "10m", _EVRF, format="ASCII-NMT"),
    _pl_sheet_source("nmt", "1m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "5m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "10m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "15m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "20m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "25m", _BOTH, format="TBD"),
    _pl_sheet_source("nmt", "30m", _KRON, format="TBD"),
    _pl_sheet_source("nmt", "40m", _KRON, format="TBD"),
    _pl_sheet_source("nmt", "50m", _KRON, format="TBD"),
    _pl_sheet_source("nmt", None, _KRON, format="TIN"),
    _pl_sheet_source("nmt", None, _KRON, format="TTN"),
    _pl_sheet_source("nmt", "5m", _KRON, format="GRD"),
    _pl_sheet_source("nmt", "25m", _KRON, format="DXF"),
    _pl_sheet_source("nmt", "25m", _KRON, format="DGN"),
    _pl_sheet_source("nmpt", "0.5m", _KRON, format="XYZ"),
    _pl_sheet_source("nmpt", "1m", _KRON, format="XYZ"),
)

# --- CUZK (CZ, plan B) -----------------------------------------------------------
_AGS = "https://ags.cuzk.gov.cz/arcgis2/rest/services"
# Horizontal CRS of the CZ sheet systems (``ProductVariant.systems``): SM5 sheets
# in S-JTSK / Krovak, TM33 tiles 2x2 km in ETRS89 / TM33N.
CZ_SYSTEM_CRS = {"sm5": "EPSG:5514", "tm33": "EPSG:3045"}
# Height system of the CUZK files of a sheet system: S-JTSK files in Bpv, ETRS89
# files in EVRF2007 (CSW metadata of the datasets; research 2026-10-15, 3.3).
_CZ_FILE_VERTICAL = {"sm5": "Bpv", "tm33": "EVRF2007"}
_CZ_VERTICAL = ("Bpv", "EVRF2007")
_CZ_FILE_NOTES = {
    "sm5": message("sources.cz_file_note_sm5"),
    "tm33": message("sources.cz_file_note_tm33"),
}


def _cz_image(service: str) -> AccessChannel:
    """ImageServer of a CUZK model: requests only in EPSG:5514 + Bpv (ADR-024)."""
    return AccessChannel(
        transport=TransportKind.ARCGIS_IMAGE,
        update_signal="none",
        horizontal_crs="EPSG:5514",
        vertical_crs_options=("EPSG:8357",),
        notes=message("sources.cz_image_notes"),
        capabilities=frozenset({"bbox_raster"}),
        endpoint=f"{_AGS}/{service}/ImageServer",
    )


def _cz_files(directory: str, system: str) -> AccessChannel:
    """Openzu files of one sheet system (one ZIP per sheet, signal ``http``)."""
    crs = CZ_SYSTEM_CRS[system]
    return AccessChannel(
        transport=TransportKind.DIRECT_FILES,
        update_signal="http",
        horizontal_crs=crs,
        vertical_crs_options=(_VERTICAL_CRS_CODES[_CZ_FILE_VERTICAL[system]],),
        capabilities=frozenset({"sheet_files"}),
        endpoint=f"{_CUZK_OPENZU}/{directory}/epsg-{crs.split(':')[1]}/{{sheet}}.zip",
        notes=_CZ_FILE_NOTES[system],
    )


def _cz_raster_source(
    model: str,
    product: str,
    resolution: str,
    name: str,
    service: str,
    files: str | None,
) -> SourceDescriptor:
    """Build the descriptor of a CUZK raster model.

    The rows of the route table (plan B, decision 2).

    With files (``files`` = the openzu directory, e.g. ``DMR4G-TIFF``): SM5
    sheets from the S-JTSK file in Bpv and EVRF2007 (pinned operation), TM33
    tiles from the ETRS89 file in EVRF2007 (native) and from the ImageServer
    warped onto the tile grid in Bpv. Without files: TM33 tiles from the
    ImageServer in both height systems, no SM5 sheets. A cutout is the
    ImageServer channel (not a row).
    """
    key = f"cz.cuzk.{model}"
    value = parse_resolution(resolution)
    if value is None:
        raise ValueError(f"resolution label outside K2: {resolution!r}")
    rows = []
    for system in ("sm5", "tm33"):
        for vertical_crs in _CZ_VERTICAL:
            if files is None and system == "sm5":
                continue
            from_file = files is not None and (
                system == "sm5" or vertical_crs == _CZ_FILE_VERTICAL[system]
            )
            rows.append(
                ProductVariant(
                    source=key,
                    product=product,
                    country="CZ",
                    resolution_m=value,
                    vertical_crs=vertical_crs,
                    format="TIFF",
                    systems=(system,),
                    channel=(
                        TransportKind.DIRECT_FILES
                        if from_file
                        else TransportKind.ARCGIS_IMAGE
                    ),
                    index_ref=None,
                    model=model,
                )
            )
    file_channels = (
        ()
        if files is None
        else tuple(_cz_files(files, system) for system in ("sm5", "tm33"))
    )
    return SourceDescriptor(
        key=key,
        country="CZ",
        product=product,
        name=name,
        provider_name="CUZK",
        channels=(*file_channels, _cz_image(service)),
        storage_subdir=f"{product}/cz_{model}_{{vcrs}}",
        default_extension=".tif",
        license=_CUZK_LICENSE,
        resolution=resolution,
        variants=tuple(rows),
    )


def _cz_laz_source(model: str, directory: str, name: str) -> SourceDescriptor:
    """Build the descriptor of the point clouds of a CUZK model.

    Point clouds of a CUZK model: S-JTSK sheets in Bpv, ETRS89 tiles in EVRF2007 - the
    file as published, never transformed.
    """
    key = f"cz.cuzk.{model}_laz"
    return SourceDescriptor(
        key=key,
        country="CZ",
        product="laz",
        name=name,
        provider_name="CUZK",
        channels=tuple(_cz_files(directory, system) for system in ("sm5", "tm33")),
        storage_subdir=f"laz/cz_{model}_{{vcrs}}",
        default_extension=".laz",
        license=_CUZK_LICENSE,
        variants=tuple(
            ProductVariant(
                source=key,
                product="laz",
                country="CZ",
                resolution_m=None,
                vertical_crs=_CZ_FILE_VERTICAL[system],
                format="LAZ",
                systems=(system,),
                channel=TransportKind.DIRECT_FILES,
                index_ref=None,
                model=model,
            )
            for system in ("sm5", "tm33")
        ),
    )


# CZ collections (plan D, ADR-042 D15-D17). Area results come from the
# services in their DefaultCRS (EPSG:5514); national files from CUZK in the
# CRS of the file (ATOM category / file name).
_CUZK_ARCGIS = "https://ags.cuzk.gov.cz/arcgis/rest/services"
_CUZK_OPENZU = "https://openzu.cuzk.gov.cz/opendata"
_CUZK_ATOM = "https://atom.cuzk.gov.cz"

# ZABAGED land cover and hydrography layers (ADR-042 D15): the ArcGIS REST
# layer id and its code = the layer name without diacritics, lower case,
# runs outside [a-z0-9] as "_" (ZABAGED_POLOHOPIS/MapServer?f=pjson,
# 2026-10-15). The codes are the GPKG layer names; no translation of the
# classes to BDOT10k codes. Lines: 93, 112; the rest polygons.
_ZABAGED_LAYERS = (
    ("93", "vodni_tok"),
    ("99", "budova_jednotliva_nebo_blok_budov_plocha"),
    ("112", "brehova_cara"),
    ("114", "areal_ucelove_zastavby"),
    ("115", "ostatni_plocha_v_sidlech"),
    ("116", "hrbitov"),
    ("117", "skladka"),
    ("118", "povrchova_tezba_lom"),
    ("129", "sesuv_pudy_sut"),
    ("130", "skalni_utvary"),
    ("131", "bazina_mocal"),
    ("132", "vodni_plocha"),
    ("134", "udrzovana_zelen"),
    ("135", "ovocny_sad_zahrada"),
    ("136", "vinice"),
    ("137", "chmelnice"),
    ("138", "orna_puda_a_ostatni_dale_nespecifikovane_plochy"),
    ("139", "trvaly_travni_porost"),
    ("140", "lesni_puda_s_krovinatym_porostem"),
    ("141", "lesni_puda_s_kosodrevinou"),
    ("142", "lesni_puda_se_stromy"),
    ("144", "lesni_puda_se_stromy_kategorizovana_plocha"),
)

_CZ_ZABAGED = SourceDescriptor(
    key="cz.cuzk.zabaged",
    country="CZ",
    product="zabaged",
    name=message("sources.zabaged_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.ARCGIS_QUERY,
            update_signal="none",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_CUZK_ARCGIS}/ZABAGED_POLOHOPIS/MapServer",
            notes=message("sources.cz_zabaged_notes"),
            params=FeatureBBoxParams(
                protocol="arcgis",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=2000,
                layers=tuple(
                    FeatureLayer(code=code, source=layer, name=code, id_field="fid_zbg")
                    for layer, code in _ZABAGED_LAYERS
                ),
                selection="all",
                order_field="OBJECTID",
                area_omitted=message("sources.cz_zabaged_area_omitted"),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_CUZK_ATOM}/ZABAGED-GPKG/ZABAGED-GPKG.xml",
            notes=message("sources.zabaged_national_gpkg_note"),
            params=AtomFilesParams(
                service_feed=f"{_CUZK_ATOM}/ZABAGED-GPKG/ZABAGED-GPKG.xml",
                entry_pattern=r"CUZK_ZABAGED-GPKG_[0-9]+\.xml$",
                crs=("EPSG:5514", "EPSG:3045"),
                segment_tokens=("gpkg",),
            ),
        ),
    ),
    storage_subdir="landcover/cz_zabaged",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

# RUIAN levels (ADR-042 D17): --level code -> layer of RUIAN/MapServer.
_RUIAN_LEVELS = (
    ("kraj", "17", "VyssiUzemneSamospravnyCelek"),
    ("okres", "15", "Okres"),
    ("obec", "12", "Obec"),
    ("katastralni-uzemi", "7", "KatastralniUzemi"),
)

_CZ_RUIAN = SourceDescriptor(
    key="cz.cuzk.ruian",
    country="CZ",
    product="admin",
    name=message("sources.ruian_admin_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.ARCGIS_QUERY,
            update_signal="none",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_CUZK_ARCGIS}/RUIAN/MapServer",
            notes=message("sources.ruian_area_note"),
            params=FeatureBBoxParams(
                protocol="arcgis",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=1000,
                layers=tuple(
                    FeatureLayer(code=code, source=layer, name=name, id_field="kod")
                    for code, layer, name in _RUIAN_LEVELS
                ),
                selection="level",
                order_field="objectid",
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="http",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"country_files"}),
            endpoint="https://services.cuzk.gov.cz/shp/stat/epsg-5514/",
            notes=message("sources.ruian_national_shp_note"),
            params=UnitPackageParams(
                unit="country",
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template="https://services.cuzk.gov.cz/shp/stat/epsg-5514/1.zip",
                        segment_tokens=("shp",),
                        members=(".shp",),
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="boundaries/cz_ruian",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

_CZ_HYNET = SourceDescriptor(
    key="cz.cuzk.hynet",
    country="CZ",
    product="network",
    name=message("sources.hynet_network_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.WFS,
            update_signal="none",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint="https://geoportal.cuzk.gov.cz/geoserver/hy-n/wfs",
            notes=message("sources.hynet_area_note"),
            params=FeatureBBoxParams(
                protocol="wfs",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=1000,
                # No WatercourseSeparatedCrossing: its GML has no geometry (a
                # relation of two links) and GeoServer answers RESULTTYPE=hits
                # with a BBOX by 0 while the pages hold objects (2026-10-16:
                # 30 x 30 km 0 vs 4, 100 x 100 km 0 vs 24), so completeness
                # cannot be checked; the national file has the crossings.
                layers=tuple(
                    FeatureLayer(
                        code=name, source=f"hy-n:{name}", name=name, id_field="gml_id"
                    )
                    for name in ("WatercourseLink", "HydroNode")
                ),
                selection="all",
                area_omitted=message("sources.hynet_area_omitted"),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="http",
            horizontal_crs="EPSG:3045",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_CUZK_OPENZU}/HY-NET/",
            notes=message("sources.hynet_national_gpkg_note"),
            params=UnitPackageParams(
                unit="country",
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template=f"{_CUZK_OPENZU}/HY-NET/HY-NET.zip",
                        segment_tokens=("gpkg",),
                        members=(".gpkg",),
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="hydro/cz_hynet",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

# Orthophotomap WCS (DescribeCoverage 2.0.1, 2026-10-16): Standard and High
# share one national grid with a 0.1 m step, the true orthophotomap has a
# 0.05 m grid; the cutout pixel is a choice (SCALEFACTOR). One GetCoverage
# reads at most 4 Mpx of coverage = 200 x 200 m at 0.1 m (64 s live
# 2026-10-15).
_ORTO_WCS = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/ORTO/WCS"
_ORTO_PIXELS = ("0.1", "0.25", "0.5", "1")
# The WFS sheet index of the orthophotomap: a feature type per year (1957-2026, read
# 2026-12-25). The sheets are resolved by it, not by the WMS index of the channel:
# that one gives at most 20 records of a point (FEATURE_COUNT changes nothing) and
# drops the newest of its layer of older years.
ORTO_INDEX = IndexRef(
    endpoint=f"{_PZGIK}/ORTO/WFS/Skorowidze",
    layer_prefix="SkorowidzOrtofomapy",  # as published, without the second "to"
)


def _orto_wcs(
    service: str,
    variant: str,
    coverage_id: str,
    notes: str,
    *,
    native_step: str,
    resolutions: tuple[str, ...],
) -> AccessChannel:
    """Build the WCS cutout channel of an orthophotomap (ADR-042 D14).

    WCS cutout channel of an orthophotomap (ADR-042 D14); ``notes`` = the meaning of
    ``variant`` named in messages (abstract of the service).
    """
    return AccessChannel(
        transport=TransportKind.WCS,
        update_signal="none",
        horizontal_crs=PL_1992_CRS,
        capabilities=frozenset({"bbox_raster"}),
        notes=notes,
        endpoint=f"{_ORTO_WCS}/{service}",
        params=WcsCutoutParams(
            variant=variant,
            coverage_id=coverage_id,
            native_step=Decimal(native_step),
            resolutions=tuple(Decimal(v) for v in resolutions),
            max_native_pixels=4_000_000,
        ),
    )


# CUZK products (research 2026-10-15, 3.1-3.3): DMR 5G and DMP 1G have no
# raster files (DMR5G-TIFF/DMP1G-TIFF = 404), every model has LAZ files.
_CZ_SOURCES = (
    _cz_raster_source(
        "dmr5g",
        "nmt",
        "2m",
        message("sources.cz_dmr5g_name"),
        "dmr5g",
        None,
    ),
    _cz_raster_source(
        "dmr4g",
        "nmt",
        "5m",
        message("sources.cz_dmr4g_name"),
        "dmr4g",
        "DMR4G-TIFF",
    ),
    _cz_raster_source(
        "dmp1g",
        "nmpt",
        "2m",
        message("sources.cz_dmp1g_name"),
        "dmp1g",
        None,
    ),
    _cz_raster_source(
        "dmpok",
        "nmpt",
        "0.5m",
        message("sources.cz_dmpok_name"),
        "dmp_obrazova_korelace",
        "DMPOK-TIFF",
    ),
    _cz_laz_source("dmr5g", "DMR5G", message("sources.cz_dmr5g_laz_name")),
    _cz_laz_source(
        "dmr4g",
        "DMR4G",
        message("sources.cz_dmr4g_laz_name"),
    ),
    _cz_laz_source("dmp1g", "DMP1G", message("sources.cz_dmp1g_laz_name")),
    _cz_laz_source(
        "dmpok",
        "DMPOK-LAZ",
        message("sources.cz_dmpok_laz_name"),
    ),
)

# Orthophoto of CR (ADR-042 D13): one ZIP per SM5 sheet listed by the ORTOFOTO
# ATOM feed (the release year is in the file name, so the URL exists only in
# the feed); the JPEG and its three world files are stored 1:1.
_ORTOFOTO_FEED = f"{_CUZK_ATOM}/ORTOFOTO/ORTOFOTO.xml"
_CZ_ORTO = SourceDescriptor(
    key="cz.cuzk.orto",
    country="CZ",
    product="orto",
    name=message("sources.cz_orto_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"sheet_files"}),
            endpoint=_ORTOFOTO_FEED,
            notes=message("sources.cz_orto_notes"),
            params=AtomFilesParams(
                service_feed=_ORTOFOTO_FEED,
                entry_pattern=(
                    r"ORTOFOTO_WRTO24\.(?P<year>[0-9]{4})\."
                    r"(?P<sheet>[A-Z]{2,4}[0-9]{2})\.xml$"
                ),
                members=(
                    (".jpg", ".jpg"),
                    (".jgw", ".jgw"),
                    (".TM33N.jgw", ".TM33N.jgw"),
                    (".TM34N.jgw", ".TM34N.jgw"),
                ),
            ),
        ),
    ),
    storage_subdir="orto/cz_sjtsk",
    default_extension=".jpg",
    license=_CUZK_LICENSE,
)

# --- plan E - E1 (PL) -------------------------------------------------------------
# NMT 100 m (raport E, wiersz 1; feeds recorded 2026-10-16): one ATOM dataset per
# voivodeship (dataset feed id ``...spatial_dataset_identifier_code=NMT100_<woj>``),
# one ZIP with an XYZ text file each. The feeds link everything with http://, the
# host answers over https. Neither the feeds nor the CSW record declare a height
# system (decision P1 of 2026-10-15: unknown; no {vcrs} in the segment).
_NMT100_FEED = (
    "https://mapy.geoportal.gov.pl/wss/service/ATOM/httpauth/atom/GUGIK_NMT100"
)
_NMT100_NOTE = message("sources.nmt100_vertical_crs_note")
_PL_NMT_100M = SourceDescriptor(
    key="pl.gugik.nmt_100m",
    country="PL",
    product="nmt",
    name=message("sources.nmt100_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=_NMT100_FEED,
            notes=message("sources.nmt100_notes"),
            params=AtomFilesParams(
                service_feed=_NMT100_FEED,
                entry_pattern=r"spatial_dataset_identifier_code=NMT100_(?P<woj>[0-9]{2})",
                force_https=True,
            ),
        ),
    ),
    storage_subdir="nmt/pl_1992_100m",
    default_extension=".zip",
    license=_GUGIK_LICENSE,
    resolution="100m",
    variants=(
        ProductVariant(
            source="pl.gugik.nmt_100m",
            product="nmt",
            country="PL",
            resolution_m=Decimal("100"),
            vertical_crs=None,
            format="XYZ",
            systems=("1992",),
            channel=TransportKind.DIRECT_FILES,
            index_ref=None,
            vertical_note=_NMT100_NOTE,
        ),
    ),
)

# Image products on GUGiK WMS sheet indexes (raport E, wiersze 2-4; GFI recorded
# 2026-10-16, tests/fixtures/pl/{intensity,orto_true,orto_oblique}): one layer of
# records each (intensity: PL-1992 and PL-2000 sheets in one layer; true orto:
# 8-part PL-1992 codes; oblique: one layer per view direction, PL-2000 sheets of
# 1:2000 and 1:1000). The layers are fixed, no GetCapabilities; the records of
# intensity and true orto have no calyArkuszWypelnionyTrescia.
_PL_INTENSITY = SourceDescriptor(
    key="pl.gugik.intensity",
    country="PL",
    product="intensity",
    name=message("sources.intensity_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.WMS_SHEET_INDEX,
            update_signal="index",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"sheet_files"}),
            endpoint=f"{_PZGIK}/OI/WMS/SkorowidzeObrazowIntensywnosci",
            notes=message("sources.intensity_notes"),
            params=SheetIndexParams(
                layers=("SkorowidzeOI",),
                systems=("1992", "2000"),
                sheet_parts=7,
                full_sheet=False,
            ),
        ),
    ),
    storage_subdir="intensity/pl_{system}",
    default_extension=".tif",
    license=_GUGIK_LICENSE,
)
_PL_TRUE_ORTO = SourceDescriptor(
    key="pl.gugik.true_orto",
    country="PL",
    product="true-orto",
    name=message("sources.true_orto_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.WMS_SHEET_INDEX,
            update_signal="index",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"sheet_files"}),
            endpoint=f"{_PZGIK}/ORTO/WMS/TrueOrtho",
            notes=message("sources.true_orto_notes"),
            params=SheetIndexParams(
                layers=("Skorowidze",),
                systems=("1992",),
                sheet_parts=8,
                full_sheet=False,
                extent=message("sources.true_orto_extent"),
            ),
        ),
        _orto_wcs(
            "TrueOrto",
            "true",
            "True_Orthoimagery",
            message("sources.true_orto_wcs_desc"),
            native_step="0.05",
            resolutions=("0.05", *_ORTO_PIXELS),
        ),
    ),
    storage_subdir="true-orto/pl_{system}",
    default_extension=".tif",
    license=_GUGIK_LICENSE,
)
_OBLIQUE_LAYER = "SkorowidzeOrtofotomapyUkosnej"
_PL_OBLIQUE_ORTO = SourceDescriptor(
    key="pl.gugik.oblique_orto",
    country="PL",
    product="oblique-orto",
    name=message("sources.oblique_orto_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.WMS_SHEET_INDEX,
            update_signal="index",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"sheet_files"}),
            endpoint=f"{_PZGIK}/ORTO/WMS/{_OBLIQUE_LAYER}",
            notes=message("sources.oblique_orto_notes"),
            params=SheetIndexParams(
                layers=(),
                systems=("2000",),
                sheet_parts=7,
                full_sheet=True,
                directions=tuple(
                    (code, f"{_OBLIQUE_LAYER}-{name}")
                    for code, name in (
                        ("n", "Polnoc"),
                        ("e", "Wschod"),
                        ("s", "Poludnie"),
                        ("w", "Zachod"),
                    )
                ),
                extent=message("sources.oblique_orto_extent"),
            ),
        ),
    ),
    storage_subdir="oblique-orto/pl_{system}",
    default_extension=".tif",
    license=_GUGIK_LICENSE,
)
_E1_PL_SOURCES = (_PL_NMT_100M, _PL_INTENSITY, _PL_TRUE_ORTO, _PL_OBLIQUE_ORTO)

# --- plan E - E1 (CZ) -------------------------------------------------------------
# ZABAGED 2D contours (raport E, wiersz 16; HEAD recorded 2026-10-16,
# tests/fixtures/cz/contours): one ZIP per SM5 sheet on openzu, S-JTSK with heights
# in Bpv, ETag and Last-Modified; SHP (8 files) and DGN (3 files) in two
# directories - one descriptor per format, as the PL archive formats. The ZIP is
# kept as published. The ATOM feed of the dataset (16 301 entries) and the REST
# service stay unused: the sheet URL is a template (plan E, decision 7).
_CZ_CONTOURS_FORMATS = (("SHP", "ZABAGED-vyskopis"), ("DGN", "ZABAGED-vyskopis-DGN"))


def _cz_contours_source(fmt: str, directory: str) -> SourceDescriptor:
    """ZABAGED contours in ``fmt``: the openzu ZIP of an SM5 sheet (signal ``http``)."""
    key = f"cz.cuzk.zabaged_contours_{fmt.lower()}"
    return SourceDescriptor(
        key=key,
        country="CZ",
        product="contours",
        name=message("sources.cz_contours_name", fmt=fmt),
        provider_name="CUZK",
        channels=(
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                update_signal="http",
                horizontal_crs=CZ_SYSTEM_CRS["sm5"],
                vertical_crs_options=(_VERTICAL_CRS_CODES["Bpv"],),
                capabilities=frozenset({"sheet_files"}),
                endpoint=f"{_CUZK_OPENZU}/{directory}/epsg-5514/{{sheet}}.zip",
                notes=message("sources.cz_contours_notes"),
            ),
        ),
        storage_subdir=f"contours/cz_zabaged_{fmt.lower()}",
        default_extension=".zip",
        license=_CUZK_LICENSE,
        variants=(
            ProductVariant(
                source=key,
                product="contours",
                country="CZ",
                resolution_m=None,
                vertical_crs="Bpv",
                format=fmt,
                systems=("sm5",),
                channel=TransportKind.DIRECT_FILES,
                index_ref=None,
            ),
        ),
    )


_E1_CZ_SOURCES = tuple(
    _cz_contours_source(fmt, directory) for fmt, directory in _CZ_CONTOURS_FORMATS
)

# plan E - E2: geographic names and published topographic map sheets.
_PRNG_API = "https://ogcapi.geoportal.gov.pl/res/ims/maps/PRNG/apiFeatures"
_BDOT10K_MAP_INDEX = IndexSource(
    kind="wms_gfi",
    endpoint=f"{_PZGIK}/BDOT/WMS/PobieranieArkuszeMapBDOT10k",
    parser="map_links",
    unit_field="godlo",
    url_field=None,
    label_fields=("stan_bazy",),
)


def _prng_source(*, world: bool) -> SourceDescriptor:
    product = "world" if world else "geographic"
    source = "prng_world" if world else "prng"
    collection = "PolskaNazwaGeograficznaSwiata" if world else "NazwaGeograficznaRP"
    themes = ("SWIAT",) if world else ("MIEJSCOWOSCI", "OBIEKTY_FIZJOGRAFICZNE")
    return SourceDescriptor(
        key=f"pl.gugik.{source}",
        country="PL",
        product=product,
        name=(
            message("sources.prng_world_name")
            if world
            else message("sources.prng_poland_name")
        ),
        provider_name="GUGiK",
        channels=(
            AccessChannel(
                transport=TransportKind.OGC_API_FEATURES,
                horizontal_crs="OGC:CRS84",
                capabilities=frozenset({"bbox_vector"}),
                endpoint=_PRNG_API,
                update_signal="none",
                params=FeatureBBoxParams(
                    protocol="ogcapi",
                    native_crs="OGC:CRS84",
                    axis_order="xy",
                    page_size=10000,
                    layers=(
                        FeatureLayer(
                            code=product,
                            source=collection,
                            name="prng_world" if world else "prng",
                            id_field="id",
                        ),
                    ),
                    selection="all",
                    timeout=180,
                    # measured for NazwaGeograficznaRP only; the names of the
                    # world (7 s of a whole request, 2026-10-19) are not slow
                    response_note=None
                    if world
                    else message("sources.prng_slow_response_note"),
                ),
            ),
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                horizontal_crs="EPSG:2180" if not world else "EPSG:4326",
                capabilities=frozenset({"country_files"}),
                endpoint=f"{_OPENDATA}/prng/",
                update_signal="none",
                params=UnitPackageParams(
                    unit="country",
                    themes=themes,
                    variants=tuple(
                        PackageVariant(
                            choice=(("format", fmt),),
                            url_template=f"{_OPENDATA}/prng/PRNG_{{theme}}_{fmt}.zip",
                            segment_tokens=(fmt.lower(),),
                        )
                        for fmt in ("GML", "SHP", "XLSX")
                    ),
                ),
            ),
        ),
        storage_subdir=f"names/pl_{source}",
        default_extension=".gpkg",
        license=_GUGIK_LICENSE,
    )


_PL_PRNG = _prng_source(world=False)
_PL_PRNG_WORLD = _prng_source(world=True)

_PL_BDOT10K_MAPS = SourceDescriptor(
    key="pl.gugik.bdot10k_maps",
    country="PL",
    product="topographic",
    name=message("sources.bdot10k_maps_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"sheet_files"}),
            endpoint=_BDOT10K_MAP_INDEX.endpoint,
            update_signal="index",
            params=UnitPackageParams(
                unit="sheet",
                index=_BDOT10K_MAP_INDEX,
                variants=tuple(
                    PackageVariant(
                        choice=(("scale", scale), ("format", fmt)),
                        url_template=None,
                        segment_tokens=(scale.split(":")[1], fmt.lower()),
                        sheet_grid=SheetGrid(system="1992", parts=parts),
                        index_layer=layer,
                        file_kind="tiff" if fmt == "TIFF" else "pdf",
                    )
                    for scale, parts, layer in (
                        ("1:10000", 6, "Mapy10k"),
                        ("1:25000", 5, "Mapy25k"),
                        ("1:50000", 4, "Mapy50k"),
                        ("1:100000", 3, "Mapy100k"),
                    )
                    for fmt in ("TIFF", "PDF")
                ),
            ),
        ),
    ),
    storage_subdir="maps/pl_bdot10k",
    default_extension=".tif",
    license=_GUGIK_LICENSE,
)

# Object layers 0-24 of GEONAMES/Geonames/MapServer (published 2026-10-16).
_GEONAMES_NAMES = (
    "mesta_obce",
    "casti_mest_obci",
    "mistni_casti",
    "chranena_uzemi_prirody",
    "regiony",
    "reky_velke_vodni_plochy",
    "ostatni_vodni_toky_a_plochy",
    "ostatni_objekty_vodstva",
    "rozsahle_terenni_tvary",
    "ostatni_terenni_tvary",
    "povrch_vegetace",
    "pozemni_komunikace",
    "vodni_komunikace",
    "letiste",
    "telekomunikacni_zarizeni",
    "kulturni_objekty",
    "hrady_zamky_tvrze",
    "sakralni_objekty",
    "hrbitovy_hrobky",
    "sportovni_zarizeni",
    "lecebna_lazenska_zarizeni",
    "ubytovaci_stravovaci_zarizeni",
    "vyrobni_tezebni_zarizeni",
    "ostatni",
    "hranicni_jmena",
)

_CZ_GEONAMES = SourceDescriptor(
    key="cz.cuzk.geonames",
    country="CZ",
    product="geographic",
    name=message("sources.cz_geonames_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.ARCGIS_QUERY,
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_CUZK_ARCGIS}/GEONAMES/Geonames/MapServer",
            update_signal="none",
            params=FeatureBBoxParams(
                protocol="arcgis",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=1000,
                layers=tuple(
                    FeatureLayer(
                        code=name, source=str(i), name=name, id_field="OBJECTID"
                    )
                    for i, name in enumerate(_GEONAMES_NAMES)
                ),
                selection="all",
                order_field="OBJECTID",
            ),
        ),
        *(
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                horizontal_crs="EPSG:5514",
                capabilities=frozenset({"country_files"}),
                endpoint=f"{_CUZK_ATOM}/GEONAMES-{fmt}/GEONAMES-{fmt}.xml",
                update_signal="metadata",
                params=AtomFilesParams(
                    service_feed=f"{_CUZK_ATOM}/GEONAMES-{fmt}/GEONAMES-{fmt}.xml",
                    entry_pattern=rf"CUZK_GEONAMES-{fmt}_[0-9]+\.xml$",
                    crs=("EPSG:5514", "EPSG:3045"),
                    segment_tokens=(fmt.lower(),),
                    choice=(("format", fmt),),
                ),
            )
            for fmt in ("GPKG", "FGDB")
        ),
    ),
    storage_subdir="names/cz_geonames",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

_CZ_ZTM = SourceDescriptor(
    key="cz.cuzk.ztm",
    country="CZ",
    product="topographic",
    name=message("sources.ztm_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"sheet_files"}),
            endpoint=f"{_CUZK_OPENZU}/",
            update_signal="http",
            params=UnitPackageParams(
                unit="sheet",
                variants=tuple(
                    PackageVariant(
                        choice=(
                            ("scale", f"1:{scale * 1000}"),
                            ("sheet_system", system.lower()),
                            ("format", fmt),
                        ),
                        url_template=(
                            f"{_CUZK_OPENZU}/ZTM{scale}-{service}-{fmt}/"
                            "{sheet}" + (".pdf" if fmt == "PDF" else ".zip")
                        ),
                        segment_tokens=(str(scale * 1000), system.lower(), fmt.lower()),
                        sheet_grid=SheetGrid(
                            system="cuzk",
                            layer=2 * i + (12 if system == "ETRS89" else 0),
                            crs="EPSG:3045" if system == "ETRS89" else "EPSG:5514",
                        ),
                        file_kind="pdf" if fmt == "PDF" else "zip",
                    )
                    for i, scale in enumerate((5, 10, 25, 50, 100, 250))
                    for system, service, formats in (
                        ("SJTSK", "SJTSK", ("TIFF", "PDF", "DGN", "SHP")),
                        ("ETRS89", "ETRS89", ("TIFF", "PDF")),
                    )
                    for fmt in formats
                ),
            ),
        ),
    ),
    storage_subdir="maps/cz_ztm",
    default_extension=".zip",
    license=_CUZK_LICENSE,
)

# plan E - E3: special PRG boundaries, separate from administrative boundaries.
# One OGC API request per collection (items of an area, CRS84). Measured
# 2026-10-16 (Krakow, 0.015 x 0.01 deg): 42 collections answer in 0.4-11 s,
# GranicaRejonuStatystycznego in 36-38 s (channel timeout 120 s) and
# GranicaObwoduSpisowego (census districts) in 158-184 s, over 400 s in
# Warsaw - it is not part of the area result (decision of 2026-10-16,
# ADR-043 errata 1); the national files have it (R02_Granice_obwodow_spisowych).
_PRG_SPECIAL_API = "https://ogcapi.geoportal.gov.pl/res/ims/maps/PRG/apiFeatures"
_PRG_SPECIAL_COLLECTIONS = (
    "GranicaRejonuStatystycznego",
    "SadApelacyjny",
    "SadOkregowy",
    "SadRejonowy",
    "WojewodzkiSadAdministracyjny",
    "ProkuraturaRegionalna",
    "ProkuraturaOkregowa",
    "ProkuraturaRejonowa",
    "KomendaWojewodzkaPolicji",
    "KomendaPowiatowaPolicji",
    "KomendaStolecznaPolicji",
    "KomendaRejonowaPolicji",
    "KomisariatPolicji",
    "KomendaWojewodzkaStrazyPozarnej",
    "KomendaPowiatowaStrazyPozarnej",
    "OddzialStrazyGranicznej",
    "PlacowkaStrazyGranicznej",
    "DywizjonStrazyGranicznej",
    "ObszarDzialaniaSzefaObronyCywilnejWojewodztwa",
    "ObszarDzialaniaSzefaObronyCywilnejPowiatu",
    "ObszarDzialaniaSzefaObronyCywilnejGminy",
    "ArchiwumPanstwowe",
    "UrzadSkarbowy",
    "WyspecjalizowanyUrzadSkarbowy",
    "UrzadCelnoSkarbowy",
    "IzbaAdministracjiSkarbowej",
    "Nadlesnictwo",
    "RegionalnaDyrekcjaLasowPanstwowych",
    "ZarzadZlewniPanstwowegoGospodarstwaWodnegoWodyPolskie",
    "RegionalnyZarzadGospodarkiWodnejPanstwowegoGospodarstwaWodnegoWodyPolskie",
    "UrzadMorski",
    "UrzadZeglugiSrodladowej",
    "LiniaPodstawowaMorzaTerytorialnego",
    "MorzeTerytorialneRP",
    "MorskieWodyWewnetrzne",
    "WylacznaStrefaEkonomiczna",
    "StrefaPrzylegla",
    "MorskaLiniaBrzegowa",
    "PasNadbrzezny",
    "PasOchronny",
    "PasTechniczny",
    "Reda",
    "PortMorski",
    "PrzystanMorska",
)

_PL_PRG_SPECIAL = SourceDescriptor(
    key="pl.gugik.prg_special",
    country="PL",
    product="special",
    name=message("sources.prg_special_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.OGC_API_FEATURES,
            horizontal_crs="OGC:CRS84",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=_PRG_SPECIAL_API,
            update_signal="none",
            params=FeatureBBoxParams(
                protocol="ogcapi",
                native_crs="OGC:CRS84",
                axis_order="xy",
                page_size=10000,
                layers=tuple(
                    FeatureLayer(code=name, source=name, name=name, id_field="id")
                    for name in _PRG_SPECIAL_COLLECTIONS
                ),
                selection="all",
                timeout=120,
                area_omitted=message("sources.prg_special_area_omitted"),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_OPENDATA}/prg/granice/",
            update_signal="none",
            params=UnitPackageParams(
                unit="country",
                variants=tuple(
                    PackageVariant(
                        choice=(("format", fmt),),
                        url_template=(
                            f"{_OPENDATA}/prg/granice/00_granice_specjalne_{suffix}.zip"
                        ),
                        segment_tokens=(fmt.lower(),),
                        members=(member,),
                    )
                    for fmt, suffix, member in (
                        ("SHP", "shp", ".shp"),
                        ("GML", "xml", ".gml"),
                    )
                ),
            ),
        ),
    ),
    storage_subdir="boundaries/pl_prg_special",
    default_extension=".gpkg",
    license=_GUGIK_LICENSE,
)

# PRG address points (raport E, wiersz 9; WFS and package heads recorded
# 2026-10-16, tests/fixtures/pl/prg_addresses): the KIN WFS (GeoServer, N,E
# axes, gml:id on every feature, CountDefault 10000), one SHP package per
# powiat (no voivodeship packages: 404) and two national files - SHP
# (POLSKA.zip) and GML (PRG-punkty_adresowe.zip: 16 voivodeship GML files of
# the PRGAD schema).
_PRG_ADDRESSES = f"{_OPENDATA}/prg/adresy"
_PL_PRG_ADDRESSES = SourceDescriptor(
    key="pl.gugik.prg_addresses",
    country="PL",
    product="addresses",
    name=message("sources.prg_addresses_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.WFS,
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=(
                "https://mapy.geoportal.gov.pl/wss/ext/wfs/"
                "KrajowaIntegracjaNumeracjiAdresowej"
            ),
            update_signal="none",
            notes=message("sources.prg_addresses_service_note"),
            params=FeatureBBoxParams(
                protocol="wfs",
                native_crs="EPSG:2180",
                axis_order="yx",
                page_size=1000,
                layers=(
                    FeatureLayer(
                        code="punkty_adresowe",
                        source="adresyUlice:A07_Punkty_adresowe",
                        name="punkty_adresowe",
                        id_field="gml_id",
                    ),
                    FeatureLayer(
                        code="ulice",
                        source="adresyUlice:A08_Ulice",
                        name="ulice",
                        id_field="gml_id",
                    ),
                ),
                selection="all",
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=f"{_PRG_ADDRESSES}/PunktyAdresowe/",
            update_signal="none",
            notes=message("sources.prg_addresses_county_note"),
            params=UnitPackageParams(
                unit="powiat",
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template=f"{_PRG_ADDRESSES}/PunktyAdresowe/{{woj}}/{{teryt}}.zip",
                        segment_tokens=("shp",),
                        members=(".shp",),
                    ),
                ),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_PRG_ADDRESSES}/",
            update_signal="none",
            notes=message("sources.prg_addresses_national_note"),
            params=UnitPackageParams(
                unit="country",
                variants=(
                    PackageVariant(
                        choice=(("format", "SHP"),),
                        url_template=f"{_PRG_ADDRESSES}/PunktyAdresowe/POLSKA.zip",
                        segment_tokens=("shp",),
                        members=(".shp",),
                    ),
                    PackageVariant(
                        choice=(("format", "GML"),),
                        url_template=f"{_PRG_ADDRESSES}/PRG-punkty_adresowe.zip",
                        segment_tokens=("gml",),
                        members=(".gml",),
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="boundaries/pl_prg_addresses",
    default_extension=".gpkg",
    license=_GUGIK_LICENSE,
)

# Transaction prices (RCN; raport E, wiersz 14; heads and a trimmed real
# GeoPackage recorded 2026-10-16, tests/fixtures/pl/rcn): the daily export of
# one powiat or voivodeship, a ZIP with ONE GeoPackage of three layers in
# EPSG:2180. The file under latest_exports is replaced (1261: 236 404 584 B
# on 2026-10-15, 301 623 607 B on 2026-10-16), so there is no cheap signal.
_RCN = f"{_OPENDATA}/InneDane/latest_exports/rcn_transakcje_ceny/GPKG"


def _rcn_channel(unit: Literal["powiat", "woj"], scope: str) -> AccessChannel:
    """Build the RCN export channel of one TERYT unit (``powiat`` or ``woj``)."""
    return AccessChannel(
        transport=TransportKind.DIRECT_FILES,
        horizontal_crs="EPSG:2180",
        capabilities=frozenset({"admin_unit_files"}),
        endpoint=f"{_RCN}/",
        update_signal="none",
        notes=message("sources.rcn_daily_export_note", scope=scope),
        params=UnitPackageParams(
            unit=unit,
            variants=(
                PackageVariant(
                    choice=(),
                    url_template=f"{_RCN}/{{teryt}}_transakcje_ceny.gpkg.zip",
                ),
            ),
            unpack=".gpkg",
            unpack_layers=(
                "transakcje_dzialki",
                "transakcje_budynki",
                "transakcje_lokale",
            ),
        ),
    )


_PL_RCN = SourceDescriptor(
    key="pl.gugik.rcn",
    country="PL",
    product="prices",
    name=message("sources.rcn_name"),
    provider_name="GUGiK",
    channels=(
        _rcn_channel("powiat", message("sources.rcn_scope_county")),
        _rcn_channel("woj", message("sources.rcn_scope_voivodeship")),
    ),
    storage_subdir="cadastre/pl_rcn",
    default_extension=".gpkg",
    license=_GUGIK_LICENSE,
)
_E3_PL_SOURCES = (_PL_PRG_ADDRESSES, _PL_PRG_SPECIAL, _PL_RCN)

# Geomorphological units (raport E, wiersz 24; service and layer 39 recorded
# 2026-10-16, tests/fixtures/cz/geomorphology): --level -> one polygon layer
# of GeomorfologickeJednotky/MapServer. The annotation layers (0-21) and the
# shaded relief mosaic (22-25) are not data.
_GEOMORPHOLOGY_LEVELS = (
    ("subprovincie", "33"),
    ("oblast", "34"),
    ("celek", "39"),
    ("podcelek", "35"),
    ("okrsek", "36"),
    ("podokrsek", "37"),
    ("cast", "38"),
)
_CZ_GEOMORPHOLOGY = SourceDescriptor(
    key="cz.cuzk.geomorphology",
    country="CZ",
    product="geomorphology",
    name=message("sources.cz_geomorphology_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.ARCGIS_QUERY,
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_CUZK_ARCGIS}/GeomorfologickeJednotky/MapServer",
            update_signal="none",
            notes=message("sources.cz_geomorphology_note"),
            params=FeatureBBoxParams(
                protocol="arcgis",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=1000,
                layers=tuple(
                    FeatureLayer(
                        code=code, source=layer, name=code, id_field="OBJECTID"
                    )
                    for code, layer in _GEOMORPHOLOGY_LEVELS
                ),
                selection="level",
                order_field="OBJECTID",
            ),
        ),
    ),
    storage_subdir="boundaries/cz_geomorphology",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

# Cadastral map (raport E, wiersz 19; heads and member lists recorded
# 2026-10-16, tests/fixtures/cz/cadastral_map): one ZIP per cadastral area
# (KU) in each of four formats, each with ETag and Last-Modified; the KU of
# an area come from RUIAN KatastralniUzemi. VKM (a pilot of 10 KU) is not
# part of 0.8.0 (decision P2 of 2026-10-15).
_CUZK_SERVICES = "https://services.cuzk.gov.cz"
_CZ_CADASTRAL_MAP = SourceDescriptor(
    key="cz.cuzk.cadastral_map",
    country="CZ",
    product="map",
    name=message("sources.cz_cadastral_map_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=f"{_CUZK_SERVICES}/",
            update_signal="http",
            notes=message("sources.cz_cadastral_map_note"),
            params=UnitPackageParams(
                unit="ku",
                ku_layer=f"{_CUZK_ARCGIS}/RUIAN/MapServer/7",
                variants=tuple(
                    PackageVariant(
                        choice=(("format", fmt),),
                        url_template=f"{_CUZK_SERVICES}/{path}/{{ku}}.zip",
                        segment_tokens=(fmt.lower(),),
                        members=(member,),
                    )
                    for fmt, path, member in (
                        ("SHP", "shp/ku/epsg-5514", ".shp"),
                        ("DXF", "dxf/ku", ".dxf"),
                        ("DGN", "dgn/ku", ".dgn"),
                        ("VFK", "vfk/stavy/aktualni", ".vfk"),
                    )
                ),
            ),
        ),
    ),
    storage_subdir="cadastre/cz_cadastral-map",
    default_extension=".zip",
    license=_CUZK_LICENSE,
)
_E3_CZ_SOURCES = (_CZ_GEOMORPHOLOGY, _CZ_CADASTRAL_MAP)

# --- plan E - E4 -------------------------------------------------------------
# BDOO (raport E, wiersz 8; the 112 packages of 2026-10-16,
# tests/fixtures/pl/bdoo): one GML ZIP per voivodeship and release (2015,
# 2021-2026; 2014, 2016-2020 answer 404; no national file). The classes of a
# release are the union over its 16 voivodeship packages: up to 2023 a
# package has no file of a class without objects in its voivodeship, from
# 2024 every package has all 26. GML in ``.xml`` files up to 2023, ``.gml``
# from 2024; EPSG:2180.
_BDOO = f"{_OPENDATA}/bdoo"
_BDOO_CLASSES_2015 = (
    "ADJA",
    "ADMS",
    "BUHD",
    "BUIN",
    "BUIT",
    "BUTR",
    "BUUO",
    "BUWT",
    "BUZM",
    "KUHU",
    "KUIK",
    "KUKO",
    "KUPG",
    "KUSC",
    "KUSK",
    "KUZA",
    "OIKM",
    "OIMK",
    "PTGN",
    "PTKM",
    "PTLZ",
    "PTNZ",
    "PTPL",
    "PTRK",
    "PTSO",
    "PTTR",
    "PTUT",
    "PTWP",
    "PTWZ",
    "PTZB",
    "SKDR",
    "SKPP",
    "SKRP",
    "SKRW",
    "SKTR",
    "SULN",
    "SUPR",
    "SWKN",
    "SWRM",
    "SWRS",
    "TCON",
    "TCPK",
    "TCPN",
    "TCRZ",
)
_BDOO_CLASSES_2021 = (
    "ADJA",
    "ADMS",
    "BUHD",
    "BUIN",
    "BUIT",
    "BUWT",
    "BUZM",
    "KUIK",
    "KUKO",
    "KUPG",
    "KUSC",
    "KUSK",
    "OIKM",
    "OIMK",
    "PTGN",
    "PTLZ",
    "PTNZ",
    "PTPL",
    "PTRK",
    "PTSO",
    "PTTR",
    "PTUT",
    "PTWP",
    "PTZB",
    "SKDR",
    "SKPP",
    "SKRP",
    "SKRW",
    "SKTR",
    "SULN",
    "SWKN",
    "SWRM",
    "SWRS",
    "TCON",
    "TCPK",
    "TCPN",
    "TCRZ",
)
_BDOO_CLASSES_2024 = (
    "ADJA",
    "ADMS",
    "BUUO",
    "KUKO",
    "KUPG",
    "KUPW",
    "KUSC",
    "OIKM",
    "OIMK",
    "PTGN",
    "PTLZ",
    "PTNZ",
    "PTRK",
    "PTTR",
    "PTUT",
    "PTWP",
    "PTZB",
    "SKDR",
    "SKPP",
    "SKTR",
    "SULN",
    "SWKN",
    "SWRS",
    "TCPK",
    "TCPN",
    "TCRZ",
)
_BDOO_RELEASES = (
    ("2015", ".xml", _BDOO_CLASSES_2015),
    ("2021", ".xml", _BDOO_CLASSES_2021),
    ("2022", ".xml", _BDOO_CLASSES_2021),
    ("2023", ".xml", _BDOO_CLASSES_2021),
    ("2024", ".gml", _BDOO_CLASSES_2024),
    ("2025", ".gml", _BDOO_CLASSES_2024),
    ("2026", ".gml", _BDOO_CLASSES_2024),
)
_PL_BDOO = SourceDescriptor(
    key="pl.gugik.bdoo",
    country="PL",
    product="bdoo",
    name=message("sources.bdoo_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=f"{_BDOO}/",
            notes=message("sources.bdoo_gml_package_note"),
            params=UnitPackageParams(
                unit="woj",
                variants=tuple(
                    PackageVariant(
                        choice=(("year", year),),
                        url_template=f"{_BDOO}/{year}/PL.PZGiK.201.{{woj}}.zip",
                        edition=year,
                        segment_tokens=(year,),
                        members=(suffix,),
                        classes=classes,
                    )
                    for year, suffix, classes in _BDOO_RELEASES
                ),
                class_pattern=r"__OT_(?P<code>[A-Z]{4})_[A-Z]\.",
            ),
        ),
    ),
    storage_subdir="landcover/pl_bdoo",
    default_extension=".zip",
    license=_GUGIK_LICENSE,
)
_E4_PL_SOURCES = (_PL_BDOO,)

# Data50 and Data250 (raport E, wiersze 17-18; services and feeds recorded
# 2026-10-16, the layers of Data50 again 2026-12-25, after CUZK split layer 65
# into 69 and 70; tests/fixtures/cz/data50_250): an area = one GeoPackage of
# every object layer of DATA50/DATA250 MapServer in EPSG:5514 (the shaded
# relief rasters 5 and 6 of DATA250 are not data), layer codes as ZABAGED
# (the CUZK name without diacritics; no mapping to BDOT10k classes); the
# national SHP ZIP of the ATOM feed in EPSG:5514 or EPSG:3045 only with
# --whole-country.
_DATA50_LAYERS = (
    ("0", "hranice_spravni_jednotky_a_ku"),
    ("1", "spravni_jednotky"),
    ("2", "chranene_uzemi"),
    ("3", "definicni_bod_spravniho_celku"),
    ("4", "definicni_bod_casti_obce"),
    ("5", "jmeno_b"),
    ("6", "jmeno_l"),
    ("7", "jmeno_p"),
    ("8", "objekt_ruzny"),
    ("9", "kotovany_bod"),
    ("10", "pevnustka_bunkr"),
    ("11", "kostel"),
    ("12", "synagoga"),
    ("13", "hrad"),
    ("14", "zamek"),
    ("15", "zricenina"),
    ("16", "rozhledna_vysilac"),
    ("17", "vezovita_stavba"),
    ("18", "vodojem_vezovy"),
    ("19", "vodojem_zemni"),
    ("20", "vetrny_motor"),
    ("21", "lyzarsky_mustek"),
    ("22", "nemocnice"),
    ("23", "autobusove_nadrazi"),
    ("24", "cerpaci_stanice"),
    ("25", "stadion"),
    ("26", "budova"),
    ("27", "zeleznicni_stanice"),
    ("28", "pristav"),
    ("29", "letiste"),
    ("30", "akvadukt"),
    ("31", "shybka"),
    ("32", "lavka"),
    ("33", "plavebni_komora"),
    ("34", "jez"),
    ("35", "hraz"),
    ("36", "most"),
    ("37", "zeleznicni_trat"),
    ("38", "zeleznicni_vlecka"),
    ("39", "lanova_draha"),
    ("40", "tunel"),
    ("41", "silnice_a_dalnice"),
    ("42", "cesta"),
    ("43", "pesina"),
    ("44", "silnice_ve_vystavbe"),
    ("45", "ulice"),
    ("46", "privoz"),
    ("47", "letiste_obvodova_linie"),
    ("48", "elektricke_vedeni"),
    ("49", "produktovod_potrubi"),
    ("50", "jeskyne"),
    ("51", "lesni_prusek"),
    ("52", "skalnaty_sraz_skaly_bod"),
    ("53", "skalnaty_sraz_skaly_linie"),
    ("54", "terenni_stupen"),
    ("55", "terenni_stupen_spadnice"),
    ("56", "vrstevnice"),
    ("57", "budova_blok_budov"),
    ("58", "znicena_budova_rozvalina"),
    ("59", "chatova_kolonie"),
    ("60", "hrbitov"),
    ("61", "usazovaci_nadrz_odkaliste"),
    ("62", "vodni_plocha"),
    ("63", "vodni_tok"),
    ("64", "raseliniste_mocal_bazina"),
    ("66", "louka_pastvina"),
    ("67", "les"),
    ("68", "orna_puda_a_ostatni_plochy"),
    ("69", "vinice_chmelnice_ovocny_sad_ostatni"),
    ("70", "zahrada_park_okrana_zahrada_udrzovana_zelen"),
)
_DATA250_LAYERS = (
    ("0", "hranice_statniho_uzemi"),
    ("1", "hranice_kraje"),
    ("2", "hranice_okresu_obvodu_prahy"),
    ("3", "hranice_obce"),
    ("4", "chranene_uzemi"),
    ("7", "nazev_mesta_s_vice_nez_100000_obyvateli"),
    ("8", "nazev_mesta_od_50001_do_100000_obyvatel"),
    ("9", "nazev_mesta_od_20001_do_50000_obyvatel"),
    ("10", "nazev_mesta_od_5001_do_20000_obyvatel"),
    ("11", "nazev_mesta_do_5000_obyvatel"),
    ("12", "nazev_casti_mesta"),
    ("13", "nazev_obce_s_vice_nez_2000_obyvateli"),
    ("14", "nazev_obce_od_501_do_2000_obyvatel"),
    ("15", "nazev_obce_do_500_obyvatel"),
    ("16", "nazev_casti_obce"),
    ("17", "nazev_mistni_casti"),
    ("18", "kotovany_bod"),
    ("19", "vstup_do_jeskyne"),
    ("20", "pramen"),
    ("21", "studna_vrt"),
    ("22", "vodopad"),
    ("23", "jez_bod"),
    ("24", "plavebni_komora_bod"),
    ("25", "rozhledna"),
    ("26", "rozhledna_s_vysilacem"),
    ("27", "vysilac"),
    ("28", "kostel"),
    ("29", "zamek"),
    ("30", "zricenina_hradu_zricenina_zamku"),
    ("31", "historicka_hradba_opevneni"),
    ("32", "mohyla_pomnik_nahrobek"),
    ("33", "hvezdarna"),
    ("34", "nemocnice"),
    ("35", "spravni_budova_urad"),
    ("36", "skola"),
    ("37", "sportovni_areal"),
    ("38", "stadion"),
    ("39", "aquapark"),
    ("40", "upravna_vody"),
    ("41", "cistirna_odpadnich_vod_cov"),
    ("42", "prumyslovy_podnik"),
    ("43", "precerpavaci_stanice"),
    ("44", "halda_odval"),
    ("45", "skladka_odpadu"),
    ("46", "povrchova_tezba_lom"),
    ("47", "usti_sachty_stoly_v_provozu"),
    ("48", "elektrarna_jaderna"),
    ("49", "elektrarna_tepelna"),
    ("50", "elektrarna_vodni"),
    ("51", "elektrarna_vetrna"),
    ("52", "elektrarna_solarni"),
    ("53", "spalovani_biomasy"),
    ("54", "letiste_bod"),
    ("55", "heliport"),
    ("56", "pristav"),
    ("57", "zeleznicni_stanice"),
    ("58", "zeleznicni_zastavka"),
    ("59", "zeleznicni_prejezd"),
    ("60", "silnicni_krizeni"),
    ("61", "krizovatka_mimourovnova_s_najezdy"),
    ("62", "parkoviste_s_cerpaci_stanici"),
    ("63", "parkoviste_bez_cerpaci_stanice"),
    ("64", "stanice_privozu"),
    ("65", "elektricke_vedeni"),
    ("66", "dalkovy_produktovod_dalkove_potrubi"),
    ("67", "privoz"),
    ("68", "most_silnicni_2_uroven"),
    ("69", "most_silnicni_1_uroven"),
    ("70", "zeleznicni_trat"),
    ("71", "zeleznicni_trat_elektrifikovana_normalni_rozchod_vice_koleji"),
    ("72", "zeleznicni_trat_elektrifikovana_normalni_rozchod_1_kolej"),
    ("73", "zeleznicni_trat_neelektrifikovana_normalni_rozchod_vice_koleji"),
    ("74", "zeleznicni_trat_neelektrifikovana_normalni_rozchod_1_kolej"),
    ("75", "zeleznicni_trat_nepouzivana"),
    ("76", "most_zeleznicni_2_uroven"),
    ("77", "most_zeleznicni_1_uroven"),
    ("78", "tunel_silnicni"),
    ("79", "tunel_zeleznicni"),
    ("80", "dalnice_linie_bez_kontur"),
    ("81", "silnice_pro_motorova_vozidla_linie_bez_kontur"),
    ("82", "silnice_1_tridy_linie_bez_kontur"),
    ("83", "silnice_2_tridy_linie_bez_kontur"),
    ("84", "silnice_3_tridy_linie_bez_kontur"),
    ("85", "dalnice"),
    ("86", "silnice_pro_motorova_vozidla"),
    ("87", "silnice_1_tridy"),
    ("88", "silnice_2_tridy"),
    ("89", "silnice_3_tridy"),
    ("90", "silnice_neevidovana"),
    ("91", "silnice_ve_vystavbe"),
    ("92", "najezd"),
    ("93", "pristavaci_draha"),
    ("94", "hraz"),
    ("95", "jez_linie"),
    ("96", "plavebni_komora_linie"),
    ("97", "vodni_tok_povrchovy_staly_od_20_do_50_m"),
    ("98", "vodni_tok_povrchovy_staly_od_5_do_20_m"),
    ("99", "vodni_tok_povrchovy_staly_do_5_m"),
    ("100", "vodni_tok_povrchovy_obcasny"),
    ("101", "vodni_tok_podzemni"),
    ("102", "vodni_tok_popis"),
    ("103", "terenni_stupen_hrana_jama"),
    ("104", "skalnaty_sraz_skaly_linie"),
    ("105", "vrstevnice_zesilena"),
    ("106", "vrstevnice_zakladni"),
    ("107", "vrstevnice_doplnkova"),
    ("108", "vodni_plocha"),
    ("109", "vodni_tok_povrchovy_sirsi_nez_50_m"),
    ("110", "bazina_mocal"),
    ("111", "ostrov"),
    ("112", "blok_zastavby_s_vice_nez_5000_obyvateli"),
    ("113", "letiste_plocha"),
    ("114", "ovocny_sad_zahrada"),
    ("115", "vinice"),
    ("116", "chmelnice"),
    ("117", "les"),
)


def _cz_data_source(
    dataset: str, scale: str, layers: tuple[tuple[str, str], ...], sizes: str
) -> SourceDescriptor:
    """Build the descriptor of the Data50/Data250 of CUZK.

    Data50/Data250 of CUZK: the objects of an area (REST) or the national SHP ZIP (ATOM
    feed, one file per CRS).
    """
    feed = f"{_CUZK_ATOM}/{dataset}/{dataset}.xml"
    return SourceDescriptor(
        key=f"cz.cuzk.{dataset.lower()}",
        country="CZ",
        product=dataset.lower(),
        name=message("sources.cz_data_model_name", dataset=dataset, scale=scale),
        provider_name="CUZK",
        channels=(
            AccessChannel(
                transport=TransportKind.ARCGIS_QUERY,
                update_signal="none",
                horizontal_crs="EPSG:5514",
                capabilities=frozenset({"bbox_vector"}),
                endpoint=f"{_CUZK_ARCGIS}/{dataset.upper()}/MapServer",
                notes=(
                    message("sources.cz_feature_layers_note", layers_count=len(layers))
                ),
                params=FeatureBBoxParams(
                    protocol="arcgis",
                    native_crs="EPSG:5514",
                    axis_order="xy",
                    page_size=2000,
                    layers=tuple(
                        FeatureLayer(
                            code=code, source=layer, name=code, id_field="OBJECTID"
                        )
                        for layer, code in layers
                    ),
                    selection="all",
                    order_field="OBJECTID",
                ),
            ),
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                update_signal="metadata",
                horizontal_crs="EPSG:5514",
                capabilities=frozenset({"country_files"}),
                endpoint=feed,
                notes=message("sources.cz_national_shp_note", sizes=sizes),
                params=AtomFilesParams(
                    service_feed=feed,
                    entry_pattern=rf"CUZK_{dataset}_[0-9]+\.xml$",
                    crs=("EPSG:5514", "EPSG:3045"),
                    segment_tokens=("shp",),
                ),
            ),
        ),
        storage_subdir=f"landcover/cz_{dataset.lower()}",
        default_extension=".gpkg",
        license=_CUZK_LICENSE,
    )


_E4_CZ_SOURCES = (
    _cz_data_source(
        "Data50", "1:50 000", _DATA50_LAYERS, "516 MB EPSG:5514, 757 MB EPSG:3045"
    ),
    _cz_data_source(
        "Data250", "1:250 000", _DATA250_LAYERS, "230 MB EPSG:5514, 320 MB EPSG:3045"
    ),
)

# --- plan E - E5 -------------------------------------------------------------
# Mesh 3D (raport E, wiersz 5; WFS pages, HEAD of tiles and ZIP members
# recorded 2026-10-16, tests/fixtures/pl/mesh_3d): one record per file of the
# index ModeleSiatkowe3D; the field ``modul`` repeats across works and towns,
# so a tile is the file of its record (unit_field=None: the file name). OBJ,
# MTL and JPG in one ZIP stored 1:1; PL-1992 or PL-2000 zone S5-S7 per record
# (uklad_xy), heights PL-EVRF2007-NH in every record (uklad_h).
_MESH_3D_INDEX = IndexSource(
    kind="wfs",
    endpoint=f"{_PZGIK}/NMT/WFS/ModeleSiatkowe3D",
    parser=None,
    unit_field=None,
    url_field="URL_do_pobrania",
    label_fields=("Aktualnosc", "Numer_zgloszenia_pracy"),
    year_field="akt_rok",
    zone_field="uklad_xy",
)
_PL_MESH = SourceDescriptor(
    key="pl.gugik.mesh",
    country="PL",
    product="mesh",
    name=message("sources.mesh_product_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="index",
            horizontal_crs="EPSG:2180",
            vertical_crs_options=("EPSG:9651",),
            capabilities=frozenset({"area_files"}),
            endpoint=_MESH_3D_INDEX.endpoint,
            notes=message("sources.mesh_tile_note"),
            params=UnitPackageParams(
                unit="tile",
                index=_MESH_3D_INDEX,
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template=None,
                        members=(".obj",),
                        vertical_crs="EPSG:9651",
                        index_layer="gugik:SkorowidzModeleSiatkowe3D",
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="models3d/pl_mesh",
    default_extension=".zip",
    license=_GUGIK_LICENSE,
)

# 3D trees (raport E, wiersz 6; HEAD of packages recorded 2026-10-16,
# tests/fixtures/pl/trees_3d): one CityGML LoD1 package of the 2023 release
# per powiat (0.3-25 GB; some powiats have none: 404), the GML files of
# 1:500 sheets in EPSG:2180 without a vertical CRS; no LoD2, no other year.
_TREES_3D = f"{_OPENDATA}/InneDane/Drzewa3D"
_PL_TREES = SourceDescriptor(
    key="pl.gugik.trees",
    country="PL",
    product="trees",
    name=message("sources.trees_product_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=f"{_TREES_3D}/",
            notes=message("sources.trees_county_package_note"),
            params=UnitPackageParams(
                unit="powiat",
                variants=(
                    PackageVariant(
                        choice=(("lod", "1"), ("year", "2023")),
                        url_template=f"{_TREES_3D}/LOD1/2023/{{woj}}/{{teryt}}.zip",
                        edition="2023",
                        segment_tokens=("lod1", "2023"),
                        members=(".gml",),
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="models3d/pl_trees",
    default_extension=".zip",
    license=_GUGIK_LICENSE,
)

# Basic survey control networks (raport E, wiersz 13; WFS of each network,
# packages and archives recorded 2026-10-16, tests/fixtures/pl/prpog): one
# WFS 2.0 service per network (MapServer, EPSG:2180 N,E, no gml:id - a point
# is ``nr_punktu``, an isogonic zone ``zakres_wartosci_deklinacji``; the
# labels of the isogons are not data), the packages of the horizontal and
# vertical network per powiat (coordinate lists XLS and point descriptions
# JPG) and the archive catalogues per 1:100 000 sheet (scans, PDF and TIFF).
_BDPOG = f"{_OPENDATA}/bdpog"
_PL_CONTROL_SERVICES = (
    (
        "horizontal",
        "PodstawowaOsnowaGeodezyjnaPozioma",
        ("Fundamentalna_pozioma", "Bazowa_pozioma"),
    ),
    (
        "vertical",
        "PodstawowaOsnowaGeodezyjnaWysokosciowa",
        ("Fundamentalna_wysokosciowa", "Bazowa_wysokosciowa"),
    ),
    (
        "gravity",
        "OsnowaGrawimetryczna",
        ("Fundamentalna_grawimetryczna", "Bazowa_grawimetryczna"),
    ),
    (
        "magnetic",
        "OsnowaMagnetyczna",
        ("Fundamentalna_magnetyczna", "Bazowa_magnetyczna", "izogony"),
    ),
)


def _pl_control_wfs(
    network: str, service: str, layers: tuple[str, ...]
) -> AccessChannel:
    """Build the channel of the WFS of one PL control network.

    The WFS of one PL control network (the address without ``/WFS`` does not answer).
    """
    return AccessChannel(
        transport=TransportKind.WFS,
        update_signal="none",
        horizontal_crs="EPSG:2180",
        capabilities=frozenset({"bbox_vector"}),
        endpoint=f"{_PZGIK}/{service}/WFS",
        notes=message("sources.control_wfs_note"),
        params=FeatureBBoxParams(
            protocol="wfs",
            native_crs="EPSG:2180",
            axis_order="yx",
            page_size=1000,
            layers=tuple(
                FeatureLayer(
                    code=name.lower(),
                    source=f"ms:{name}",
                    name=name.lower(),
                    id_field=(
                        "zakres_wartosci_deklinacji"
                        if name == "izogony"
                        else "nr_punktu"
                    ),
                )
                for name in layers
            ),
            selection="all",
            choice=(("network", network),),
        ),
    )


_PL_CONTROL = SourceDescriptor(
    key="pl.gugik.control",
    country="PL",
    product="control",
    name=message("sources.control_product_name"),
    provider_name="GUGiK",
    channels=(
        *(
            _pl_control_wfs(network, service, layers)
            for network, service, layers in _PL_CONTROL_SERVICES
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"admin_unit_files"}),
            endpoint=f"{_BDPOG}/",
            notes=message("sources.control_county_package_note"),
            params=UnitPackageParams(
                unit="powiat",
                variants=tuple(
                    PackageVariant(
                        choice=(("network", network),),
                        url_template=(
                            f"{_BDPOG}/{folder}/{{teryt}}_PodstawowaOsnowa{folder}.zip"
                        ),
                        segment_tokens=(network, "xls"),
                        members=(".xls",),
                    )
                    for network, folder in (
                        ("horizontal", "Pozioma"),
                        ("vertical", "Wysokosciowa"),
                    )
                ),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs="EPSG:2180",
            capabilities=frozenset({"sheet_files"}),
            endpoint=f"{_BDPOG}/MaterialyArchiwalne/",
            notes=message("sources.control_archive_notes"),
            params=UnitPackageParams(
                unit="sheet",
                variants=tuple(
                    PackageVariant(
                        choice=(("network", network),),
                        url_template=(
                            f"{_BDPOG}/MaterialyArchiwalne/Katalogi_{folder}/{{sheet}}.zip"
                        ),
                        segment_tokens=(network,),
                        members=(".pdf",),
                        sheet_grid=SheetGrid(system="1992", parts=3),
                    )
                    for network, folder in (
                        ("archive-1942", "Kartoteki1942"),
                        ("archive-kronsztadt60", "Kronsztadt60"),
                    )
                ),
            ),
        ),
    ),
    storage_subdir="geodesy/pl_control",
    default_extension=".gpkg",
    license=_GUGIK_LICENSE,
)

# PL-geoid2021 (raport E, wiersz 15; head and tail of the file recorded
# 2026-10-16, tests/fixtures/pl/quasigeoid): one text file (latitude,
# longitude, zeta on a 0.01 deg grid in ETRF2000-PL, 42 MB) of the quasi-geoid
# of PL-EVRF2007-NH; the KRON86 variant is not published (404).
_QUASIGEOID = f"{_OPENDATA}/InneDane/ModeleQuasiGeoidy"
_PL_GEOID2021 = SourceDescriptor(
    key="pl.gugik.geoid2021",
    country="PL",
    product="geoid",
    name=message("sources.geoid2021_name"),
    provider_name="GUGiK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs="EPSG:9702",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_QUASIGEOID}/",
            notes=message("sources.geoid2021_notes"),
            params=UnitPackageParams(
                unit="country",
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template=(
                            f"{_QUASIGEOID}/PL-geoid2021/"
                            "Model_quasi-geoidy-geoid2021-PL-EVRF2007-NH.txt"
                        ),
                        segment_tokens=("evrf2007",),
                        file_kind="txt",
                    ),
                ),
            ),
        ),
    ),
    storage_subdir="geodesy/pl_geoid2021",
    default_extension=".txt",
    license=_GUGIK_LICENSE,
)
_E5_PL_SOURCES = (_PL_MESH, _PL_TREES, _PL_CONTROL, _PL_GEOID2021)

# --- PGW Wody Polskie (ADR-059) -------------------------------------------------
# The spatial geodatabase of the second update of the river basin management plans
# (IIaPGW, 2022-2027): one File Geodatabase in a ZIP, the only spatial file of
# https://apgw.gov.pl/pl/III-cykl-materialy-do-pobrania (HEAD recorded 2026-11-06,
# tests/fixtures/pl/pgw: 200, application/zip, 142048450 B, no ETag or
# Last-Modified - signal none). The file id and the name in the URL name the
# edition; the member check finds its date in the geodatabase name, so a file of
# another edition behind the URL is never a version under this label.
_PGW_DOWNLOAD = "https://wody.isok.gov.pl/api/repo-mdd/publ/download/file"
# The 25 spatial layers of the geodatabase of 2023-09-15 (recorded in
# src/kartograf/_data/pgw_geodatabase.json; the 34 attribute tables stay in the
# archive): its feature dataset (the value of --layers), the source name, the
# GeoPackage layer - the source name in lowercase with the Polish letters
# written without diacritics, the source spelling kept (ADR-059 decision 6) -
# and the identifier column.
_PGW_LAYERS = tuple(
    FeatureLayer(code, source, name, id_field)
    for code, source, name, id_field in (
        (
            "PGW_WP",
            "Jednolite_Części_Wód_Powierzchniowych_Przybrzeżnych",
            "jednolite_czesci_wod_powierzchniowych_przybrzeznych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Jednolite_Części_Wód_Powierzchniowych_Rzecznych",
            "jednolite_czesci_wod_powierzchniowych_rzecznych",
            "OBJECTID",
        ),
        ("PGW_WP", "Zlewnie_JCWP_rzecznych", "zlewnie_jcwp_rzecznych", "OBJECTID"),
        (
            "PGW_WP",
            "Zlewnie_bezpośrednie_JCWP_zbiornikowych",
            "zlewnie_bezposrednie_jcwp_zbiornikowych",
            "OBJECTID",
        ),
        ("PGW_WP", "Pozostale_obszary_JCWP", "pozostale_obszary_jcwp", "OBJECTID"),
        ("PGW_WP", "Obszary_dorzeczy", "obszary_dorzeczy", "OBJECTID"),
        ("PGW_WP", "Regiony_wodne", "regiony_wodne", "OBJECTID"),
        ("PGW_WP", "Ekoregiony", "ekoregiony", "OBJECTID"),
        (
            "PGW_WP",
            "Jednolite_Części_Wód_Powierzchniowych_Jeziornych",
            "jednolite_czesci_wod_powierzchniowych_jeziornych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Jednolite_Części_Wód_Powierzchniowych_Przejściowych",
            "jednolite_czesci_wod_powierzchniowych_przejsciowych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Jednolite_Części_Wód_Powierzchniowych_Zbiornikowych",
            "jednolite_czesci_wod_powierzchniowych_zbiornikowych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Zlewnie_bezpośrednie_JCWP_jeziornych",
            "zlewnie_bezposrednie_jcwp_jeziornych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Zlewnie_JCWP_przejściowych",
            "zlewnie_jcwp_przejsciowych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Zlewnie_JCWP_przybrzeżnych",
            "zlewnie_jcwp_przybrzeznych",
            "OBJECTID",
        ),
        (
            "PGW_WP",
            "Regionalne_Zarządy_Gospodarki_Wodnej",
            "regionalne_zarzady_gospodarki_wodnej",
            "OBJECTID_1",
        ),
        ("PGW_WP", "Rzeki_glowne", "rzeki_glowne", "OBJECTID"),
        (
            "JCWPd",
            "Jednolite_części_wód_podziemnych",
            "jednolite_czesci_wod_podziemnych",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_wodozależne_pominiki_przyrody",
            "obszary_chronione_wodozalezne_pominiki_przyrody",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_wodozależne",
            "obszary_chronione_wodozalezne",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_JCWP_TW_troć",
            "obszary_chronione_jcwp_tw_troc",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_cieki_troć",
            "obszary_chronione_cieki_troc",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_jeziora_zbiorniki_troć",
            "obszary_chronione_jeziora_zbiorniki_troc",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_cieki_węgorz",
            "obszary_chronione_cieki_wegorz",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_jeziora_zbiorniki_węgorz",
            "obszary_chronione_jeziora_zbiorniki_wegorz",
            "OBJECTID",
        ),
        (
            "SIG",
            "Obszary_chronione_JCWP_TW_węgorz",
            "obszary_chronione_jcwp_tw_wegorz",
            "OBJECTID",
        ),
    )
)
_PL_PGW = SourceDescriptor(
    key="pl.pgw.pgw",
    country="PL",
    product="pgw",
    name=message("sources.pgw_name"),
    provider_name="PGW Wody Polskie",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_PGW_DOWNLOAD}/",
            notes=message("sources.pgw_national_gdb_note"),
            params=UnitPackageParams(
                unit="country",
                variants=(
                    PackageVariant(
                        choice=(),
                        url_template=(
                            f"{_PGW_DOWNLOAD}/bccfebcf31ac47799fe1de6294b73c29/"
                            "geobaza-2apgw-ver-20230915-gdb-zip"
                        ),
                        edition="2023-09-15",
                        segment_tokens=("gdb",),
                        members=("_ver_20230915.gdb/gdb",),
                    ),
                ),
            ),
        ),
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="none",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_PGW_DOWNLOAD}/",
            notes=message("sources.pgw_area_note"),
            params=ArchiveLayersParams(
                native_crs=PL_1992_CRS,
                layers=_PGW_LAYERS,
                area_omitted=message("sources.pgw_area_omitted"),
            ),
        ),
    ),
    storage_subdir="hydro/pl_pgw",
    default_extension=".gpkg",
    license=_PGW_LICENSE,
)

# CAMELS-PL (ECO-086, ADR-062): the catchment boundaries and the gauging stations of
# a release, two GeoPackages (EPSG:2180) of its ZIP on Zenodo. Checked on 2026-11-23,
# and 2.2.0 on 2026-12-25, from the central directories of the ZIPs (range requests):
# 2.0.0, 2.1.0 and 2.2.0 hold the same bytes of both files; 1.0.0 (354
# catchments, another file under the root ``CAMELS-PL/``, CC BY-NC 4.0) is known and
# refused.
_ZENODO_RECORDS = "https://zenodo.org/api/records"
_CAMELS_CATCHMENTS = (
    "CAMELS_PL_catchment_boundaries/catchments/CAMELS_PL_catchments.gpkg"
)
_CAMELS_GAUGES = (
    "CAMELS_PL_catchment_boundaries/gauging_stations/CAMELS_PL_gauging_stations.gpkg"
)
_CAMELS_CATCHMENTS_SHA256 = (
    "dadc37e02febc0f188683c0df18b2380767a4396e7948213b73617ff4746d6b9"
)
_CAMELS_GAUGES_SHA256 = (
    "a0616fc6eef89b1a3e84de3688e35a87c54ffb2517dc1a54ddcc3af4579d8c14"
)


def _camels_members(root: str) -> tuple[ReleaseMember, ...]:
    """Return the two files of releases 2.0.0 to 2.2.0 below the root of a ZIP."""
    return (
        ReleaseMember(
            "catchments",
            f"{root}/{_CAMELS_CATCHMENTS}",
            95_703_040,
            "2ff1251b",
            _CAMELS_CATCHMENTS_SHA256,
        ),
        ReleaseMember(
            "gauging-stations",
            f"{root}/{_CAMELS_GAUGES}",
            196_608,
            "6addfeba",
            _CAMELS_GAUGES_SHA256,
        ),
    )


_PL_CAMELS = SourceDescriptor(
    key="pl.camels.camels",
    country="PL",
    product="camels",
    name=message("sources.camels_name"),
    provider_name="CAMELS-PL",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs=PL_1992_CRS,
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_ZENODO_RECORDS}/",
            notes=message("sources.camels_note"),
            params=ReleaseFilesParams(
                dataset="CAMELS-PL",
                files=(
                    ReleaseFile(
                        "catchments",
                        r"(?:^|/)CAMELS_PL_catchment_boundaries/catchments/"
                        r"CAMELS_PL_catchments\.gpkg$",
                    ),
                    ReleaseFile(
                        "gauging-stations",
                        r"(?:^|/)CAMELS_PL_catchment_boundaries/gauging_stations/"
                        r"CAMELS_PL_gauging_stations\.gpkg$",
                    ),
                ),
                releases=(
                    DatasetRelease(
                        version="1.0.0",
                        record="20133183",
                        doi="10.5281/zenodo.20133183",
                        published="2026-05-29",
                        url=f"{_ZENODO_RECORDS}/20133183/files/CAMELS-PL.zip/content",
                        size=780_566_205,
                        refusal=message("sources.camels_1_0_0_refused"),
                    ),
                    DatasetRelease(
                        version="2.0.0",
                        record="23102156",
                        doi="10.5281/zenodo.23102156",
                        published="2026-10-07",
                        url=f"{_ZENODO_RECORDS}/23102156/files/CAMELS_PL_2.0.zip/content",
                        size=1_654_474_228,
                        members=_camels_members("CAMELS_PL_2.0"),
                    ),
                    DatasetRelease(
                        version="2.1.0",
                        record="23275336",
                        doi="10.5281/zenodo.23275336",
                        published="2026-10-11",
                        url=f"{_ZENODO_RECORDS}/23275336/files/CAMELS_PL_2.1.zip/content",
                        size=1_670_805_350,
                        members=_camels_members("CAMELS_PL_2.1"),
                    ),
                    DatasetRelease(
                        version="2.2.0",
                        record="24725254",
                        doi="10.5281/zenodo.24725254",
                        published="2026-12-01",
                        url=f"{_ZENODO_RECORDS}/24725254/files/CAMELS_PL_2.2.0.zip/content",
                        size=1_550_532_098,
                        members=_camels_members("CAMELS_PL_2.2.0"),
                    ),
                ),
                concept=f"{_ZENODO_RECORDS}/20133182",
                concept_doi="10.5281/zenodo.20133182",
                lines=("S", "P", "L", "RD"),
            ),
        ),
    ),
    storage_subdir="hydro/pl_camels",
    default_extension=".gpkg",
    license=_CAMELS_LICENSE,
)

# ČHMÚ's CAMELS-CZ (ADR-076): the boundaries of the catchments of ČHMÚ's gauges, a
# shapefile (WGS 84) of its ZIP on Zenodo. Read on 2026-12-25 from the central directory
# and the members (range requests). The record has no version, so the release is named
# by its id. Record 17593968 (1.1) holds a ``.tgz``, which cannot be read by ranges;
# record 17338511 (1.0) holds no file.
_CAMELS_CZ_SHAPES = "CAMELS-CZ/shapefiles/camelscz/camelscz_basin_shapes"


def _camels_cz_member(
    extension: str,
    size: int,
    crc32: str,
    sha256: str,
    companions: tuple[ReleaseMember, ...] = (),
) -> ReleaseMember:
    """Return one file of the shapefile of the catchments."""
    path = f"{_CAMELS_CZ_SHAPES}{extension}"
    return ReleaseMember("catchments", path, size, crc32, sha256, companions)


_CZ_CAMELS = SourceDescriptor(
    key="cz.camelschmu.camels",
    country="CZ",
    product="camels",
    name=message("sources.camels_cz_name"),
    provider_name="CAMELS-CZ (CHMU)",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs="EPSG:4326",
            capabilities=frozenset({"country_files"}),
            endpoint=f"{_ZENODO_RECORDS}/",
            notes=message("sources.camels_cz_note"),
            params=ReleaseFilesParams(
                dataset="CAMELS-CZ",
                files=(
                    ReleaseFile(
                        "catchments",
                        r"(?:^|/)shapefiles/camelscz/camelscz_basin_shapes\.shp$",
                    ),
                ),
                releases=(
                    DatasetRelease(
                        version="17593968",
                        record="17593968",
                        doi="10.5281/zenodo.17593968",
                        published="2025-11-12",
                        url=f"{_ZENODO_RECORDS}/17593968/files/CAMELS-CZ.tgz/content",
                        size=823_501_225,
                        refusal=message("sources.camels_cz_1_1_refused"),
                    ),
                    DatasetRelease(
                        version="17769325",
                        record="17769325",
                        doi="10.5281/zenodo.17769325",
                        published="2025-11-30",
                        url=f"{_ZENODO_RECORDS}/17769325/files/CAMELS-CZ.zip/content",
                        size=706_970_757,
                        members=(
                            _camels_cz_member(
                                ".shp",
                                53_320_368,
                                "32f0a163",
                                "92d9fb8031178d978cc05e96284484eb"
                                "da4df780f9c6d06da4f50f1b4be42c52",
                                (
                                    _camels_cz_member(
                                        ".shx",
                                        2_092,
                                        "b3628eb8",
                                        "c158260eb6cd0c22db8ca6fd4769cd30"
                                        "63d55eec0594a1407cdea1adf770392c",
                                    ),
                                    _camels_cz_member(
                                        ".dbf",
                                        84_605,
                                        "d40cea7e",
                                        "563bc258059f19540c88be9137c2d874"
                                        "bdf46e274ef25b9ca05b53a1fbc7b5d2",
                                    ),
                                    _camels_cz_member(
                                        ".prj",
                                        145,
                                        "af437f55",
                                        "a02a27b1d1982c8516d83398e85a3c8b"
                                        "1aef1713c13ef4d84d7bde17430c07c4",
                                    ),
                                    _camels_cz_member(
                                        ".cpg",
                                        5,
                                        "0e813c50",
                                        "3ad3031f5503a4404af825262ee8232c"
                                        "c04d4ea6683d42c5dd0a2f2a27ac9824",
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                concept=f"{_ZENODO_RECORDS}/17338510",
                concept_doi="10.5281/zenodo.17338510",
                lines=("C", "CP", "LC"),
            ),
        ),
    ),
    storage_subdir="hydro/cz_camels_chmu",
    default_extension=".shp",
    license=_CAMELS_CZ_LICENSE,
)

# Survey control of CR (raport E, wiersz 23; service and layers recorded
# 2026-10-16, tests/fixtures/cz/survey_control): --network -> the point layers
# of BodovaPole/MapServer, layer names without diacritics. The points
# determined in ETRS89 (layers 2-8, 22-28) are not subsets of the main
# layers (18/20, 38/40: no common point in the whole country), so a network
# is the union of its layers; abolished points (10-17, 30-37) and the number
# labels (odd layers) are not data.
_BODOVA_POLE_NETWORKS = (
    ("gnss", (("0", "czepos"),)),
    (
        "horizontal",
        (
            ("18", "bod_zpbp"),
            ("20", "pridruzeny_bod_k_bodu_zpbp"),
            ("2", "bod_zpbp_urceny_v_etrs89"),
            ("4", "bod_zpbp_urceny_v_etrs89_metodou_rtk"),
            ("6", "pridruzeny_bod_k_bodu_zpbp_urceny_v_etrs89"),
            ("8", "pridruzeny_bod_k_bodu_zpbp_urceny_v_etrs89_metodou_rtk"),
        ),
    ),
    (
        "densification",
        (
            ("38", "zhb"),
            ("40", "pridruzeny_bod_k_zhb"),
            ("22", "zhb_urceny_v_etrs89"),
            ("24", "zhb_urceny_v_etrs89_metodou_rtk"),
            ("26", "pridruzeny_bod_k_zhb_urceny_v_etrs89"),
            ("28", "pridruzeny_bod_k_zhb_urceny_v_etrs89_metodou_rtk"),
        ),
    ),
    ("horizontal-detailed", (("42", "bod_ppbp"),)),
    ("vertical", (("44", "bod_zvbp"),)),
    ("vertical-detailed", (("46", "bod_pvbp"),)),
    ("gravity", (("48", "bod_ztbp"),)),
)
_CZ_CONTROL = SourceDescriptor(
    key="cz.cuzk.control",
    country="CZ",
    product="control",
    name=message("sources.cz_control_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.ARCGIS_QUERY,
            update_signal="none",
            horizontal_crs="EPSG:5514",
            capabilities=frozenset({"bbox_vector"}),
            endpoint=f"{_CUZK_ARCGIS}/BodovaPole/MapServer",
            notes=message("sources.cz_control_notes"),
            params=FeatureBBoxParams(
                protocol="arcgis",
                native_crs="EPSG:5514",
                axis_order="xy",
                page_size=1000,
                layers=tuple(
                    FeatureLayer(
                        code=network, source=layer, name=name, id_field="OBJECTID"
                    )
                    for network, layers in _BODOVA_POLE_NETWORKS
                    for layer, name in layers
                ),
                selection="level",
                order_field="OBJECTID",
                selection_key="network",
            ),
        ),
    ),
    storage_subdir="geodesy/cz_control",
    default_extension=".gpkg",
    license=_CUZK_LICENSE,
)

# QGZU-2013 (raport E, wiersz 22; feeds recorded 2026-10-16,
# tests/fixtures/cz/qgzu): one dataset of the ATOM feed QGZU, one ZIP of 17
# text grids (ETRS89, EPSG:4258; the quasi-geoid of Bpv heights) stored 1:1.
_QGZU_FEED = f"{_CUZK_ATOM}/QGZU/QGZU.xml"
_CZ_QGZU2013 = SourceDescriptor(
    key="cz.cuzk.qgzu2013",
    country="CZ",
    product="geoid",
    name=message("sources.cz_qgzu2013_name"),
    provider_name="CUZK",
    channels=(
        AccessChannel(
            transport=TransportKind.DIRECT_FILES,
            update_signal="metadata",
            horizontal_crs="EPSG:4258",
            capabilities=frozenset({"country_files"}),
            endpoint=_QGZU_FEED,
            notes=message("sources.cz_qgzu2013_notes"),
            params=AtomFilesParams(
                service_feed=_QGZU_FEED,
                entry_pattern=r"CUZK_QGZU_KVAZIGEOID\.xml$",
                segment_tokens=("bpv",),
            ),
        ),
    ),
    storage_subdir="geodesy/cz_qgzu2013",
    default_extension=".zip",
    license=_CUZK_LICENSE,
)
_E5_CZ_SOURCES = (_CZ_CONTROL, _CZ_QGZU2013)

# --- State territories of national registers (ADR-066) ------------------------
# The national file of each register that carries its state's territory, read on
# 2026-12-08 (tests/fixtures/borders, README there): one file per country, stored as
# published, the only selection of these countries (``--whole-country``; no area, no
# ``auto``). Each licence is the register's own; no line of Nogat DEV §20 names these
# registers yet (``line`` None: the sidecar carries the attribution below).
# Maa- ja Ruumiamet: the open data of its land operations platform (the MTP terms of
# use of its data services): commercial use, derivatives and redistribution with the
# source and the date of the data.
_MARU_LICENSE = LicenseInfo(
    id="EE-MTP-open-data",
    attribution=message("legal.maru_attribution"),
    url="https://geoportaal.maaruum.ee/est/ruumiandmed/haldus-ja-asustusjaotus-p119.html",
)
_MML_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.mml_attribution"),
    url="https://www.maanmittauslaitos.fi/en/opendata-licence-cc40",
)
_RC_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.rc_attribution"),
    url=(
        "https://www.registrucentras.lt/atviri-duomenys-ir-statistika/"
        "adresu-registro-pirminiai-duomenys-raw-data"
    ),
)
_VZD_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.vzd_attribution"),
    url="https://data.gov.lv/dati/lv/dataset/varis-atvertie-dati",
)
_GKU_LICENSE = LicenseInfo(
    id="CC-BY-4.0",
    attribution=message("legal.gku_attribution"),
    url="https://www.gku.sk/geoportal-en/inspire/download-services/",
)


def _state_file(
    *,
    key: str,
    name: str,
    provider: str,
    crs: str,
    signal: SignalKind,
    endpoint: str,
    notes: str,
    variant: PackageVariant,
    license: LicenseInfo,
) -> SourceDescriptor:
    """Return the descriptor of the national file of a state's territory (ADR-066).

    The product ``admin`` of the group ``boundaries``: one ``country_files`` channel of
    one variant, stored under ``boundaries/<country>_<name>_<format>/country/``.
    """
    country, _, dataset = key.split(".")
    return SourceDescriptor(
        key=key,
        country=country.upper(),
        product="admin",
        name=name,
        provider_name=provider,
        channels=(
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                update_signal=signal,
                horizontal_crs=crs,
                capabilities=frozenset({"country_files"}),
                endpoint=endpoint,
                notes=notes,
                params=UnitPackageParams(unit="country", variants=(variant,)),
            ),
        ),
        storage_subdir=f"boundaries/{country}_{dataset.replace('_', '-')}",
        default_extension=FILE_SUFFIX[variant.file_kind],
        license=license,
    )


_EHAK = "https://s3.pilw.io/rp-kemit-kataster/EHAK/"
_MML_AU_WFS = "https://inspire-wfs.maanmittauslaitos.fi/inspire-wfs/au/wfs"
_RC_FILES = "https://www.registrucentras.lt/aduomenys/"
_GKU_AU = "https://opendata.skgeodesy.sk/static/INSPIRE/Administrative_units/"
_STATE_FILE_SOURCES = (
    # The municipalities with their sea border (78 polygons, territorial sea and the
    # large lakes included) of the administrative and settlement division (EHAK).
    _state_file(
        key="ee.maru.ehak",
        name=message("sources.ee_ehak_name"),
        provider="MaRu",
        crs="EPSG:3301",
        signal="http",
        endpoint=_EHAK,
        notes=message("sources.ee_ehak_notes"),
        variant=PackageVariant(
            choice=(),
            url_template=f"{_EHAK}omavalitsus_valispiirini_shp.zip",
            segment_tokens=("shp",),
            members=("omavalitsus_valispiirini.shp",),
        ),
        license=_MARU_LICENSE,
    ),
    # The state unit of the INSPIRE administrative units (1stOrder, the sea areas
    # included): ONE GetFeature by its resourceId, no paging, no filter (the service's
    # firewall refuses a filter in a GET); the answer has no validators and carries
    # its timeStamp, so every download is other bytes.
    _state_file(
        key="fi.mml.inspire_au",
        name=message("sources.fi_inspire_au_name"),
        provider="MML",
        crs="EPSG:3067",
        signal="none",
        endpoint=_MML_AU_WFS,
        notes=message("sources.fi_inspire_au_notes"),
        variant=PackageVariant(
            choice=(),
            url_template=(
                f"{_MML_AU_WFS}?service=WFS&version=2.0.0&request=GetFeature"
                "&typeNames=au:AdministrativeUnit"
                "&resourceId=FI_AU_ADMINISTRATIVEUNIT_COUNTRY_FI"
                "&srsName=http://www.opengis.net/def/crs/EPSG/0/3067"
            ),
            segment_tokens=("gml",),
            file_kind="gml",
        ),
        license=_MML_LICENSE,
    ),
    # The 10 counties of the address register, to the coastline with the Lithuanian
    # part of the Curonian Lagoon; no validators (a monthly file, Cloudflare).
    _state_file(
        key="lt.rc.address_register",
        name=message("sources.lt_address_register_name"),
        provider="RC",
        crs="EPSG:3346",
        signal="none",
        endpoint=_RC_FILES,
        notes=message("sources.lt_address_register_notes"),
        variant=PackageVariant(
            choice=(),
            url_template=(
                "https://www.registrucentras.lt/aduomenys/?byla=adr_gra_apskritys.json"
            ),
            segment_tokens=("geojson",),
            file_kind="geojson",
        ),
        license=_RC_LICENSE,
    ),
    # The spatial data of the state address register: the state is the 35
    # municipalities (Novadi) and the 7 state cities (Pilsetas, VKUR_TIPS 101), to the
    # coastline; LKS-2020 / Latvia TM since 2026-10-07; a daily file.
    _state_file(
        key="lv.vzd.address_register",
        name=message("sources.lv_address_register_name"),
        provider="VZD",
        crs="EPSG:10306",
        signal="http",
        endpoint="https://data.gov.lv/dati/lv/dataset/varis-atvertie-dati",
        notes=message("sources.lv_address_register_notes"),
        variant=PackageVariant(
            choice=(),
            url_template=(
                "https://data.gov.lv/dati/dataset/6b06a7e8-dedf-4705-a47b-2a7c51177473"
                "/resource/b643b1b3-223f-4394-9beb-18524f8b0b82/download/aw_shp.zip"
            ),
            segment_tokens=("shp",),
            members=("Novadi.shp", "Pilsetas.shp"),
        ),
        license=_VZD_LICENSE,
    ),
    # The INSPIRE administrative units (HVD) of GKU taken from ZBGIS, in ETRS89: the
    # state is the unit of nationalLevel 1stOrder; Slovakia is landlocked.
    _state_file(
        key="sk.gku.inspire_au",
        name=message("sources.sk_inspire_au_name"),
        provider="GKU",
        crs="EPSG:4258",
        signal="http",
        endpoint=_GKU_AU,
        notes=message("sources.sk_inspire_au_notes"),
        variant=PackageVariant(
            choice=(),
            url_template=f"{_GKU_AU}inspire_au_gpkg.zip",
            segment_tokens=("gpkg",),
            members=("INSPIRE_AU.gpkg",),
        ),
        license=_GKU_LICENSE,
    ),
)

# --- The seas (ADR-067) --------------------------------------------------------
# EMODnet's Digital Terrain Model of the European seas (a cutout of the release's
# ERDDAP grid, LAT, or a published tile, LAT or MSL) and its satellite-derived
# coastline of Europe (one vertical level, a member of the release's ZIP). The
# releases are pinned in ``kartograf.sources.sea``; a file is labelled by the release
# it was read from, so the signal is the registry's (``metadata``).
_SEA_SOURCES = (
    SourceDescriptor(
        key="eu.emodnet.bathymetry",
        country="EU",
        product="bathymetry",
        name=message("sources.emodnet_bathymetry_name"),
        provider_name="EMODnet",
        channels=(
            AccessChannel(
                transport=TransportKind.ERDDAP,
                update_signal="metadata",
                horizontal_crs="EPSG:4326",
                vertical_crs_options=(_VERTICAL_CRS_CODES["LAT"],),
                capabilities=frozenset({"bbox_raster"}),
                endpoint="https://erddap.emodnet.eu/erddap/griddap",
                notes=message("sources.emodnet_bathymetry_cutout_notes"),
            ),
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                update_signal="metadata",
                horizontal_crs="EPSG:4326",
                vertical_crs_options=(
                    _VERTICAL_CRS_CODES["LAT"],
                    _VERTICAL_CRS_CODES["MSL"],
                ),
                capabilities=frozenset({"sheet_files"}),
                endpoint="https://downloads.emodnet-bathymetry.eu",
                notes=message("sources.emodnet_bathymetry_tile_notes"),
            ),
        ),
        storage_subdir="sea/eu_bathymetry",
        default_extension=".nc",
        license=_EMODNET_LICENSE,
    ),
    SourceDescriptor(
        key="eu.emodnet.coastline",
        country="EU",
        product="coastline",
        name=message("sources.emodnet_coastline_name"),
        provider_name="EMODnet",
        channels=(
            AccessChannel(
                transport=TransportKind.DIRECT_FILES,
                update_signal="metadata",
                horizontal_crs="EPSG:4326",
                vertical_crs_options=(
                    _VERTICAL_CRS_CODES["LAT"],
                    _VERTICAL_CRS_CODES["MSL"],
                    _VERTICAL_CRS_CODES["HAT"],
                ),
                capabilities=frozenset({"region_files"}),
                endpoint="https://downloads.emodnet-bathymetry.eu",
                notes=message("sources.emodnet_coastline_notes"),
            ),
        ),
        storage_subdir="sea/eu_coastline",
        default_extension=".zip",
        license=_EMODNET_LICENSE,
    ),
)

_SOURCES: dict[str, SourceDescriptor] = {
    d.key: d
    for d in (
        *_PL_SHEET_SOURCES,
        SourceDescriptor(
            key="pl.gugik.orto",
            country="PL",
            product="orto",
            name=message("sources.orto_name"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.WMS_SHEET_INDEX,
                    update_signal="index",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"sheet_files"}),
                    endpoint=f"{_PZGIK}/ORTO/WMS/SkorowidzeWgAktualnosci",
                    params=SheetIndexParams(
                        layers=(),
                        systems=("1992", "2000"),
                        sheet_parts=7,
                        full_sheet=True,
                    ),
                ),
                _orto_wcs(
                    "StandardResolution",
                    "standard",
                    "Orthoimagery_StandardResolution",
                    message("sources.orto_standard_desc"),
                    native_step="0.1",
                    resolutions=_ORTO_PIXELS,
                ),
                _orto_wcs(
                    "HighResolution",
                    "high",
                    "Orthoimagery_High_Resolution",
                    message("sources.orto_high_desc"),
                    native_step="0.1",
                    resolutions=_ORTO_PIXELS,
                ),
            ),
            storage_subdir="orto/pl_{system}",
            default_extension=".tif",
            license=_GUGIK_LICENSE,
        ),
        SourceDescriptor(
            key="pl.gugik.laz",
            country="PL",
            product="laz",
            name=message("sources.laz_name"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.WFS,
                    update_signal="index",
                    horizontal_crs="EPSG:2180",
                    vertical_crs_options=_PL_VERTICAL_BOTH,
                    capabilities=frozenset({"area_files"}),
                    notes=message("sources.laz_wms_notes"),
                ),
            ),
            storage_subdir="laz/pl_{system}_{vcrs}",
            default_extension=".laz",
            license=_GUGIK_LICENSE,
            variants=tuple(
                ProductVariant(
                    source="pl.gugik.laz",
                    product="laz",
                    country="PL",
                    resolution_m=None,
                    vertical_crs=vertical_crs,
                    format="LAZ",
                    systems=("1992", "2000"),
                    channel=TransportKind.WFS,
                    index_ref=_PL_INDEX["laz"][vertical_crs],
                )
                for vertical_crs in _BOTH
            ),
        ),
        SourceDescriptor(
            key="pl.gugik.bdot10k",
            country="PL",
            product="bdot10k",
            name=message("sources.bdot10k_name"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"admin_unit_files"}),
                ),
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"archive_unit_files"}),
                    endpoint=f"{_BDOT10K_ARCHIVE}/",
                    notes=message("sources.bdot10k_notes"),
                    params=UnitPackageParams(
                        unit="powiat", variants=_bdot10k_archive_variants()
                    ),
                ),
            ),
            storage_subdir="landcover/pl_bdot10k",
            default_extension=".gpkg",
            license=_GUGIK_LICENSE,
        ),
        SourceDescriptor(
            key="pl.gugik.prg",
            country="PL",
            product="admin",
            name=message("sources.admin_name"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.WFS,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"bbox_vector"}),
                    endpoint=f"{_PZGIK}/PRG/WFS/AdministrativeBoundaries",
                    notes=message("sources.ruian_area_note"),
                    params=FeatureBBoxParams(
                        protocol="wfs",
                        native_crs="EPSG:2180",
                        axis_order="yx",
                        page_size=1000,
                        layers=tuple(
                            FeatureLayer(
                                code=code,
                                source=f"ms:{name}",
                                name=name,
                                id_field="IIP_IDENTY",
                            )
                            for code, name in _PRG_LEVELS
                        ),
                        selection="level",
                    ),
                ),
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"admin_unit_files"}),
                    endpoint=f"{_OPENDATA}/prg/granice/",
                    notes=message("sources.admin_notes"),
                    params=UnitPackageParams(
                        unit="woj",
                        variants=(
                            PackageVariant(
                                choice=(),
                                url_template=(
                                    f"{_OPENDATA}/prg/granice/"
                                    "{woj}_GraniceAdministracyjne.zip"
                                ),
                                segment_tokens=("gml",),
                                members=(".gml",),
                            ),
                        ),
                    ),
                ),
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"country_files"}),
                    endpoint=f"{_OPENDATA}/prg/granice/",
                    notes=message("sources.national_shp_note"),
                    params=UnitPackageParams(
                        unit="country",
                        variants=(
                            PackageVariant(
                                choice=(),
                                url_template=(
                                    f"{_OPENDATA}/prg/granice/"
                                    "00_jednostki_administracyjne.zip"
                                ),
                                segment_tokens=("shp",),
                                members=(".shp",),
                            ),
                        ),
                    ),
                ),
            ),
            storage_subdir="boundaries/pl_prg",
            default_extension=".gpkg",
            license=_GUGIK_LICENSE,
        ),
        SourceDescriptor(
            key="pl.gugik.egib",
            country="PL",
            product="map",
            name=message("sources.product_name_egib_map"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"admin_unit_files"}),
                    endpoint=f"{_OPENDATA}/InneDane/latest_exports/eziudp_wfs/GPKG/",
                    notes=message("sources.county_export_note"),
                    params=UnitPackageParams(
                        unit="powiat",
                        variants=(
                            PackageVariant(
                                choice=(),
                                url_template=(
                                    f"{_OPENDATA}/InneDane/latest_exports/"
                                    "eziudp_wfs/GPKG/{teryt}.gpkg.zip"
                                ),
                                segment_tokens=("gpkg",),
                            ),
                        ),
                        unpack=".gpkg",
                    ),
                ),
                AccessChannel(
                    transport=TransportKind.WFS,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    capabilities=frozenset({"bbox_vector"}),
                    endpoint=f"{_PZGIK}/EGIB/WFS/UslugaZbiorcza",
                    notes=message("sources.county_wfs_note"),
                    params=FeatureBBoxParams(
                        protocol="wfs",
                        native_crs="EPSG:2180",
                        axis_order="yx",
                        page_size=1000,
                        layers=(
                            FeatureLayer(
                                code="dzialki",
                                source="ms:dzialki",
                                name="dzialki",
                                id_field="gml_id",
                            ),
                            FeatureLayer(
                                code="budynki",
                                source="ms:budynki",
                                name="budynki",
                                id_field="gml_id",
                            ),
                        ),
                        selection="all",
                        drop_fields=("DATA",),
                    ),
                ),
            ),
            storage_subdir="cadastre/pl_egib",
            default_extension=".gpkg",
            license=_GUGIK_LICENSE,
        ),
        SourceDescriptor(
            key="pl.gugik.buildings",
            country="PL",
            product="buildings",
            name=message("sources.product_name_buildings"),
            provider_name="GUGiK",
            channels=(
                AccessChannel(
                    transport=TransportKind.DIRECT_FILES,
                    update_signal="none",
                    horizontal_crs="EPSG:2180",
                    vertical_crs_options=_PL_VERTICAL_BOTH,
                    capabilities=frozenset({"admin_unit_files"}),
                    endpoint=f"{_BUILDINGS_3D}/",
                    notes=message("sources.lod2_coverage_note"),
                    params=UnitPackageParams(
                        unit="powiat", variants=_buildings_variants()
                    ),
                ),
            ),
            storage_subdir="models3d/pl_buildings",
            default_extension=".zip",
            license=_GUGIK_LICENSE,
        ),
        # plan E - E1
        *_E1_PL_SOURCES,
        # plan E - E2: PL names and maps.
        _PL_PRNG,
        _PL_PRNG_WORLD,
        _PL_BDOT10K_MAPS,
        # plan E - E3: PRG addresses and special boundaries, RCN.
        *_E3_PL_SOURCES,
        # plan E - E4: BDOO.
        *_E4_PL_SOURCES,
        # plan E - E5: mesh 3D, 3D trees, survey control networks, PL-geoid2021.
        *_E5_PL_SOURCES,
        # ADR-059: the water management plan data of PGW Wody Polskie.
        _PL_PGW,
        # ADR-062: the catchments and gauges of CAMELS-PL.
        _PL_CAMELS,
        # ADR-076: the catchments of ČHMÚ's CAMELS-CZ.
        _CZ_CAMELS,
        SourceDescriptor(
            key="eu.clms.corine",
            country="EU",
            product="corine",
            name="CORINE Land Cover",
            provider_name="Copernicus CLMS",
            channels=(
                AccessChannel(
                    transport=TransportKind.CLMS_API,
                    update_signal="metadata",
                    horizontal_crs="EPSG:3035",
                    capabilities=frozenset({"bbox_raster"}),
                    notes=message("sources.clms_credentials_note"),
                ),
                AccessChannel(
                    transport=TransportKind.WMS,
                    update_signal="none",
                    horizontal_crs="EPSG:3857",
                    capabilities=frozenset({"bbox_raster"}),
                    notes=message("sources.clms_no_credentials_note"),
                ),
            ),
            storage_subdir="landcover/eu_corine",
            default_extension=".tif",
            license=_CLMS_LICENSE,
            auth="clms_oauth",
        ),
        SourceDescriptor(
            key="global.isric.soilgrids",
            country="GLOBAL",
            product="soil",
            name=message("sources.product_name_soilgrids"),
            provider_name="ISRIC",
            channels=(
                AccessChannel(
                    transport=TransportKind.WCS,
                    update_signal="metadata",
                    horizontal_crs="EPSG:4326",
                    capabilities=frozenset({"bbox_raster"}),
                    notes=message("sources.soilgrids_bbox_note"),
                ),
            ),
            storage_subdir="soil/global_soilgrids",
            default_extension=".tif",
            license=_SOILGRIDS_LICENSE,
        ),
        *_CZ_SOURCES,
        _CZ_ZABAGED,
        _CZ_RUIAN,
        _CZ_HYNET,
        _CZ_ORTO,
        # plan E - E1: CZ contours.
        *_E1_CZ_SOURCES,
        # plan E - E2: CZ names and maps.
        _CZ_GEONAMES,
        _CZ_ZTM,
        # plan E - E3: CZ geomorphology and cadastral map.
        *_E3_CZ_SOURCES,
        # plan E - E4: CZ Data50 and Data250.
        *_E4_CZ_SOURCES,
        # plan E - E5: CZ survey control and QGZU.
        *_E5_CZ_SOURCES,
        # The state territories of national registers (ADR-066).
        *_STATE_FILE_SOURCES,
        # The seas: EMODnet's DTM and coastline (ADR-067).
        *_SEA_SOURCES,
    )
}

_COUNTRIES: dict[str, CountryProfile] = {
    "PL": CountryProfile(
        code="PL",
        name=message("sources.country_name_pl"),
        extent_wgs84=BBox(14.07, 49.00, 24.20, 54.90, "EPSG:4326"),
    ),
    "CZ": CountryProfile(
        code="CZ",
        name=message("sources.country_name_cz"),
        extent_wgs84=BBox(12.09, 48.55, 18.86, 51.06, "EPSG:4326"),
    ),
}


def get_source(key: str) -> SourceDescriptor:
    """Return a source descriptor; KeyError with a list of available keys."""
    try:
        return _SOURCES[key]
    except KeyError:
        raise KeyError(
            f"Unknown source: '{key}'. Available: {sorted(_SOURCES)}"
        ) from None


def _channels(
    key: str, transport: TransportKind, horizontal_crs: str | None
) -> list[AccessChannel]:
    """Return the channels of ``key`` with ``transport``.

    Channels of ``key`` with ``transport`` (in ``horizontal_crs``, if given);
    ``ValidationError`` for an unknown source or no such channel.
    """
    source = _SOURCES.get(key)
    if source is None:
        raise ValidationError(
            message("sources.unknown_source", key_value=key, sources=sorted(_SOURCES))
        )
    found = [
        channel
        for channel in source.channels
        if channel.transport == transport
        and (horizontal_crs is None or channel.horizontal_crs == horizontal_crs)
    ]
    if not found:
        where = f" w {horizontal_crs}" if horizontal_crs is not None else ""
        raise ValidationError(
            message(
                "sources.source_no_channel",
                source_key=key,
                transport=transport.value,
                where=where,
                channels=[
                    (c.transport.value, c.horizontal_crs) for c in source.channels
                ],
            )
        )
    return found


def channel_for(
    key: str, transport: TransportKind, horizontal_crs: str | None = None
) -> AccessChannel:
    """Return the ONE channel of source ``key`` for ``transport`` and CRS.

    CZ descriptors publish one file channel per sheet system (SM5 in
    EPSG:5514, TM33 tiles in EPSG:3045): the CRS chooses the endpoint.
    ``horizontal_crs=None`` is enough for a transport with one channel.

    Raises
    ------
    ValidationError
        Unknown source, no such channel, or several channels left (the CRS
        is needed to choose).
    """
    found = _channels(key, transport, horizontal_crs)
    if len(found) > 1:
        raise ValidationError(
            message(
                "sources.multiple_channels_ambiguous",
                source_key=key,
                transport=transport.value,
                crs_list=", ".join(c.horizontal_crs for c in found),
            )
        )
    return found[0]


def channel_signal(
    key: str, transport: TransportKind, horizontal_crs: str | None = None
) -> SignalKind:
    """Freshness signal of the ``transport`` channel of source ``key``.

    ``horizontal_crs`` chooses among channels of one transport (CZ files of
    SM5 and TM33); without it every channel of the transport must declare the
    same signal.

    Raises
    ------
    ValidationError
        Unknown source, a source without such a channel, or channels of the
        transport with different signals and no ``horizontal_crs``.
    """
    signals = {c.update_signal for c in _channels(key, transport, horizontal_crs)}
    if len(signals) > 1:
        raise ValidationError(
            message(
                "sources.channels_differing_signals",
                transport=transport.value,
                source_key=key,
                signals=", ".join(sorted(signals)),
            )
        )
    return signals.pop()


def sources_for(
    country: str | None = None, product: str | None = None
) -> list[SourceDescriptor]:
    """Return descriptors matching the country and/or product."""
    return [
        d
        for d in _SOURCES.values()
        if (country is None or d.country == country)
        and (product is None or d.product == product)
    ]


def all_sources() -> list[SourceDescriptor]:
    """Every registered descriptor in registry order (variants, tests)."""
    return list(_SOURCES.values())


def get_country(code: str) -> CountryProfile:
    """Return a country profile; KeyError with a list of available codes."""
    try:
        return _COUNTRIES[code]
    except KeyError:
        raise KeyError(
            f"Unknown country: '{code}'. Available: {sorted(_COUNTRIES)}"
        ) from None


def all_countries() -> list[CountryProfile]:
    """All country profiles, deterministically by code (for --country auto)."""
    return [_COUNTRIES[code] for code in sorted(_COUNTRIES)]


def vertical_crs_code(name: str) -> str:
    """Map a CLI vertical CRS name to an EPSG code (codes pass through unchanged)."""
    if name in _VERTICAL_CRS_CODES:
        return _VERTICAL_CRS_CODES[name]
    if name in _VERTICAL_CRS_CODES.values():
        return name
    raise KeyError(
        f"Unknown vertical CRS: '{name}'. Available: {sorted(_VERTICAL_CRS_CODES)}"
    )


def resolve_vertical_crs(name: str, options: tuple[str, ...]) -> str:
    """EPSG code of a CRS name given the channel options (family -> realization)."""
    code = vertical_crs_code(name)
    if code in options:
        return code
    for realization in _VERTICAL_FAMILY.get(code, ()):
        if realization in options:
            return realization
    return code


def horizontal_crs_for_sheet(sheet: str) -> str:
    """Horizontal CRS of a PL sheet code: PL-1992 -> 2180, PL-2000 -> its zone."""
    parser = SheetParser(sheet)
    if parser.sheet_system == "2000":
        return ZONE_EPSG[int(parser.sheet.split(".")[0])]
    return PL_1992_CRS


def parse_pl_system(value: str | None) -> tuple[str, int | None] | None:
    """Parse a GUGiK horizontal CRS value (the ONLY parser; review-1 D3, E11).

    The index fields ``ukladWspolrzednychPoziomych``/``ukladWspolrzednych``
    and WFS LAZ ``uklad_xy``: ``"PL-1992"`` -> ``("1992", None)``,
    ``"PL-2000:S5"``..``"PL-2000:S8"`` -> ``("2000", zone)``. Surrounding
    whitespace is stripped; any other value (``"PL-2000"`` without a zone,
    ``"PL-2000:S9"``, different letter case, ``None``) -> ``None``. Real GUGiK
    data (E2E 2026-10-06) contains only recognized values.

    Consumers (index record selection, ``horizontal_crs_for_system``,
    ``LazTile.system``) treat ``None`` consistently: the record/tile is rejected
    or an explicit error is raised - never a ``pl_2000`` segment with an EPSG:2180
    sidecar.
    """
    text = (value or "").strip()
    if text == "PL-1992":
        return "1992", None
    match = re.fullmatch(r"PL-2000:S([5-8])", text)
    return ("2000", int(match[1])) if match else None


def horizontal_crs_for_system(system: str | None) -> str | None:
    """EPSG code from a GUGiK CRS name ("PL-1992", "PL-2000:S6"); None if unknown.

    Value recognition: ``parse_pl_system`` (shared with the index and LAZ).
    """
    parsed = parse_pl_system(system)
    if parsed is None:
        return None
    _system, zone = parsed
    return ZONE_EPSG[zone] if zone is not None else PL_1992_CRS
