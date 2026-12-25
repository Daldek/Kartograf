"""The catalog documents ``kartograf-command-list/1`` and ``kartograf-commands/1``
(AGI-2.4, spec 8.1, 8.5), built from synthetic declarations; the parts on the real
declarations are in ``tests/contract/test_commands_schema.py``."""

import dataclasses
import json

import pytest

from kartograf import messages
from kartograf.catalog import build
from kartograf.catalog.build import (
    build_entries,
    command_schema,
    declared_options,
    effects,
    is_option,
    list_commands,
)
from kartograf.catalog.commands import Declared
from kartograf.catalog.model import (
    CommandCatalog,
    CommandList,
    OptionEntry,
    OptionI18nEntry,
    OptionPolishTexts,
    RestEntry,
)
from kartograf.catalog.spec import (
    Command,
    Constraint,
    Example,
    Group,
    Param,
)
from kartograf.exceptions import ValidationError
from kartograf.messages import Text, message
from kartograf.serialization import SCHEMAS, encode

_PRODUCTS = ("nmt", "nmpt")


def _params() -> tuple[Param, ...]:
    return (
        Param(
            "product",
            "str",
            lambda: "Product (required).",
            allowed=lambda: _PRODUCTS,
            choices=True,
            required=True,
        ),
        Param(
            "sheet",
            "str",
            "Sheet code.",
            metavar="GODLO",
            normalize="strip",
            accepts=("pl1992", "pl2000"),
            examples=("N-34-130-D-d-2-4",),
        ),
        Param(
            "bbox",
            "bbox",
            "Area rectangle.",
            metavar="BBOX",
        ),
        Param(
            "bbox_crs",
            "bbox_crs",
            "CRS of the rectangle.",
            allowed=("EPSG:2180", "EPSG:4326"),
            cli_default="EPSG:2180",
        ),
        Param(
            "resolution",
            "per_country",
            "Grid resolution.",
            allowed=("1m", "5m"),
        ),
        Param(
            "format",
            "str_list",
            "File formats.",
            allowed=("ASC", "XYZ"),
        ),
        Param(
            "limit",
            "int",
            "Most entries.",
            default=10,
            minimum=1,
            maximum=100,
            unit="entries",
        ),
        Param(
            "all_campaigns",
            "flag",
            "Every flight.",
            default=False,
        ),
        Param(
            "root",
            "path",
            "Store directory.",
            flag="--root",
            short="-o",
            dest="output",
            required=True,
            path_role="root",
        ),
        Param(
            "check",
            "flag",
            "Plan without effects.",
            argument=None,
        ),
        Param(
            "group",
            "str",
            "The group of the sources.",
            flag=None,
            fixed="elevation",
        ),
        Param(
            "quiet",
            "flag",
            "No progress bar.",
            argument=None,
            short="-q",
        ),
    )


def _commands() -> tuple[Command, ...]:
    return (
        Command(
            "elevation download",
            "Download NMT and NMPT",
            "data",
            "download_data",
            "kartograf-download/1",
            _params(),
            description="Download the data into a versioned store.",
            effects=("network", "store_write"),
            check_function="check_data",
            check_result_schema="kartograf-plan/1",
            constraints=(
                Constraint(
                    "one_of",
                    ("sheet", "bbox"),
                    "Podaj dokladnie jeden obszar: --sheet albo --bbox",
                ),
                Constraint("requires", ("bbox_crs",), "bbox_crs z bbox", "bbox"),
            ),
            examples=(
                Example({"product": "nmt", "sheet": "N-34-130-D-d-2-4"}, title="Sheet"),
                Example(
                    {"product": "nmpt", "bbox": [1, 2, 3, 4], "bbox_crs": "EPSG:2180"},
                    title="Area",
                    result={"schema": "kartograf-download/1", "ok": True},
                ),
            ),
            rules=("Check first.",),
            errors=("validation_error", "io_error"),
            family="data",
            core=True,
        ),
        Command(
            "elevation list-sources",
            "List the sources",
            "query",
            "list_sources",
            "kartograf-sources/1",
            (_params()[10],),
            description="The registered sources.",
            examples=(Example({}, title="The sources"),),
            family="discovery",
            cardinality="bounded",
        ),
        Command(
            "cache clear",
            "Delete every cache entry",
            "manage",
            "clear_cache",
            "kartograf-cache/1",
            (),
            description="Delete the cache.",
            effects=("cache_delete",),
            destructive=True,
            examples=(Example({}, title="Clear"),),
        ),
        Command(
            "sheet parse",
            "Recognise a sheet code",
            "query",
            "describe_sheet",
            "kartograf-sheet/1",
            (
                Param(
                    "sheet",
                    "str",
                    "Sheet code.",
                    positional=True,
                    required=True,
                ),
            ),
            description="Offline.",
            examples=(Example({"sheet": "N-34-130-D"}, title="A sheet"),),
            family="discovery",
        ),
    )


