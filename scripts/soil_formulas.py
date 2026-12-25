"""The Tier A formulas of Kartograf: its soil computation (Nogat CMP-1.1, CMP-2.1).

``soil hsg`` classifies the clay, sand and silt of SoilGrids (``usda_texture``), takes
of several layers the one of the lowest conductivity (``texture_ksat``) and gives its
hydrologic soil group (``texture_hsg``). Hydrolog computes the first and the last too:
its specs of the same names have the same sources, and where the two tools agree the
same words. A convention that starts with "Kartograf" is one where they differ.

``python -m scripts.generate_formulas`` writes ``docs/FORMULAS.md`` and the cards of
``formulas/`` from them; ``tests/unit/test_soil_formulas.py`` tests the functions
against them. The program itself does not read them: the checks of CMP-3.5 stand in
its functions, with the reasons of the standard.
"""

from collections.abc import Callable
from typing import Final

from kartograf.hydrology.hsg import (
    HSG_VALUES,
    TEXTURE_CLASSES,
    TEXTURE_HSG_VERSION,
)
from scripts.nogat_formulas import (
    Constraint,
    FormulaSpec,
    Limit,
    Oracle,
    Output,
    Properties,
    Range,
    Scaling,
    Source,
    Table,
    Tolerance,
    Values,
    Variable,
)

_TESTS: Final = "tests/unit/test_soil_formulas.py"

_SSM_2017: Final = Source(
    citation="Soil Science Division Staff (2017). Soil Survey Manual. USDA "
    "Agriculture Handbook No. 18 (minor amendments February 2018). USDA-NRCS, "
    "Washington, DC",
    locator="ch. 3, 'Definitions of Soil Texture Classes and Subclasses', pp. 122-124 "
    "(sands and loamy sands p. 122, sandy loams p. 123, loam to clay p. 124); the "
    "textural triangle, Fig. 3-7, p. 125",
    url="https://www.govinfo.gov/content/pkg/GOVPUB-A-PURL-gpo113168/pdf/"
    "GOVPUB-A-PURL-gpo113168.pdf",
)
_SOILGRIDS: Final = Source(
    citation="ISRIC - World Soil Information (2026). SoilGrids FAQ, 'Which soil "
    "properties are predicted': clay, sand and silt of the fine earth in g/kg",
    locator="the data of soil hsg: integers 0 to 1000 g/kg",
    url="https://www.isric.org/explore/soilgrids/faq-soilgrids",
)
_TR55_APP_A: Final = Source(
    citation="USDA-SCS (1986). Urban Hydrology for Small Watersheds, Technical "
    "Release 55, 2nd ed. (210-VI-TR-55, June 1986)",
    locator="appendix A, p. A-1, 'Disturbed soil profiles': HSG by soil texture, "
    "after Brakensiek and Rawls (1983)",
    url="https://www.hydrocad.net/pdf/TR-55%20Manual.pdf",
)
_NEH_630_7: Final = Source(
    citation="USDA-NRCS (2009). National Engineering Handbook, Part 630 Hydrology, "
    "Chapter 7: Hydrologic Soil Groups (210-VI-NEH, January 2009)",
    locator="table 7-1, p. 7-4: the groups by the saturated hydraulic conductivity of "
    "the least transmissive layer; p. 7-2: the textures groups A to D 'typically' "
    "have, group B 'loamy sand or sandy loam', group C 'loam, silt loam, sandy clay "
    "loam, clay loam, and silty clay loam'; loam, silt loam or silt may be B 'if they "
    "are well aggregated, of low bulk density, or contain greater than 35 percent rock "
    "fragments'",
    url="https://www.hydrocad.net/neh/630ch7.pdf",
)
_RAWLS_1982: Final = Source(
    citation="Rawls, W. J., Brakensiek, D. L. and Saxton, K. E. (1982). Estimation "
    "of soil water properties. Transactions of the ASAE 25(5): 1316-1320, 1328",
    locator="Table 2: saturated hydraulic conductivity of eleven texture classes "
    "(no silt)",
    access="author-provided",
)
_MASSDEP_2008: Final = Source(
    citation="MassDEP (2008). Massachusetts Stormwater Handbook, Volume 3: "
    "Documenting Compliance with the Massachusetts Stormwater Management Standards, "
    "Chapter 1",
    locator="table 2.3.3, '1982 Rawls Rates', p. 22: the values of Rawls et al. "
    "(1982) in in/h, two decimals",
    url="https://www.ipswichma.gov/DocumentCenter/View/2732/"
    "DEP-Stormwater-Manual---vol-3-chapter-1",
)

