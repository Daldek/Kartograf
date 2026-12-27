"""
PL image cutouts from GUGiK WCS in the versioned store (ADR-042 D14, ADR-044).

``download_image_cutout`` / ``check_image_cutout`` (Z2 pair; ``download_data``
with ``product="orto"`` or ``"true-orto"`` and ``cutout=True``): one RGB
GeoTIFF of an area from the Standard or High WCS coverage of ``pl.gugik.orto``
(``coverage``) with the chosen pixel (``resolution``, label K2), in EPSG:2180
only - the image is never resampled locally (no warp; no land mask: pixels
without imagery stay 0,0,0 as the service sends them). A cutout without any
image pixel (every pixel 0,0,0: the true orthophotomap outside its cities,
``high`` outside the 10 cm flights, the sea or an area abroad) is
``NoCoverageError`` and never becomes a version - the service publishes no
cutout extent, so the image is checked after the download. The request is
aligned OUTWARD to multiples of the pixel and fetched by the image provider
(``SCALEFACTOR``, chunks within the channel budget counted in coverage
pixels, stitched without resampling). The true orthophotomap
(``product="true-orto"``, plan E1) has one WCS channel (0.05 m coverage,
``pl.gugik.true_orto``) and takes no ``coverage``.

The standard path ``<output>/orto/pl_1992_<coverage>_<res>/bbox/<coords>.tif``
(coords of the aligned grid in EPSG:2180; true orthophotomap:
``true-orto/pl_1992_<res>``) links to an immutable version in
``versions/bbox/``. The channel has no freshness signal (``none``): a local
version is used without any request and ``update="force"`` downloads again
(the same bytes = ``unchanged``; a repeated request gives the same bytes).

Measured live 2026-10-16 (``tests/fixtures/pl/orto_wcs/README.md``): the
server resamples every request within its own extent, so a result stitched
from chunks is NOT bit-identical to one request of the whole area (it is for
NMT, ADR-034) - every chunk is an exact server answer copied 1:1. Chunks have
even sizes (``GugikWcsMixin.plan_wcs_chunks``): an odd number of 0.25 m
pixels is a fractional number of coverage pixels, which the server answers
with a wrong grid or HTTP 400.

Example::

    from kartograf import BBox, download_image_cutout

    result = download_image_cutout(
        product="orto", bbox=BBox(566000, 243000, 566200, 243200, "EPSG:2180"),
        horizontal_crs="EPSG:2180", root="./data",
        coverage="standard", resolution="0.25m",
    )
    print(result.file.path)
"""

import shutil
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import numpy as np
import rasterio
from rasterio.errors import RasterioError

from kartograf.cache.metadata import MetadataCache
from kartograf.core.bbox import BBox, bbox_coords
from kartograf.download.area import bbox_to_2180
from kartograf.download.cutout import kept_parts
from kartograf.download.fetch import (
    FileSlot,
    UpdateMode,
    VersionedFile,
    fetch_version,
    inspect_version,
    local_only,
    validate_update,
)
from kartograf.download.plan import (
    PlanItem,
    Track,
    UpdatePlan,
    new_plan,
    refusal_plan,
    require_store,
    select_planned,
    store_id,
)
from kartograf.download.storage import bbox_slot, token_segment
from kartograf.download.versions import ContentDigest, VersionRef
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.messages import message, reason
from kartograf.notices import CUTOUT_SIZE, Notice, NoticeSink
from kartograf.output import preflight, writing
from kartograf.providers.pl.gugik_orto import (
    ORTO_KEY,
    GugikImageProvider,
    GugikOrtoProvider,
    OrtoCoverage,
    coverage_choices,
    cutout_choice_error,
    cutout_resolution_labels,
    image_source,
    wcs_cutout_channel,
    wcs_cutout_channels,
)
from kartograf.sources.descriptor import AccessChannel, WcsCutoutParams
from kartograf.sources.registry import PL_1992_CRS, get_source
from kartograf.sources.variants import parse_resolution
from kartograf.transport.chunks import GridSpec, align_bbox

