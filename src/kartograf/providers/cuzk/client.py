"""
CuzkClient — CUZK source engine: ArcGIS REST (exportImage, query) + openzu files.

The first descriptor-driven engine (ADR-022/ADR-023): the methods are generic,
parameterized by endpoint; the client knows no sheet codes, products or sidecars.
Retry/backoff and atomic write come from transport/http.py.
"""

import math
import os
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import rasterio
import requests
from rasterio.crs import CRS
from rasterio.transform import from_origin

from kartograf.core.bbox import BBox
from kartograf.exceptions import DownloadError, ValidationError
from kartograf.messages import message, reason
from kartograf.transport.chunks import (
    Chunk,
    ChunkLimits,
    align_bbox,
    fetch_chunks,
    plan_chunks,
)
from kartograf.transport.http import download_to, get_with_retry, make_session

_TIFF_MAGIC = (b"II*\x00", b"MM\x00*")
# ArcGIS answers a service it does not have with 404 ("Service not found"): the HTTP
# status of an image, the ``error.code`` of a JSON answer sent with HTTP 200.
_GONE = 404
# How far the grid of an answer may lie from the grid asked for, in pixels. The service
# answers with the asked extent to about 1e-13 of a pixel.
_ANSWER_TOL_PX = 0.01


def wkid(crs: str) -> str:
    """'EPSG:5514' -> '5514' (ArcGIS accepts a bare wkid)."""
    return crs.split(":", 1)[1] if ":" in crs else crs


