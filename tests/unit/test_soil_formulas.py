"""The soil formulas against their specs, sources and Hydrolog's table (Nogat CMP §6).

The reference cases of ``usda_texture`` and ``texture_hsg`` and the table of the class
limits are Hydrolog's, frozen in ``tests/fixtures/hydrolog/``; those of
``texture_ksat`` are the values an open handbook quotes in another unit.
"""

import csv
import hashlib
import importlib
import json
import math
import tomllib
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from kartograf.exceptions import ValidationError
from kartograf.hydrology.hsg import (
    HSG_VALUES,
    TEXTURE_CLASSES,
    TEXTURE_NAMES,
    TEXTURE_TO_HSG,
    _classify_hsg,
    _texture_ksat,
    classify_usda_texture,
    classify_usda_texture_array,
    texture_to_hsg,
)
from scripts.generate_formulas import cards
from scripts.nogat_formulas import (
    assert_case,
    assert_limits,
    load_cases,
    range_cases,
    run_case,
    spec_problems,
    type_cases,
)
from scripts.soil_formulas import TEXTURE_HSG, TEXTURE_KSAT, TIER_A, USDA_TEXTURE

ROOT = Path(__file__).resolve().parents[2]
HYDROLOG = ROOT / "tests" / "fixtures" / "hydrolog"
FUNCTIONS = {
    "usda_texture": classify_usda_texture,
    "texture_ksat": _texture_ksat,
    "texture_hsg": texture_to_hsg,
}
LOWER_LIMITS_UM_PER_S = {"A": 10.0, "B": 4.0, "C": 0.40, "D": 0.0}
"""NEH 630 ch. 7, table 7-1: the Ksat a group is above, in a soil deeper than 100 cm to
a water impermeable layer and to a water table."""
_RELATIONS = {
    "<": np.less,
    "<=": np.less_equal,
    ">": np.greater,
    ">=": np.greater_equal,
}


class _Errors:
    """Kartograf's exceptions as the generated tests judge them."""

    def validation(self, message, details):
        return _Refusal(message, details)

    def calculation(self, message, details):
        return RuntimeError(message)


class _Refusal(Exception):
    code = "validation_error"

    def __init__(self, message, details):
        super().__init__(message)
        self.details = details


def _as_standard(function):
    """The function with its ``ValidationError`` as the module reads one."""

    def call(**inputs):
        try:
            return function(**inputs)
        except ValidationError as error:
            raise _Refusal(str(error), error.details()) from error

    return call


def _generated(spec):
    return [p.values[0] for p in range_cases(spec) + type_cases(spec)]


def _reference_cases():
    return [
        pytest.param(spec, case, id=case.case_id)
        for spec in TIER_A
        for path in spec.reference_cases
        for case in load_cases(ROOT / path, spec.name)
    ]


# --- the specs and their files --------------------------------------------------------


@pytest.mark.parametrize("spec", TIER_A, ids=lambda spec: spec.name)
def test_a_spec_agrees_with_its_function_and_its_evidence(spec):
    module, _, name = spec.function.rpartition(".")

    function = getattr(importlib.import_module(module), name)

    assert spec_problems(spec, function, root=ROOT) == []


def test_the_cards_are_valid():
    schema = ROOT / "schemas" / "nogat" / "card-1.schema.json"
    validator = Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))

    for name, text in cards().items():
        assert list(validator.iter_errors(tomllib.loads(text))) == [], name


def test_the_files_of_hydrolog_are_those_its_record_names():
    record = json.loads((HYDROLOG / "soil_specs.json").read_text(encoding="utf-8"))

    for name, file in record["files"].items():
        digest = hashlib.sha256((HYDROLOG / name).read_bytes()).hexdigest()
        assert digest == file["sha256"], name
    table = "usda_texture_classes.csv"
    own = ROOT / "src" / "kartograf" / "_data" / table
    assert own.read_bytes() == (HYDROLOG / table).read_bytes()
    assert record["formula_versions"] == {
        spec.name: spec.formula_version for spec in (USDA_TEXTURE, TEXTURE_HSG)
    }


# --- cases, ranges and properties (CMP-6.1, CMP-6.5) ----------------------------------


@pytest.mark.parametrize(("spec", "case"), _reference_cases())
def test_reference_cases(spec, case):
    assert_case(spec, FUNCTIONS[spec.name], case)


@pytest.mark.parametrize("spec", TIER_A, ids=lambda spec: spec.name)
def test_limits_and_accepted_values(spec):
    for case in _generated(spec):
        if case.expect == "ok":
            run_case(spec, FUNCTIONS[spec.name], case)
    assert_limits(spec, FUNCTIONS[spec.name])


@pytest.mark.parametrize(
    "case",
    [case for case in _generated(USDA_TEXTURE) if case.expect != "ok"],
    ids=lambda case: case.id,
)
def test_an_amount_that_is_none_is_refused(case):
    run_case(USDA_TEXTURE, _as_standard(classify_usda_texture), case, _Errors())