# The only CRS of the cutout: the service grid, never resampled locally.
ORTO_CUTOUT_CRS = PL_1992_CRS
# ``--cutout`` with ``--product orto`` outside PL (validation text).
ORTO_CUTOUT_PL_ONLY = message("cutouts.orto_cutout_pl_only")
_TRACK: Track = "pl_cutout"
# Bytes per pixel of the result: 3 bands uint8 (RGB).
_RGB_BYTES = 3
# Grid tolerance of the checked result, in pixels (server transforms deviate
# by ~1e-9 px from the requested grid).
_GRID_TOL_PX = 1e-6


def orto_cutout_error(
    *, key: str, coverage: object, resolution: object, horizontal_crs: object
) -> ValidationError | None:
    """Return the error of the cutout choice of image source ``key``.

    ``None`` = valid.

    Texts name the CLI flags (``download_data`` passes them 1:1); the coverages
    and pixels are listed from the registry; ``option`` and
    ``allowed`` name the argument and its values.
    """
    error = cutout_choice_error(key, coverage, resolution)
    if error is not None:
        return error
    product = get_source(key).product
    if horizontal_crs is None:
        return ValidationError(
            message(
                "cutouts.orto_cutout_crs_required",
                product=product,
                orto_cutout_crs=ORTO_CUTOUT_CRS,
            ),
            option="horizontal_crs",
            allowed=(ORTO_CUTOUT_CRS,),
            reason="missing_option",
        )
    if horizontal_crs != ORTO_CUTOUT_CRS:
        return ValidationError(
            message(
                "cutouts.orto_cutout_crs_unsupported",
                horizontal_crs=horizontal_crs,
                product=product,
                orto_cutout_crs=ORTO_CUTOUT_CRS,
            ),
            option="horizontal_crs",
            allowed=(ORTO_CUTOUT_CRS,),
        )
    return None


def orto_coverage_choices() -> str:
    """Return the ``--coverage`` values of the orthophotomap cutout.

    ``--help`` of the CLI, which imports no providers, Z1.
    """
    return coverage_choices(ORTO_KEY)


def cutout_resolution_choices(products: tuple[str, ...]) -> str:
    """Return the cutout pixels of every cutout channel of the image ``products``.

    Format ``orto standard: 0.1m, ...; true-orto: 0.05m, ...`` in registry order
    (``--resolution`` in ``--help``).
    """
    parts = []
    for product in products:
        source = image_source(product)
        channels = wcs_cutout_channels(source.key) if source is not None else ()
        for channel in channels:
            assert source is not None  # channels of a source
            params = channel.params
            assert isinstance(params, WcsCutoutParams)  # wcs_cutout_channels
            coverage = params.variant if len(channels) > 1 else None
            labels = cutout_resolution_labels(source.key, coverage)
            name = f"{product} {coverage}" if coverage is not None else product
            parts.append(f"{name}: {', '.join(labels)}")
    return "; ".join(parts)


@dataclass(frozen=True)
class ImageCutoutResult:
    """Versioned image cutout (orthophotomap, true orthophotomap) and its data notices.

    ``file`` is ``None`` only when a plan skips the cutout and nothing is
    available locally; otherwise it points to the standard bbox link.
    ``stale``: plan positions changed since the plan. ``notices``:
    ``CUTOUT_SIZE`` (several WCS requests or >= 1 GiB, before the first
    request).
    """

    file: VersionedFile | None
    stale: tuple[PlanItem, ...] = ()
    notices: tuple[Notice, ...] = ()


@dataclass(frozen=True)
class _OrtoCutout:
    """A prepared cutout: the source, the choice, the aligned result grid and its slot.

    ``coverage`` ``None``: the one channel of the source.
    """

    key: str
    coverage: str | None
    resolution: str
    channel: AccessChannel
    grid: BBox
    width: int
    height: int
    slot: FileSlot

    @property
    def estimated_bytes(self) -> int:
        """Size of the uncompressed RGB result (bytes)."""
        return self.width * self.height * _RGB_BYTES

    @property
    def variant(self) -> str:
        """Name of the WCS channel in messages (``standard``, ``true``)."""
        params = self.channel.params
        assert isinstance(params, WcsCutoutParams)  # wcs_cutout_channel
        return params.variant


