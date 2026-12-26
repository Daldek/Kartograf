"""
Hydrologic Soil Group (HSG) calculation from soil texture data.

This module provides functions to:
1. Classify soil texture according to USDA texture triangle
2. Map texture classes to Hydrologic Soil Groups (A, B, C, D)
3. Process SoilGrids raster data to produce HSG maps

Texture -> HSG mapping (TEXTURE_TO_HSG) is Hydrolog's table: the group that NEH
630 ch. 7, table 7-1, gives the saturated hydraulic conductivity of a class in a
deep soil. Loam, silt loam and silt are C (they were B up to 0.14.x) - see
docs/DECISIONS.md ADR-025, erratum 3. ``depth_rule="least-permeable"`` classifies the
SoilGrids layers of 0-100 cm and takes per cell the layer with the lowest
saturated hydraulic conductivity (Rawls, Brakensiek & Saxton 1982) - ADR-061.

Reference:
- USDA-NRCS National Engineering Handbook, Part 630, Chapter 7
- SCS-CN method for runoff estimation
"""

import contextlib
import copy
import csv
import logging
import math
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from kartograf.attribution import source_line
from kartograf.config import resolve_root
from kartograf.download.data import (
    DOWNLOAD_FILL,
    DOWNLOAD_KEYS,
    DOWNLOAD_SCHEMA,
    UnitFile,
    WriteTarget,
    attribution_files,
)
from kartograf.download.failure import UnitFailure
from kartograf.download.plan import plans
from kartograf.exceptions import ValidationError
from kartograf.messages import message, reason
from kartograf.notices import ALL_NODATA, OLDER_COMPUTATION, Notice, NoticeSink
from kartograf.output import (
    Staging,
    plain_of,
    preflight,
    report_target,
    resolve_target,
    unit_of,
    writes,
)
from kartograf.serialization import Document

if TYPE_CHECKING:
    from kartograf.cache.metadata import MetadataCache
    from kartograf.core.bbox import BBox
    from kartograf.download.fetch import FileSlot, UpdateMode, VersionedFile
    from kartograf.download.plan import ItemStatus, PlanItem, Track, UpdatePlan
    from kartograf.download.versions import ContentDigest, LocalVersion, VersionRef
    from kartograf.landcover.manager import LandCoverManager
    from kartograf.providers.soilgrids import SoilGridsProvider
logger = logging.getLogger(__name__)

# The factors of clay, sand and silt and the percent of the total they are held to.
type _Line = tuple[float, float, float, float]


# USDA Soil Texture Classes
TEXTURE_CLASSES = {
    "sand": 1,
    "loamy_sand": 2,
    "sandy_loam": 3,
    "loam": 4,
    "silt_loam": 5,
    "silt": 6,
    "sandy_clay_loam": 7,
    "clay_loam": 8,
    "silty_clay_loam": 9,
    "sandy_clay": 10,
    "silty_clay": 11,
    "clay": 12,
}

# Reverse mapping for display
TEXTURE_NAMES = {v: k for k, v in TEXTURE_CLASSES.items()}

# Hydrologic Soil Groups
HSG_VALUES = {
    "A": 1,
    "B": 2,
    "C": 3,
    "D": 4,
}

# HSG descriptions (user texts: Polish in ASCII, Z5)
HSG_DESCRIPTIONS = {
    "A": message("hydrology.class_a"),
    "B": message("hydrology.class_b"),
    "C": message("hydrology.class_c"),
    "D": message("hydrology.class_d"),
}
# ``computation_version`` of ``soil hsg`` (CMP-2.9), raised whenever the raster or its
# statistics can change for the same inputs; a stored raster of another version, or
# without one, is computed again (ADR-069). 1: every release up to 0.14.1, which
# recorded none; 2: true areas in every projection (ADR-068); 3: version 2 of the
# texture table (loam, silt loam and silt are C); 4: the area of a geometry file is
# shifted between datums also where PROJ would skip the shift; S-JTSK goes by the Czech
# operation everywhere. Version 2 of ``usda_texture`` needs no other: it moves decimals
# on a class limit, and SoilGrids has whole g/kg. 5: the statistics of a plain file
# (``output_dir``) are of the area asked for, not of the whole raster. 6: the report
# with statistics says ``area_method``; no class and no number changes.
HSG_COMPUTATION_VERSION = 6
# The schema of the HSG raster, in the tag ``kartograf_schema`` of its dataset
# (Nogat DAT-6.4; the form is in docs/USAGE.md 8.1).
HSG_RASTER_SCHEMA = "kartograf-hsg-raster/1"
# How ``hsg_statistics`` measures an area (Nogat DAT-5.3).
_AREA_METHOD = "ellipsoidal"

# Cells ``hsg_statistics`` reads at a time.
_MAX_BLOCK_CELLS = 4_000_000
# Cells the texture classifier works on at a time: its masks stay in the cache.
_TEXTURE_BLOCK_CELLS = 65_536

# The hydrologic group of a USDA texture class (ADR-025): Hydrolog's table
# ``texture_hsg``, kept as its data file because Kartograf does not depend on Hydrolog
# (ADR-069). ``TEXTURE_HSG_VERSION`` is Hydrolog's ``TEXTURE_HSG.formula_version`` of
# this content; ``tests/unit/test_texture_table.py`` compares both with a frozen copy.
TEXTURE_HSG_VERSION = 2
_TEXTURE_HSG = "texture_hsg"


def _texture_groups() -> dict[str, str]:
    """Read the group of every texture class; a row holds the classes of one group."""
    table = resources.files("kartograf").joinpath("_data", f"{_TEXTURE_HSG}.csv")
    return {
        name: row["hsg"]
        for row in csv.DictReader(table.read_text(encoding="utf-8").splitlines())
        for name in row["texture_classes"].split()
    }


TEXTURE_TO_HSG = _texture_groups()


def _texture_conductivities() -> dict[str, float]:
    """Read the saturated hydraulic conductivity of every texture class."""
    table = resources.files("kartograf").joinpath("_data", "rawls_1982_ksat.csv")
    return {
        row["texture_class"]: float(row["ksat_cm_h"])
        for row in csv.DictReader(table.read_text(encoding="utf-8").splitlines())
    }


# Saturated hydraulic conductivity of the USDA texture classes, cm/h: Rawls,
# Brakensiek & Saxton (1982), "Estimation of soil water properties", Trans.
# ASAE 25(5), Table 2 (``depth_rule="least-permeable"``, ADR-061). The table has
# no ``silt`` class; it takes the value of ``silt_loam``, its neighbour of the same
# group. The order of the values agrees with TEXTURE_TO_HSG: a lower Ksat never has
# a milder group, so the least permeable layer has the strictest group.
RAWLS_1982_KSAT_CM_H = _texture_conductivities()
# Sidecar ``extra.ksat`` of an HSG of a ``depth_rule``.
_KSAT_SOURCE = "Rawls, Brakensiek & Saxton (1982), Ksat of the USDA texture classes"

# ``depth_rule`` of ``calculate_hsg``: the HSG of the least permeable layer of
# the profile ``HSG_PROFILE`` (the SoilGrids layers ``HSG_PROFILE_DEPTHS``).
DEPTH_RULES = ("least-permeable",)
HSG_PROFILE = "0-100cm"
HSG_PROFILE_DEPTHS = ("0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm")


# How far a share may lie from a class limit and be on it: twice the largest rounding
# of three decimal amounts and of the comparison in float64. A decimal such as 5.4 has
# no exact binary value, and 5.4 % clay with 6.9 % silt is on a limit.
_ON_LIMIT = 2.0**-48


def _usda_classes() -> dict[str, dict[str, list[tuple[_Line, str]]]]:
    """Read the limits of the USDA texture classes: class, alternative, inequalities.

    Hydrolog's table of the Soil Survey Manual (2017, ch. 3, pp. 122-124), byte for
    byte (``tests/unit/test_soil_formulas.py`` compares them). A row is ``a clay + b
    sand + c silt <relation> k`` percent of the total; each limit is closed or open as
    the Manual words it, so the classes are disjoint and cover the triangle.
    """
    classes: dict[str, dict[str, list[tuple[_Line, str]]]] = {}
    table = resources.files("kartograf").joinpath("_data", "usda_texture_classes.csv")
    for row in csv.DictReader(table.read_text(encoding="utf-8").splitlines()):
        clay, sand, silt, percent = (
            float(row[name]) for name in ("clay", "sand", "silt", "percent")
        )
        classes.setdefault(row["texture_class"], {}).setdefault(
            row["alternative"], []
        ).append(((clay, sand, silt, percent), row["relation"]))
    return classes


