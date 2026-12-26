"""
Strict CRS transformation policy.

Four safety rules (each follows from a pitfall measured on 2026-08-10, ADR-022):
1. The Transformer is built ONLY through TransformerGroup(..., allow_ballpark=False,
   always_xy=True) - Transformer.from_crs can silently return the identity.
2. An empty list of operations = TransformUnavailableError, never a fallback.
3. Filter: reject accuracy < 0 (unknown; pyproj encodes it as -1 - 0.0 means
   an EXACT operation and is accepted) and accuracy > policy.min_accuracy_m;
   then pin the datum step for CRSs shared between countries and probe
   a control point (inf/NaN => the operation is rejected - the case of a
   foreign country's grid). Of the rest, pick the best accuracy. The one
   exception to "unknown is rejected": two CRSs that differ only in the axis
   order of a geographic CRS (``OGC:CRS84``, ``EPSG:4326``) - the operation is
   an axis swap, which ``always_xy`` makes the identity, exact whatever
   accuracy PROJ reports for it (0 in PROJ 9.5.1, -1 in 9.8.1).
4. Every transformation result passes an isfinite check; otherwise TransformError.

The policy applies to NEW code (stage 1+); migration of the existing pyproj calls in
core/geometry.py, core/sheet_parser.py, core/parser_2000.py, providers/corine.py
and providers/soilgrids.py is deferred (stage 0 spec, section "Out of scope").
"""

import contextlib
import threading
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, overload

import numpy as np
import numpy.typing as npt
from pyproj import CRS, Transformer, network
from pyproj.exceptions import CRSError
from pyproj.transformer import TransformerGroup

from kartograf.exceptions import KartografError
from kartograf.messages import message

# Coordinate arrays accepted by ``PinnedTransform.transform`` (any float dtype;
# pyproj returns float64).
_FloatArray = npt.NDArray[np.floating[Any]]


class TransformError(KartografError):
    """Coordinate transformation error (e.g. an infinite result)."""

    code = "calculation_error"
    reason = "transform_failed"


class TransformUnavailableError(TransformError):
    """No safe transformation operation for the CRS pair.

    Attributes
    ----------
    rejected : list[tuple[str, str]]
        Operations considered and the reason each was rejected.
    remedy : str, optional
        What the user can do (the hint of the error).
    """

    code = "unsupported"
    reason = "transform_unavailable"
    DETAIL_FIELDS = ("rejected", "remedy")

    def __init__(
        self,
        message: str,
        rejected: list[tuple[str, str]] | None = None,
        remedy: str | None = None,
        *,
        hint: str | None = None,
    ):
        super().__init__(message, hint=hint)
        self.rejected = rejected or []
        self.remedy = remedy


@dataclass(frozen=True)
class TransformPolicy:
    """Transformation operation selection policy."""

    min_accuracy_m: float = 1.0
    probe_point: tuple[float, float] | None = None  # in the source CRS
    allow_network_grids: bool = True  # PROJ CDN


# Policy for operations that reproject raster CONTENT (the CZ path
# ``CuzkRasterProvider`` and the PL cutout ``download/cutout.py``) - the only one
# that moves pixels, so the accuracy limit is stricter than for envelopes. The
# datum step to the 2180/3045 CRSs is pinned to the Czech EPSG:1622 (1.0 m,
# KNOWN_PATHS);
# probe_point is added per request (``dataclasses.replace``).
CONTENT_POLICY = TransformPolicy(min_accuracy_m=1.0, allow_network_grids=False)
# Source envelope margin in pixels for the warp: covers the uncertainty of the
# envelope operation (<= 2 m) and the bilinear interpolator halo (1 px) at the edges.
WARP_MARGIN_PX = 4