def _groups() -> tuple[Group, ...]:
    return (
        Group(
            "elevation",
            "Elevation",
            "NMT and NMPT",
            products=lambda: [("nmt", "Terrain model"), ("nmpt", "Surface model")],
        ),
        Group(
            "sheet",
            "Sheet codes",
            "Sheet codes",
        ),
        Group(
            "cache",
            "Cache",
            "The metadata cache",
            position=2,
        ),
    )


@pytest.fixture
def synthetic(monkeypatch):
    """``list_commands`` and ``command_schema`` over the synthetic declarations, with
    the caches cleared before and after (the process builds the documents once)."""
    monkeypatch.setattr(build, "declared", lambda: Declared(_commands(), _groups()))
    _forget_documents()
    yield
    _forget_documents()


def _forget_documents():
    """Drop the documents the process built once (``functools.cache``)."""
    build._entries.cache_clear()
    build._list.cache_clear()


def _entry(name: str):
    return next(e for e in build_entries(_commands(), _groups()) if e.name == name)


def test_the_list_has_every_group_and_command_in_catalog_order(synthetic):
    document = list_commands()

    assert isinstance(document, CommandList)
    assert document.schema == "kartograf-command-list/1"
    assert SCHEMAS["kartograf-command-list/1"] == (CommandList,)
    assert (document.tool, document.version) == ("kartograf", build._version())
    # the groups of ``kartograf --help``: the position first, then the name
    assert [g.name for g in document.groups] == ["elevation", "sheet", "cache"]
    assert [c.name for c in document.commands] == [
        "elevation download",
        "elevation list-sources",
        "cache clear",
        "sheet parse",
    ]
    assert list(document.to_dict()) == [
        "schema",
        "tool",
        "version",
        "groups",
        "commands",
    ]


def test_a_row_of_the_list_is_short_and_says_what_the_command_does_to_the_world(
    synthetic,
):
    rows = {c.name: c for c in list_commands().commands}
    download = rows["elevation download"]

    assert dataclasses.asdict(download) == {
        "name": "elevation download",
        "operation_id": "kartograf_elevation_download",
        "summary": "Download NMT and NMPT",
        "families": ("data", "core"),
        "read_only": False,
        "check": "elevation download",  # the plan is the command with check
        "effects": {
            "read_only": False,
            "writes": "add",
            "idempotent": True,
            "network": True,
            "destructive": False,
        },
        # a proxy (Latarnik) routes the plan of a data command by the list
        "rest": {"method": "POST", "path": "/api/v1/elevation/download", "key": True},
        "computation_version": None,  # it computes nothing: no key in the JSON
    }
    assert (rows["cache clear"].read_only, rows["cache clear"].families) == (False, ())
    assert (rows["sheet parse"].read_only, rows["sheet parse"].check) == (True, None)
    assert rows["sheet parse"].operation_id == "kartograf_sheet_parse"
    assert rows["elevation list-sources"].operation_id == (
        "kartograf_elevation_list_sources"
    )