def _prepare(
    bbox: BBox,
    *,
    key: str,
    horizontal_crs: str,
    root: str | Path,
    coverage: str | None,
    resolution: str,
) -> _OrtoCutout:
    """Validate the choice and fix the result grid, without network access.

    Raises ``ValidationError`` for an invalid bbox or choice and
    ``TransformError`` when a bbox in a Czech CRS has no safe pinned
    operation to EPSG:2180.
    """
    # local import: options imports this module
    from kartograf.download.options import validate_request_bbox

    bbox = validate_request_bbox(bbox)
    error = orto_cutout_error(
        key=key,
        coverage=coverage,
        resolution=resolution,
        horizontal_crs=horizontal_crs,
    )
    if error is not None:
        raise error
    step = parse_resolution(resolution)
    assert step is not None  # a label of the channel (orto_cutout_error)
    pixel = float(step)
    aligned, width, height = align_bbox(bbox_to_2180(bbox), pixel, GridSpec(pixel))
    # the exact multiples of the pixel (float steps add ~1e-11 m of noise)
    min_x, min_y, max_x, max_y = (
        float(round(Decimal(repr(v)) / step) * step)
        for v in (aligned.min_x, aligned.min_y, aligned.max_x, aligned.max_y)
    )
    grid = BBox(min_x, min_y, max_x, max_y, aligned.crs)
    # one channel: its segment names the product (true-orto/pl_1992_<res>)
    tokens = (resolution,) if coverage is None else (coverage, resolution)
    segment = token_segment(get_source(key).resolve_subdir(system="1992"), tokens)
    return _OrtoCutout(
        key=key,
        coverage=coverage,
        resolution=resolution,
        channel=wcs_cutout_channel(key, coverage),
        grid=grid,
        width=width,
        height=height,
        slot=bbox_slot(root, segment, grid, ".tif"),
    )


def _cutout_provider(cutout: _OrtoCutout) -> GugikImageProvider:
    """Return the provider of the cutout's WCS channel and pixel.

    The orthophotomap: the RGB composition.
    """
    if cutout.key == ORTO_KEY:
        return GugikOrtoProvider(
            color=GugikOrtoProvider.DEFAULT_COLOR,
            coverage=cast(OrtoCoverage, cutout.coverage),
            resolution=cutout.resolution,
        )
    return GugikImageProvider(
        cutout.key, coverage=cutout.coverage, resolution=cutout.resolution
    )


def _check_disk_space(cutout: _OrtoCutout, staged: Path) -> None:
    """``ValidationError`` when the store lacks room for the chunks and the result."""
    need = 2 * cutout.estimated_bytes
    probe = staged.parent
    while not probe.exists():
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < need:
        raise ValidationError(
            message(
                "cutouts.orto_disk_space_low",
                need_gib=need / 2**30,
                width=cutout.width,
                height=cutout.height,
                free_gib=free / 2**30,
                probe=probe,
            )
        )


def _check_result(path: Path, cutout: _OrtoCutout) -> None:
    """``DownloadError`` unless ``path`` is an RGB uint8 raster on the cutout grid.

    The service answers a request it cannot honour exactly with another grid
    (``standard_0.25m_odd_3x3.tif`` in the fixtures); such a file never
    becomes a version.
    """
    grid = cutout.grid
    step = (grid.max_x - grid.min_x) / cutout.width
    tol = _GRID_TOL_PX * step
    try:
        with rasterio.open(path) as src:
            t = src.transform
            size = (src.width, src.height)
            bands = (src.count, set(src.dtypes))
            epsg = src.crs.to_epsg() if src.crs is not None else None
    except RasterioError as e:
        raise DownloadError(
            message("cutouts.orto_wcs_unreadable_tiff", error=reason(e))
        ) from e
    problems = []
    if size != (cutout.width, cutout.height):
        problems.append(
            message(
                "cutouts.cutout_size_mismatch",
                width_px=size[0],
                height_px=size[1],
                expected_width=cutout.width,
                expected_height=cutout.height,
            )
        )
    if (
        abs(t.a - step) > tol
        or abs(-t.e - step) > tol
        or abs(t.b) > tol
        or abs(t.d) > tol
    ):
        problems.append(
            message(
                "cutouts.pixel_size_mismatch",
                pixel_width=t.a,
                pixel_height=-t.e,
                step=step,
            )
        )
    if abs(t.c - grid.min_x) > tol or abs(t.f - grid.max_y) > tol:
        problems.append(
            message(
                "cutouts.nw_corner_mismatch",
                origin_x=t.c,
                origin_y=t.f,
                min_x=grid.min_x,
                max_y=grid.max_y,
            )
        )
    if bands != (3, {"uint8"}):
        problems.append(
            message(
                "cutouts.band_layout_mismatch",
                band_count=bands[0],
                dtypes="/".join(sorted(bands[1])),
            )
        )
    if epsg != 2180:
        problems.append(
            message("cutouts.crs_mismatch", epsg=epsg, expected_crs=ORTO_CUTOUT_CRS)
        )
    if problems:
        raise DownloadError(
            message("cutouts.orto_wcs_grid_mismatch", problems="; ".join(problems))
        )


