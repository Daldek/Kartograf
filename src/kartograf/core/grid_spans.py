"""Counts of pixels under polygons on a grid of 1 m, without the pixels.

A pixel belongs to a polygon when its centre does: the rule of GDAL's rasterization
(``all_touched=False``), so a count is what burning the polygons and counting gives. A
polygon is one span of columns or more in each row; the rows of the grid are laid on one
line (``row * width + column``), where a set of pixels is a sorted array of half-open
spans. The work grows with the rows and the polygons, not with the pixels: 800 km2 are
800 million of these and 28 thousand of those.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = ["Edges", "Grid", "Spans", "covered", "edges_of"]

Rings = Sequence[Sequence[Sequence[float]]]
"""The rings of one polygon: the outer one, then the holes."""


@dataclass(frozen=True)
class Edges:
    """The edges of polygons, each with the number of its polygon."""

    ends: NDArray[np.float64]
    """``x1, y1, x2, y2`` of each edge."""
    owner: NDArray[np.int64]


def edges_of(polygons: Iterable[Rings]) -> Edges:
    """Return the edges of ``polygons``, numbered in their order."""
    ends, owner = [], []
    for number, rings in enumerate(polygons):
        for ring in rings:
            points = np.asarray(ring, dtype=np.float64)[:, :2]
            x, y = (points - points[0]).T
            if np.dot(x, np.roll(y, -1)) > np.dot(y, np.roll(x, -1)):
                # clockwise, as GDAL turns them: see `Grid.spans`
                points = points[::-1]
            ends.append(np.hstack([points, np.roll(points, -1, axis=0)]))
            owner.append(np.full(len(points), number, dtype=np.int64))
    if not ends:
        return Edges(np.empty((0, 4)), np.empty(0, dtype=np.int64))
    return Edges(np.concatenate(ends), np.concatenate(owner))


@dataclass(frozen=True)
class Spans:
    """A set of pixels: disjoint half-open spans on the line of the grid, sorted."""

    start: NDArray[np.int64]
    end: NDArray[np.int64]

    @classmethod
    def union(cls, start: NDArray[np.int64], end: NDArray[np.int64]) -> "Spans":
        """Return the pixels of any of the spans, which may overlap, in any order."""
        if not len(start):
            return cls(start, end)
        order = np.argsort(start, kind="stable")
        start, end = start[order], np.maximum.accumulate(end[order])
        first = np.concatenate([[True], start[1:] > end[:-1]])
        return cls(start[first], end[np.append(np.flatnonzero(first)[1:] - 1, -1)])

    def count(self) -> int:
        """Return the number of pixels."""
        return int((self.end - self.start).sum())

    def holds(self, places: NDArray[np.int64]) -> NDArray[np.bool_]:
        """Say of each place of the line whether it is a pixel of the set."""
        held: NDArray[np.bool_] = np.searchsorted(
            self.start, places, "right"
        ) > np.searchsorted(self.end, places, "right")
        return held

    def also(self, other: "Spans", *, held: bool = True) -> "Spans":
        """Return the pixels that ``other`` holds too, or with ``held=False`` not."""
        cuts = np.unique(np.concatenate([self.start, self.end, other.start, other.end]))
        if not len(cuts):
            return self
        kept = self.holds(cuts[:-1]) & (other.holds(cuts[:-1]) == held)
        return Spans(cuts[:-1][kept], cuts[1:][kept])

    def before(self, places: NDArray[np.int64]) -> NDArray[np.int64]:
        """Return how many pixels of the set lie before each place of the line."""
        if not len(self.start):
            return np.zeros(len(places), dtype=np.int64)
        length = self.end - self.start
        total = np.concatenate([[0], np.cumsum(length)[:-1]])
        at = np.searchsorted(self.start, places, "right") - 1
        inside = np.minimum(places - self.start[at], length[at])
        found: NDArray[np.int64] = np.where(at < 0, 0, total[at] + inside)
        return found


@dataclass(frozen=True)
class Grid:
    """Rows of 1 m of a north-up grid whose upper left corner is ``(left, top)``."""

    left: float
    top: float
    width: int
    height: int

    def spans(self, edges: Edges) -> tuple[NDArray[np.int64], ...]:
        """Return ``(owner, start, end)`` of the spans of each polygon alone.

        The spans of one polygon are disjoint; those of two may overlap.
        """
        x1, x2 = edges.ends[:, 0] - self.left, edges.ends[:, 2] - self.left
        y1, y2 = self.top - edges.ends[:, 1], self.top - edges.ends[:, 3]
        flat = y1 == y2
        # an edge on the centres of a row belongs to the polygon above it: the
        # rings run clockwise, so it runs to the left there
        rows = np.floor(y1)
        on_centres = flat & (y1 - rows == 0.5) & (x1 > x2)
        on_centres &= (rows >= 0) & (rows < self.height)
        down = y1 < y2
        low, high = np.where(down, y1, y2), np.where(down, y2, y1)
        first = np.clip(np.ceil(low - 0.5), 0, self.height).astype(np.int64)
        last = np.clip(np.ceil(high - 0.5), 0, self.height).astype(np.int64)
        count = np.where(flat, 0, last - first)
        edge = np.repeat(np.arange(len(count)), count)
        row = np.arange(len(edge)) - np.repeat(np.cumsum(count) - count, count)
        row += first[edge]
        from_x, to_x = np.where(down, x1, x2)[edge], np.where(down, x2, x1)[edge]
        # the order of the operations is GDAL's: the last bit decides on a border
        along = (row + 0.5 - low[edge]) * (to_x - from_x) / (high[edge] - low[edge])
        cross, owner = along + from_x, edges.owner[edge]
        order = np.lexsort((cross, row, owner))
        cross, row, owner = cross[order], row[order], owner[order]
        begin = np.concatenate([cross[0::2], x2[on_centres]])
        stop = np.concatenate([cross[1::2], x1[on_centres]])
        line = np.concatenate([row[0::2], rows[on_centres].astype(np.int64)])
        number = np.concatenate([owner[0::2], edges.owner[on_centres]])
        start = np.clip(np.floor(begin + 0.5), 0, self.width).astype(np.int64)
        end = np.clip(np.floor(stop + 0.5), 0, self.width).astype(np.int64)
        kept = end > start
        base = line[kept] * self.width
        return number[kept], base + start[kept], base + end[kept]

    def union(self, edges: Edges) -> Spans:
        """Return the pixels of any of the polygons."""
        _, start, end = self.spans(edges)
        return Spans.union(start, end)


def covered(start: NDArray[np.int64], end: NDArray[np.int64]) -> int:
    """Return how many places any of the spans holds; ``start`` is sorted."""
    if not len(start):
        return 0
    reached = np.maximum.accumulate(end)
    from_ = np.maximum(start[1:], reached[:-1])
    return int(end[0] - start[0] + np.maximum(end[1:] - from_, 0).sum())