def test_the_groups_of_the_list_name_their_products_from_the_provider(synthetic):
    groups = {g.name: g for g in list_commands().groups}

    assert groups["elevation"].products == ("nmt", "nmpt")
    assert groups["elevation"].summary == "Elevation"
    assert groups["sheet"].products == ()
    assert list(groups["cache"].__dict__) == ["name", "summary", "products"]


def test_the_list_is_built_once_and_a_schema_reuses_its_entries(synthetic, monkeypatch):
    built = []
    original = build.command_entry

    def counting(command, summaries, **kwargs):
        built.append(command.id)
        return original(command, summaries, **kwargs)

    monkeypatch.setattr(build, "command_entry", counting)

    first = list_commands()
    second = list_commands()
    one = command_schema("sheet parse")
    other = command_schema("kartograf_sheet_parse")

    assert first is second
    assert one.commands[0] is other.commands[0]
    assert len(built) == 4  # every command once


def test_command_schema_takes_the_name_or_the_operation_id(synthetic):
    by_name = command_schema("elevation download")
    by_operation = command_schema("kartograf_elevation_download")

    assert isinstance(by_name, CommandCatalog)
    assert by_name.schema == "kartograf-commands/1"
    assert SCHEMAS["kartograf-commands/1"] == (CommandCatalog,)
    assert by_name == by_operation
    assert [c.name for c in by_name.commands] == ["elevation download"]
    assert (by_name.tool, by_name.version) == ("kartograf", build._version())
    assert list(by_name.to_dict()) == ["schema", "tool", "version", "commands"]


@pytest.mark.parametrize(
    "given", ["elevation nope", "elevation", "", "KARTOGRAF_X", None]
)
def test_command_schema_of_an_unknown_command_names_the_known_ones(synthetic, given):
    with pytest.raises(ValidationError) as caught:
        command_schema(given)

    error = caught.value
    assert error.option == "command"
    assert error.allowed == (
        "elevation download",
        "elevation list-sources",
        "cache clear",
        "sheet parse",
    )
    assert "kartograf commands list" in (error.hint or "")
    assert ("no command given" if given is None else repr(given)) in str(error)


def test_an_option_has_an_argument_of_the_function_or_is_the_plan_option(synthetic):
    command = _commands()[0]
    params = {p.name: p for p in command.params}

    assert {name for name, p in params.items() if is_option(command, p)} == {
        "product",
        "sheet",
        "bbox",
        "bbox_crs",
        "resolution",
        "format",
        "limit",
        "all_campaigns",
        "root",
        "check",  # no function takes it, the command has a check
    }
    assert [p.name for p in declared_options(command)][-1] == "check"
    # without a check the plan option is no option; a fixed argument never is
    sources = _commands()[1]
    assert not any(is_option(sources, p) for p in sources.params)
    without_check = dataclasses.replace(
        command, check_function=None, check_result_schema=None
    )
    assert "check" not in {p.name for p in declared_options(without_check)}


def test_the_options_of_a_command_are_typed_and_bounded(synthetic):
    options = {o.name: o for o in _entry("elevation download").options}

    assert [o.name for o in _entry("elevation download").options] == [
        "product",
        "sheet",
        "bbox",
        "bbox_crs",
        "resolution",
        "format",
        "limit",
        "all_campaigns",
        "root",
        "check",
    ]
    assert (options["product"].type, options["product"].required) == ("string", True)
    assert options["bbox"].type == "array" and options["bbox"].items == "number"
    assert options["bbox"].unit == "m, or degrees for EPSG:4326"
    assert options["bbox_crs"].type == "string"
    assert options["resolution"].type == "string"  # or {"pl": ..., "cz": ...}
    assert (options["format"].type, options["format"].items) == ("array", "string")
    assert (options["limit"].type, options["limit"].unit) == ("integer", "entries")
    assert (options["limit"].minimum, options["limit"].maximum) == (1, 100)
    assert (options["limit"].default, options["all_campaigns"].default) == (10, False)
    assert options["all_campaigns"].type == "boolean"
    assert options["sheet"].examples == ("N-34-130-D-d-2-4",)
    assert options["root"].path_role == "root"
    assert options["product"].path_role is None
    assert options["check"].type == "boolean"
    assert options["check"].description == "Plan without effects."