_USDA_CLASSES = _usda_classes()


def _texture_codes(clay: np.ndarray, sand: np.ndarray, silt: np.ndarray) -> np.ndarray:
    """Return the class codes of finite, non-negative float64 amounts of a soil.

    The rows compare ``100 (a clay + b sand + c silt)`` with ``k`` times the total and
    never divide, after the amounts are scaled by one power of two, so whole amounts
    (the g/kg of SoilGrids) are compared exactly; the two sides are equal where they
    differ by no more than ``_ON_LIMIT`` of the total.
    """
    _, exponent = np.frexp(np.maximum(np.maximum(clay, sand), silt))
    amounts = [np.ldexp(x, -exponent) for x in (clay, sand, silt)]
    total = amounts[0] + amounts[1] + amounts[2]
    margin = 100 * _ON_LIMIT * total
    sides: dict[_Line, tuple[np.ndarray, np.ndarray]] = {}

    def holds(line: _Line, relation: str) -> np.ndarray:
        if line not in sides:
            *factors, percent = line
            terms = (f * x for f, x in zip(factors, amounts, strict=True) if f)
            excess = 100 * sum(terms) - percent * total
            sides[line] = (excess < -margin, excess > margin)
        below, above = sides[line]
        mask: np.ndarray = {"<": below, "<=": ~above, ">": above, ">=": ~below}[
            relation
        ]
        return mask

    masks = [
        np.logical_or.reduce(
            [
                np.logical_and.reduce([holds(*row) for row in rows])
                for rows in alternatives.values()
            ]
        )
        for alternatives in _USDA_CLASSES.values()
    ]
    codes = [TEXTURE_CLASSES[name] for name in _USDA_CLASSES]
    return np.select(masks, codes, default=TEXTURE_CLASSES["loam"]).astype(np.uint8)


def _sample_amount(name: str, value: object) -> float:
    """Return an amount of a sample, a finite number not below zero."""
    if isinstance(value, bool | np.bool_ | np.timedelta64) or not isinstance(
        value, int | float | np.integer | np.floating
    ):
        raise ValidationError(
            message("hydrology.amount_no_number", name=name, type=type(value).__name__),
            option=name,
            reason="invalid_type",
        )
    if not 0 <= value < math.inf:
        raise ValidationError(
            message("hydrology.amount_outside_range", name=name, value=value),
            option=name,
            reason="outside_physical_range",
        )
    return float(value)


def classify_usda_texture(clay: float, sand: float, silt: float) -> str:
    """
    Return the USDA texture class of clay, sand and silt amounts, spec usda_texture.

    Parameters
    ----------
    clay : float
        Clay amount, in any unit the three amounts share (percent, g/kg)
    sand : float
        Sand amount, in the same unit
    silt : float
        Silt amount, in the same unit

    Returns
    -------
    str
        USDA texture class name

    Raises
    ------
    ValidationError
        An amount is no number (``reason`` ``invalid_type``), is negative or not
        finite (``outside_physical_range``), or all three are zero, which is no soil
        (``precondition_failed``).
    """
    amounts = {
        name: _sample_amount(name, value)
        for name, value in (("clay", clay), ("sand", sand), ("silt", silt))
    }
    if not any(amounts.values()):
        raise ValidationError(
            message("hydrology.amounts_all_zero"),
            options=tuple(amounts),
            reason="precondition_failed",
        )
    code = int(_texture_codes(*(np.array([x]) for x in amounts.values()))[0])
    return TEXTURE_NAMES[code]


def texture_to_hsg(texture_class: str) -> str:
    """
    Return the Hydrologic Soil Group of a USDA texture class, spec texture_hsg.

    Parameters
    ----------
    texture_class : str
        USDA texture class name

    Returns
    -------
    str
        Hydrologic Soil Group (A, B, C, or D)

    Raises
    ------
    ValidationError
        Not one of the twelve USDA classes.
    """
    group = TEXTURE_TO_HSG.get(texture_class)
    if group is None:
        raise ValidationError(
            message(
                "hydrology.unknown_texture_class",
                value=texture_class,
                classes=list(TEXTURE_CLASSES),
            ),
            option="texture_class",
            allowed=tuple(TEXTURE_CLASSES),
        )
    return group


def _texture_ksat(texture_class: str) -> float:
    """Return the saturated conductivity of a USDA texture class, spec texture_ksat."""
    return RAWLS_1982_KSAT_CM_H[texture_class]


def classify_usda_texture_array(
    clay: np.ndarray, sand: np.ndarray, silt: np.ndarray
) -> np.ndarray:
    """
    Classify soil texture for arrays (vectorized).

    Uses the same table as the scalar `classify_usda_texture`, evaluated in
    float64 on the amounts and their total: a share is never computed
    (``clay / total * 100`` rounds, so a value exactly on a boundary of the
    triangle - silt + 2 * clay = 300 g/kg, clay = 270 g/kg - would fall on
    either side by the rounding). Integers (the g/kg of SoilGrids) are
    therefore classified exactly by the rules.

    Parameters
    ----------
    clay : np.ndarray
        Clay amount array (percent or any consistent unit, e.g. g/kg)
    sand : np.ndarray
        Sand amount array, in the same unit
    silt : np.ndarray
        Silt amount array, in the same unit

    Returns
    -------
    np.ndarray
        Array of texture class codes (1-12); cells without soil data (a sum of
        0, a NaN or an infinite amount) get "loam".

    Raises
    ------
    ValidationError
        An amount is negative (``reason`` ``outside_physical_range``).
    """
    amounts = [np.asarray(x, dtype=np.float64) for x in (clay, sand, silt)]
    for name, values in zip(("clay", "sand", "silt"), amounts, strict=True):
        negative = values < 0
        if negative.any():
            raise ValidationError(
                message(
                    "hydrology.cell_negative",
                    name=name,
                    value=float(values[negative].min()),
                ),
                option=name,
                reason="outside_physical_range",
            )
    codes = np.full(amounts[0].shape, TEXTURE_CLASSES["loam"], dtype=np.uint8)
    flat, cells = codes.reshape(-1), [x.reshape(-1) for x in amounts]
    for start in range(0, flat.size, _TEXTURE_BLOCK_CELLS):
        block = [x[start : start + _TEXTURE_BLOCK_CELLS] for x in cells]
        data = np.logical_and.reduce([np.isfinite(x) for x in block])
        data &= np.logical_or.reduce([x > 0 for x in block])
        flat[start : start + _TEXTURE_BLOCK_CELLS][data] = _texture_codes(
            *(x[data] for x in block)
        )
    return codes


def _nodata_mask(arr: np.ndarray, nodata: float | None) -> np.ndarray:
    """
    Boolean mask of cells that carry no usable value.

    Covers NaN/Inf (which survive any arithmetic and would otherwise be
    classified as soil) plus the raster's own nodata tag, when it has one.
    """
    mask = ~np.isfinite(arr)
    if nodata is not None:
        mask |= arr == nodata
    return mask


def texture_to_hsg_array(texture: np.ndarray) -> np.ndarray:
    """
    Map texture class array to HSG array.

    Parameters
    ----------
    texture : np.ndarray
        Array of texture class codes (1-12)

    Returns
    -------
    np.ndarray
        Array of HSG codes (1-4 for A-D)
    """
    groups = [HSG_VALUES[TEXTURE_TO_HSG[TEXTURE_NAMES[code]]] for code in range(1, 13)]
    mapping = np.array([0, *groups], dtype=np.uint8)  # 0: no data

    result: np.ndarray = mapping[texture]
    return result


def _cell_textures(
    clay: np.ndarray,
    sand: np.ndarray,
    silt: np.ndarray,
    nodata: tuple[float | None, float | None, float | None],
) -> tuple[np.ndarray, np.ndarray]:
    """Return the texture codes of the cells and the mask of the gaps.

    A gap is a cell with a nodata tag, a NaN or an infinity in one of the three, or with
    three zeros (SoilGrids convention); a negative amount in another cell is refused.
    """
    gap = (
        _nodata_mask(clay, nodata[0])
        | _nodata_mask(sand, nodata[1])
        | _nodata_mask(silt, nodata[2])
    )
    gap |= (clay == 0) & (sand == 0) & (silt == 0)
    amounts = (np.where(gap, 0.0, values) for values in (clay, sand, silt))
    return classify_usda_texture_array(*amounts), gap