_FALLING_KSAT: Final = (
    "sand",
    "loamy_sand",
    "sandy_loam",
    "loam",
    "silt_loam",
    "sandy_clay_loam",
    "clay_loam",
    "silty_clay_loam",
    "sandy_clay",
    "silty_clay",
    "clay",
)
"""The classes of Rawls et al. (1982, Table 2) in the order of falling Ksat."""

_SCALE_FREE: Final = (
    (5, 90, 5),
    (20, 60, 20),
    (19, 61, 20),
    (27, 38, 35),
    (26, 39, 35),
    (0, 70, 30),
    (0, 85, 15),
    (7, 45, 48),
    (45, 20, 35),
    (12, 8, 80),
)
"""Compositions in percent, among them points on class limits, for ``unit_free``."""


def _unit_free(run: Callable[..., Values]) -> None:
    for clay, sand, silt in _SCALE_FREE:
        here = run(clay=float(clay), sand=float(sand), silt=float(silt))
        for factor in (10.0, 1000.0, 2.0**-7, 3.0):
            there = run(clay=clay * factor, sand=sand * factor, silt=silt * factor)
            assert there.choice("texture_class") == here.choice("texture_class"), (
                clay,
                sand,
                silt,
                factor,
            )


def _not_milder_as_ksat_falls(run: Callable[..., Values]) -> None:
    groups = [run(texture_class=name).choice("hsg") for name in _FALLING_KSAT]
    assert groups == sorted(groups), list(zip(_FALLING_KSAT, groups, strict=True))


def _falls_from_sand_to_clay(run: Callable[..., Values]) -> None:
    found = [run(texture_class=name).real("ksat") for name in _FALLING_KSAT]
    assert found == sorted(set(found), reverse=True), found


def _silt_as_silt_loam(run: Callable[..., Values]) -> None:
    silt, silt_loam = (run(texture_class=name) for name in ("silt", "silt_loam"))
    assert silt == silt_loam


def _amount(name: str, what: str) -> Variable:
    return Variable(
        name=name,
        symbol=rf"m_\mathrm{{{name}}}",
        unit="shared unit",
        description=f"Amount of {what} of the fine earth, in any unit the three "
        "amounts share (percent, g/kg); they need not sum to 100.",
        physical=Range(
            low=0.0,
            high=float("inf"),
            test_high=10_000.0,
            test_reason="ten times the largest amount of the ecosystem's data, 1000 "
            "g/kg of SoilGrids; the class depends on the shares only",
        ),
        applicability="unstated",
        typical=Range(low=0.0, high=1000.0, source=_SOILGRIDS),
    )


_TEXTURE_CLASS: Final = Variable(
    name="texture_class",
    symbol=r"\mathrm{class}",
    unit="-",
    kind="choice",
    description="USDA texture class (spec usda_texture).",
    choices=tuple(TEXTURE_CLASSES),
)

