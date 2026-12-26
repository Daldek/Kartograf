"""The counts of ``grid_spans`` are those of GDAL's rasterization of the polygons."""

import numpy as np
import pytest
from rasterio.features import rasterize
from rasterio.transform import from_origin

from kartograf.core.grid_spans import Grid, Spans, covered, edges_of

LEFT, TOP, WIDTH, HEIGHT = 1000.0, 5000.0, 90, 70
GRID = Grid(LEFT, TOP, WIDTH, HEIGHT)


def _burned(polygons) -> np.ndarray:
    shapes = [({"type": "Polygon", "coordinates": rings}, 1) for rings in polygons]
    transform = from_origin(LEFT, TOP, 1.0, 1.0)
    return rasterize(shapes, out_shape=(HEIGHT, WIDTH), transform=transform)


def _pixels(spans: Spans) -> np.ndarray:
    line = np.zeros(WIDTH * HEIGHT, dtype=np.uint8)
    for start, end in zip(spans.start, spans.end, strict=True):
        line[start:end] += 1
    return line.reshape(HEIGHT, WIDTH)


def _polygons(rng: np.random.Generator, count: int, step: float) -> list:
    """Stars around random centres, some with a hole, some beyond the grid; corners at
    multiples of ``step``, so many lie on the centres and the borders of pixels."""
    found = []
    for _ in range(count):
        centre = rng.uniform((LEFT - 5, TOP - HEIGHT - 5), (LEFT + WIDTH + 5, TOP + 5))
        points = int(rng.integers(4, 9))
        angles = np.arange(points) + rng.uniform(0, 0.9, points)
        angles *= 2 * np.pi / points
        if rng.random() < 0.5:
            angles = angles[::-1]
        far = rng.uniform(3, 40, len(angles))[:, None]
        ring = centre + far * np.column_stack([np.cos(angles), np.sin(angles)])
        rings = [ring, centre + 0.4 * (ring - centre)] if rng.random() < 0.3 else [ring]
        corners = [np.round(r / step) * step for r in rings]
        found.append([[*r.tolist(), r[0].tolist()] for r in corners])
    return found


@pytest.mark.parametrize("step", [0.5, 0.01, 1e-6])
def test_the_pixels_are_those_gdal_burns(step):
    rng = np.random.default_rng(7)
    for _ in range(150):
        polygons = _polygons(rng, int(rng.integers(1, 6)), step)
        pixels = _pixels(GRID.union(edges_of(polygons)))
        np.testing.assert_array_equal(pixels, _burned(polygons))


def test_the_sets_are_those_of_the_pixels():
    rng = np.random.default_rng(11)
    for _ in range(100):
        one, two = (_polygons(rng, int(rng.integers(0, 4)), 0.01) for _ in range(2))
        a, b = (
            _burned(one) == 1 if one else np.zeros((HEIGHT, WIDTH), bool),
            (_burned(two) == 1 if two else np.zeros((HEIGHT, WIDTH), bool)),
        )
        first, second = GRID.union(edges_of(one)), GRID.union(edges_of(two))
        assert first.count() == a.sum()
        assert first.also(second).count() == (a & b).sum()
        assert first.also(second, held=False).count() == (a & ~b).sum()
        # the part of `first` that the polygons of `two` cover, by its own places
        _, start, end = GRID.spans(edges_of(two))
        order = np.argsort(start)
        places = first.before(start[order]), first.before(end[order])
        assert covered(*places) == (a & b).sum()