def _has_image(path: Path) -> bool:
    """Whether any pixel of the raster is not 0,0,0 (early exit)."""
    with rasterio.open(path) as src:
        for _, window in src.block_windows(1):
            if np.any(src.read(window=window)):
                return True
    return False


def _no_image_error(cutout: _OrtoCutout) -> NoCoverageError:
    """Build the ``NoCoverageError`` of a cutout whose every pixel is 0,0,0.

    The error carries the reason and the remedy of its WCS channel.
    """
    if cutout.key != ORTO_KEY:
        what = message("cutouts.true_orto_no_coverage")
        remedy = message("cutouts.remedy_change_bbox")
    elif cutout.coverage == "high":
        what = message("cutouts.high_orto_no_coverage")
        remedy = message("cutouts.remedy_bbox_or_standard")
    else:
        what = message("cutouts.orto_no_coverage_area", coverage=cutout.coverage)
        remedy = message("cutouts.remedy_change_bbox")
    return NoCoverageError(
        message("cutouts.cutout_image_all_zero", what=what, remedy=remedy)
    )


def _write_sidecar(
    cutout: _OrtoCutout,
    path: Path,
    provider: GugikImageProvider,
    *,
    version: VersionRef,
    digest: ContentDigest,
    http: dict[str, Any] | None,
    parent_request: dict[str, Any] | None,
) -> None:
    """Write the mandatory, exclusive sidecar of a cutout version.

    ``request`` = the aligned grid and the choice (``coverage`` only where
    the source has several channels); ``extra.source`` = the WCS request
    (endpoint, coverage id, format, ``scalefactor`` when the pixel is not the
    coverage step) and the server composition of flights.
    """
    from kartograf.sources.sidecar import emit_sidecar

    endpoint, coverage_id = provider._wcs_target()
    source: dict[str, Any] = {
        "service": "WCS",
        "endpoint": endpoint,
        "coverage": coverage_id,
        "format": provider.WCS_FORMATS["GTiff"],
    }
    scale = provider._wcs_scale()
    if scale is not None:
        source["scalefactor"] = float(f"{scale:g}")  # the value of the URL
    source["composition"] = "server"
    extra: dict[str, Any] = {}
    if parent_request:
        extra["parent_request"] = parent_request
    extra["source"] = source
    if http is not None:
        extra["http"] = http
    request: dict[str, Any] = {
        "bbox": bbox_coords(cutout.grid),
        "crs": ORTO_CUTOUT_CRS,
    }
    if cutout.coverage is not None:
        request["coverage"] = cutout.coverage
    request["resolution"] = cutout.resolution
    emit_sidecar(
        cutout.key,
        path,
        request=request,
        horizontal_crs=ORTO_CUTOUT_CRS,
        capability="bbox_raster",
        extra=extra,
        digest=(digest.sha256, digest.size_bytes),
        version=version.to_extra(),
        exclusive=True,
    )