USDA_TEXTURE: Final = FormulaSpec(
    name="usda_texture",
    title="USDA soil texture class of clay, sand and silt amounts",
    function="kartograf.hydrology.hsg.classify_usda_texture",
    family="classification",
    equation="class = the class C of the table usda_texture_classes.csv for which "
    "every row (a, b, c, relation, k) of one alternative holds: 100 (a clay + b sand "
    "+ c silt) relation k (clay + sand + silt)",
    latex=r"\mathrm{class} = C \iff \exists j\ \forall (a, b, c, \sim, k) \in "
    r"T_{C,j}:\ 100\,(a\,m_\mathrm{clay} + b\,m_\mathrm{sand} + c\,m_\mathrm{silt}) "
    r"\sim k\,(m_\mathrm{clay} + m_\mathrm{sand} + m_\mathrm{silt})",
    variables=(
        _amount("clay", "clay (< 0.002 mm)"),
        _amount("sand", "sand (0.05 to 2 mm)"),
        _amount("silt", "silt (0.002 to 0.05 mm)"),
    ),
    outputs=(
        Output(
            name="texture_class",
            unit="-",
            kind="choice",
            symbol=r"\mathrm{class}",
            description="USDA texture class, one of the twelve of the Soil Survey "
            "Manual.",
            choices=tuple(TEXTURE_CLASSES),
        ),
    ),
    constraints=(
        Constraint(
            name="positive_total",
            cls="precondition",
            check=lambda x: x.real("clay") + x.real("sand") + x.real("silt") > 0,
            text="clay + sand + silt > 0",
            source=_SSM_2017,
            satisfied={"clay": 0.0, "sand": 5e-324, "silt": 0.0},
            violated={"clay": 0.0, "sand": 0.0, "silt": 0.0},
        ),
    ),
    sources=(_SSM_2017,),
    properties=Properties(
        units="homogeneous",
        scalings=(
            Scaling(
                name="shared_unit",
                inputs={"clay": 1.0, "sand": 1.0, "silt": 1.0},
                outputs={},
                tolerance=Tolerance(
                    abs=0.0,
                    reason="a class is not a number: the limit unit_free asserts the "
                    "same class",
                ),
            ),
        ),
        limits=(
            Limit(
                name="unit_free",
                text="multiplying the three amounts by one positive factor (10 from "
                "percent to g/kg, 1000, 3, a power of two) leaves the class unchanged, "
                "also on the limits of the classes",
                check=_unit_free,
            ),
        ),
    ),
    validation="none: the classes are defined by the Manual, not fitted to "
    "observations",
    formula_version=2,
    status="referenced",
    conventions=(
        (
            "amounts in any unit the three share (percent, g/kg), compared with "
            "their total: the class depends on the shares of clay + sand + silt "
            "only, which need not be 100 % (organic matter and gravel are outside "
            "the fine earth)"
        ),
        (
            "USDA separates: sand 0.05 to 2 mm, silt 0.002 to 0.05 mm, clay below "
            "0.002 mm (the PTG 2008 Polish classes use the same limits); the "
            "twelve classes cover every composition of the triangle, so no amount "
            "has an applicability range (unstated)"
        ),
        (
            "'X to less than Y percent' is X <= share < Y, 'more than X' is > X, "
            "'X or more' is >= X, 'X or less' is <= X, 'more than 20 to 45 "
            "percent sand' (clay loam) is 20 < sand <= 45, as the Manual words "
            "each class"
        ),
        (
            "the sand ranges the Manual also gives in words, sands 'more than 85 "
            "percent sand' and loamy sands 'between 70 and 90 percent sand', are "
            "implied by their other inequalities (silt + 1.5 clay < 15 gives sand "
            "> 85; silt + 1.5 clay >= 15 and silt + 2 clay < 30 give 70 < sand <= "
            "90) and are not rows of the table"
        ),
        (
            "float64 throughout, the amounts scaled by one power of two first; a "
            "share within 2**-48 of a class limit is on the limit, so a decimal such "
            "as 5.4 % is classified as it is written and not by the rounding of its "
            "binary value; exact for integer amounts (total below 10**11); where two "
            "classes hold at a corner the first in the table's order is taken"
        ),
        (
            "version 1 took no share as equal to a limit it "
            "missed by rounding: of the compositions in tenths of a percent, 42 in "
            "501,501 had the class of the other side"
        ),
        (
            "a zero total has no texture and is refused (precondition "
            "positive_total); in a raster a cell of three zeros, a nodata value, NaN "
            "or infinity has no group, and a negative amount in another cell is "
            "refused"
        ),
        (
            "Kartograf takes loam where rounding at a corner lets no class hold, and "
            "has no wider tolerance for float32"
        ),
    ),
    assumptions=(
        (
            "the amounts are of the fine earth (< 2 mm) of a mineral soil; the "
            "Manual's subclasses by sand size (coarse sand, fine sandy loam, ...) "
            "are not given"
        ),
    ),
    traps={
        "class_limit": f"{_TESTS}::test_every_composition_in_whole_numbers_has_the_"
        "class_of_the_table: every integer composition in percent and in g/kg, those "
        "on a limit and one g/kg beyond among them, and the latter in decimals",
        "gap_propagation": f"{_TESTS}::test_a_gap_gets_no_group: a cell of three "
        "zeros, a nodata value, NaN or infinity",
    },
    reference_cases=("tests/fixtures/hydrolog/texture-cases.json",),
    oracles=(
        Oracle(
            kind="exact",
            description="Hydrolog's table of the Manual's limits evaluated in whole "
            "numbers, on all 5,151 integer percent and 501,501 integer g/kg "
            "compositions",
            test=f"{_TESTS}::test_every_composition_in_whole_numbers_has_the_class_"
            "of_the_table",
            conventions=(
                "both: amounts compared with their total, no division",
                "the grids have no zero total",
            ),
        ),
    ),
    tables=(
        Table(
            path="src/kartograf/_data/usda_texture_classes.csv",
            sha256="b957a339f36ec7c0ee82ec1f25e286e401f26afeffa85dcccca24f9a4e61c381",
            source=_SSM_2017,
            comparison="tests/fixtures/hydrolog/usda_texture_classes.csv, the table of "
            "its home, Hydrolog, whose tests/oracles/ has the two transcriptions; "
            f"compared with the data file by {_TESTS}",
        ),
    ),
    base={"clay": 20.0, "sand": 40.0, "silt": 40.0},
)

