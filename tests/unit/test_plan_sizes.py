"""The sizes a plan asks of GUGiK's file server."""

from dataclasses import replace

import pytest

from kartograf.download import plan_sizes
from kartograf.download.plan import Fetch, PlanItem
from kartograf.exceptions import DownloadError

HOST = "https://opendata.geoportal.gov.pl"
_ASKED = plan_sizes._length  # the request itself: `plan_file_sizes` replaces it


def _item(name, status="missing", *, url=None, size=None):
    return PlanItem(
        track="pl_sheet",
        segment="nmt/pl_1992_1m_evrf2007",
        hierarchy="N-34",
        name=name,
        unit=name,
        local_label=None,
        local_sha256=None,
        available_label=None,
        available_signal=None,
        status=status,
        fetch=Fetch(url or f"{HOST}/{name}", size),
    )


def test_only_the_files_to_download_are_asked_once_each(monkeypatch):
    asked = []
    monkeypatch.setattr(plan_sizes, "_length", lambda url: asked.append(url) or 7)
    items = [
        _item("missing.asc"),
        _item("newer.asc", "newer"),
        _item("current.asc", "current"),
        _item("known.asc", size=3),
        _item("other.zip", url="https://openzu.cuzk.gov.cz/other.zip"),
        replace(_item("built.gpkg"), fetch=None),
    ]

    found = plan_sizes.with_sizes(items)

    assert sorted(asked) == [f"{HOST}/missing.asc", f"{HOST}/newer.asc"]
    sizes = [item.fetch and item.fetch.size_bytes for item in found]
    assert sizes == [7, 7, None, 3, None, None]


def test_a_larger_plan_stays_without_sizes_and_asks_nothing(monkeypatch):
    monkeypatch.setattr(plan_sizes, "_length", lambda url: pytest.fail(url))
    items = [_item(f"{n}.asc") for n in range(plan_sizes.MAX_ASKED + 1)]

    assert plan_sizes.with_sizes(items) == tuple(items)


def test_a_failed_request_is_an_unknown_size(monkeypatch):
    def refused(*_args, **_options):
        raise DownloadError("HTTP 404", status_code=404)

    monkeypatch.setattr(plan_sizes, "_length", _ASKED)
    monkeypatch.setattr(plan_sizes, "head_signal", refused)
    (item,) = plan_sizes.with_sizes([_item("gone.asc")])

    assert (item.status, item.fetch.size_bytes) == ("missing", None)
