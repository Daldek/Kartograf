"""Which images would repeat a coarser grid, by the records of the index."""

import pytest

from kartograf.core.bbox import BBox
from kartograf.core.coverage import rectangle
from kartograf.download.editions import Edition, coarser_edition

AREA = BBox(0, 0, 1000, 1000, "EPSG:2180")
ALL = rectangle(-10, -10, 1010, 1010)
WEST = rectangle(-10, -10, 500, 1010)


def _of(date, resolution_m, frame=ALL, full=True):
    return Edition(date, resolution_m, full, frame)


@pytest.mark.parametrize(
    ("editions", "found"),
    [
        ([], None),
        ([_of("2025-06-14", 5.0), _of("2023-07-08", 1.0)], "2025-06-14"),
        ([_of("2024-06-21", 5.0), _of("2025-04-04", 1.0)], None),
        ([_of("2024-06-21", 5.0), _of("2024-06-21", 0.5)], None),
        # a newer fine flight covers a half: the other one is still coarse
        ([_of("2024-06-21", 5.0), _of("2025-04-04", 1.0, WEST)], "2024-06-21"),
        # the newest coarse flight is covered, an older one beside it is not
        (
            [
                _of("2025-07-01", 5.0, WEST),
                _of("2025-08-01", 1.0, WEST),
                _of("2023-05-01", 5.0),
            ],
            "2023-05-01",
        ),
        # the index does not say where a sheet that is not full has data
        ([_of("2025-06-14", 5.0, full=False), _of("2023-07-08", 1.0)], None),
        ([_of("2024-06-21", 5.0), _of("2025-04-04", 1.0, full=False)], None),
        # the edge of a neighbour, less than the download refuses (1 %)
        ([_of("2025-06-14", 5.0, rectangle(-500, 0, 9, 1000))], None),
        ([_of("2025-06-14", 5.0, rectangle(-500, 0, 11, 1000))], "2025-06-14"),
    ],
)
def test_the_newest_flight_of_each_place_decides(editions, found):
    edition = coarser_edition(editions, AREA)
    assert (edition and edition.date) == found