TEXTURE_HSG: Final = FormulaSpec(
    name="texture_hsg",
    title="Hydrologic soil group of a USDA texture class",
    function="kartograf.hydrology.hsg.texture_to_hsg",
    family="classification",
    equation="HSG = G(texture class), G the table texture_hsg.csv: the group that NEH "
    "630 ch. 7, table 7-1, gives the saturated hydraulic conductivity of the class in "
    "a soil deeper than 100 cm to rock and water, silt as silt loam",
    latex=r"\mathrm{HSG} = G(\mathrm{class})",
    variables=(_TEXTURE_CLASS,),
    outputs=(
        Output(
            name="hsg",
            unit="-",
            kind="choice",
            symbol=r"\mathrm{HSG}",
            description="Hydrologic soil group, from A (low runoff potential) to D "
            "(high).",
            choices=tuple(HSG_VALUES),
        ),
    ),
    sources=(_NEH_630_7, _TR55_APP_A, _RAWLS_1982),
    properties=Properties(
        units="unit_specific",
        limits=(
            Limit(
                name="not_milder_as_ksat_falls",
                text="along the classes in the order of falling saturated hydraulic "
                "conductivity of Rawls et al. (1982), sand, loamy sand, sandy loam, "
                "loam, silt loam, sandy clay loam, clay loam, silty clay loam, sandy "
                "clay, silty clay, clay, the group never gets milder (NEH 630 ch. 7 "
                "assigns the groups by falling Ksat; silt has no value)",
                check=_not_milder_as_ksat_falls,
                source=_RAWLS_1982,
            ),
        ),
    ),
    validation="none stated: NEH 630 ch. 7 gives limits of conductivity and typical "
    "textures, not a fit; TR-55 derives its texture groups from Brakensiek and Rawls "
    "(1983) for disturbed profiles",
    formula_version=TEXTURE_HSG_VERSION,
    status="referenced",
    conventions=(
        (
            "the limits of NEH 630 ch. 7, table 7-1, for a soil deeper than 100 cm to "
            "a water impermeable layer and to a water table: A above 10, B above 4.0 "
            "to 10, C above 0.40 to 4.0, D to 0.40 um/s, applied to the Ksat of the "
            "class (Rawls et al. 1982)"
        ),
        (
            "silt, which has no Ksat in Rawls et al. (1982) and no group in TR-55, "
            "takes the group of silt loam"
        ),
        (
            "TR-55 appendix A, for disturbed profiles, has the same group for six "
            "classes; it differs for sandy loam (A, here B), loam and silt loam (B, "
            "here C), a stricter group here, and for clay loam and silty clay loam (D, "
            "here C), a milder one"
        ),
        (
            "loamy sand is A, as in TR-55: NEH 630 ch. 7 p. 7-2 names it as typical "
            "of group B, but by its table 7-1 the Ksat of loamy sand is A in a soil "
            "deeper than 100 cm to rock and water, and B only with a layer or a water "
            "table above that depth"
        ),
        (
            "version 1 (Kartograf up to 0.14.1) had loam and silt loam in B, as TR-55, "
            "and silt with them (ADR-025, erratum 3)"
        ),
        (
            "Kartograf gives the group of the least permeable of the layers from 0 to "
            "100 cm (spec texture_ksat), the 'least transmissive layer' of table 7-1, "
            "or, when one depth is asked for, of that layer alone, whatever lies "
            "under it"
        ),
    ),
    assumptions=(
        (
            "the group of a texture alone: no water table, impermeable layer, rock "
            "fragments, bulk density or structure (NEH 630 ch. 7, table 7-1); a well "
            "aggregated loam, silt loam or silt may be B (p. 7-2)"
        ),
    ),
    no_traps_reason="a lookup of a categorical key: no numeric class limit and no "
    "series",
    reference_cases=("tests/fixtures/hydrolog/hsg-cases.json",),
    oracles=(
        Oracle(
            kind="algorithm",
            description="the limits of NEH 630 table 7-1 applied to the conductivity "
            "of each class (spec texture_ksat)",
            test=f"{_TESTS}::test_every_group_is_that_of_neh_630_table_7_1_for_the_"
            "ksat_of_the_class",
        ),
    ),
    tables=(
        Table(
            path="src/kartograf/_data/texture_hsg.csv",
            sha256="bb89ea10bebba5b1368cb60d58e7bf0645c47c39e7711b41da68e1e1a13e8f7e",
            source=_NEH_630_7,
            comparison="tests/fixtures/hydrolog/texture_hsg.csv, the table of its "
            "home, Hydrolog, whose tests/oracles/ has the transcriptions; compared "
            "with the data file by tests/unit/test_texture_table.py",
        ),
    ),
)