def test_the_choice_of_the_area_is_the_one_of_group(synthetic):
    options = {o.name: o for o in _entry("elevation download").options}

    assert {name for name, o in options.items() if o.one_of} == {"sheet", "bbox"}
    assert options["sheet"].one_of == options["bbox"].one_of == "area"
    assert (
        options["sheet"].description
        == "Sheet code. Give exactly one of `sheet`, `bbox`."
    )
    assert options["bbox"].description.endswith(" Give exactly one of `sheet`, `bbox`.")
    assert options["bbox_crs"].description == "CRS of the rectangle."  # not a member


def test_two_choices_of_an_area_in_one_command_are_refused():
    command = dataclasses.replace(
        _commands()[0],
        constraints=(
            Constraint("one_of", ("sheet", "bbox"), "x"),
            Constraint("one_of", ("product", "bbox"), "y"),
        ),
    )

    with pytest.raises(ValueError, match="one_of"):
        build_entries((command,), _groups()[:1])


def _options(command: Command, *, form: bool = False) -> dict[str, OptionEntry]:
    entry = build.command_entry(command, {}, form=form)
    return {option.name: option for option in entry.options}


def test_the_rules_on_an_option_name_what_it_requires_and_excludes():
    command = dataclasses.replace(
        _commands()[0],
        constraints=(
            Constraint("requires", ("bbox_crs",), "x", "bbox"),
            Constraint("excludes", ("sheet", "quiet"), "y", "bbox"),
            Constraint("excludes", ("resolution", "sheet"), "z", "bbox"),
        ),
    )

    options = _options(command)

    assert options["bbox"].requires == ("bbox_crs",)
    # two rules of a kind merge in the order of the declaration; ``quiet`` is a flag
    # only the CLI has, so a form has no field of it to disable
    assert options["bbox"].excludes == ("sheet", "resolution")
    assert not {"requires", "excludes"} & set(encode(options["sheet"]))  # type: ignore[arg-type]


def test_the_conditions_of_the_rules_say_where_an_option_applies_and_is_required():
    command = dataclasses.replace(
        _commands()[0],
        constraints=(
            Constraint("applies_to", (), "x", "limit", {"product": ["nmt", "nmpt"]}),
            Constraint(
                "applies_to", (), "y", "limit", {"product": ["nmpt"], "bbox": True}
            ),
            Constraint("required_when", (), "z", "resolution", {"product": ["nmt"]}),
            Constraint("required_when", (), "w", "resolution", {"product": ["nmpt"]}),
        ),
    )

    options = {name: encode(option) for name, option in _options(command).items()}

    # the option applies where every one of its rules holds...
    assert options["limit"]["applies_to"] == {"product": ["nmpt"], "bbox": True}  # type: ignore[index]
    # ...and is required where any of them does
    assert options["resolution"]["required_when"] == {"product": ["nmt", "nmpt"]}  # type: ignore[index]
    assert "applies_to" not in options["resolution"]  # type: ignore[operator]


@pytest.mark.parametrize(
    "rules",
    [
        (
            Constraint("applies_to", (), "x", "limit", {"product": ["nmt"]}),
            Constraint("applies_to", (), "y", "limit", {"product": ["nmpt"]}),
        ),
        (
            Constraint("required_when", (), "x", "limit", {"product": ["nmt"]}),
            Constraint("required_when", (), "y", "limit", {"bbox": True}),
        ),
    ],
    ids=["applies-nowhere", "required-where-either"],
)
def test_rules_of_one_kind_that_no_single_condition_says_are_refused(rules):
    command = dataclasses.replace(_commands()[0], constraints=rules)

    with pytest.raises(ValueError, match="'limit'"):
        build.command_entry(command, {})


