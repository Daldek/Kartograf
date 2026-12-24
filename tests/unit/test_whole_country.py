"""``whole_country`` in every download command (ADR-071): a product is served for a
whole country or refuses it as ``unsupported`` before any request, and the catalog says
which."""

from functools import partial
from typing import Any

import pytest

from kartograf import download_landcover, download_soil, validate_command
from kartograf.catalog.build import command_schema
from kartograf.catalog.commands import declared_commands
from kartograf.exceptions import UnsupportedError, ValidationError

# The products with a national file or, BDOT10k, with every unit package of the country.
SERVED = {
    "landcover download": {"bdot10k", "zabaged", "data50", "data250"},
    "boundaries download": {"admin", "addresses", "special"},
    "geodesy download": {"geoid"},
    "hydro download": {"network", "pgw", "camels"},
    "names download": {"geographic", "world"},
}
DOWNLOADS = sorted(name for name in declared_commands() if name.endswith(" download"))


def _schema(command: str) -> tuple[Any, dict[str, Any]]:
    """The entry of a command in ``commands schema`` and its options by name."""
    (entry,) = command_schema(command).commands
    return entry, {option.name: option for option in entry.options}


def _products(command: str) -> list[str | None]:
    options = _schema(command)[1]
    if "product" not in options:
        return [None]  # SoilGrids
    return [entry.value for entry in options["product"].enum]


CASES = [(name, product) for name in DOWNLOADS for product in _products(name)]


@pytest.mark.parametrize(("command", "product"), CASES)
def test_a_product_serves_the_whole_country_or_refuses_it_as_unsupported(
    command, product
):
    options: dict[str, object] = {"whole_country": True}
    if product is not None:
        options["product"] = product
    try:
        validate_command(command, options)
    except UnsupportedError as error:
        refused = error
    except ValidationError:
        refused = None  # served, and a choice of its file is still missing
    else:
        refused = None

    assert (refused is None) == (product in SERVED.get(command, set()))
    if refused is not None:
        assert refused.reason == "no_whole_country"
        assert refused.option == "whole_country"
        assert (product or "soil") in str(refused)
        assert refused.options  # what to give instead
        assert "whole_country" not in refused.options


@pytest.mark.parametrize("command", DOWNLOADS)
def test_the_schema_of_a_download_names_the_products_of_the_whole_country(command):
    entry, options = _schema(command)
    option = options["whole_country"]
    served = SERVED.get(command, set())
    offered = (("whole_country",) in entry.one_of) if entry.one_of else False

    assert offered == bool(served)
    if not served:
        assert "`unsupported`" in option.description
    elif served != set(_products(command)):
        assert set(option.applies_to["product"]) == served


@pytest.mark.parametrize(
    "download",
    [
        download_soil,
        partial(download_landcover, product="bdot10k"),
        partial(download_landcover, product="bdoo"),
    ],
)
def test_whole_country_of_the_library_is_a_switch(download):
    with pytest.raises(ValidationError, match="--whole-country"):
        download(whole_country="yes")