def _classify_hsg(
    clay: np.ndarray,
    sand: np.ndarray,
    silt: np.ndarray,
    nodata: tuple[float | None, float | None, float | None],
) -> np.ndarray:
    """HSG classes (uint8, 0 = nodata) from clay/sand/silt in g/kg.

    The texture comes from the RAW g/kg values by exact arithmetic
    (``classify_usda_texture_array`` compares them with their total, no unit
    conversion and no division); nodata comes from the raw values too
    (``_cell_textures``).
    """
    texture, gap = _cell_textures(clay, sand, silt, nodata)
    hsg = texture_to_hsg_array(texture)
    hsg[gap] = 0
    return hsg


def _least_permeable_hsg(
    layers: "list[tuple[np.ndarray, np.ndarray, np.ndarray]]",
    nodata: "list[tuple[float | None, float | None, float | None]]",
) -> np.ndarray:
    """HSG (uint8, 0 = nodata) of the least permeable of several layers.

    Every layer is classified like ``_classify_hsg`` (USDA texture from the raw
    g/kg); per cell the layer with the lowest ``RAWLS_1982_KSAT_CM_H`` gives the
    texture and its group (``TEXTURE_TO_HSG``; the first, i.e. shallowest, of
    equal values). A cell without data in any layer is a gap: the limiting layer
    is unknown there.
    """
    ksat_of = np.array(
        [np.inf] + [_texture_ksat(TEXTURE_NAMES[c]) for c in range(1, 13)]
    )
    cells = [
        _cell_textures(clay, sand, silt, tags)
        for (clay, sand, silt), tags in zip(layers, nodata, strict=True)
    ]
    texture = np.stack([codes for codes, _ in cells])
    limiting = np.argmin(ksat_of[texture], axis=0)
    chosen = np.take_along_axis(texture, limiting[None], axis=0)[0]
    hsg = texture_to_hsg_array(chosen)
    hsg[np.any(np.stack([gap for _, gap in cells]), axis=0)] = 0
    return hsg


def _computation() -> dict[str, Any]:
    """Return what a sidecar and a raster say of the computation that made them."""
    return {
        "computation_version": HSG_COMPUTATION_VERSION,
        "texture_table": f"{_TEXTURE_HSG}/{TEXTURE_HSG_VERSION}",
    }


def _write_hsg_geotiff(
    output_path: Path, hsg: np.ndarray, profile: dict[str, Any]
) -> None:
    """Write HSG classes as uint8 GeoTIFF (nodata 0) with the band tags."""
    import rasterio

    profile = {
        **profile,
        "dtype": rasterio.uint8,
        "count": 1,
        "nodata": 0,
        "compress": "deflate",
    }
    # The directory appears only now, so a failed input leaves none behind.
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(hsg, 1)
        # In the file too: a raster of another version is another content, so a new
        # version of the store with its own sidecar even when no cell differs.
        dst.update_tags(
            kartograf_schema=HSG_RASTER_SCHEMA,
            **{k.upper(): v for k, v in _computation().items()},
        )
        dst.update_tags(
            1,
            LAYER_NAME="Hydrologic Soil Group",
            LAYER_DESCRIPTION="HSG classification: 1=A, 2=B, 3=C, 4=D",
        )


# SoilGrids inputs of HSG, in the order of ``HsgReport.inputs``.
HSG_INPUTS = ("clay", "sand", "silt")
_HSG_CLASSES = "1=A, 2=B, 3=C, 4=D"
_HSG_TRACK: "Track" = "hsg"
# HSG always classifies the mean texture estimate (R3): the store segments
# ``soil/global_soilgrids_<prop>_<depth>_mean`` and
# ``hsg/global_soilgrids_<depth>_mean`` and the sidecar ``stat`` stay as before.
_HSG_STAT = "mean"
# The source of the inputs and of the HSG sidecar.
_SOILGRIDS = "global.isric.soilgrids"
# Sidecar ``product`` of the HSG raster: its command and store directory
# (``soil hsg`` -> ``hsg/``; the inputs stay ``soil``).
_HSG_PRODUCT = "hsg"
# Where ``calculate_hsg`` writes (the ``--root`` help of ``soil hsg`` and
# the error of a call without a store).
HSG_OUTPUT_FILES = message("hydrology.hsg_output_files")


@dataclass(frozen=True)
class _Layers:
    """The SoilGrids layers of one HSG request: one ``depth`` or a ``depth_rule``.

    One layer keeps the store segment ``hsg/global_soilgrids_<depth>_mean``, the
    units ``<property> <unit>`` of the inputs and the sidecar of before; a rule
    reads the layers ``HSG_PROFILE_DEPTHS`` (segment
    ``hsg/global_soilgrids_0-100cm_<rule>_mean``, input units
    ``<property> <depth> <unit>``).
    """

    depths: tuple[str, ...]
    rule: str | None = None

    @property
    def depth(self) -> str:
        """Return the depth of the result: the layer or ``HSG_PROFILE``."""
        return self.depths[0] if self.rule is None else HSG_PROFILE

    @property
    def inputs(self) -> tuple[tuple[str, str], ...]:
        """Return ``(property, depth)`` of every input, layer by layer."""
        return tuple((prop, depth) for depth in self.depths for prop in HSG_INPUTS)

    def unit(self, prop: str, depth: str, unit: str) -> str:
        """Return the report unit of one input."""
        return f"{prop} {unit}" if self.rule is None else f"{prop} {depth} {unit}"

    def segment(self, stat: str) -> str:
        """Return the store segment of the HSG raster."""
        from kartograf.landcover.store import hsg_segment

        return hsg_segment(self.depth, stat, self.rule)


def _layers(depth: str | None, depth_rule: str | None) -> "_Layers | None":
    """Return the layers of a ``depth_rule``; ``None`` for one ``depth``.

    Raises
    ------
    ValidationError
        ``depth`` together with ``depth_rule``, or an unknown rule.
    """
    if depth_rule is None:
        return None
    if depth is not None:
        raise ValidationError(
            message("hydrology.depth_with_depth_rule"),
            options=("depth", "depth_rule"),
        )
    if depth_rule not in DEPTH_RULES:
        raise ValidationError(
            message(
                "hydrology.depth_rule_not_allowed",
                value=depth_rule,
                rules=list(DEPTH_RULES),
            ),
            option="depth_rule",
            allowed=DEPTH_RULES,
        )
    return _Layers(HSG_PROFILE_DEPTHS, depth_rule)


@dataclass(frozen=True)
class HsgReport(WriteTarget, Document):
    """Outcome of ``calculate_hsg`` (``soil hsg``; ``kartograf-download/1``).

    ``files``: the HSG raster (one ``UnitFile``, ``unit`` = bbox coordinates
    or the sheet, ``country`` = ``GLOBAL``; status ``new``/``unchanged``/
    ``relabeled`` when computed, ``reused`` when a version of the same input
    set exists, ``local`` for a position left out of a plan; none when an
    input failed, or out of a plan without a local version). ``inputs``:
    clay, sand and silt in the store (``unit`` = ``"<property> <unit>"``,
    e.g. ``"clay N-34-130-D"``; with a ``depth_rule``
    ``"<property> <depth> <unit>"``, e.g. ``"clay 30-60cm N-34-130-D"``).
    ``failed``: an input that failed (its unit
    as in ``inputs``; no HSG is computed) or the store failure of the HSG.
    ``stale``: planned positions whose source changed since the plan.
    ``notices``: data messages (e.g. the geometry layer choice). ``ok``: no
    failure and no stale position. ``summary``: ``hsg_statistics`` of the
    HSG raster, only when ``calculate_hsg(summary=True)`` and the report has
    the raster; else ``None``. ``area_method``: ``"ellipsoidal"`` with a
    ``summary``, whose areas are measured on the ellipsoid; else ``None``.
    """

    SCHEMA = DOWNLOAD_SCHEMA
    JSON_KEYS = DOWNLOAD_KEYS
    JSON_FILL = {key: DOWNLOAD_FILL[key] for key in ("raw", "skipped", "superseded")}

    files: "tuple[UnitFile, ...]"
    inputs: "tuple[UnitFile, ...]"
    failed: "tuple[UnitFailure, ...]"
    stale: "tuple[PlanItem, ...]"
    notices: "tuple[Notice, ...]"
    ok: bool
    summary: "dict[str, Any] | None" = None
    root: "Path | None" = None
    output_dir: "Path | None" = None
    area_method: str | None = None


