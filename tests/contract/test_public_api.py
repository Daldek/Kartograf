"""A5: transport and mosaic helpers are part of the stable public API;
the download and check functions take their arguments by name."""

import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

import kartograf
import kartograf.testing

ROOT = Path(__file__).resolve().parents[2]

# Modules of the data tracks (``check_source_grid`` is a mosaic helper, not a check
# of a download).
_TRACK_MODULES = (
    "kartograf.download.",
    "kartograf.landcover.",
    "kartograf.hydrology.",
)


def _download_and_check_functions() -> list[str]:
    return sorted(
        name
        for name in kartograf.__all__
        if name.startswith(("download_", "check_", "calculate_"))
        and getattr(kartograf, name).__module__.startswith(_TRACK_MODULES)
    )


@pytest.mark.parametrize("name", _download_and_check_functions())
def test_download_and_check_functions_are_keyword_only(name):
    """Every download/check function of ``kartograf.__all__`` takes its
    selection by name, as ``download_data`` (``download_pl_cutout(bbox, ...)``
    is a ``TypeError``)."""
    params = inspect.signature(getattr(kartograf, name)).parameters.values()
    assert [p.name for p in params if p.kind is not p.KEYWORD_ONLY] == []


# Functions that return a document (spec 5.5): all arguments by name, except the
# one that identifies the object, which is positional like ``read_sidecar(path)``.
_DOCUMENT_FUNCTIONS = {
    "list_sources": [],
    "list_layers": [],
    "get_cache_info": [],
    "get_cache_path": [],
    "clear_cache": [],
    "describe_store": ["root"],
    "list_store_entries": ["root"],
    "read_store_sidecar": ["data_file"],
    "describe_sheet": ["sheet"],
    "find_sheets": [],
    "list_commands": [],
    "command_schema": ["command"],
    "serve_gui": [],
}


@pytest.mark.parametrize(("name", "expected"), sorted(_DOCUMENT_FUNCTIONS.items()))
def test_document_functions_are_keyword_only(name, expected):
    """The new document functions take their selection by name; only the
    object that is read is positional."""
    assert name in kartograf.__all__
    params = inspect.signature(getattr(kartograf, name)).parameters.values()
    assert [p.name for p in params if p.kind is not p.KEYWORD_ONLY] == expected


# The command layer (KB-2..KB-5): what names the command - the line, or the command
# and its options - is positional; everything else is by name.
_COMMAND_FUNCTIONS = {
    "parse_command": ["argv"],
    "validate_command": ["command", "options"],
    "format_command": ["command", "options"],
    "run_command": ["command", "options"],
    "check_command": ["command", "options"],
    "command_for_file": ["sidecar"],
}


@pytest.mark.parametrize(("name", "expected"), sorted(_COMMAND_FUNCTIONS.items()))
def test_command_functions_take_only_the_command_positionally(name, expected):
    assert name in kartograf.__all__
    params = inspect.signature(getattr(kartograf, name)).parameters.values()
    assert [p.name for p in params if p.kind is not p.KEYWORD_ONLY] == expected


def test_command_call_is_exported():
    """``parse_command`` returns it, ``format_command`` and ``run_command`` take its
    parts: a caller needs the type by name."""
    assert "CommandCall" in kartograf.__all__
    assert isinstance(
        kartograf.parse_command("elevation download --product nmt"),
        kartograf.CommandCall,
    )


def test_transport_and_mosaic_exported():
    from kartograf.transport.http import get_with_retry, make_gugik_session
    from kartograf.transport.mosaic import check_source_grid, mosaic_and_crop

    assert kartograf.get_with_retry is get_with_retry
    assert kartograf.make_gugik_session is make_gugik_session
    assert kartograf.mosaic_and_crop is mosaic_and_crop
    assert kartograf.check_source_grid is check_source_grid
    for name in (
        "get_with_retry",
        "make_gugik_session",
        "mosaic_and_crop",
        "check_source_grid",
        "CacheError",
    ):
        assert name in kartograf.__all__


