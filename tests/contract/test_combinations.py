"""The rows of ``combinations`` (``commands schema --form``) are what the commands take.

Each row is compared with the check of a call that a download makes before its first
request: all its calls are taken, and none next to them that no row has.
"""

import itertools
from functools import cache

import pytest

from kartograf.catalog import command_schema
from kartograf.commands import validate_command
from kartograf.exceptions import KartografError

COMMANDS = ("elevation download", "imagery download")
RECTANGLES = {"pl": [20.99, 52.19, 21.02, 52.21], "cz": [16.58, 49.18, 16.62, 49.2]}
BORDER = [18.6, 49.73, 18.66, 49.77]
SHEETS = {
    "pl1992": "N-34-139-A-c-1-3",
    "pl2000": "7.150.23.17",
    "cz_sm5": "CTES96",
    "cz_tm33": "758_5514",
}
# A value of each option that chooses among the data of a call.
CHOICES = {
    "year": 2023,
    "years": "2021-2023",
    "all_campaigns": True,
    "full_sheet": True,
    "min_points_per_m2": 12,
}


@cache
def _entry(command):
    (entry,) = command_schema(command, form=True).commands
    return entry


def _takes(command, call):
    try:
        validate_command(command, call)
    except KartografError:
        return False
    return True


def _areas(row):
    """The areas of a row: a rectangle, and a sheet of each of its systems."""
    if "bbox" in row.area:
        area = {"bbox": RECTANGLES[row.country], "crs": "EPSG:4326"}
        yield None, {"country": row.country, **area}
    for system in row.sheets:
        yield system, {"sheet": SHEETS[system]}


def _calls(row, system):
    """The option values of the calls of a row, without what a sheet code says."""
    names = [
        n for n in row.options if system is None or n not in ("sheet_system", "scale")
    ]
    for values in itertools.product(*(row.options[name] for name in names)):
        yield dict(zip(names, values, strict=True))


ROWS = [
    pytest.param(command, row, id=f"{row.product}-{row.country}-{number}")
    for command in COMMANDS
    for number, row in enumerate(_entry(command).combinations)
]


@pytest.mark.parametrize(("command", "row"), ROWS)
def test_every_call_of_a_row_is_taken_with_its_own_choices_alone(command, row):
    named = {option.name for option in _entry(command).options}
    for system, area in _areas(row):
        call = {}
        for call in _calls(row, system):
            assert _takes(command, {"product": row.product, **area, **call}), call
        for name in CHOICES.keys() & named:
            chosen = {"product": row.product, **area, **call, name: CHOICES[name]}
            assert _takes(command, chosen) == (name in row.optional), (system, name)


@pytest.mark.parametrize("command", COMMANDS)
def test_no_call_next_to_the_rows_is_taken(command):
    entry = _entry(command)
    values = {o.name: [v.value for v in o.enum] for o in entry.options if o.enum}
    listed: dict[tuple, set] = {}
    asked = []
    for row in entry.combinations:
        for system, area in _areas(row):
            place = (row.product, row.country, system)
            for call in _calls(row, system):
                listed.setdefault(place, set()).add(frozenset(call.items()))
                asked.append((place, area, call))
    seen = set()
    for place, area, call in asked:
        for name in call.keys() & values.keys():
            for value in values[name]:
                other = {**call, name: value}
                key = frozenset(other.items())
                # a call may leave out what only one value goes with
                if any(key <= known for known in listed[place]) or (place, key) in seen:
                    continue
                seen.add((place, key))
                assert not _takes(command, {"product": place[0], **area, **other}), (
                    place,
                    other,
                )
    assert seen


def test_a_product_without_a_row_for_a_country_has_no_data_there():
    for command in COMMANDS:
        entry = _entry(command)
        products = next(o for o in entry.options if o.name == "product").enum
        rows = {(row.product, row.country) for row in entry.combinations}
        assert {product.value for product in products} == {p for p, _ in rows}


def test_both_countries_follow_a_row_of_each():
    rows = _entry("elevation download").combinations
    area = {"country": "auto", "bbox": BORDER, "crs": "EPSG:4326"}
    per_country = {
        option.name
        for option in _entry("elevation download").options
        if option.per_country
    }
    assert per_country == {"resolution", "vertical_crs"}
    for product in ("nmt", "nmpt"):
        polish, czech = (
            next(
                row
                for row in rows
                if (row.product, row.country) == (product, country)
                and "cutout" in row.options
            )
            for country in ("pl", "cz")
        )
        for here, there in itertools.product(_calls(polish, None), _calls(czech, None)):
            both = {name: {"pl": here[name], "cz": there[name]} for name in per_country}
            call = {"product": product, **area, **here, **both}
            assert _takes("elevation download", call), call
    clouds = {"product": "laz", **area, "model": "dmr5g", "vertical_crs": "EVRF2007"}
    assert _takes("elevation download", clouds)
    for name in ("year", "years", "all_campaigns", "min_points_per_m2"):
        # an option of the Polish row alone
        assert not _takes("elevation download", {**clouds, name: CHOICES[name]})