class HSGCalculator:
    """
    Compute Hydrologic Soil Groups from SoilGrids in the version store.

    Hydrologic Soil Groups from SoilGrids clay/sand/silt in the version
    store (the layer below ``calculate_hsg``/``check_hsg``; not in the
    public API).

    The inputs are SoilGrids ``mean`` versions of ``root``
    (``soil/global_soilgrids_{clay,sand,silt}_<depth>_mean/``, labelled by
    the SoilGrids edition, D33); the HSG raster is a version of
    ``hsg/global_soilgrids_<depth>_mean/`` (with a ``depth_rule``
    ``hsg/global_soilgrids_0-100cm_<rule>_mean/``) with the same selection
    hierarchy (``bbox/<coords>`` or the sheet hierarchy). A version whose
    ``extra.source_files`` has the same input sha256 and whose
    ``extra.computation_version`` and ``extra.texture_table`` are these ones is used
    again (``reused``, nothing computed); an older one is computed again and named in
    a notice (ADR-069). Rasters outside the store: ``hsg_from_rasters``.
    """

    def __init__(
        self,
        provider: "SoilGridsProvider | None" = None,
        *,
        root: str | Path | None = None,
        output_dir: str | Path | None = None,
        cache: "MetadataCache | bool" = True,
    ) -> None:
        """
        Initialize HSG calculator.

        Parameters
        ----------
        provider : SoilGridsProvider, optional
            Provider of the inputs (keeps its own cache). Default: a
            SoilGrids provider using ``cache``.
        root : str or Path, optional
            Store root (``--root``); created only when a file is written.
            Default: the store root of the settings (``store_root()``).
        output_dir : str or Path, optional
            Write the HSG raster as a plain file into this directory instead (the
            SoilGrids inputs are fetched to the staging directory and not kept;
            ``update="force"`` replaces an existing file). ``root`` is then the
            output directory.
        cache : MetadataCache or bool
            ``True`` = default metadata cache in the current directory, a
            ``MetadataCache`` = that cache, ``False`` = none (default provider).
        """
        self._output_dir: Path | None = None
        if output_dir is not None:
            self._output_dir = resolve_target(output_dir=output_dir, root=root).path
            self._root = self._output_dir
        else:
            self._root = resolve_root(root)
            if self._root.suffix.lower() in (".tif", ".tiff"):
                raise ValidationError(
                    message("hydrology.root_is_store_dir"),
                    option="root",
                )
        self._provider = provider
        self._cache = cache

    def _on(self, handle: Path) -> "HSGCalculator":
        """Return a copy of this calculator that writes where a plain write says.

        The copy shares the provider and the cache; its store root is ``handle``, the
        handle root of the plain write of one call.
        """
        view = copy.copy(self)
        view._root = handle
        view._output_dir = None
        return view

    @property
    def _store_root(self) -> Path:
        """Return the store root (a handle root inside a plain write)."""
        return self._root

    @property
    def provider(self) -> "SoilGridsProvider":
        """Return the input provider without changing cache ownership."""
        if self._provider is not None:
            return self._provider
        from kartograf.providers.soilgrids import SoilGridsProvider

        return SoilGridsProvider()

    @writes
    def calculate_hsg(
        self,
        *,
        sheet: str | None = None,
        bbox: "BBox | None" = None,
        geometry: str | Path | None = None,
        layer: str | None = None,
        depth: str | None = None,
        depth_rule: str | None = None,
        update: "UpdateMode | None" = None,
        plan: "UpdatePlan | None" = None,
        summary: bool = False,
        on_notice: "Callable[[Notice], None] | None" = None,
    ) -> HsgReport:
        """HSG of one selection (see the module function ``calculate_hsg``).

        Raises
        ------
        ValidationError
            Not exactly one selection, a missing or invalid depth or rule, bad
            mode, a plan of another store or without ``update="upgrade"``.
        """
        sink = NoticeSink(on_notice)
        selection, layers = self._validated(
            sheet, bbox, geometry, layer, depth, depth_rule, sink
        )
        report = self._calculate(selection, layers, _HSG_STAT, update, plan, sink)
        if summary and report.files:
            found = _statistics(report.files[0].file.path, _area_of(selection))
            report = replace(report, summary=found, area_method=_AREA_METHOD)
        return replace(report, notices=sink.notices)

    @plans
    def check_hsg(
        self,
        *,
        sheet: str | None = None,
        bbox: "BBox | None" = None,
        geometry: str | Path | None = None,
        layer: str | None = None,
        depth: str | None = None,
        depth_rule: str | None = None,
        force: bool = False,
        on_notice: "Callable[[Notice], None] | None" = None,
    ) -> "UpdatePlan":
        """Return the plan of ``calculate_hsg`` without downloading or computing.

        Plan of ``calculate_hsg`` with the same selection, WITHOUT
        downloading or computing: 3 x ``landcover`` per layer + 1 x ``hsg``.
        """
        sink = NoticeSink(on_notice)
        selection, layers = self._validated(
            sheet, bbox, geometry, layer, depth, depth_rule, sink
        )
        plan = self._check(selection, layers, _HSG_STAT, sink)
        return replace(plan, notices=sink.notices)

    def validate_request(
        self,
        *,
        sheet: str | None = None,
        bbox: "BBox | None" = None,
        geometry: str | Path | None = None,
        layer: str | None = None,
        depth: str | None = None,
        depth_rule: str | None = None,
    ) -> None:
        """Check the request of ``calculate_hsg`` before the first network access.

        Every check of ``calculate_hsg``/``check_hsg`` before the first
        request: one selection and the input depth or rule (no network, nothing
        written; a ``geometry`` file is read for its envelope) - the same
        exception type and text as ``calculate_hsg`` (``validate_command``).

        Raises
        ------
        ValidationError
            Not exactly one selection, an invalid sheet code, depth or rule.
        """
        self._validated(
            sheet, bbox, geometry, layer, depth, depth_rule, NoticeSink(None)
        )

    def _validated(
        self,
        sheet: str | None,
        bbox: "BBox | None",
        geometry: str | Path | None,
        layer: str | None,
        depth: str | None,
        depth_rule: str | None,
        sink: NoticeSink,
    ) -> tuple[dict[str, Any], _Layers]:
        """Check the selection, the rule, then the depth by the input manager's checks.

        Without a rule a missing ``depth`` is the manager's error, as before the rule.
        """
        selection = self._selection(sheet, bbox, geometry, layer, sink)
        layers = _layers(depth, depth_rule)
        self._manager().validate_request(
            **_where(selection),
            property=HSG_INPUTS[0],
            depth=depth if layers is None else layers.depths[0],
            stat=_HSG_STAT,
        )
        if layers is None:
            assert depth is not None  # the manager refuses a missing depth
            return selection, _Layers((depth,))
        return selection, layers

    @staticmethod
    def _selection(
        sheet: str | None,
        bbox: "BBox | None",
        geometry: str | Path | None,
        layer: str | None,
        sink: "NoticeSink",
    ) -> dict[str, Any]:
        """HSG selection: the canonical sheet or an EPSG:2180 bbox."""
        from kartograf.core.sheet_parser import SheetParser
        from kartograf.download.area import bbox_to_2180, geometry_envelope_2180
        from kartograf.download.options import (
            check_layer,
            require_geometry_area,
            validate_request_bbox,
        )
        from kartograf.exceptions import ValidationError

        if sum(v is not None for v in (sheet, bbox, geometry)) != 1:
            raise ValidationError(
                message("hydrology.exactly_one_selection"),
                options=("sheet", "bbox", "geometry"),
            )
        check_layer(layer, geometry)
        if sheet is not None:
            return {"sheet": SheetParser(sheet).sheet}
        if geometry is not None:
            envelope = geometry_envelope_2180(geometry, layer, sink)
            require_geometry_area(envelope, message("hydrology.hsg_calculation"))
            return _bbox_request(envelope)
        assert bbox is not None
        return _bbox_request(bbox_to_2180(validate_request_bbox(bbox)))

    # -------------------------------------------------------------------------

    def _manager(self, root: Path | None = None) -> "LandCoverManager":
        from kartograf.landcover.manager import LandCoverManager

        where = self._root if root is None else root
        if self._provider is None:  # by name: the manager attaches the cache
            return LandCoverManager("soilgrids", cache=self._cache, root=where)
        return LandCoverManager(self._provider, root=where)

    def _slot(
        self, selection: dict[str, Any], layers: _Layers, stat: str
    ) -> "FileSlot":
        from kartograf.download.storage import unit_slot

        return unit_slot(
            self._root,
            layers.segment(stat),
            ".tif",
            bbox=selection.get("bbox_obj"),
            sheet=selection.get("sheet"),
        )

    def _check(
        self,
        selection: dict[str, Any],
        layers: _Layers,
        stat: str,
        sink: "NoticeSink",
    ) -> "UpdatePlan":
        from kartograf.download.fetch import inspect_version
        from kartograf.download.plan import new_plan
        from kartograf.landcover.store import selection_unit

        if plain_of(self._root) is not None:  # the inputs are not kept: one target
            unit = selection_unit(
                bbox=selection.get("bbox_obj"), sheet=selection.get("sheet")
            )
            slot = self._slot(selection, layers, stat)
            item = inspect_version(  # computed from the inputs: built
                slot,
                track=_HSG_TRACK,
                unit=unit,
                signal="none",
                source=_SOILGRIDS,
                fetch=None,
            )
            return new_plan(self._root, [item])
        inputs = self._input_items(selection, layers, stat, sink)
        item = self._hsg_item(selection, layers, stat, inputs)
        if item.status == "missing":
            self._name_older(
                self._slot(selection, layers, stat),
                tuple(str(i.local_sha256) for i in inputs),
                sink,
            )
        return new_plan(self._root, [*inputs, item])

    def _name_older(
        self, slot: "FileSlot", shas: tuple[str, ...], sink: "NoticeSink"
    ) -> None:
        """Name the stored HSG of these inputs if only older computations made it."""
        from kartograf.download.versions import newest_version

        stored = list(_versions_of_inputs(slot, shas))
        older = newest_version(stored)
        if older is not None and not any(map(_is_current, stored)):
            sink.emit(
                "info",
                OLDER_COMPUTATION,
                message(
                    "hydrology.hsg_older_computation",
                    path=unit_of(older.path, self._root),
                    stored=_computation_text(older.meta),
                    current=_computation_text({"extra": _computation()}),
                ),
            )

    def _input_items(
        self,
        selection: dict[str, Any],
        layers: _Layers,
        stat: str,
        sink: "NoticeSink",
    ) -> list[Any]:
        manager = self._manager()
        where = _where(selection)
        return [
            item
            for prop, depth in layers.inputs
            for item in manager.check(
                **where, property=prop, depth=depth, stat=stat, on_notice=sink.add
            ).items
        ]

    def _hsg_item(
        self,
        selection: dict[str, Any],
        layers: _Layers,
        stat: str,
        inputs: list[Any],
    ) -> "PlanItem":
        """Return the plan position of the HSG.

        Plan position of the HSG: ``current`` when a version of the current
        local inputs and of this computation exists and every input is current;
        ``check_failed`` when an input could not be checked; otherwise ``missing`` (to
        compute). The file is
        computed from the inputs (``fetch_reason`` ``built``), stored with the
        SoilGrids source of its inputs.
        """
        from kartograf.download.fetch import local_version
        from kartograf.download.plan import PlanItem, fetch_fields
        from kartograf.landcover.store import selection_unit

        slot = self._slot(selection, layers, stat)
        labels = [i.available_label for i in inputs]
        label = "+".join(sorted(set(labels))) if all(labels) else None
        failed = [i for i in inputs if i.status == "check_failed"]
        shas = tuple(i.local_sha256 for i in inputs)
        reusable = _matching_version(slot, shas) if all(shas) else None
        local = local_version(slot)
        status: ItemStatus
        if failed:
            status = "check_failed"
        elif reusable is not None and all(i.status == "current" for i in inputs):
            status = "current"
        else:
            status = "missing"
        fetch, why = fetch_fields(_SOILGRIDS, None)
        return PlanItem(
            track=_HSG_TRACK,
            segment=slot.segment,
            hierarchy=slot.hierarchy,
            name=slot.name,
            unit=selection_unit(
                bbox=selection.get("bbox_obj"), sheet=selection.get("sheet")
            ),
            local_label=local.label if local is not None else None,
            local_sha256=local.sha256 if local is not None else None,
            available_label=label,
            available_signal=None,
            status=status,
            error=failed[0].error if failed else None,
            source=_SOILGRIDS,
            fetch=fetch,
            fetch_reason=why,
        )

    def _calculate(
        self,
        selection: dict[str, Any],
        layers: _Layers,
        stat: str,
        update: "UpdateMode | None",
        plan: "UpdatePlan | None",
        sink: "NoticeSink",
    ) -> HsgReport:
        """Run the inputs, then the HSG of their set.

        The inputs, then the HSG of their set (computed or reused). An
        input that failed leaves the HSG out (its failure in ``failed``);
        a plan without the HSG position keeps its local version.
        """
        from kartograf.download.data import UnitFile, failure_kind
        from kartograf.download.fetch import local_only, local_version, validate_update
        from kartograf.download.plan import require_store, select_planned, store_id
        from kartograf.exceptions import DownloadError, ValidationError
        from kartograf.landcover.store import selection_unit
        from kartograf.sources.registry import get_source

        validate_update(update, check="check_hsg")
        slot = self._slot(selection, layers, stat)
        unit = selection_unit(
            bbox=selection.get("bbox_obj"), sheet=selection.get("sheet")
        )
        write = plain_of(self._root)
        if write is not None:
            return self._calculate_plain(
                write, slot, unit, selection, layers, update, sink
            )
        planned_hsg = True
        stale: list[Any] = []
        if plan is not None:
            if update != "upgrade":
                raise ValidationError(
                    message("hydrology.plan_requires_upgrade"),
                    options=("plan", "upgrade"),
                )
            require_store(plan, store_id(self._root))
            # The HSG position is checked BEFORE the inputs change.
            fresh = self._hsg_item(
                selection,
                layers,
                stat,
                self._input_items(selection, layers, stat, sink),
            )
            todo, skipped = select_planned(plan, [fresh], _HSG_TRACK)
            planned_hsg, stale = bool(todo), list(skipped)

        manager = self._manager()
        where = _where(selection)
        inputs: list[UnitFile] = []
        failed: list[UnitFailure] = []
        for prop, depth in layers.inputs:
            report = manager.download(
                **where,
                update=update,
                plan=_input_plan(plan, prop, depth, stat),
                property=prop,
                depth=depth,
                stat=stat,
                on_notice=sink.add,
            )
            # one raster per input (a plan may leave it without a file); its
            # unit names the property (``<property> [<depth> ]<unit>``)
            inputs += [
                replace(i, unit=layers.unit(prop, depth, i.unit)) for i in report.files
            ]
            failed += [
                replace(i, unit=layers.unit(prop, depth, i.unit)) for i in report.failed
            ]
            stale.extend(report.stale)
        country = get_source(_SOILGRIDS).country
        hsg: VersionedFile | None = None
        if not failed:  # no HSG of an incomplete input set
            if not planned_hsg or len(inputs) != len(layers.inputs):
                hsg = local_only(slot)
                kept = local_version(slot)
                if kept is not None and not _is_current(kept):
                    sink.emit(
                        "warning",
                        OLDER_COMPUTATION,
                        message(
                            "hydrology.hsg_older_computation_kept",
                            path=unit_of(kept.path, self._root),
                            stored=_computation_text(kept.meta),
                            current=_computation_text({"extra": _computation()}),
                        ),
                    )
            else:
                try:
                    hsg = self._reuse_or_compute(
                        slot, selection, layers, stat, [i.file for i in inputs], sink
                    )
                except DownloadError as e:  # the store: a failure of the HSG
                    logger.debug("HSG %s: %s", unit, e)
                    failed.append(
                        UnitFailure(unit, country, reason(e), failure_kind(e))
                    )
        files = (UnitFile(unit, country, hsg),) if hsg is not None else ()
        stored, plain = report_target(self._root)
        return HsgReport(
            files=files,
            inputs=tuple(inputs),
            failed=tuple(failed),
            stale=tuple(stale),
            notices=(),
            ok=not failed and not stale,
            root=stored,
            output_dir=plain,
        )

    def _calculate_plain(
        self,
        write: Staging,
        slot: "FileSlot",
        unit: str,
        selection: dict[str, Any],
        layers: _Layers,
        update: "UpdateMode | None",
        sink: "NoticeSink",
    ) -> HsgReport:
        """Write the HSG of one selection as a plain file (DEV-19.18).

        The SoilGrids inputs are fetched into private directories of the staging
        directory and removed with it: only the HSG raster reaches the output
        directory, under its slot name, and its line SG reaches ``ATTRIBUTION.txt``
        there (listed after it, DEV-20.5). An input that failed leaves the HSG out.
        """
        from kartograf.download.data import failure_kind
        from kartograf.exceptions import DownloadError
        from kartograf.sources.registry import get_source

        preflight(self._root, [slot.name])
        country = get_source(_SOILGRIDS).country
        files: list[VersionedFile] = []
        failed: list[UnitFailure] = []
        hsg: VersionedFile | None = None
        with contextlib.ExitStack() as stack:
            for prop, depth in layers.inputs:
                inputs = stack.enter_context(write.scratch())
                report = self._manager(inputs.handle).download(
                    **_where(selection),
                    update=update,
                    property=prop,
                    depth=depth,
                    stat=_HSG_STAT,
                    on_notice=sink.add,
                )
                files += [i.file for i in report.files]
                failed += [
                    replace(i, unit=layers.unit(prop, depth, i.unit))
                    for i in report.failed
                ]
            if not failed and len(files) == len(layers.inputs):
                try:
                    hsg = self._compute_plain(slot, layers, files, sink)
                except DownloadError as e:
                    logger.debug("HSG %s: %s", unit, e)
                    failed.append(
                        UnitFailure(unit, country, reason(e), failure_kind(e))
                    )
        found = (UnitFile(unit, country, hsg),) if hsg is not None else ()
        return HsgReport(
            files=(*found, *attribution_files(self._root, found)),
            inputs=(),
            failed=tuple(failed),
            stale=(),
            notices=(),
            ok=not failed,
            output_dir=write.directory,
        )

    def _compute_plain(
        self,
        slot: "FileSlot",
        layers: _Layers,
        files: "list[VersionedFile]",
        sink: "NoticeSink",
    ) -> "VersionedFile":
        """Compute the HSG of the staged inputs and move it into the output folder.

        The raster carries the line of SoilGrids, whose data it is derived from (SG,
        DEV-20.10), as its sidecar in the store would.
        """
        from kartograf.download.fetch import (
            discard_staging,
            new_staging,
            store_plain_file,
        )
        from kartograf.sources.registry import get_source

        staged = new_staging(slot)
        try:
            _, empty = _classify_files(files, layers, staged)
        except BaseException:
            discard_staging(staged, slot)
            raise
        line = source_line(get_source(_SOILGRIDS))
        stored = store_plain_file(slot, staged, lines=() if line is None else (line,))
        if empty:
            _warn_empty(sink, unit_of(stored.path, self._root))
        return stored

    def _reuse_or_compute(
        self,
        slot: "FileSlot",
        selection: dict[str, Any],
        layers: _Layers,
        stat: str,
        files: "list[VersionedFile]",
        sink: "NoticeSink",
    ) -> "VersionedFile":
        """Return the HSG version of these inputs, reusing or computing it.

        The HSG version of these inputs: reused, or computed and stored (a
        computed HSG without a single class - every input cell is a gap -
        gets ``extra.all_nodata`` and the ``ALL_NODATA`` warning). A rule
        records ``depth_rule``, ``depths``, ``ksat`` and the ``depth`` of every
        source file.
        """
        from kartograf.download.fetch import (
            discard_staging,
            link_version,
            local_file,
            new_staging,
            store_file,
        )
        from kartograf.download.versions import VersionRef
        from kartograf.sources.sidecar import emit_sidecar

        shas = tuple(f.sha256 for f in files)
        match = _matching_version(slot, shas)
        if match is not None:
            link_version(slot.std, match, refresh=True)
            logger.info(f"HSG {slot.std}: version {match.label} reused")
            return local_file(slot.std, match, status="reused")
        self._name_older(slot, shas, sink)

        label = "+".join(sorted({f.label for f in files}))
        staged = new_staging(slot)
        try:
            profile, empty = _classify_files(files, layers, staged)
        except BaseException:
            discard_staging(staged, slot)
            raise
        crs = profile.get("crs")
        request = {k: v for k, v in selection.items() if k != "bbox_obj"}
        extra: dict[str, object] = {
            "derived": "hsg",
            **_computation(),
            "depth": layers.depth,
            "stat": stat,
            "classes": _HSG_CLASSES,
            "source_layers": list(HSG_INPUTS),
            "source_files": [
                {
                    "name": name,
                    **({} if layers.rule is None else {"depth": depth}),
                    "file": f.version_path.relative_to(self._root).as_posix(),
                    "sha256": f.sha256,
                    "label": f.label,
                }
                for (name, depth), f in zip(layers.inputs, files, strict=True)
            ],
        }
        if layers.rule is not None:
            extra["depth_rule"] = layers.rule
            extra["depths"] = list(layers.depths)
            extra["ksat"] = _KSAT_SOURCE
        if empty:
            extra["all_nodata"] = True

        def write(
            data: Path,
            ref: "VersionRef",
            dg: "ContentDigest",
            _http: dict[str, Any] | None,
        ) -> None:
            emit_sidecar(
                _SOILGRIDS,
                data,
                request=request,
                horizontal_crs=str(crs) if crs else None,
                capability="bbox_raster",
                nodata=0,
                extra=extra,
                exclusive=True,
                digest=(dg.sha256, dg.size_bytes),
                version=ref.to_extra(),
                product=_HSG_PRODUCT,
            )

        stored = store_file(
            slot,
            staged,
            version=VersionRef(label, "edition"),
            write_sidecar=write,
            http=None,
            signal="metadata",
        )
        if empty:
            _warn_empty(sink, unit_of(stored.path, self._root))
        return stored