@dataclass(frozen=True)
class PinnedTransform:
    """Pinned (chosen once, deterministic) transformation operation."""

    accuracy_m: float
    description: str  # operation description (goes to the sidecar in stage 1+)
    _transformer: Any = field(repr=False)
    src_crs: str | None = None
    dst_crs: str | None = None

    @overload
    def transform(self, x: float, y: float, z: None = None) -> tuple[float, float]: ...

    @overload
    def transform(self, x: float, y: float, z: float) -> tuple[float, float, float]: ...

    @overload
    def transform(
        self, x: _FloatArray, y: _FloatArray, z: None = None
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]: ...

    @overload
    def transform(
        self, x: _FloatArray, y: _FloatArray, z: _FloatArray
    ) -> tuple[
        npt.NDArray[np.float64], npt.NDArray[np.float64], npt.NDArray[np.float64]
    ]: ...

    def transform(
        self,
        x: float | _FloatArray,
        y: float | _FloatArray,
        z: float | _FloatArray | None = None,
    ) -> tuple[Any, ...]:
        """Transform a point or numpy arrays; an inf/NaN result => TransformError."""
        result: tuple[Any, ...]
        if z is None:
            result = self._transformer.transform(x, y)
        else:
            result = self._transformer.transform(x, y, z)
        if not all(bool(np.all(np.isfinite(v))) for v in result):
            raise TransformError(
                message(
                    "transform.transformation_returned_infinite_value",
                    description=self.description,
                )
            )
        return result

    def gdal_operation(self) -> str:
        """Return the same operation as a PROJ pipeline for GDAL.

        Lets ``rasterio.warp.reproject`` be forced to use EXACTLY the operation
        that passed the policy in ``build_pinned_transform`` - without it GDAL
        picks the operation itself (measured 2026-08-11: GDAL's choice differs from
        the pinned one by 0.08 m on average, 1.9 m max) and has no ban
        on ballpark.

        The axis correction is necessary: the pipeline comes from an ``always_xy=True``
        transformer (E-N order), while GDAL passes coordinates to the operation in the
        AUTHORITATIVE axis order of both CRSs. Therefore ``axisswap`` is added
        INDEPENDENTLY for the source (at the front) and for the target (at the end) -
        each time the given CRS is northing-first (EPSG:2180, EPSG:3045; EPSG:5514 is
        not). Without the correction the raster is entirely nodata - a silent failure
        mode that is easy to overlook (measured for the PL 2180 -> 5514 path without
        the leading ``axisswap``: 0 of 46225 valid pixels) - so it is derived from
        ``axis_info`` rather than assumed.
        """
        if self.src_crs is None or self.dst_crs is None:
            raise TransformError(
                message(
                    "transform.gdal_operation_needs_known_pair_systems",
                    description=self.description,
                )
            )
        pipeline = str(self._transformer.definition).strip()
        if not pipeline.startswith("proj=pipeline"):
            pipeline = f"proj=pipeline step {pipeline}"
        if _is_northing_first(self.src_crs):
            head, sep, rest = pipeline.partition(" step ")
            pipeline = f"{head} step {_AXIS_SWAP}{sep}{rest}"
        if _is_northing_first(self.dst_crs):
            pipeline = f"{pipeline} step {_AXIS_SWAP}"
        return pipeline


_AXIS_SWAP = "proj=axisswap order=2,1"


def _is_northing_first(crs: str) -> bool:
    """Check whether the CRS's authoritative axis order starts with north/south."""
    axes = CRS.from_user_input(crs).axis_info
    return bool(axes) and axes[0].direction.lower() in ("north", "south")


@dataclass(frozen=True)
class KnownPath:
    """Documentation entry: a verified transformation path."""

    src: str
    dst: str
    expected_accuracy_m: float
    note: str


# Reference table (spec 6.4); in stage 0 consumed by tests.
KNOWN_PATHS: tuple[KnownPath, ...] = (
    KnownPath(
        "EPSG:5514",
        "EPSG:2180",
        1.0,
        "EPSG:1622 S-JTSK to ETRS89 (1), Czechia; pin DATUM_STEP_PINS - "
        "EPSG:4829 (0.5 m) is the Slovak operation; the content is "
        "reprojected LOCALLY, the CUZK server drops the datum shift for "
        "imageSR=2180 (ADR-024)",
    ),
    KnownPath(
        "EPSG:2180",
        "EPSG:5514",
        1.0,
        "PL --cutout (ADR-027, ADR-038); pin of the inverse EPSG:1622: "
        "Inverse of Poland CS92 + ETRF2000-PL to ETRS89 (1) + Inverse of "
        "S-JTSK to ETRS89 (1) + Krovak East North",
    ),
    KnownPath(
        "EPSG:5514",
        "EPSG:3045",
        1.0,
        "TM33 tile; pin EPSG:1622 S-JTSK to ETRS89 (1), Czechia",
    ),
    KnownPath(
        "EPSG:5514",
        "EPSG:4326",
        1.0,
        "lon/lat and envelopes; pin EPSG:1623 S-JTSK to WGS 84 (1), Czechia; "
        "the same Helmert parameters as EPSG:1622",
    ),
    KnownPath(
        "EPSG:2180",
        "EPSG:3045",
        0.0,
        "PL --cutout (ADR-027, ADR-038) onto the grid of a TM33 tile; "
        "measured: Inverse of Poland CS92 + ETRF2000-PL to ETRS89 (1) + UTM "
        "zone 33N",
    ),
    KnownPath("EPSG:8353", "EPSG:2180", 0.001, "SK, no grids"),
    KnownPath("EPSG:25833", "EPSG:2180", 0.0, "DE, the only operation, no grids"),
    KnownPath("EPSG:8357", "EPSG:5621", 0.1, "Bpv->EVRF2007; +0.11..+0.15 m"),
    KnownPath("EPSG:7837", "EPSG:5621", 0.1, "DHHN2016; in fact 1-14 mm"),
    KnownPath(
        "EPSG:4937",
        "EPSG:8357",
        0.03,
        "grid sk_gku_Slovakia_ETRS89h_to_Baltic1957; the probe is needed (the "
        "first PROJ operation is the CZ grid)",
    ),
)