def test_an_any_of_rule_and_a_rule_about_a_cli_flag_stay_in_the_prose():
    command = dataclasses.replace(
        _commands()[0],
        constraints=(
            Constraint("any_of", ("sheet", "bbox"), "x"),
            Constraint("applies_to", (), "y", "limit", {"quiet": True}),
            Constraint("required_when", (), "z", "quiet", {"bbox": True}),
        ),
    )

    data = encode(build.command_entry(command, {}))

    assert "one_of" not in data  # type: ignore[operator]
    fields = {"one_of", "requires", "excludes", "applies_to", "required_when"}
    for option in data["options"]:  # type: ignore[index]
        assert not fields & set(option), option["name"]


def test_the_choice_of_a_command_is_its_required_one_of_never_the_optional_target():
    command = dataclasses.replace(
        _commands()[0],
        params=(
            *_commands()[0].params,
            Param("output_dir", "path", "Plain files.", path_role="output"),
        ),
        constraints=(
            Constraint(
                "one_of", ("output_dir", "root"), "x", group="target", optional=True
            ),
            Constraint("one_of", ("sheet", "bbox"), "y"),
            Constraint("one_of", ("resolution", "format"), "z", group="grid"),
        ),
    )

    entry = build.command_entry(command, {})
    options = {option.name: option for option in entry.options}

    # one alternative per option; commands-1 holds one choice, the first one required
    assert encode(entry)["one_of"] == [["sheet"], ["bbox"]]  # type: ignore[index]
    # the options keep their groups, the others too
    assert options["sheet"].one_of == options["bbox"].one_of == "area"
    assert options["output_dir"].one_of == options["root"].one_of == "target"
    assert options["resolution"].one_of == "grid"


def test_the_allowed_values_come_from_the_provider_with_their_meanings(synthetic):
    options = {o.name: o for o in _entry("elevation download").options}

    assert [(v.value, v.meaning) for v in options["product"].enum or ()] == [
        ("nmt", "Digital terrain model (bare earth); PL and CZ."),
        (
            "nmpt",
            "Digital surface model (with the objects on the ground); PL and CZ.",
        ),
    ]
    assert [v.value for v in options["bbox_crs"].enum or ()] == [
        "EPSG:2180",
        "EPSG:4326",
    ]
    assert [v.value for v in options["resolution"].enum or ()] == ["1m", "5m"]
    assert options["sheet"].enum is None and options["limit"].enum is None


def test_a_value_without_a_meaning_is_not_published():
    command = dataclasses.replace(
        _commands()[0],
        params=(
            dataclasses.replace(_commands()[0].params[0], allowed=("nmt", "no-such")),
        ),
        constraints=(),
        examples=(Example({"product": "nmt"}, title="x"),),
    )

    with pytest.raises(KeyError, match="no-such"):
        build_entries((command,), _groups()[:1])


def test_the_commands_the_schema_names_say_themselves(synthetic):
    schema = dataclasses.replace(
        _commands()[3],
        id="commands schema",
        function="command_schema",
        params=(
            Param(
                "command",
                "str",
                "The command.",
                allowed=lambda: [c.id for c in _commands()],
                required=True,
            ),
        ),
        examples=(Example({"command": "sheet parse"}, title="A command"),),
    )
    groups = (*_groups(), Group("commands", "Commands", "The catalog"))
    entries = build_entries((*_commands(), schema), groups)

    (command,) = entries[-1].options
    assert [(v.value, v.meaning) for v in command.enum or ()][:2] == [
        ("elevation download", "Download NMT and NMPT"),
        ("elevation list-sources", "List the sources"),
    ]


def test_effects_say_what_a_command_changes(synthetic):
    entries = {e.name: e.effects for e in build_entries(_commands(), _groups())}

    assert dataclasses.asdict(entries["elevation download"]) == {
        "read_only": False,
        "writes": "add",
        "idempotent": True,
        "network": True,
        "destructive": False,
    }
    assert dataclasses.asdict(entries["elevation list-sources"]) == {
        "read_only": True,
        "writes": "none",
        "idempotent": True,
        "network": False,
        "destructive": False,
    }
    assert (entries["cache clear"].writes, entries["cache clear"].destructive) == (
        "delete",
        True,
    )