def _calculator(
    root: str | Path | None,
    cache: "MetadataCache | bool",
    output_dir: str | Path | None = None,
) -> HSGCalculator:
    """Return the calculator of the store ``root`` or of the plain ``output_dir``."""
    return HSGCalculator(root=root, output_dir=output_dir, cache=cache)


def calculate_hsg(
    *,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    sheet: str | None = None,
    bbox: "BBox | None" = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    depth: str | None = None,
    depth_rule: str | None = None,
    upgrade: bool = False,
    force: bool = False,
    plan: "UpdatePlan | None" = None,
    summary: bool = False,
    cache: "MetadataCache | bool" = True,
    on_notice: "Callable[[Notice], None] | None" = None,
) -> HsgReport:
    """Calculate Hydrologic Soil Groups of an area in the version store.

    Hydrologic Soil Groups of an area (``soil hsg``) in the version store
    of ``root``.

    Parameter names and values are the flags of the command in
    ``snake_case``. One area: ``sheet`` (canonical code, sheet hierarchy),
    ``bbox`` (any supported CRS; ``bbox/<coords>`` of its EPSG:2180
    envelope) or ``geometry`` (SHP/GPKG, ``layer`` of a GPKG); exactly one of
    ``depth``: 0-5cm, 5-15cm, 15-30cm, 30-60cm, 60-100cm or 100-200cm (one
    layer) and ``depth_rule``: ``"least-permeable"`` (the profile 0-100cm: the
    layers 0-5cm to 60-100cm, per cell the group of the layer with the lowest
    saturated hydraulic conductivity of its USDA texture class by Rawls,
    Brakensiek & Saxton 1982; a cell without data in any layer is 0; ADR-061);
    the statistic is always ``mean``. The inputs are the SoilGrids clay, sand and
    silt of the area in the store
    (``soil/global_soilgrids_<property>_<depth>_mean/``, downloaded when
    missing); the HSG raster ``hsg/global_soilgrids_<depth>_mean/`` (a rule:
    ``hsg/global_soilgrids_0-100cm_least-permeable_mean/``; uint8,
    1=A, 2=B, 3=C, 4=D, 0 = no data) is computed for a new input set and when
    an older computation made the stored one (a notice names it); a version of the
    same inputs and computation is used again (``reused``). ``upgrade`` and
    ``force`` are the mode of the INPUTS (spec 4.2); ``plan`` from ``check_hsg``, with
    ``upgrade``; ``summary``: also put ``hsg_statistics`` of the HSG
    raster into the report (``soil hsg --summary``); ``cache``: SoilGrids
    metadata cache (``True``: default file in the current directory,
    ``False``: none); ``on_notice`` receives each notice when emitted.
    Statistics of any HSG raster: ``hsg_statistics``; rasters outside the
    store: ``hsg_from_rasters``.

    ``output_dir`` writes the HSG raster as a plain file named as in the store
    (``<coordinates or sheet>.tif``) with its source line in ``ATTRIBUTION.txt``: the
    SoilGrids inputs are fetched into the staging directory and removed with it, nothing
    is reused, and a file of that name that exists is a ``conflict`` before the first
    byte unless
    ``force``. It excludes ``root``, ``upgrade`` and ``plan``;
    ``report.inputs`` is empty.

    Returns
    -------
    HsgReport
        ``files`` (the HSG raster), ``inputs``, ``failed`` (an input that
        failed - no HSG is computed - or the store failure of the HSG),
        ``stale``, ``notices``, ``ok`` and ``summary`` (``None`` unless
        ``summary=True`` and the report has the HSG raster).

    Raises
    ------
    ValidationError
        Missing store (or a ``.tif`` path - a file outside the store is
        ``hsg_from_rasters``), not exactly one selection, a missing or
        invalid depth, ``depth`` with ``depth_rule``, an unknown rule, bad mode,
        a plan of another store or without ``upgrade`` - before any
        request.

    Examples
    --------
    >>> report = calculate_hsg(
    ...     root="./data", sheet="N-34-130-D", depth="0-5cm"
    ... )
    >>> hsg = report.files[0].file
    >>> hsg.path, hsg.status  # data/hsg/.../N-34-130-D.tif, "new"
    >>> hsg_statistics(hsg.path)["B"]["percent"]
    """
    from kartograf.download.fetch import update_mode

    return _calculator(root, cache, output_dir).calculate_hsg(
        sheet=sheet,
        bbox=bbox,
        geometry=geometry,
        layer=layer,
        depth=depth,
        depth_rule=depth_rule,
        update=update_mode(upgrade, force),
        plan=plan,
        summary=summary,
        on_notice=on_notice,
    )