# EPSG areas of use are rectangles: the Slovak one also covers Zlin and Jablunkov, so
# neither the AOI nor the PROJ ranking decides a data's country. The CUZK S-JTSK needs
# the Czech datum step, not the Slovak operation (EPSG:4829) that is more accurate on
# paper. Both pins have the same Helmert parameters.
_S_JTSK = frozenset({"EPSG:1622", "EPSG:1623"})
DATUM_STEP_PINS: dict[int, frozenset[str]] = {
    5514: _S_JTSK,
    # Only of a user's geometry file:
    5513: _S_JTSK,
    2065: _S_JTSK,
    4156: _S_JTSK,
}

_KRON86_EVRF_REMEDY = message("transform.grids_pl86_2019_pl07_2019_not")

# Remedy per TARGET CRS, attached to TransformUnavailableError.
REMEDIES: dict[str, str] = {
    "EPSG:9650": _KRON86_EVRF_REMEDY,
    "EPSG:9651": _KRON86_EVRF_REMEDY,
}


def _epsg_code(crs: str) -> int | None:
    """EPSG code of a CRS, of the horizontal part of a compound one.

    ``None`` for WKT or a proj-string without an authority.
    """
    try:
        parsed = CRS.from_user_input(crs)
        return (parsed.sub_crs_list[0] if parsed.is_compound else parsed).to_epsg()
    except Exception:  # noqa: BLE001
        return None


def _axis_order_only(src_crs: str, dst_crs: str) -> bool:
    """Check whether two CRSs differ only in the axis order of a geographic CRS.

    ``OGC:CRS84`` (longitude, latitude) and ``EPSG:4326`` (latitude,
    longitude) are one WGS 84; with ``always_xy`` the operation between them is
    the identity. ``False`` for a CRS pyproj cannot parse (the transformer
    reports that).
    """
    try:
        return bool(
            CRS.from_user_input(src_crs).equals(
                CRS.from_user_input(dst_crs), ignore_axis_order=True
            )
        )
    except CRSError:
        return False


def pinned_datum_transformer(src_crs: str, dst_crs: str) -> Transformer | None:
    """Return the pyproj transformer of a pair with a pinned datum step.

    ``None``: neither CRS is in ``DATUM_STEP_PINS``, or PROJ offers no pinned
    operation for the pair (the PL-2000 zones 7 and 8, which do not meet Czechia).
    For envelopes and geometries (accuracy up to 2 m), as
    ``providers.cuzk.raster.bbox_to_crs``; unlike it a place outside the operation
    comes back infinite, for the caller to refuse.
    """
    if not {_epsg_code(src_crs), _epsg_code(dst_crs)} & DATUM_STEP_PINS.keys():
        return None
    policy = TransformPolicy(min_accuracy_m=2.0, allow_network_grids=False)
    try:
        pinned = build_pinned_transform(src_crs, dst_crs, policy)
    except TransformUnavailableError:
        return None
    transformer: Transformer = pinned._transformer
    return transformer


def _operation_codes(transformer: Any) -> frozenset[str]:
    """Codes of operation steps, including inverted ones: INVERSE(EPSG) -> EPSG."""
    doc = transformer.to_json_dict()
    steps = doc.get("steps") or [doc]
    codes = set()
    for step in steps:
        ident = step.get("id") or {}
        authority = str(ident.get("authority", ""))
        authority = authority.removeprefix("INVERSE(").removesuffix(")")
        if authority and "code" in ident:
            codes.add(f"{authority}:{ident['code']}")
    return frozenset(codes)


