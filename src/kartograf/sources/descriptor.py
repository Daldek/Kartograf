"""
Source descriptors - pure data, zero IO, zero behavior.

A descriptor describes ONE dataset (e.g. NMT 1 m from GUGiK): access channels,
coordinate systems, licenses, storage segment. The providers remain the source of
truth for runtime logic; capabilities currently only drive channel selection
in the sidecar (``build_metadata(capability=)``) and are not enforced in managers.

A provider-driven channel may carry a typed configuration as well:
``WcsCutoutParams`` describes a WCS coverage offered as a cutout in the store
(the orthophotomap Standard and High coverages of ``pl.gugik.orto``, ADR-042
D14; the true orthophotomap) - a cutout of the provider, not a collection
product; ``SheetIndexParams`` the WMS sheet index of a GUGiK image product
(orthophotomap, intensity images, true and oblique orthophotomap, plan E1).

Collection channels (ADR-042, ADR-043) carry typed engine configuration in
``AccessChannel.params``: ``UnitPackageParams`` (one file per unit - TERYT
unit, country, map sheet, index tile or CZ cadastral area - from a URL
template or from the record of an index), ``FeatureBBoxParams`` (features of
an area from WFS / ArcGIS REST / OGC API Features into one GeoPackage),
``AtomFilesParams`` (files listed by a CUZK ATOM feed),
``ArchiveLayersParams`` (features of an area read from the stored national
archive of the same source, ADR-059) and ``ReleaseFilesParams`` (files of the
releases of a published data set, read from the ZIP of a release, ADR-062). A
new product of such a channel is a descriptor entry, not a provider.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from kartograf.core.bbox import BBox
from kartograf.exceptions import ValidationError
from kartograf.messages import message

if TYPE_CHECKING:
    # variants.py imports TransportKind from here; the field only needs the type
    from kartograf.sources.variants import ProductVariant


class TransportKind(StrEnum):
    """Kind of data transport (the download mechanism)."""

    WCS = "wcs"  # PL nmt_1m bbox, SoilGrids; later DE/SK
    WMS_SHEET_INDEX = "wms_sheet_index"  # PL: WMS index (skorowidz) -> file URL
    WFS = "wfs"  # PL LAZ
    DIRECT_FILES = "direct_files"  # PL BDOT10k, CZ openzu (DMR 4G)
    CLMS_API = "clms_api"  # CORINE
    WMS = "wms"  # CORINE preview (EEA/DLR styled PNG, not data)
    ARCGIS_IMAGE = "arcgis_image"  # stage 1 (CZ exportImage)
    ARCGIS_QUERY = "arcgis_query"  # stage 3 (ZABAGED), SK
    OGC_API_FEATURES = "ogc_api_features"  # DE basemap.de
    ERDDAP = "erddap"  # EMODnet: a griddap subset of an area (ADR-067)


# Cheap freshness signal of a channel (versioned store spec 4.1, 8): the
# sheet index record (``index``), source metadata (``metadata``), HTTP
# ``ETag``/``Last-Modified`` of the file (``http``) or none (``none``).
SignalKind = Literal["index", "metadata", "http", "none"]


@dataclass(frozen=True)
class WcsCutoutParams:
    """WCS channel offered as a cutout in the store (ADR-042 D14).

    ``variant`` is the public choice (``coverage="standard"``, CLI
    ``--coverage``; the channel ``notes`` say what it holds) of a descriptor
    with several cutout channels; with one (the true orthophotomap) there is
    no choice and ``variant`` only names the channel. ``coverage_id`` is the
    ``COVERAGEID`` of the service, ``native_step`` the coverage pixel in
    metres (DescribeCoverage) and ``resolutions`` the result pixels offered
    (labels K2 via ``kartograf.sources.variants.resolution_label``); a pixel
    other than ``native_step`` is requested with ``SCALEFACTOR``.
    ``max_native_pixels`` is the budget of one GetCoverage request counted in
    COVERAGE pixels: the server time grows with the coverage pixels it reads,
    not with the result pixels.
    """

    variant: str
    coverage_id: str
    native_step: Decimal
    resolutions: tuple[Decimal, ...]
    max_native_pixels: int


@dataclass(frozen=True)
class SheetIndexParams:
    """WMS sheet index (skorowidz) of a GUGiK image product (plan E1).

    The image provider asks the index of ``AccessChannel.endpoint`` for each
    sheet (GetFeatureInfo at its centre) and downloads the file of the
    chosen record: the orthophotomap, the intensity images, the true and the
    oblique orthophotomap share one code. ``layers``: the index layers, the
    newest first; ``()`` = the provider resolves the sheets by a WFS index of its
    own (the orthophotomap, ``ORTO_INDEX``). ``directions``: ``(code, layer)`` of
    each view direction of an oblique image - one file per direction in its own
    layer, the
    record field ``kierunek`` holds the code in upper case. ``systems``: the
    PL sheet systems of the records (``"1992"``, ``"2000"``);
    ``sheet_parts``: the members of their PL-1992 codes (7 = the ``1:10000``
    sheets, 8 = the ``1:5000`` ones of the true orthophotomap;
    ``series_scale``). ``full_sheet``: the records declare whether the sheet
    is full (``calyArkuszWypelnionyTrescia``, ``--full-sheet``). ``extent``:
    where the product exists - the hint of a sheet without a record
    (``None``: the whole country).
    """

    layers: tuple[str, ...]
    systems: tuple[str, ...]
    sheet_parts: int
    full_sheet: bool
    directions: tuple[tuple[str, str], ...] = ()
    extent: str | None = None


# URL template tokens of a unit package (ADR-042 D1, ADR-043): the TERYT code
# of the unit, the voivodeship code (its first two digits), the sheet code,
# the CZ cadastral area code and the theme of a national file.
PACKAGE_URL_TOKENS = ("teryt", "woj", "sheet", "ku", "theme")

# Kind of a file that is not a ZIP package, checked by its content (ADR-043): the
# answer of a WFS GetFeature (``gml``) and a GeoJSON file (``geojson``) are the state
# territories of the registers that publish no ZIP (ADR-066).
FileKind = Literal["zip", "tiff", "pdf", "txt", "gml", "geojson"]
# Suffix of the stored file of each kind (a ZIP without ``unpack`` included).
FILE_SUFFIX: dict[FileKind, str] = {
    "zip": ".zip",
    "tiff": ".tif",
    "pdf": ".pdf",
    "txt": ".txt",
    "gml": ".gml",
    "geojson": ".geojson",
}


@dataclass(frozen=True)
class SheetGrid:
    """Sheets of an area for a ``unit="sheet"`` channel (ADR-043).

    ``system="1992"``: PL-1992 sheet codes with ``parts`` members computed
    from the extent (the GUGiK 1:10000 series = 6 members, 1:100000 = 3;
    ``SheetParser`` labels are one level finer than the GUGiK nomenclature,
    so the series is named by its number of members, never by a scale
    label). ``system="cuzk"``: the sheets (``MAPNOM``) of layer ``layer`` of
    the CUZK index ``KladyMapovychListu``, queried and compared in the native
    CRS of the layer ``crs`` (ZTM10 S-JTSK: layer 2, EPSG:5514).
    """

    system: Literal["1992", "cuzk"]
    parts: int | None = None
    layer: int | None = None
    crs: str | None = None


@dataclass(frozen=True)
class IndexSource:
    """Index whose records give the files of ``sheet``/``tile`` units (ADR-043).

    ``kind="wms_gfi"``: one GetFeatureInfo at the centre of each sheet in the
    layer of the variant (``PackageVariant.index_layer``); the answer is read
    by ``parser`` (``map_links``: the HTML table of the BDOT10k map sheets -
    sheet code ``godlo``, one link per format, base date ``stan_bazy``).
    ``kind="wfs"``: the features of an area of the type
    ``PackageVariant.index_layer`` (WFS 2.0, EPSG:2180 N,E, pages by
    ``next``); every feature is a record of one unit (tile). ``unit_field``
    names the unit; ``None``: the unit is the name of the record's file
    without its suffix (the index's own tile ids repeat across works - mesh
    3D, measured 2026-10-16). ``url_field`` names the file URL (``None``: the
    parser gives one link per format), ``label_fields`` the fields joined
    with ``_`` into the version label (D29: date, request number),
    ``year_field`` the year of the data (``year`` filter: the newest record
    of a unit unless a year is chosen), ``zone_field`` the GUGiK CRS of a
    tile (``PL-2000:S7`` -> slot directory ``2000/7``, ADR-044 D7).
    """

    kind: Literal["wms_gfi", "wfs"]
    endpoint: str
    parser: Literal["map_links"] | None
    unit_field: str | None
    url_field: str | None
    label_fields: tuple[str, ...]
    year_field: str | None = None
    zone_field: str | None = None


@dataclass(frozen=True)
class PackageVariant:
    """One published package variant: choice values -> URL template.

    ``choice`` = the user's choice that selects this variant (keys are the
    API/CLI option names: ``("format", "SHP"), ("year", "2024")``, also
    ``scale``, ``sheet_system``, ``network``); ``()`` when the source
    publishes one variant. ``url_template`` fills ``PACKAGE_URL_TOKENS``;
    ``None`` = the URL of the unit's index record (``IndexSource``), the link
    of the ``format`` of ``choice`` when the record has one per format.
    ``edition`` labels the version (``label_source="edition"``) of a product
    with the release in its segment (BDOT10k archive year, 3D models year).
    ``segment_tokens`` name the content in the storage segment (ADR-042 D8).
    ``members``: suffixes that must occur among the ZIP members of this
    variant (a package without them is not data; the GML and SHP packages of
    one channel differ). ``vertical_crs`` is the vertical CRS declared in
    the data (3D CityGML), ``None`` for 2D data. ``sheet_grid`` and
    ``index_layer``: the sheets of an area and the index layer of this
    variant (a map scale has its own grid and layer). ``file_kind``: a file
    other than a ZIP is stored as published and checked by its content (TIFF
    magic, ``%PDF``, a text header, the root of a complete WFS feature
    collection, a GeoJSON feature collection) instead of a ZIP directory. ``classes``:
    the class codes of the release that ``layers`` may select (BDOO: the
    union over its voivodeship packages; ``()`` = no class selection), the
    members of a class found by ``UnitPackageParams.class_pattern``.
    """

    choice: tuple[tuple[str, str], ...]
    url_template: str | None
    edition: str | None = None
    segment_tokens: tuple[str, ...] = ()
    members: tuple[str, ...] = ()
    vertical_crs: str | None = None
    sheet_grid: SheetGrid | None = None
    index_layer: str | None = None
    file_kind: FileKind = "zip"
    classes: tuple[str, ...] = ()


@dataclass(frozen=True)
class UnitPackageParams:
    """Engine ``unit_package``: one file per unit.

    ``unit``: ``powiat``/``woj`` (TERYT, PRG for an area), ``country`` (the
    national file; ``themes`` = one file per theme, unit
    ``<country>-<theme>``), ``sheet`` (the sheets of an area from the
    variant's ``SheetGrid``), ``tile`` (the records of an ``index`` in an
    area) or ``ku`` (CZ cadastral areas from ``ku_layer``, the ArcGIS REST
    layer of RUIAN ``KatastralniUzemi``, field ``kod``). ``index``: the
    records giving the URL and the version label of each sheet or tile.
    ``unpack``: the suffix of the ONE member stored instead of the ZIP
    (``None`` = the file is stored 1:1). ``unpack_layers``: the layers
    (``gpkg_contents`` tables) the unpacked GeoPackage must hold (RCN: the
    three transaction layers; ``()`` = not checked). ``class_pattern``: a
    regular expression searched in the file name of each ZIP member whose
    group ``code`` is the class of the member (BDOO
    ``__OT_<KOD>_<typ>.``): a package without any class member is not data,
    and a choice of ``layers`` stores a ZIP of the members of those classes
    only (each member byte for byte).
    """

    unit: Literal["powiat", "woj", "country", "sheet", "tile", "ku"]
    variants: tuple[PackageVariant, ...]
    unpack: str | None = None
    themes: tuple[str, ...] = ()
    index: IndexSource | None = None
    ku_layer: str | None = None
    unpack_layers: tuple[str, ...] = ()
    class_pattern: str | None = None


@dataclass(frozen=True)
class FeatureLayer:
    """One source layer of a ``feature_bbox`` or ``ArchiveLayersParams`` channel.

    ``code`` is the public value (``--level gmina``, ``--layers PGW_WP``) or a
    fixed layer code, ``source`` the WFS type name (``ms:A03_Granice_gmin``),
    the ArcGIS layer id (``"12"``) or the layer of a geodatabase, ``name`` the
    GeoPackage layer name and ``id_field`` the stable feature identifier
    (deduplication, order of the features).
    """

    code: str
    source: str
    name: str
    id_field: str


@dataclass(frozen=True)
class FeatureBBoxParams:
    """Engine ``feature_bbox``: features of an area into one GPKG (ADR-042 D3-D5).

    ``axis_order`` is the order of the BBOX numbers of the service in
    ``native_crs`` (``"yx"`` = northing first, EPSG:2180 per EPSG; a swapped
    order gives an empty answer without an error; OGC API Features: always
    ``"xy"`` in ``OGC:CRS84``). ``selection``: ``level`` = the layers chosen
    by ``FeatureLayer.code`` with the option ``selection_key`` (``--level``;
    ``network`` for the CZ survey control networks; one code may name
    several layers), ``all`` = every layer. ``order_field``: ArcGIS
    ``orderByFields`` of the pages. ``drop_fields``: fields whose value is
    the moment of the response (EGiB ``DATA``) - kept out of the GeoPackage,
    reported in the sidecar. ``choice``: the option values selecting this
    channel when a product has one service per value (ADR-043:
    ``(("network", "gravity"),)``). ``timeout``: seconds of one request of
    a service slower than the default of the orchestrator (OGC API Features
    of GUGiK PRNG: 78-95 s per page of items, measured 2026-10-16); ``None`` =
    the default. ``area_omitted``: the source layers an area result leaves
    out on purpose and where they are (PRG census districts: the service
    answers an area in minutes, the national file has them) - the text of
    the ``Info`` (``AREA_OMITTED``) of every area request of the channel.
    ``response_note``: the measured answer time of a slow service, the text
    of the ``Info`` (``SLOW_SOURCE``) right before the request of an area
    (``None``: a usual service).
    """

    protocol: Literal["wfs", "arcgis", "ogcapi"]
    native_crs: str
    axis_order: Literal["xy", "yx"]
    page_size: int
    layers: tuple[FeatureLayer, ...]
    selection: Literal["level", "all"]
    order_field: str | None = None
    drop_fields: tuple[str, ...] = ()
    choice: tuple[tuple[str, str], ...] = ()
    selection_key: str = "level"
    timeout: int | None = None
    area_omitted: str | None = None
    response_note: str | None = None


@dataclass(frozen=True)
class AtomFilesParams:
    """Engine ``atom_files`` (ADR-042 D12): files listed by an ATOM feed.

    ``service_feed`` lists one entry per dataset, each linking its dataset
    feed, whose entries link the files. ``entry_pattern`` is searched in the
    dataset feed id of a service entry: its named group ``sheet`` keys the
    index (one dataset per SM5 sheet), ``woj`` keys it by the TERYT code of a
    voivodeship (one dataset per voivodeship: GUGiK NMT 100 m; an area is the
    files of its voivodeships), ``year`` is the release in the file name;
    without ``sheet``/``woj`` the feed has exactly one dataset. ``crs``: EPSG
    codes of the CRS categories of the files of one dataset (a national file
    in several CRSs); ``()`` = one file per dataset. ``members``: pairs (ZIP
    member suffix, stored suffix), the longest suffix matching first; ``()``
    = the ZIP is stored 1:1. ``segment_tokens``: content tokens of the
    storage segment; the EPSG number of the chosen file is appended when the
    dataset has several CRSs. ``choice``: the option values selecting this
    channel when a product publishes one feed per value (ADR-043:
    ``(("format", "GPKG"),)``). ``force_https``: the feeds link their
    dataset feeds and files with ``http://`` while the same host answers
    over ``https`` (GUGiK ATOM, measured 2026-10-15/16): the links are
    followed over ``https``.
    """

    service_feed: str
    entry_pattern: str
    crs: tuple[str, ...] = ()
    members: tuple[tuple[str, str], ...] = ()
    segment_tokens: tuple[str, ...] = ()
    choice: tuple[tuple[str, str], ...] = ()
    force_https: bool = False


@dataclass(frozen=True)
class ArchiveLayersParams:
    """Layers of an area read from the national archive of a source (ADR-059).

    The archive is the file of the descriptor's national channel
    (``UnitPackageParams(unit="country")``, exactly one): its local version, or
    one download into its slot. ``layers``: one ``FeatureLayer`` per layer of
    the vector dataset in the archive - ``code`` = the group the option
    ``layers`` chooses (a feature dataset of a File Geodatabase), ``source`` =
    the layer name in the dataset, ``name`` = the GeoPackage layer and
    ``id_field`` = its identifier (FID) column. ``native_crs``: the CRS written
    to the GeoPackage; every layer must be in its projection (nothing is
    reprojected). ``area_omitted``: the text of the ``Info`` (``AREA_OMITTED``)
    of every area request: what the area result leaves out and where it is.
    """

    native_crs: str
    layers: tuple[FeatureLayer, ...]
    area_omitted: str | None = None


def layer_groups_token(codes: Iterable[str]) -> str:
    """Return the segment token of a choice of layer groups (ADR-059 decision 5).

    The codes of ``ArchiveLayersParams.layers`` chosen by ``layers``: sorted,
    lowercase, ``_`` written as ``-``, joined by ``-`` (``PGW_WP`` and ``SIG``:
    ``pgw-wp-sig``). The writer names the segment with it and the read API of the
    store knows the segment by it.
    """
    return "-".join(sorted(code.lower().replace("_", "-") for code in codes))


@dataclass(frozen=True)
class ReleaseFile:
    """One file a release of a published data set holds in its ZIP (ADR-062).

    ``theme`` names the file in the store, unit ``<country>_<theme>`` of the
    national files (``pl_catchments``); ``pattern`` is a regular expression
    searched in the path of every ZIP member - the file is the one member it
    matches, whatever the root directory of the release (``CAMELS_PL_2.1/``).
    """

    theme: str
    pattern: str


@dataclass(frozen=True)
class ReleaseMember:
    """What a release holds for one ``ReleaseFile``, as checked when it was added.

    ``path`` is the member in the ZIP, ``size`` its unpacked bytes, ``crc32`` the
    CRC of the central directory (eight lower-case hexadecimal digits) and
    ``sha256`` the SHA-256 of its unpacked bytes. ``companions``: the members that
    make one file with it, each beside it in the ZIP under its name with another
    extension (the ``.shx``, ``.dbf``, ``.prj`` and ``.cpg`` of a shapefile, ADR-076).
    """

    theme: str
    path: str
    size: int
    crc32: str
    sha256: str
    companions: tuple["ReleaseMember", ...] = ()

    @property
    def digests(self) -> tuple[str, ...]:
        """The SHA-256 of the member and of each companion: the content of the file."""
        return (self.sha256, *(member.sha256 for member in self.companions))


@dataclass(frozen=True)
class DatasetRelease:
    """One release of a published data set that the registry knows (ADR-062).

    ``version`` as the publisher writes it (``2.1.0``), ``record`` the id of its
    record (Zenodo), ``doi`` the DOI of this release (never the concept DOI),
    ``published`` the date of the record (``YYYY-MM-DD``), ``url`` the ZIP of the
    release and ``size`` its bytes. ``members``: one ``ReleaseMember`` per
    ``ReleaseFilesParams.files``. ``refusal``: why a known release is not read
    (its layout or licence differs; a catalog message naming it), ``None`` for a
    supported release, which has every member.
    """

    version: str
    record: str
    doi: str
    published: str
    url: str
    size: int
    members: tuple[ReleaseMember, ...] = ()
    refusal: str | None = None

    def member(self, theme: str) -> ReleaseMember:
        """Return the member of the file ``theme`` (``KeyError`` when absent)."""
        for member in self.members:
            if member.theme == theme:
                return member
        raise KeyError(theme)


@dataclass(frozen=True)
class ReleaseFilesParams:
    """Engine ``release_files``: files of the releases of a published data set.

    The files (``files``) are read out of the ZIP of a release by HTTP range
    requests (its central directory, then the member), the whole ZIP being the
    fallback, and kept as published. ``releases``: every release the registry
    knows, oldest first - the newest supported one is the default, a refused one
    is an error naming it, and an unknown version is refused (a new release is a
    registry change, after its layout is checked). ``dataset`` names the data set
    in messages, ``concept`` is the record that resolves to the newest release
    (its API address) and ``concept_doi`` its DOI: they only tell that a newer
    release exists (a notice), never which one is read. ``lines``: the codes of
    the provider lines and the terms lines of the files (DEV §20; ``L`` names the
    release).
    """

    dataset: str
    files: tuple[ReleaseFile, ...]
    releases: tuple[DatasetRelease, ...]
    concept: str
    concept_doi: str
    lines: tuple[str, ...] = ()


ChannelParams = (
    UnitPackageParams
    | FeatureBBoxParams
    | AtomFilesParams
    | ArchiveLayersParams
    | ReleaseFilesParams
    | WcsCutoutParams
    | SheetIndexParams
)


@dataclass(frozen=True)
class LicenseInfo:
    """License and ready-made attribution text for a source.

    ``attribution`` is the text of the source (``list-sources``, the ``sources`` of a
    plan). ``line`` is the code of the line of Nogat DEV §20 that the data of the
    source carry, ``G`` (GUGiK), ``SG`` (ISRIC SoilGrids) or ``Z`` (ČÚZK), and the
    sidecar of a file carries that line filled (``kartograf.attribution``, ADR-064);
    ``None`` for a source the table of provider lines holds no row for. Neither
    written into a document (``license`` keeps ``{id, attribution, url}``) nor
    compared, so a licence read back from a plan equals the registry's.
    """

    id: str  # e.g. "CC-BY-4.0", "PL-PGiK-40a", "dl-de/by-2-0"
    attribution: str  # ready-made attribution text
    url: str = ""
    line: str | None = field(default=None, compare=False, metadata={"json": False})


@dataclass(frozen=True)
class AccessChannel:
    """One access channel to a source (transport + CRSs + capabilities)."""

    transport: TransportKind
    horizontal_crs: str  # "EPSG:2180", "EPSG:5514", ...
    vertical_crs_options: tuple[str, ...] = ()  # () when n/a (orto, landcover)
    # "native" | "ellipsoidal" | "server"; a file whose heights Kartograf converted
    # says "converted" in its sidecar instead (``build_metadata``)
    vertical_source: str = "native"
    capabilities: frozenset[str] = frozenset()
    # {"bbox_raster","bbox_vector","sheet_files","area_files","admin_unit_files",
    #  "archive_unit_files","country_files","region_files"}; ``region_files`` is the
    # file of a region of a sea product (ADR-067); the sidecar of a collection file
    # reads the CRSs from the first channel of the capability naming its
    # channel (``build_metadata(capability=)``): a capability no other channel
    # of the descriptor has, or one shared by channels of one kind with the
    # same CRSs (ADR-043: one WFS service per network; the WCS cutout channels
    # of one descriptor share ``bbox_raster``; the sidecar names the service in
    # ``extra.source``)
    notes: str = ""
    endpoint: str = ""
    # Channel URL for descriptor-driven engines (stage 1: CuzkClient; ADR-042:
    # the service of a feature_bbox channel, the directory of unit packages, the
    # WCS service of a cutout channel).
    # PL sheet entries: "" - the provider constants remain the source of truth.
    update_signal: SignalKind = "none"
    # Freshness signal of THIS channel (one dataset may have several, e.g.
    # CZ DMR 4G: SM5 files with ETag, exportImage without a content signal).
    params: ChannelParams | None = None
    # Typed configuration of a collection engine (ADR-042 D1) or of a provider
    # cutout (``WcsCutoutParams``, D14); None = the channel is driven by a
    # provider alone.


@dataclass(frozen=True)
class SourceDescriptor:
    """Full description of one dataset."""

    key: str  # "pl.gugik.nmt_1m"
    country: str  # "PL" | "CZ" | "EU" | "GLOBAL" (later "DE","SK")
    product: str  # "nmt" | "nmpt" | "orto" | "laz" | "landcover" | "soil"
    name: str  # human-readable dataset name
    provider_name: str  # "GUGiK", "CUZK", ...
    channels: tuple[AccessChannel, ...]
    # Segment template {system}/{vcrs} (ADR-026); land cover and collections: a
    # prefix completed by content tokens (download.storage.content_segment,
    # spec 3.4, ADR-042 D8)
    storage_subdir: str
    default_extension: str
    license: LicenseInfo
    resolution: str | None = None
    auth: str = "none"  # "none" | "clms_oauth"
    # Variants stored by this descriptor (ADR-041, kartograf.sources.variants):
    # PL NMT/NMPT one per height system of the (product, format, resolution).
    variants: tuple["ProductVariant", ...] = ()

    @property
    def provider(self) -> str:
        """The id of the provider, the second part of the key in capitals (DAT-2.3)."""
        return self.key.split(".")[1].upper()

    def resolve_subdir(
        self, *, system: str | None = None, vertical_crs: str | None = None
    ) -> str:
        """Fill in the ``storage_subdir`` template (placeholders {system}, {vcrs}).

        ``str.replace``, not ``str.format`` - partial filling is legal
        ({system} may be left to be resolved later, per sheet code, in
        FileStorage). A dimension absent from the template = no-op (orto ignores
        vcrs). The "no braces left in the segment" validation is done by the
        final caller (FileStorage) - ADR-026.

        ``None`` still means "fill in later" (allowed), but an empty string
        (or whitespace only) is a caller error, not a missing dimension - without
        this check it produced a silent, dangling storage segment (e.g.
        `nmt/pl_1992_1m_`, review max 2026-08-30, finding 7).
        """
        for name, value in (("system", system), ("vcrs", vertical_crs)):
            if value is not None and not value.strip():
                raise ValidationError(
                    message(
                        "sources.empty_segment_dimension",
                        name=name,
                        source_key=self.key,
                    )
                )
        subdir = self.storage_subdir
        if system is not None:
            subdir = subdir.replace("{system}", system)
        if vertical_crs is not None:
            subdir = subdir.replace("{vcrs}", vertical_crs.lower())
        return subdir


@dataclass(frozen=True)
class CountryProfile:
    """Country profile: rough extent (for ``--country auto``)."""

    code: str  # "PL"
    name: str
    extent_wgs84: BBox