def check_hsg(
    *,
    root: str | Path | None = None,
    output_dir: str | Path | None = None,
    sheet: str | None = None,
    bbox: "BBox | None" = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    depth: str | None = None,
    depth_rule: str | None = None,
    force: bool = False,
    cache: "MetadataCache | bool" = True,
    on_notice: "Callable[[Notice], None] | None" = None,
) -> "UpdatePlan":
    """Return the update plan of ``calculate_hsg`` without downloading.

    Update plan of ``calculate_hsg`` with the same choice, WITHOUT
    downloading or computing: the three inputs of every layer (track
    ``landcover``, compared with the SoilGrids edition) and the HSG (track
    ``hsg``: ``current`` when a version of the current inputs and of this
    computation exists, else ``missing``).

    Raises
    ------
    ValidationError
        Invalid or missing choice (as ``calculate_hsg``).
    """
    return _calculator(root, cache, output_dir).check_hsg(
        sheet=sheet,
        bbox=bbox,
        geometry=geometry,
        layer=layer,
        depth=depth,
        depth_rule=depth_rule,
        force=force,
        on_notice=on_notice,
    )


def validate_hsg_request(
    *,
    root: str | Path | None = None,
    sheet: str | None = None,
    bbox: "BBox | None" = None,
    geometry: str | Path | None = None,
    layer: str | None = None,
    depth: str | None = None,
    depth_rule: str | None = None,
) -> None:
    """Check the request of ``calculate_hsg`` before the first network access.

    Every check of ``calculate_hsg``/``check_hsg`` before the first
    request: the store, one selection and the input depth or rule (no network,
    nothing written; a ``geometry`` file is read for its envelope) - the
    same exception type and text as ``calculate_hsg`` (``validate_command``).

    Raises
    ------
    ValidationError
        Invalid or missing choice.
    """
    _calculator(root, False).validate_request(
        sheet=sheet,
        bbox=bbox,
        geometry=geometry,
        layer=layer,
        depth=depth,
        depth_rule=depth_rule,
    )