TEXTURE_KSAT: Final = FormulaSpec(
    name="texture_ksat",
    title="Saturated hydraulic conductivity of a USDA texture class",
    function="kartograf.hydrology.hsg._texture_ksat",
    family="classification",
    equation="Ksat = K(texture class), K the table rawls_1982_ksat.csv, silt as silt "
    "loam",
    latex=r"K_\mathrm{sat} = K(\mathrm{class})",
    variables=(_TEXTURE_CLASS,),
    outputs=(
        Output(
            name="ksat",
            unit="cm/h",
            symbol=r"K_\mathrm{sat}",
            description="Saturated hydraulic conductivity of the class.",
            physical=Range(low=0.0, high=float("inf"), low_inclusive=False),
        ),
    ),
    sources=(_RAWLS_1982, _MASSDEP_2008),
    properties=Properties(
        units="unit_specific",
        limits=(
            Limit(
                name="falls_from_sand_to_clay",
                text="no two of the eleven classes have one value, and it falls in the "
                "order sand, loamy sand, sandy loam, loam, silt loam, sandy clay loam, "
                "clay loam, silty clay loam, sandy clay, silty clay, clay",
                check=_falls_from_sand_to_clay,
                source=_RAWLS_1982,
            ),
            Limit(
                name="silt_as_silt_loam",
                text="silt has the value of silt loam",
                check=_silt_as_silt_loam,
            ),
        ),
    ),
    validation="none in the sources read: Table 2 gives one value for a class",
    formula_version=1,
    status="referenced",
    conventions=(
        (
            "silt, which has no value in Rawls et al. (1982), takes that of silt "
            "loam, the class with which it shares its group"
        ),
        (
            "used for the order of the layers of a profile alone: the lowest value is "
            "the limiting layer, the shallowest of equal ones; no result has the value"
        ),
    ),
    assumptions=(
        (
            "one value for a class: no organic matter, bulk density or structure "
            "(ADR-061 has the alternative of Saxton and Rawls, 2006)"
        ),
    ),
    no_traps_reason="a lookup of a categorical key: no numeric class limit and no "
    "series",
    reference_cases=("tests/fixtures/formulas/ksat-cases.json",),
    tables=(
        Table(
            path="src/kartograf/_data/rawls_1982_ksat.csv",
            sha256="975f262bf14e55d362524ba1ed20e2e64d07ca5cfabdb39ca1b09270a55915d6",
            source=_RAWLS_1982,
            comparison="tests/fixtures/formulas/ksat-cases.json, the same values in "
            "in/h typed from MassDEP (2008), table 2.3.3; each agrees within half of "
            f"its last printed digit ({_TESTS})",
        ),
    ),
)

TIER_A: Final[tuple[FormulaSpec, ...]] = (USDA_TEXTURE, TEXTURE_KSAT, TEXTURE_HSG)
"""The Tier A formulas of Kartograf, in the order ``soil hsg`` uses them."""