class CuzkClient:
    """CUZK transport: ArcGIS REST queries and openzu file downloads."""

    MAX_EXPORT_WIDTH = 15000
    MAX_EXPORT_HEIGHT = 4100
    # Probes of 2026-09-29: 7.5 Mpx OK, 8.38 Mpx HTTP 500 regardless of
    # shape. The budget leaves a margin against this limit and the 60 s timeout.
    MAX_EXPORT_PIXELS = 4_000_000
    QUERY_PAGE_SIZE = 2000  # maxRecordCount of CUZK services (confirmed in Task 1)

    def __init__(self, session: requests.Session | None = None, timeout: int = 60):
        self._session = session or make_session()
        self._timeout = timeout
        self._offsets: dict[str, tuple[float, float]] = {}

    def query(
        self,
        endpoint: str,
        layer: int,
        *,
        bbox: BBox | None = None,
        where: str | None = None,
        out_fields: str = "*",
        out_sr: str | None = None,
        return_geometry: bool = True,
    ) -> list[dict[str, Any]]:
        """GET {endpoint}/{layer}/query (f=json) with resultOffset pagination.

        ``return_geometry=False`` asks for attributes only (``returnGeometry=false``).
        """
        url = f"{endpoint}/{layer}/query"
        features: list[dict[str, Any]] = []
        offset = 0
        while True:
            params: dict[str, str] = {
                "f": "json",
                "outFields": out_fields,
                "returnGeometry": "true" if return_geometry else "false",
                "resultOffset": str(offset),
                "resultRecordCount": str(self.QUERY_PAGE_SIZE),
            }
            if where is not None:
                params["where"] = where
            if bbox is not None:
                params["geometry"] = (
                    f"{bbox.min_x},{bbox.min_y},{bbox.max_x},{bbox.max_y}"
                )
                params["geometryType"] = "esriGeometryEnvelope"
                params["inSR"] = wkid(bbox.crs)
                params["spatialRel"] = "esriSpatialRelIntersects"
            if out_sr is not None:
                params["outSR"] = wkid(out_sr)
            # Network/429/5xx are retried (3 attempts, Retry-After), 4xx fails
            # at once — the shared transport/http.py policy (review N5). A
            # content (JSON) error is not retried.
            response = get_with_retry(
                self._session,
                url,
                timeout=self._timeout,
                params=params,
                description=message("providers.query_description", url=url),
            )
            try:
                data = response.json()
            except ValueError as e:
                raise DownloadError(
                    message("providers.query_failed", url=url, error=reason(e))
                ) from e
            if "error" in data:
                error = data["error"]
                if isinstance(error, dict) and error.get("code") == _GONE:
                    raise DownloadError(message("providers.service_gone", url=endpoint))
                raise DownloadError(
                    message("providers.arcgis_error", url=url, data_error=error)
                )
            page = data.get("features", [])
            features.extend(page)
            if data.get("exceededTransferLimit") and page:
                offset += len(page)
                continue
            return features

    def fetch_file(
        self,
        url: str,
        output_path: Path,
        *,
        unzip_single: str | None = None,
        on_response: Callable[[requests.Response], None] | None = None,
    ) -> Path:
        """Download a file, optionally extracting the single file inside its ZIP.

        With unzip_single extract the only file with that
        extension (+ the accompanying .tfw), write atomically (both files
        together or neither), delete the ZIP. Any extraction error =>
        DownloadError, leaving no partial results on disk.

        ``on_response`` receives the HTTP response of the source file (ZIP
        when extracting one), not the unpacked TIFF.
        """
        output_path = Path(output_path)
        if unzip_single is None:
            return download_to(
                self._session,
                url,
                output_path,
                timeout=self._timeout,
                on_response=on_response,
            )

        zip_path = output_path.with_name(
            f"{output_path.name}.{os.getpid()}_{threading.get_ident()}.zip"
        )
        download_to(
            self._session,
            url,
            zip_path,
            timeout=self._timeout,
            on_response=on_response,
        )
        try:
            _extract_zip_pair(zip_path, output_path, unzip_single, url)
        finally:
            zip_path.unlink(missing_ok=True)
        return output_path

    def export_image(
        self,
        endpoint: str,
        bbox: BBox,
        *,
        pixel_size: float,
        image_sr: str,
        no_data: float = -9999.0,
        cells_on_multiples: bool = False,
        output_path: Path,
    ) -> Path:
        """float32 GeoTIFF from {endpoint}/exportImage; tiled above the limit.

        ``bbox`` is in ``image_sr``: a service never reprojects for Kartograf (ADR-024).
        ``cells_on_multiples``: the cells of the model lie on whole multiples of the
        pixel, so a service whose grid does not is displaced by the difference
        (`cell_offset`); it is asked that much beside, and the answer is put back.

        no_data is NEVER omitted (the area outside CZ would be filled with
        unmarked zeros — research 2026-08-10/11, Task 1 step 4).

        The CRS returned by exportImage is useless for reprojection
        (`to_epsg()` gives None both for 5514 — LOCAL_CS, and for 3045 — a
        mismatched PROJCS with "(N-E)" axes vs the E-N declaration;
        reconnaissance Task 1, steps 4-5), so every answer gets the declared
        image_sr and the exact grid that was asked for (``_georeference``).
        """
        output_path = Path(output_path)
        # NW anchor and an integer pixel count, shared by a single export,
        # chunks and the mosaic (transport/chunks.py, ADR-034). An unaligned bbox
        # changed the pixel size.
        aligned, width_px, height_px = align_bbox(bbox, pixel_size)
        limits = ChunkLimits(
            self.MAX_EXPORT_WIDTH, self.MAX_EXPORT_HEIGHT, self.MAX_EXPORT_PIXELS
        )
        chunks = plan_chunks(aligned, width_px, height_px, pixel_size, limits)
        if wkid(aligned.crs) != wkid(image_sr):
            raise ValidationError(
                message(
                    "providers.export_tiling_crs_mismatch",
                    crs=aligned.crs,
                    image_sr=image_sr,
                )
            )

        offset = (0.0, 0.0)
        if cells_on_multiples:
            offset = self.cell_offset(endpoint, pixel_size)

        def fetch(chunk: Chunk, path: Path) -> None:
            asked = BBox(
                chunk.bbox.min_x + offset[0],
                chunk.bbox.min_y + offset[1],
                chunk.bbox.max_x + offset[0],
                chunk.bbox.max_y + offset[1],
                chunk.bbox.crs,
            )
            self._export_single(
                endpoint, asked, chunk.width, chunk.height, image_sr, no_data, path
            )
            _georeference(path, chunk, asked, pixel_size, image_sr)

        fetch_chunks(chunks, aligned, output_path, fetch, nodata=no_data)
        return output_path

    def cell_offset(self, endpoint: str, pixel_size: float) -> tuple[float, float]:
        """How far the grid of a service lies from whole multiples of the pixel [m].

        CUZK publishes the cells of DMR 4G and DMP OK on whole multiples of the pixel.
        Their image services hold the same values, each under a position beside its own:
        0.645 m west and 1.119 m south for DMR 4G, 0.145 m and 0.119 m for DMP OK
        (2026-12-29: asked that much beside, they equal the sheet files bit for bit).
        The origin is read from the service (``extent``), so a service CUZK puts right
        needs no change here.
        """
        if endpoint not in self._offsets:
            try:
                response = get_with_retry(
                    self._session,
                    endpoint,
                    timeout=self._timeout,
                    params={"f": "json"},
                    description=message("providers.query_description", url=endpoint),
                )
                data = response.json()
                if isinstance(data.get("error"), dict):
                    if data["error"].get("code") == _GONE:
                        raise DownloadError("", status_code=_GONE)
                    raise DownloadError(
                        message(
                            "providers.arcgis_error",
                            url=endpoint,
                            data_error=data["error"],
                        )
                    )
                extent = data["extent"]
                self._offsets[endpoint] = (
                    math.remainder(float(extent["xmin"]), pixel_size),
                    math.remainder(float(extent["ymax"]), pixel_size),
                )
            except DownloadError as e:
                if e.status_code != _GONE:
                    raise
                raise DownloadError(
                    message("providers.service_gone", url=endpoint), status_code=_GONE
                ) from e
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise DownloadError(
                    message("providers.query_failed", url=endpoint, error=reason(e))
                ) from e
        return self._offsets[endpoint]

    def _export_single(
        self,
        endpoint: str,
        bbox: BBox,
        width_px: int,
        height_px: int,
        image_sr: str,
        no_data: float,
        output_path: Path,
    ) -> None:
        params = {
            "f": "image",
            "format": "tiff",
            "pixelType": "F32",
            "bbox": ",".join(
                format(v, ".12g")
                for v in (bbox.min_x, bbox.min_y, bbox.max_x, bbox.max_y)
            ),
            "bboxSR": wkid(bbox.crs),
            "imageSR": wkid(image_sr),
            "size": f"{width_px},{height_px}",
            "noData": f"{no_data:g}",
            "noDataInterpretation": "esriNoDataMatchAny",
        }
        url = f"{endpoint}/exportImage?{urlencode(params)}"
        try:
            download_to(self._session, url, output_path, timeout=self._timeout)
        except DownloadError as e:
            if e.status_code != _GONE:
                raise
            raise DownloadError(
                message("providers.service_gone", url=endpoint), status_code=_GONE
            ) from e
        with open(output_path, "rb") as f:
            head = f.read(4)
        if head not in _TIFF_MAGIC:
            with open(output_path, "rb") as f:
                snippet = f.read(500)
            output_path.unlink(missing_ok=True)
            raise DownloadError(
                message("providers.export_not_tiff", snippet=snippet[:200], url=url)
            )