def hsg_statistics(hsg_path: str | Path) -> dict[str, Any]:
    """
    Compute statistics of an HSG raster over its request area.

    Statistics of an HSG raster over its request area (``soil hsg
    --summary``).

    The area is the ``request`` of the raster's sidecar: the bbox
    (``calculate_hsg``: the EPSG:2180 envelope of ``bbox``/``geometry``;
    ``hsg_from_rasters``: its grid) or the sheet frame. The SoilGrids grid
    reaches beyond the area, so each cell counts with its share inside it;
    without a sidecar area the whole raster is counted.

    Parameters
    ----------
    hsg_path : str or Path
        Path to an HSG GeoTIFF (``calculate_hsg``, ``hsg_from_rasters``).

    Returns
    -------
    dict
        Per-group dict (``A``-``D``) with keys: count (cells of the group
        touching the area), area_m2, area_ha (the group's area inside the
        area), percent (share of the area WITH data), description; plus
        ``nodata`` - the cells without data (class 0: an input gap, e.g.
        a SoilGrids cell with 0 in every input) with the same keys and
        ``percent`` = share of the WHOLE area. The areas of all keys add up
        to the area.

    Notes
    -----
    Areas are true areas, on the ellipsoid of the raster's CRS, whatever its
    projection (``kartograf.hydrology.areas``, ADR-068), the ones Hydrolog's
    ``soil hsg-stats`` gives for the same raster and area.

    Raises
    ------
    NoTrueAreaError
        The cells have no true area: no CRS, one that does not place the raster on
        the Earth, or a raster beyond the domain of its projection.
    """
    path = Path(hsg_path)
    return _statistics(path, _request_area(path))