@pytest.mark.parametrize(
    ("declared_effects", "read_only"),
    [
        ((), True),
        (("network",), True),
        (("store_write",), False),
        (("cache_write",), False),
        (("cache_delete",), False),
    ],
)
def test_a_command_is_read_only_unless_it_writes_somewhere(declared_effects, read_only):
    command = dataclasses.replace(
        _commands()[1], effects=declared_effects, destructive=False
    )

    assert effects(command).read_only is read_only
    assert (effects(command).writes == "none") is read_only


def test_a_read_only_command_is_never_destructive():
    command = dataclasses.replace(_commands()[1], effects=(), destructive=True)

    assert effects(command).destructive is False


def test_a_data_command_is_served_as_a_post_that_needs_the_key():
    """Its plan is ``POST ...?check=true``; the server refuses its run (ADR-063)."""
    assert build.rest(_commands()[0]) == RestEntry(
        "POST", "/api/v1/elevation/download", key=True
    )


@pytest.mark.parametrize(
    ("params", "method"),
    [((), "GET"), ((Param("plan", "plan", "A saved plan."),), "POST")],
    ids=["query", "object"],
)
def test_a_read_only_command_is_a_get_unless_an_option_is_an_object(params, method):
    command = dataclasses.replace(_commands()[3], params=params)  # sheet parse

    assert build.rest(command) == RestEntry(method, "/api/v1/sheet/parse", key=False)


@pytest.mark.parametrize(
    ("name", "declared_effects"),
    [
        ("store overview", ()),
        ("cache stats", ()),
        ("config show", ()),
        ("gui serve", ()),
        ("sheet keep", ("cache_write",)),
    ],
)
def test_a_command_of_the_user_s_machine_or_one_that_writes_has_no_route(
    name, declared_effects
):
    command = dataclasses.replace(_commands()[3], id=name, effects=declared_effects)

    assert build.rest(command) is None


def test_the_examples_have_the_call_a_result_excerpt_and_the_title(synthetic):
    first, second = _entry("elevation download").examples

    assert first.call == (
        "kartograf elevation download --product nmt --sheet N-34-130-D-d-2-4 -o ./data"
    )
    assert first.title == "Sheet"
    assert first.result["schema"] == "kartograf-download/1"  # the excerpt of the schema
    assert second.call.endswith("--product nmpt --bbox 1,2,3,4 -o ./data")
    assert second.result == {"schema": "kartograf-download/1", "ok": True}


def test_the_texts_are_english_with_the_polish_ones_in_i18n(synthetic, monkeypatch):
    texts = {
        "summary": Text("Download NMT and NMPT", "Pobierz NMT i NMPT"),
        "description": Text(
            "Download the data into a versioned store.",
            "Pobierz dane do magazynu wersji",
        ),
        "rule": Text("Check first.", "Najpierw sprawdz."),
    }
    real = messages._catalog
    monkeypatch.setattr(
        messages, "_catalog", lambda area: texts if area == "x" else real(area)
    )
    command = dataclasses.replace(
        _commands()[0],
        summary=message("x.summary"),
        description=message("x.description"),
        rules=(message("x.rule"),),
    )

    entry = build.command_entry(command, {})

    assert (entry.summary, entry.description) == (
        "Download NMT and NMPT",
        "Download the data into a versioned store.",
    )
    assert entry.rules == ("Check first.",)
    assert dataclasses.asdict(entry.i18n) == {
        "pl": {
            "summary": "Pobierz NMT i NMPT",
            "description": "Pobierz dane do magazynu wersji",
            "rules": ("Najpierw sprawdz.",),
        }
    }
    assert entry.errors == ("validation_error", "io_error")
    assert (entry.function, entry.result.schema) == (
        "download_data",
        "kartograf-download/1",
    )
    assert (entry.result.cardinality, entry.families) == ("single", ("data", "core"))
    assert _entry("elevation list-sources").result.cardinality == "bounded"