@pytest.mark.parametrize(
    "case",
    [case for case in _generated(TEXTURE_HSG) if case.expect != "ok"],
    ids=lambda case: case.id,
)
def test_another_value_than_a_class_has_no_group(case):
    with pytest.raises(ValidationError) as caught:
        texture_to_hsg(**case.inputs)

    assert caught.value.option == "texture_class"
    assert caught.value.allowed == tuple(TEXTURE_CLASSES)


# --- the class limits (CMP-6.2, CMP-6.6) ----------------------------------------------


def _classes_of_the_table(clay, sand, silt):
    """The code of the one class whose rows hold, in whole numbers.

    The coefficients are doubled (one is 1.5), and a row compares
    ``100 (a clay + b sand + c silt)`` with ``k`` times the total.
    """
    held: dict[tuple[str, str], np.ndarray] = {}
    table = (HYDROLOG / "usda_texture_classes.csv").read_text(encoding="utf-8")
    for row in csv.DictReader(table.splitlines()):
        a, b, c = (int(2 * float(row[name])) for name in ("clay", "sand", "silt"))
        amount = 100 * (a * clay + b * sand + c * silt)
        limit = 2 * int(row["percent"]) * (clay + sand + silt)
        key = (row["texture_class"], row["alternative"])
        rows = _RELATIONS[row["relation"]](amount, limit)
        held[key] = held.get(key, True) & rows
    assert {name for name, _ in held} == set(TEXTURE_CLASSES)
    assert (sum(rows.astype(int) for rows in held.values()) == 1).all()
    return sum(rows * TEXTURE_CLASSES[name] for (name, _), rows in held.items())


@pytest.mark.parametrize("total", [100, 1000], ids=["percent", "g/kg"])
def test_every_composition_in_whole_numbers_has_the_class_of_the_table(total):
    clay = np.repeat(np.arange(total + 1), np.arange(total + 1, 0, -1))
    sand = np.concatenate([np.arange(total + 1 - c) for c in range(total + 1)])
    silt = total - clay - sand

    codes = classify_usda_texture_array(clay, sand, silt)

    assert len(codes) == (total + 1) * (total + 2) // 2
    np.testing.assert_array_equal(codes, _classes_of_the_table(clay, sand, silt))


@pytest.mark.parametrize("divisor", [10, 100, 1000], ids=["percent", "tens", "shares"])
def test_decimals_have_the_class_of_the_same_composition_in_g_per_kg(divisor):
    """Clay 5.4 % and silt 6.9 % are on the limit of the sands, as 54 and 69 g/kg."""
    clay = np.repeat(np.arange(1001), np.arange(1001, 0, -1))
    sand = np.concatenate([np.arange(1001 - c) for c in range(1001)])
    whole = clay, sand, 1000 - clay - sand

    codes = classify_usda_texture_array(*(axis / divisor for axis in whole))

    np.testing.assert_array_equal(codes, _classes_of_the_table(*whole))


@pytest.mark.parametrize("name", ["clay", "sand", "silt"])
def test_a_negative_amount_in_a_cell_with_data_is_refused(name):
    cells = {
        key: np.array([[200.0, 400.0]], np.float32) for key in ("clay", "sand", "silt")
    }
    cells[name][0, 1] = -32768.0
    tags = tuple(-32768.0 if key == name else None for key in cells)

    with pytest.raises(ValidationError, match="nodata value") as caught:
        _classify_hsg(*cells.values(), (None, None, None))

    assert caught.value.option == name
    assert caught.value.reason == "outside_physical_range"
    assert _classify_hsg(*cells.values(), tags).tolist() == [[3, 0]]


def test_a_gap_gets_no_group():
    clay = np.array([0.0, 200.0, math.nan, 200.0, 0.0])
    sand = np.array([0.0, -32768.0, 400.0, math.inf, 1000.0])
    silt = np.array([0.0, 400.0, 400.0, 400.0, 0.0])

    codes = _classify_hsg(clay, sand, silt, (None, -32768.0, None))

    assert codes.tolist() == [0, 0, 0, 0, HSG_VALUES["A"]]


# --- the groups and the conductivities ------------------------------------------------


def test_every_group_is_that_of_neh_630_table_7_1_for_the_ksat_of_the_class():
    um_per_s = {
        name: _texture_ksat(name) * 10_000 / 3600 for name in TEXTURE_NAMES.values()
    }

    assert {
        name: next(g for g, low in LOWER_LIMITS_UM_PER_S.items() if ksat > low)
        for name, ksat in um_per_s.items()
    } == TEXTURE_TO_HSG


def test_every_class_but_silt_has_a_case_of_its_conductivity():
    cases = load_cases(ROOT / TEXTURE_KSAT.reference_cases[0], TEXTURE_KSAT.name)

    found = {case.inputs["texture_class"] for case in cases}

    assert found == set(TEXTURE_CLASSES) - {"silt"}