def _georeference(
    output_path: Path, chunk: Chunk, asked: BBox, pixel_size: float, image_sr: str
) -> None:
    """Write the grid of ``chunk`` and the declared image_sr into an answer.

    The service names the extent it was asked for with noise in the last digits, so the
    pixels of two answers differ by about 1e-13 and could not be stitched. An answer on
    another grid than ``asked`` is an error, not a raster in the wrong place.

    The CUZK exportImage returns a GeoTIFF whose CRS is useless for
    reprojection by GDAL/rasterio: `to_epsg()` gives None both for
    5514 (written as LOCAL_CS, not PROJCS) and for 3045
    (PROJCS with a correct AUTHORITY, but "(N-E)" axes inconsistent with the
    Easting/Northing declaration — GDAL does not match the EPSG code).
    The step runs unconditionally, because the server ALREADY sets the
    `nodata` tag correctly (reconnaissance Task 1, step 4) — there is no
    need to add it.
    """
    try:
        with rasterio.open(output_path, "r+") as ds:
            got = (ds.width, ds.height, *ds.bounds)
            sides = (asked.min_x, asked.min_y, asked.max_x, asked.max_y)
            wanted = (chunk.width, chunk.height, *sides)
            if any(
                abs(a - b) > _ANSWER_TOL_PX * pixel_size
                for a, b in zip(got, wanted, strict=True)
            ):
                raise DownloadError(
                    message("providers.export_other_grid", got=got, wanted=wanted)
                )
            ds.transform = from_origin(
                chunk.bbox.min_x, chunk.bbox.max_y, pixel_size, pixel_size
            )
            ds.crs = CRS.from_epsg(int(wkid(image_sr)))
    except DownloadError:
        output_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        output_path.unlink(missing_ok=True)
        raise DownloadError(
            message(
                "providers.crs_overwrite_failed",
                image_sr=image_sr,
                output_path=output_path,
                error=reason(e),
            )
        ) from e