def test_the_page_of_a_form_gives_each_option_its_section_and_polish_texts():
    product, sheet, bbox = _commands()[0].params[:3]
    command = dataclasses.replace(
        _commands()[0],
        params=(
            dataclasses.replace(product, section=message("catalog.section_selection")),
            dataclasses.replace(
                sheet, description=message("catalog.sheet_description")
            ),
            bbox,
            Param("lod", "int", "Level of detail.", allowed=("1", "2")),
        ),
        constraints=(Constraint("one_of", ("sheet", "bbox"), "x"),),
        examples=(Example({"product": "nmt"}, title="x"),),
    )

    plain = _options(command)
    form = _options(command, form=True)

    assert form["product"].section == "Product and area"
    assert form["product"].i18n == OptionI18nEntry(
        OptionPolishTexts(
            "Product (required).",  # a text that is no catalog message stays as it is
            "Produkt i obszar",
            {
                "nmt": "Numeryczny model terenu (sam grunt, bez obiektów); PL i CZ.",
                "nmpt": (
                    "Numeryczny model pokrycia terenu (z obiektami na powierzchni); "
                    "PL i CZ."
                ),
            },
        )
    )
    # the rule of the group is said in Polish after the Polish description
    assert form["sheet"].i18n.pl.description == (  # type: ignore[union-attr]
        message("catalog.sheet_description", "pl")
        + ". Podaj dokładnie jedno z: `sheet`, `bbox`."
    )
    assert form["sheet"].description == plain["sheet"].description
    # an integer value is keyed by its text; an option without a section has none
    assert form["lod"].i18n.pl.enum == {  # type: ignore[union-attr]
        "1": "Poziom szczegółowości 1 (LoD1).",
        "2": "Poziom szczegółowości 2 (LoD2).",
    }
    assert form["bbox"].section is None
    assert "section" not in encode(form["bbox"].i18n)["pl"]  # type: ignore[index]
    # the default page carries neither (DOC-1.7: it stays within its budget)
    assert all(o.section is None and o.i18n is None for o in plain.values())


def test_a_provider_description_is_resolved_when_the_document_is_built(synthetic):
    options = {o.name: o for o in _entry("elevation download").options}

    assert options["product"].description == "Product (required)."


def test_option_json_leaves_out_the_keys_without_a_value():
    bare = OptionEntry("limit", "integer", False, "Most entries.")
    sparse = OptionEntry("limit", "integer", True, "Most.", minimum=1, default=0)

    assert bare.__json__(None) == {  # type: ignore[arg-type]
        "name": "limit",
        "type": "integer",
        "required": False,
        "description": "Most entries.",
    }
    # a default that is false or zero is a value; the keys keep their order
    assert list(sparse.__json__(None)) == [  # type: ignore[arg-type]
        "name",
        "type",
        "required",
        "default",
        "min",
        "description",
    ]


def test_documents_are_immutable_data(synthetic):
    document = command_schema("elevation download")
    (entry,) = document.commands

    with pytest.raises(dataclasses.FrozenInstanceError):
        document.tool = "other"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.options[0].name = "other"  # type: ignore[misc]
    assert isinstance(document.commands, tuple) and isinstance(entry.options, tuple)
    assert json.loads(document.to_json()) == json.loads(document.to_json(indent=None))


@pytest.mark.parametrize(
    "fields",
    [
        {"constraints": (Constraint("requires", ("nope",), "x", "sheet"),)},
        {"constraints": (Constraint("applies_to", (), "x", "sheet", {"nope": True}),)},
        {"examples": (Example({"nope": 1}),)},
        {"examples": (Example({}, run={"nope": True}),)},
    ],
    ids=["param", "when", "example", "run"],
)
def test_constraints_and_examples_must_reference_declared_params(fields):
    command = dataclasses.replace(_commands()[0], **fields)

    with pytest.raises(ValueError, match="nope"):
        build_entries((command,), _groups()[:1])


def test_declarations_of_a_group_without_commands_are_refused():
    with pytest.raises(ValueError, match="cache"):
        build_entries(_commands()[:1], (_groups()[0], _groups()[2]))