def _run(
    cutout: _OrtoCutout,
    *,
    update: UpdateMode | None,
    plan: UpdatePlan | None,
    parent_request: dict[str, Any] | None,
    sink: NoticeSink,
    now: datetime | None = None,
    on_part: Callable[[int, int], None] | None = None,
) -> ImageCutoutResult:
    """Use the local cutout or download a new immutable version.

    A plan executes only its matching missing position (changed ones land in
    ``stale``). A download checks disk space, announces a cutout of several
    requests (or >= 1 GiB) with ``CUTOUT_SIZE`` before the first one, fetches
    into the private staging directory and checks the grid of the result; a
    cutout without any image pixel raises ``NoCoverageError`` before the
    version is stored (``_no_image_error``).
    """
    slot = cutout.slot
    preflight(slot.root, [slot.name])
    signal = cutout.channel.update_signal
    stale: tuple[PlanItem, ...] = ()
    if plan is not None:
        require_store(plan, store_id(slot.root))
        current = inspect_version(
            slot,
            track=_TRACK,
            unit=slot.std.stem,
            signal=signal,
            source=cutout.key,
            fetch=None,
        )
        todo, excluded = select_planned(plan, [current], _TRACK)
        stale = tuple(excluded)
        if not todo:
            return ImageCutoutResult(local_only(slot), stale=stale)

    provider: GugikImageProvider | None = None

    def fetch(staged: Path) -> None:
        nonlocal provider
        provider = _cutout_provider(cutout)
        chunks = len(provider.plan_wcs_chunks(cutout.grid))
        if chunks > 1 or cutout.estimated_bytes >= 2**30:
            sink.emit(
                "info",
                CUTOUT_SIZE,
                message(
                    "cutouts.cutout_size_notice",
                    width=cutout.width,
                    height=cutout.height,
                    size_mib=cutout.estimated_bytes / 2**20,
                    chunks=chunks,
                    variant=cutout.variant,
                    resolution=cutout.resolution,
                ),
            )
        _check_disk_space(cutout, staged)
        grid = cutout.grid
        with kept_parts(update, sink) as parts:
            provider._download_wcs(
                grid,
                staged,
                "GTiff",
                provider.WCS_CUTOUT_READ_TIMEOUT,
                message(
                    "cutouts.orto_cutout_download_label",
                    variant=cutout.variant,
                    resolution=cutout.resolution,
                    min_x=grid.min_x,
                    min_y=grid.min_y,
                    max_x=grid.max_x,
                    max_y=grid.max_y,
                ),
                parts=parts,
                on_part=on_part,
            )
        _check_result(staged, cutout)
        if not _has_image(staged):
            raise _no_image_error(cutout)

    def write_sidecar(
        path: Path,
        version: VersionRef,
        digest: ContentDigest,
        http: dict[str, Any] | None,
    ) -> None:
        assert provider is not None  # fetch ran first
        _write_sidecar(
            cutout,
            path,
            provider,
            version=version,
            digest=digest,
            http=http,
            parent_request=parent_request,
        )

    file = fetch_version(
        slot,
        update,
        signal=signal,
        fetch=fetch,
        version=VersionRef.downloaded(now),
        write_sidecar=write_sidecar,
    )
    return ImageCutoutResult(file, stale=stale)


def _cutout_key(product: str) -> str:
    """Descriptor key of the WCS cutout of an image ``product``."""
    source = image_source(product)
    if source is None or not wcs_cutout_channels(source.key):
        raise ValidationError(message("cutouts.no_wcs_image_cutout", product=product))
    return source.key


def check_image_cutout(
    *,
    product: str,
    bbox: BBox,
    horizontal_crs: str,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    resolution: str,
    coverage: str | None = None,
    cache: MetadataCache | bool = True,
    on_notice: Callable[[Notice], None] | None = None,
) -> UpdatePlan:
    """Build the update plan of ``download_image_cutout``.

    It takes the same arguments as the download and downloads nothing.

    The WCS channel has no remote version signal, so the plan (track
    ``pl_cutout``) reads only the local store: no request is made. ``cache``
    and ``on_notice`` are accepted for symmetry with the download. With
    ``output_dir`` the position is the target of a plain write (``action``,
    ``path``).

    Raises ``ValidationError`` for an invalid choice and ``TransformError``
    when a Czech CRS has no safe pinned operation, exactly as the download.
    """
    del cache, on_notice  # same signature as the download (Z2); unused here
    with writing(output_dir=output_dir, root=root, guard=False) as store:
        cutout = _prepare(
            bbox,
            key=_cutout_key(product),
            horizontal_crs=horizontal_crs,
            root=store,
            coverage=coverage,
            resolution=resolution,
        )
        if (refused := refusal_plan(store)) is not None:
            return refused
        slot = cutout.slot
        item = inspect_version(  # a WCS cutout: built
            slot,
            track=_TRACK,
            unit=slot.std.stem,
            signal=cutout.channel.update_signal,
            source=cutout.key,
            fetch=None,
        )
        return new_plan(store_id(slot.root), (item,))