def _statistics(path: Path, area: "BBox | None") -> dict[str, Any]:
    """``hsg_statistics`` of a raster over ``area`` (``None``: all of it)."""
    import rasterio

    from kartograf.hydrology.areas import area_shares, cell_areas

    codes = (0, *HSG_VALUES.values())
    counts = dict.fromkeys(codes, 0)
    parts: dict[int, list[float]] = {code: [] for code in codes}
    with rasterio.open(path) as src:
        if area is None:
            window, shares = (0, src.height, 0, src.width), None
        else:
            window, shares = area_shares(src, area, path)
        first_row, last_row, first_col, last_col = window
        cells_m2 = cell_areas(src, window, path)
        block_rows = max(1, _MAX_BLOCK_CELLS // max(1, last_col - first_col))
        for start in range(first_row, last_row, block_rows):
            stop = min(start + block_rows, last_row)
            hsg = src.read(1, window=((start, stop), (first_col, last_col)))
            areas_m2 = np.broadcast_to(cells_m2(start, stop), hsg.shape)
            inside = None
            if shares is not None:
                share = shares[start - first_row : stop - first_row]
                areas_m2 = areas_m2 * share
                inside = share > 0
            for code in codes:
                cells = hsg == code
                if inside is not None:
                    cells &= inside
                counts[code] += int(np.count_nonzero(cells))
                parts[code].append(float(np.sum(areas_m2, where=cells)))
    sums_m2 = {code: math.fsum(values) for code, values in parts.items()}
    valid_m2 = math.fsum(sums_m2[code] for code in HSG_VALUES.values())
    total_m2 = valid_m2 + sums_m2[0]

    def entry(code: int, of_m2: float, description: str) -> dict[str, Any]:
        area_m2 = sums_m2[code]
        return {
            "count": counts[code],
            "area_m2": area_m2,
            "area_ha": area_m2 / 10000,
            "percent": area_m2 / of_m2 * 100 if of_m2 > 0 else 0.0,
            "description": description,
        }

    # group shares of the area with data; the cells without data (0): of the area
    stats = {
        name: entry(code, valid_m2, HSG_DESCRIPTIONS[name])
        for name, code in HSG_VALUES.items()
    }
    stats["nodata"] = entry(0, total_m2, message("hydrology.stat_nodata_description"))
    return stats


def _request_area(hsg_path: Path) -> "BBox | None":
    """Return the request area of an HSG raster from its sidecar.

    The request area of an HSG raster from its sidecar: ``request.bbox``
    in ``request.crs`` or the frame of ``request.sheet``; ``None``
    without a readable sidecar or area.
    """
    import json

    from kartograf.stored_names import in_present_names

    try:
        meta = json.loads(
            hsg_path.with_name(f"{hsg_path.name}.meta.json").read_text("utf-8")
        )
    except (OSError, ValueError):
        return None
    request = in_present_names(meta).get("request") if isinstance(meta, dict) else None
    return _area_of(request) if isinstance(request, dict) else None


def _area_of(request: dict[str, Any]) -> "BBox | None":
    """Return the bbox of a request or the frame of its sheet; ``None`` without one."""
    from kartograf.core.bbox import BBox
    from kartograf.core.sheet_parser import SheetParser

    if request.get("bbox") and request.get("crs"):
        min_x, min_y, max_x, max_y = request["bbox"]
        return BBox(min_x, min_y, max_x, max_y, request["crs"])
    if request.get("sheet"):
        return SheetParser(request["sheet"]).get_bbox()
    return None


def hsg_from_rasters(
    clay: Path,
    sand: Path,
    silt: Path,
    *,
    bbox: "BBox",
    crs: str,
    pixel_m: float,
    output_path: Path,
) -> Path:
    """HSG raster from ready clay/sand/silt rasters (g/kg) on an explicit grid (A8).

    Each input is reprojected with a pinned operation (``CONTENT_POLICY``,
    bilinear) onto the grid anchored at ``bbox`` (converted to ``crs``) with
    ``pixel_m`` pixels, then classified like ``calculate_hsg``:
    input nodata from its tag only (no tag = no nodata value), cells outside
    an input and all-zero triplets are gaps (0). No configuration defaults.

    Raises
    ------
    TransformError
        No safe pinned operation from an input CRS to ``crs``.
    ValidationError
        ``pixel_m`` not a positive number, ``crs`` not a projected one in metres, or
        an input without a CRS.
    """
    import rasterio
    from pyproj import CRS
    from pyproj.exceptions import CRSError

    from kartograf.core.bbox import transform_bbox
    from kartograf.exceptions import ValidationError
    from kartograf.transform.crs import CONTENT_POLICY, build_pinned_transform
    from kartograf.transform.raster import warp_to_grid

    if not (math.isfinite(pixel_m) and pixel_m > 0):
        raise ValidationError(
            message("hydrology.pixel_m_not_positive", pixel_m=pixel_m), option="pixel_m"
        )
    try:
        axes = CRS.from_user_input(crs)
    except CRSError:
        axes = None
    if (
        axes is None
        or not axes.is_projected
        or axes.axis_info[0].unit_conversion_factor != 1
    ):
        raise ValidationError(
            message("hydrology.grid_crs_not_metres", crs=crs), option="crs"
        )
    grid = bbox if bbox.crs == crs else transform_bbox(bbox, crs)
    layers = {"clay": Path(clay), "sand": Path(sand), "silt": Path(silt)}
    arrays: dict[str, np.ndarray] = {}
    nodatas: dict[str, float | None] = {}
    profile: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, src_path in layers.items():
            with rasterio.open(src_path) as src:
                if src.crs is None:
                    raise ValidationError(
                        message("hydrology.input_no_crs", path=src_path), option=name
                    )
                src_crs = src.crs.to_string()
                nodatas[name] = src.nodata  # tag only, like calculate_hsg
            pinned = build_pinned_transform(src_crs, crs, CONTENT_POLICY)
            warped = Path(tmp) / f"{name}.tif"
            # Untagged input: NaN as the warp fill - cells outside the input
            # become NaN, which _nodata_mask catches; no value is masked.
            fill = nodatas[name]
            warp_to_grid(
                src_path,
                warped,
                grid,
                pixel_m,
                pinned,
                src_crs=src_crs,
                nodata=float("nan") if fill is None else fill,
            )
            with rasterio.open(warped) as w:
                arrays[name] = w.read(1).astype(np.float64)
                profile = w.profile.copy()
    hsg = _classify_hsg(
        arrays["clay"],
        arrays["sand"],
        arrays["silt"],
        (nodatas["clay"], nodatas["sand"], nodatas["silt"]),
    )
    output_path = Path(output_path)
    _write_hsg_geotiff(output_path, hsg, profile)
    _write_rasters_sidecar(output_path, grid, crs, layers)
    return output_path


def _write_rasters_sidecar(
    output_path: Path, grid: "BBox", crs: str, layers: dict[str, Path]
) -> None:
    """Best-effort sidecar of hsg_from_rasters (inputs identified by sha256)."""
    from kartograf.core.bbox import bbox_coords
    from kartograf.sources.sidecar import emit_sidecar, file_digest

    emit_sidecar(
        _SOILGRIDS,
        output_path,
        request={
            "bbox": bbox_coords(grid),
            "crs": crs,
        },
        horizontal_crs=crs,
        capability="bbox_raster",
        nodata=0,
        extra={
            "derived": "hsg",
            **_computation(),
            "source_layers": list(layers),
            "source_files": [
                {"name": name, "file": path.name, "sha256": file_digest(path)[0]}
                for name, path in layers.items()
            ],
            "classes": "1=A, 2=B, 3=C, 4=D",
        },
        product=_HSG_PRODUCT,
    )


def _bbox_request(bbox: "BBox") -> dict[str, Any]:
    """HSG selection of a bbox: sidecar ``request`` + the ``BBox`` itself."""
    from kartograf.core.bbox import bbox_coords

    return {
        "bbox": bbox_coords(bbox),
        "crs": bbox.crs,
        "bbox_obj": bbox,
    }


def _input_plan(
    plan: "UpdatePlan | None", prop: str, depth: str, stat: str
) -> "UpdatePlan | None":
    """Narrow the plan to the positions of one input.

    The plan positions of one input (its segment): the other inputs are
    separate requests of the manager, not files that left the selection.
    """
    if plan is None:
        return None
    from dataclasses import replace

    from kartograf.download.storage import content_segment

    segment = content_segment(_SOILGRIDS, (prop, depth, stat))
    return replace(plan, items=tuple(i for i in plan.items if i.segment == segment))


def _where(selection: dict[str, Any]) -> dict[str, Any]:
    """``LandCoverManager`` selection keyword of an HSG selection."""
    if "sheet" in selection:
        return {"sheet": selection["sheet"]}
    return {"bbox": selection["bbox_obj"]}


def _versions_of_inputs(
    slot: "FileSlot", shas: tuple[str, ...]
) -> "Iterator[LocalVersion]":
    """Give the stored HSG versions computed from inputs with these sha256."""
    from kartograf.download.versions import list_versions

    for version in list_versions(slot.versions_root, slot.name):
        files = (version.meta.get("extra") or {}).get("source_files") or []
        if shas == tuple(str(f.get("sha256")) for f in files if isinstance(f, dict)):
            yield version


def _is_current(version: "LocalVersion") -> bool:
    """Whether the computation of this Kartograf made the stored HSG version."""
    extra = version.meta.get("extra") or {}
    return all(extra.get(key) == value for key, value in _computation().items())


def _matching_version(slot: "FileSlot", shas: tuple[str, ...]) -> "LocalVersion | None":
    """Return the newest HSG version this computation made from these inputs."""
    from kartograf.download.versions import newest_version

    return newest_version(filter(_is_current, _versions_of_inputs(slot, shas)))


def _computation_text(meta: dict[str, Any]) -> str:
    """Name the computation a sidecar records in the text of a notice."""
    extra = meta.get("extra") or {}
    version, table = extra.get("computation_version"), extra.get("texture_table")
    if version is None or table is None:
        return message("hydrology.computation_not_recorded")
    return message("hydrology.computation_named", version=version, table=table)


def _classify_files(
    files: "list[VersionedFile]", layers: _Layers, staged: Path
) -> tuple[dict[str, Any], bool]:
    """Write the HSG of the clay, sand and silt rasters to ``staged``.

    ``files`` are clay, sand and silt of every layer of ``layers``, layer by layer.
    Returns the profile of the first clay raster (the grid of the result) and
    whether the result has no class at all (every input cell is a gap).
    """
    import rasterio

    arrays, nodatas = [], []
    profile: dict[str, Any] = {}
    for f in files:
        with rasterio.open(f.version_path) as src:
            arrays.append(src.read(1).astype(np.float64))
            nodatas.append(src.nodata)
            if len(arrays) == 1:  # grid of clay = grid of the result
                profile = src.profile.copy()
    logger.info("Classifying HSG...")
    if layers.rule is None:
        hsg = _classify_hsg(
            arrays[0], arrays[1], arrays[2], (nodatas[0], nodatas[1], nodatas[2])
        )
    else:
        hsg = _least_permeable_hsg(
            [
                (arrays[i], arrays[i + 1], arrays[i + 2])
                for i in range(0, len(files), 3)
            ],
            [
                (nodatas[i], nodatas[i + 1], nodatas[i + 2])
                for i in range(0, len(files), 3)
            ],
        )
    _write_hsg_geotiff(staged, hsg, profile)
    return profile, not hsg.any()


def _warn_empty(sink: NoticeSink, shown: str) -> None:
    """Warn that a computed HSG has no class: every input cell is a gap."""
    sink.emit(
        "warning",
        ALL_NODATA,
        message("hydrology.hsg_all_nodata", relative_to=shown),
    )
