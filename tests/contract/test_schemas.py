"""The published schemas of the documents (AGI-4.1, DAT-1.1).

``src/kartograf/schemas/`` equals the output of ``scripts/generate_schemas.py``, holds a
schema for every document a command of the catalog returns, and the schema of the
sidecar takes a file of today and one of an older Kartograf. That the documents
themselves fit is a test of ``test_json_contract.py``.
"""

import importlib.util
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from kartograf.catalog.commands import declared
from kartograf.serialization import SCHEMAS
from kartograf.sources.registry import get_source
from kartograf.sources.sidecar import emit_sidecar

ROOT = Path(__file__).parents[2]
FOLDER = ROOT / "src" / "kartograf" / "schemas"
SHEET = "N-34-130-D-d-2-4"


def _generator():
    spec = importlib.util.spec_from_file_location(
        "generate_schemas", ROOT / "scripts" / "generate_schemas.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _schema(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.schema.json").read_text(encoding="utf-8"))


def test_the_files_are_the_output_of_the_generator():
    files = {path.name: path.read_text("utf-8") for path in FOLDER.glob("*")}

    assert files == _generator().render(), "run `uv run scripts/generate_schemas.py`"


def test_every_document_of_the_catalog_and_the_library_has_a_schema():
    generator = _generator()
    named = {command.result_schema for command in declared().commands} | set(SCHEMAS)

    for schema in sorted(named - generator.NOGATS):
        if schema.startswith("kartograf-test"):  # a class of another test
            continue
        document = json.loads((FOLDER / generator.file_name(schema)).read_text("utf-8"))
        Draft202012Validator.check_schema(document)
        assert document["title"] == schema


def test_a_sidecar_of_today_has_the_present_names_and_fits_its_schema(tmp_path):
    data = tmp_path / f"{SHEET}.asc"
    data.write_text("ncols 1\n", encoding="ascii")

    path = emit_sidecar(
        "pl.gugik.nmt_1m",
        data,
        request={"sheet": SHEET},
        vertical_crs="EVRF2007",
        required=True,
    )

    meta = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator(_schema("kartograf-meta-1")).validate(meta)
    assert meta["provider"] == "GUGIK" == get_source(meta["dataset"]).provider
    assert meta["vertical_crs"] == "EPSG:9651"
    assert meta["downloaded_at"].endswith("Z")
    assert meta["terms_notice"] == []
    assert meta["license"]["attribution"] == "\n".join(meta["attribution"])


@pytest.mark.parametrize(
    "request_",
    [
        {"sheet": SHEET},
        {"bbox": [1.0, 2.0, 3.0, 4.0], "bbox_crs": "EPSG:2180"},
        {"whole_country": True, "version": "2.1.0"},
    ],
)
def test_the_schema_takes_a_sidecar_of_an_older_version(request_):
    old = {
        "schema": "kartograf-meta/1",
        "dataset": "pl.gugik.nmt_1m",
        "provider": "GUGiK",
        "vertical_crs": "EPSG:9651",
        "request": request_,
        "license": {"id": "x", "attribution": "a", "url": "u"},
        "downloaded_at": "2026-10-12T10:00:00.123456+00:00",
        "kartograf_version": "0.9.0",
        "extra": {},
    }

    Draft202012Validator(_schema("kartograf-meta-1")).validate(old)


def test_a_document_of_an_older_release_fits_the_schema_of_its_number():
    """Kartograf 0.15 wrote these without the keys added since (DAT-6.1)."""
    segment = {
        "segment": "nmt/pl_1992_1m_evrf2007",
        "product": "nmt",
        "country": "PL",
        "dataset_key": "pl.gugik.nmt_1m",
        "name": "Digital Terrain Model 1 m (ASC grid)",
        "known": True,
    }
    overview = {
        "schema": "kartograf-store-overview/1",
        "root": "/data",
        "segments": [segment],
    }

    Draft202012Validator(_schema("kartograf-store-overview-1")).validate(overview)
    added = {
        ("kartograf-download-1", "LazTile"): "survey_work_id",
        ("kartograf-store-entries-1", "StoreEntry"): "current",
    }
    for (name, kind), key in added.items():
        found = _schema(name)["$defs"][kind]
        assert key in found["properties"] and key not in found["required"]
    plan = _schema("kartograf-plan-1")
    assert "failed" in plan["properties"] and "failed" not in plan["required"]