def _transformer_group(src_crs: str, dst_crs: str) -> TransformerGroup:
    """Build a ``TransformerGroup`` without pyproj's best-transformation warning.

    ``TransformerGroup`` without pyproj's "Best transformation is not available"
    warning.

    pyproj warns when the best operation of a pair needs a grid missing from
    the PROJ data (e.g. the CUZK S-JTSK grid on a clean install). The pinned
    policy chooses by accuracy among the operations that are available and
    probes the area, so the warning only adds a raw Python line to stderr
    (the ``--json`` contract: empty stderr). Only this message is ignored.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Best transformation is not available",
            category=UserWarning,
        )
        return TransformerGroup(src_crs, dst_crs, always_xy=True, allow_ballpark=False)


# PROJ's network switch and Python's warning filters belong to the process.
_BUILD_LOCK = threading.RLock()


@contextlib.contextmanager
def _network_grids(allowed: bool) -> Iterator[None]:
    """Let PROJ take grids from the network or not, for one build at a time."""
    with _BUILD_LOCK:
        previous = network.is_network_enabled()  # type: ignore[attr-defined]  # re-exported by pyproj.network, stub lacks __all__
        network.set_network_enabled(allowed)  # type: ignore[attr-defined]  # re-exported by pyproj.network, stub lacks __all__
        try:
            yield
        finally:
            network.set_network_enabled(previous)  # type: ignore[attr-defined]  # re-exported by pyproj.network, stub lacks __all__


def build_pinned_transform(
    src_crs: str, dst_crs: str, policy: TransformPolicy
) -> PinnedTransform:
    """Build a pinned transformation per the policy or raise TransformUnavailableError.

    Whitespace around a CRS label is ignored (PROJ 9.8.1 reads a padded label
    as a name search, not as an authority code).

    Raises ``TransformUnavailableError`` when there is no safe operation.
    """
    src_crs, dst_crs = src_crs.strip(), dst_crs.strip()
    pins = [
        DATUM_STEP_PINS.get(epsg) if (epsg := _epsg_code(crs)) is not None else None
        for crs in (src_crs, dst_crs)
    ]
    required: frozenset[str] = frozenset()
    if None in pins:  # between two of S-JTSK there is no datum step to pin
        required = frozenset().union(*(pin for pin in pins if pin))
    with _network_grids(policy.allow_network_grids):
        group = _transformer_group(src_crs, dst_crs)
        identity = _axis_order_only(src_crs, dst_crs)
        rejected: list[tuple[str, str]] = []
        candidates = []
        for transformer in group.transformers:
            accuracy = transformer.accuracy
            description = str(transformer.description)
            if accuracy < 0 and identity:
                accuracy = 0.0  # PROJ 9.8.1 calls a pure axis swap "unknown"
            if accuracy < 0:
                rejected.append((description, "unknown accuracy (accuracy < 0)"))
                continue
            if accuracy > policy.min_accuracy_m:
                rejected.append(
                    (
                        description,
                        f"accuracy {accuracy} m > limit {policy.min_accuracy_m} m",
                    )
                )
                continue
            if required and not (_operation_codes(transformer) & required):
                rejected.append(
                    (
                        description,
                        f"datum step outside the pinned {sorted(required)} (an "
                        f"operation of another country for the same datum)",
                    )
                )
                continue
            if policy.probe_point is not None:
                px, py = policy.probe_point
                try:
                    probe = transformer.transform(px, py)
                except Exception as e:  # noqa: BLE001 — any probe error = rejection
                    rejected.append((description, f"probe raised an exception: {e}"))
                    continue
                if not all(bool(np.all(np.isfinite(v))) for v in probe):
                    rejected.append(
                        (
                            description,
                            "probe returned inf/NaN (the grid does not cover "
                            "the data area)",
                        )
                    )
                    continue
            candidates.append((accuracy, transformer, description))

    if not candidates:
        raise TransformUnavailableError(
            message(
                "transform.no_safe_transformation_operation",
                src_crs=src_crs,
                dst_crs=dst_crs,
                transformers_count=len(group.transformers),
                rejected_count=len(rejected),
            ),
            rejected=rejected,
            remedy=REMEDIES.get(dst_crs),
        )

    accuracy, transformer, description = min(candidates, key=lambda c: c[0])
    return PinnedTransform(
        accuracy_m=accuracy,
        description=description,
        _transformer=transformer,
        src_crs=src_crs,
        dst_crs=dst_crs,
    )
