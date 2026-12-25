"""
A plan of many sheets asks the GUGiK index once a cell, not once a sheet.

``asked_together`` (ADR-056 erratum 1) on the recorded answers of 2026-10-15: what each
sheet gives (its records, its error with the hints of the other height system) is what
its own query gives, in fewer requests; a cell the index does not answer leaves its
sheets to their own queries.
"""

import itertools
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any, cast

import pytest

from kartograf import check_data
from kartograf.bounds import CallBounds, call_bounds
from kartograf.core.sheet_parser import BBox, find_sheets_for_bbox
from kartograf.exceptions import DownloadError, NoCoverageError, ValidationError
from kartograf.providers.pl.gugik import GugikProvider
from tests.conftest import RecordedIndex, wfs_endpoint, wfs_response

KRAKOW = BBox(565000, 242000, 569000, 246000, "EPSG:2180")
POMORZE = BBox(339000, 744800, 343000, 747000, "EPSG:2180")
SESSION = "kartograf.transport.http.make_gugik_session"


def _index(place: str, **kwargs) -> RecordedIndex:
    return RecordedIndex(
        {f"nmt_{v}": [f"area_nmt_{v}_{place}.xml.gz"] for v in ("evrf2007", "kron86")},
        **kwargs,
    )


def _asked(index: RecordedIndex) -> int:
    return sum("GetFeature" in url for url in index.urls)


def _records(
    index: RecordedIndex, sheets: Sequence[str], vertical_crs: str, *, together: bool
) -> dict[str, object]:
    provider = GugikProvider(
        resolution="1m", vertical_crs=vertical_crs, session=cast(Any, index)
    )
    found: dict[str, object] = {}
    with provider.asked_together(sheets) if together else nullcontext():
        for sheet, all_campaigns in itertools.product(sheets, (False, True)):
            try:
                answer: object = provider.resolve_campaigns(
                    sheet, all_campaigns=all_campaigns
                )
            except NoCoverageError as e:
                answer = (str(e), e.hints)
            found[f"{sheet} {all_campaigns}"] = answer
    return found


@pytest.mark.parametrize("vertical_crs", ["EVRF2007", "KRON86"])
@pytest.mark.parametrize(("place", "area"), [("krakow", KRAKOW), ("pomorze", POMORZE)])
@pytest.mark.parametrize(
    ("system", "scale"), [("1992", "1:10000"), ("2000", "1:5000"), ("2000", "1:2000")]
)
def test_sheets_asked_together_give_what_each_gives_alone(
    place, area, vertical_crs, system, scale
):
    sheets = find_sheets_for_bbox(area, scale, sheet_system=system)
    alone, together = _index(place), _index(place)

    expected = _records(alone, sheets, vertical_crs, together=False)
    found = _records(together, sheets, vertical_crs, together=True)

    assert found == expected
    assert len(sheets) >= 4
    assert _asked(together) < _asked(alone) / 2


def test_a_cell_the_index_does_not_answer_leaves_its_sheets_to_their_own_queries():
    sheets = find_sheets_for_bbox(KRAKOW, "1:10000", sheet_system="1992")
    index = _index("krakow")
    answer = index.get
    widths = []

    def get(url: str, **kwargs):
        if "BBOX=" in url:
            low, _, high = url.split("BBOX=")[1].split("%2C")[:3]
            widths.append(float(high) - float(low))
            if widths[-1] > 20:  # more than the square of one sheet
                return wfs_response("<html/>", status=503)
        return answer(url, **kwargs)

    index.get = get
    expected = _records(_index("krakow"), sheets, "EVRF2007", together=False)

    assert _records(index, sheets, "EVRF2007", together=True) == expected
    assert sum(width > 20 for width in widths) == 1  # one attempt, once


def _plan(index: RecordedIndex, monkeypatch, tmp_path: Path):
    monkeypatch.setattr(SESSION, lambda: index)
    return check_data(
        product="nmt",
        root=tmp_path,
        country="pl",
        bbox=KRAKOW,
        resolution="1m",
        vertical_crs="EVRF2007",
        sheet_system="1992",
        cache=False,
    )


def test_a_plan_asks_a_request_a_cell(monkeypatch, tmp_path):
    index = _index("krakow")

    plan = _plan(index, monkeypatch, tmp_path)

    sheets = find_sheets_for_bbox(KRAKOW, "1:10000", sheet_system="1992")
    assert [item.unit for item in plan.items] == sheets
    assert _asked(index) < len(sheets) / 2


def test_the_bounds_of_a_call_hold_in_the_threads_of_a_plan(monkeypatch, tmp_path):
    down = {wfs_endpoint("nmt_evrf2007"): wfs_response("<html/>", status=404)}
    bounds = CallBounds(max_sheets=100, max_requests=3, seconds=60)

    with call_bounds(bounds), pytest.raises((ValidationError, DownloadError)) as caught:
        _plan(_index("krakow", fail=down), monkeypatch, tmp_path)

    assert caught.value.reason == "too_many_requests"