def _extract_zip_pair(
    zip_path: Path, output_path: Path, unzip_single: str, url: str
) -> None:
    """Extract exactly 1 file from zip_path to output_path.

    The file has the extension unzip_single (+ the optional accompanying .tfw).

    Both files are first unpacked to temporary locations; only when ALL
    extractions succeed are they committed (os.replace) together.
    Any error at any stage (corrupt ZIP, wrong number of matches, IO,
    unsupported compression, encrypted member, commit error) maps to
    DownloadError, and any already written temporary/result files are
    cleaned up — no partial .tif and no orphaned .tfw is left on disk.
    """
    tfw_path = output_path.with_suffix(".tfw")
    tmp_main = output_path.with_name(
        f"{output_path.name}.{os.getpid()}_{threading.get_ident()}.tmp"
    )
    tmp_tfw = tfw_path.with_name(
        f"{tfw_path.name}.{os.getpid()}_{threading.get_ident()}.tmp"
    )
    has_tfw = False
    try:
        with zipfile.ZipFile(zip_path) as zf:
            suffix = unzip_single.lower()
            names = [n for n in zf.namelist() if n.lower().endswith(suffix)]
            if len(names) != 1:
                raise DownloadError(
                    message(
                        "providers.zip_unexpected_file_count",
                        url=url,
                        unzip_single=unzip_single,
                        names_count=len(names),
                    )
                )
            _extract_to(zf, names[0], tmp_main)
            stem = names[0].rsplit(".", 1)[0].lower()
            tfw_member = next(
                (n for n in zf.namelist() if n.lower() == f"{stem}.tfw"), None
            )
            has_tfw = tfw_member is not None
            if tfw_member is not None:
                _extract_to(zf, tfw_member, tmp_tfw)

        # Both extractions ready in tmp -> atomic commit together.
        os.replace(tmp_main, output_path)
        try:
            if has_tfw:
                os.replace(tmp_tfw, tfw_path)
        except OSError:
            output_path.unlink(missing_ok=True)
            raise
    except DownloadError:
        raise
    except zipfile.BadZipFile as e:
        raise DownloadError(
            message("providers.zip_corrupt", url=url, error=reason(e))
        ) from e
    except Exception as e:
        raise DownloadError(
            message("providers.zip_extract_failed", url=url, error=reason(e))
        ) from e
    finally:
        tmp_main.unlink(missing_ok=True)
        tmp_tfw.unlink(missing_ok=True)


def _extract_to(zf: zipfile.ZipFile, member: str, target: Path) -> None:
    """Extract a ZIP member to target (no commit/rename — the caller does it)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(member) as src, open(target, "wb") as dst:
        while chunk := src.read(1_048_576):
            dst.write(chunk)