def download_image_cutout(
    *,
    product: str,
    bbox: BBox,
    horizontal_crs: str,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    resolution: str,
    coverage: str | None = None,
    update: UpdateMode | None = None,
    plan: UpdatePlan | None = None,
    parent_request: dict[str, Any] | None = None,
    cache: MetadataCache | bool = True,
    on_notice: Callable[[Notice], None] | None = None,
    on_part: Callable[[int, int], None] | None = None,
) -> ImageCutoutResult:
    """Download a versioned RGB GeoTIFF of an area from the WCS of a GUGiK image.

    ``product``: ``"orto"`` - the orthophotomap, ``coverage`` ``"standard"``
    (newest orthophotomaps) or ``"high"`` (pixel 10 cm and finer; 0,0,0
    elsewhere), ``resolution`` a label K2 of the channel (``"0.1m"``,
    ``"0.25m"``, ``"0.5m"``, ``"1m"``); ``"true-orto"`` - the true
    orthophotomap, one channel (0.05 m coverage of selected cities:
    ``coverage`` left out; pixels ``"0.05m"``, ``"0.1m"``, ``"0.25m"``,
    ``"0.5m"``, ``"1m"``). ``horizontal_crs``:
    ``"EPSG:2180"`` only (the image is not resampled). ``bbox`` may be in any
    supported CRS (for a geometry pass its envelope); the result grid is
    ``bbox`` in EPSG:2180 aligned OUTWARD to multiples of the pixel. The
    server composes the flights itself (no year choice). Default and
    ``update="upgrade"`` use a local version without a request;
    ``update="force"`` downloads again. ``plan`` (from
    ``check_image_cutout``) downloads only its missing position; a changed
    position lands in ``stale``. ``output_dir`` writes the plain file
    ``bbox_<coords>.tif`` into that directory instead of the store (no sidecar,
    no version; ``update="force"`` replaces an existing file, a conflict stops
    before the first byte; it excludes ``root``, ``update="upgrade"`` and
    ``plan``). ``parent_request`` goes to the sidecar only
    when given. ``cache`` is accepted for symmetry with the other tracks (the
    cutout reads no metadata); ``on_notice`` receives each data notice when
    it is emitted, ``on_part`` the number of each WCS request that is done and
    their count. The parts that came before a failure are kept for 24 hours: the
    same call then asks for the rest.

    Returns
    -------
    ImageCutoutResult
        ``file`` - standard link and version status; ``notices`` -
        ``CUTOUT_SIZE`` (before the first WCS request) and ``CUTOUT_PARTS``.

    Raises
    ------
    ValidationError
        A product without a WCS cutout, an invalid bbox, choice or update
        mode (before any request), or too little disk space on download.
    TransformError
        No safe pinned operation from a Czech CRS of ``bbox`` to EPSG:2180.
    NoCoverageError
        The area has no image pixel (every pixel 0,0,0: the true
        orthophotomap outside the cities of the service, ``high`` outside
        the 10 cm flights, the sea or an area abroad); no version is stored.
    DownloadError
        WCS failure, an error document or a raster off the requested grid;
        no version is committed.
    """
    validate_update(update, check="check_image_cutout")
    with writing(output_dir=output_dir, root=root, update=update, plan=plan) as store:
        cutout = _prepare(
            bbox,
            key=_cutout_key(product),
            horizontal_crs=horizontal_crs,
            root=store,
            coverage=coverage,
            resolution=resolution,
        )
        del cache  # the WCS cutout reads no metadata (symmetry, Z2)
        sink = NoticeSink(on_notice)
        result = _run(
            cutout,
            update=update,
            plan=plan,
            parent_request=parent_request,
            sink=sink,
            on_part=on_part,
        )
    return replace(result, notices=sink.notices)
