"""Whether one image of Polish heights would repeat a coarser grid, by the index.

GUGiK's WCS gives the newest flight of each place. Where that is a 5 m grid, the 1 m
image asked for would repeat its values, and the download refuses it
(``ResolutionMismatchError``, ADR-035 erratum 4). The records of the sheet index say so
before a request: the plan of an image warns and the availability report says it of its
rows. The index is no proof, the heights are: on 2026-12-26 it was right in each of 14
places over the country.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from kartograf.cache.metadata import MetadataCache
from kartograf.core.bbox import BBox
from kartograf.core.coverage import Polygon
from kartograf.core.grid_spans import Grid, Spans, edges_of
from kartograf.providers.pl.gugik import GugikProvider
from kartograf.providers.pl.skorowidz_wfs import (
    feature_footprint,
    kept_newest_features,
    parse_index_feature,
    sheet_frame_2180,
)
from kartograf.sources.variants import IndexRef, source_format

__all__ = ["Edition", "coarser_edition", "is_grid", "kept_editions"]

_IMAGE_M = 1.0
"""The grid of the images [m]."""
_REQUEST_PX = 1_000_000
"""The least cells of one WCS request, of which the download refuses a share."""
_STRIP_ROWS = 4096


@dataclass(frozen=True)
class Edition:
    """One sheet of a flight in the index: its day, its grid [m] and its frame."""

    date: str
    resolution_m: float
    full: bool | None
    frame: Polygon


def is_grid(file_format: str | None, url: str) -> bool:
    """Say whether the file of a record is a grid of heights, which the WCS may give."""
    return source_format(file_format, url) in ("ASC", "XYZ")


def kept_editions(
    cache: MetadataCache, index: IndexRef, area: BBox
) -> list[Edition] | None:
    """Return the editions of an EPSG:2180 area from a kept answer of the index.

    ``None``: no kept answer holds the area with its newest flights. No request is made.
    """
    features = kept_newest_features(cache, index.endpoint, area)
    if features is None:
        return None
    records = [(f, parse_index_feature(f)) for f in features]
    return [
        Edition(
            record.aktualnosc,
            record.resolution_m,
            record.full_sheet,
            feature_footprint(feature) or sheet_frame_2180(record.sheet),
        )
        for feature, record in records
        if record is not None
        and record.resolution_m is not None
        and is_grid(record.file_format, record.url)
    ]


def coarser_edition(editions: Iterable[Edition], area: BBox) -> Edition | None:
    """Return the newest edition whose grid an image of ``area`` would repeat, if any.

    An edition coarser than the image that no newer or equally old finer one covers, on
    as large a part as the download refuses. Only a full sheet counts as coarser and any
    sheet as finer, since the index does not say which part of a sheet has data: what is
    returned is expected to be refused, and ``None`` is no promise.
    """
    known = list(editions)
    coarse = [e for e in known if e.resolution_m > _IMAGE_M and e.full is not False]
    fine = [e for e in known if e.resolution_m <= _IMAGE_M]
    x0, x1 = math.floor(area.min_x), math.ceil(area.max_x)
    y0, y1 = math.floor(area.min_y), math.ceil(area.max_y)
    width, height = max(1, x1 - x0), max(1, y1 - y0)
    least = GugikProvider.WCS_COARSER_SHARE * min(width * height, _REQUEST_PX)
    for date in sorted({e.date for e in coarse}, reverse=True):
        flight = [e for e in coarse if e.date == date]
        seen = edges_of([e.frame] for e in flight)
        covers = edges_of([e.frame] for e in fine if e.date >= date)
        repeated = 0
        for top in range(0, height, _STRIP_ROWS):
            grid = Grid(x0, y1 - top, width, min(_STRIP_ROWS, height - top))
            part: Spans = grid.union(seen)
            if len(part.start):
                repeated += part.also(grid.union(covers), held=False).count()
            if repeated and repeated >= least:
                return flight[int(np.argmax([e.resolution_m for e in flight]))]
    return None