def test_store_read_api_exported():
    """The store reader of ADR-045 (Archiwista) is available from kartograf."""
    from kartograf.exceptions import InvalidSidecarError
    from kartograf.store import (
        SegmentInfo,
        Sidecar,
        StoreEntry,
        describe_segment,
        iter_store,
        link_target,
        list_partitions,
        list_segments,
        read_sidecar,
    )
    from kartograf.store_geometry import (
        Footprint,
        UnitExtent,
        file_footprint,
        pinned_transform,
    )
    from kartograf.transform.crs import PinnedTransform

    expected = {
        "list_segments": list_segments,
        "list_partitions": list_partitions,
        "iter_store": iter_store,
        "StoreEntry": StoreEntry,
        "read_sidecar": read_sidecar,
        "Sidecar": Sidecar,
        "InvalidSidecarError": InvalidSidecarError,
        "describe_segment": describe_segment,
        "SegmentInfo": SegmentInfo,
        "file_footprint": file_footprint,
        "Footprint": Footprint,
        "UnitExtent": UnitExtent,
        "link_target": link_target,
        "pinned_transform": pinned_transform,
        "PinnedTransform": PinnedTransform,
    }
    for name, value in expected.items():
        assert name in kartograf.__all__
        assert getattr(kartograf, name) is value


def test_get_with_retry_any_ogc_url_with_params():
    """Any service URL; params sent unchanged on every attempt."""
    from unittest.mock import Mock

    response = Mock(status_code=200)
    response.raise_for_status = Mock()
    session = Mock()
    session.get.return_value = response
    out = kartograf.get_with_retry(
        session,
        "https://example.org/wfs",
        timeout=5,
        params={"SERVICE": "WFS", "REQUEST": "GetCapabilities"},
    )
    assert out is response
    session.get.assert_called_once_with(
        "https://example.org/wfs",
        timeout=5,
        params={"SERVICE": "WFS", "REQUEST": "GetCapabilities"},
    )


def test_library_snapshot_names_testing_as_the_only_public_module():
    """AGI-7.1: ``library.json`` lists the public modules, each with the names of its
    ``__all__``; a consumer may import from no other submodule."""
    library = json.loads((ROOT / "interface/library.json").read_text(encoding="utf-8"))

    assert {
        module["name"]: {export["name"] for export in module["exports"]}
        for module in library["modules"]
    } == {"kartograf.testing": set(kartograf.testing.__all__)}


def test_import_of_the_top_level_does_not_load_the_test_helpers():
    """The reason ``kartograf.testing`` is a module of its own (AGI-7.1, AGI-7.3)."""
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, kartograf; print('kartograf.testing' in sys.modules)",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert loaded.stdout.strip() == "False"


def test_sheet_index_answer_is_read_with_public_names_only():
    """What a reader of the GUGiK sheet index needs: the query of a layer, its records,
    their year, the label of their pixel and whether their sheet meets an area."""
    from decimal import Decimal
    from unittest.mock import Mock

    sheet = "M-34-64-D-d-1-4"
    fields = {
        "url": f"https://example.org/1_{sheet}.tif",
        "godlo": sheet,
        "aktualnosc": "2024-05-06",
        "aktualnoscRok": "2024",
        "wielkoscPiksela": "0.25",
        "ukladWspolrzednych": "PL-1992",
    }
    pushed = ", ".join(f"{key}:{json.dumps(value)}" for key, value in fields.items())
    response = Mock(status_code=200, text=f"var a = []; a.push({{{pushed}}});")
    session = Mock()
    session.get.return_value = response

    (record,) = kartograf.query_skorowidz_layer(
        kartograf.SessionPerThread(session).get(),
        kartograf.GugikOrtoProvider.WMS_INDEX_ENDPOINT,
        "SkorowidzeOrtofotomapy2024",
        query_bbox="0,0,20,20",
        sheet=sheet,
        timeout=5,
    )

    assert isinstance(record, kartograf.SkorowidzRecord)
    assert (record.sheet, kartograf.record_year(record)) == (sheet, 2024)
    assert kartograf.resolution_label(Decimal(str(record.resolution_m))) == "0.25m"
    box = kartograf.SheetParser(sheet).get_bbox("EPSG:2180")
    frame = kartograf.sheet_frame_2180(record.sheet)
    for shift, meets in ((0, True), (10 * (box.max_x - box.min_x), False)):
        area = (
            (box.min_x + shift, box.min_y),
            (box.max_x + shift, box.min_y),
            (box.max_x + shift, box.max_y),
            (box.min_x + shift, box.max_y),
        )
        assert kartograf.overlaps_area(frame, area) is meets
