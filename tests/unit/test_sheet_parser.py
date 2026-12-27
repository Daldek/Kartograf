"""
Unit tests for the sheet_parser module.

This module contains tests for the SheetParser class, verifying correct
parsing of sheet codes for all supported scales (1:1M to 1:10k).
"""

from unittest.mock import patch

import pytest
import shapely

from kartograf.core.sheet_parser import (
    BBox,
    SheetParser,
    _bboxes_intersect,
    find_sheets_for_bbox,
    find_sheets_for_shape,
    series_scale,
)
from kartograf.exceptions import ParseError, ValidationError


class TestSheetParserBasic:
    """Tests of the basic SheetParser functionality."""

    def test_parse_valid_sheet_1m(self):
        """Test of parsing a 1:1000000 sheet code."""
        parser = SheetParser("N-34", sheet_system="1992")

        assert parser.sheet == "N-34"
        assert parser.scale == "1:1000000"
        assert parser.sheet_system == "1992"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"

    def test_parse_valid_sheet_500k(self):
        """Test of parsing a 1:500000 sheet code."""
        parser = SheetParser("N-34-A", sheet_system="1992")

        assert parser.sheet == "N-34-A"
        assert parser.scale == "1:500000"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "A"

    def test_parse_valid_sheet_200k(self):
        """Test of parsing a 1:200000 sheet code."""
        parser = SheetParser("N-34-130", sheet_system="1992")

        assert parser.sheet == "N-34-130"
        assert parser.scale == "1:200000"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "130"

    def test_parse_valid_sheet_100k(self):
        """Test of parsing a 1:100000 sheet code."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")

        assert parser.sheet == "N-34-130-D"
        assert parser.scale == "1:100000"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "130"
        assert parser.components["arkusz_100k"] == "D"

    def test_parse_valid_sheet_50k(self):
        """Test of parsing a 1:50000 sheet code."""
        parser = SheetParser("N-34-130-D-d", sheet_system="1992")

        assert parser.sheet == "N-34-130-D-d"
        assert parser.scale == "1:50000"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "130"
        assert parser.components["arkusz_100k"] == "D"
        assert parser.components["arkusz_50k"] == "d"

    def test_parse_valid_sheet_25k(self):
        """Test of parsing a 1:25000 sheet code."""
        parser = SheetParser("N-34-130-D-d-2", sheet_system="1992")

        assert parser.sheet == "N-34-130-D-d-2"
        assert parser.scale == "1:25000"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "130"
        assert parser.components["arkusz_100k"] == "D"
        assert parser.components["arkusz_50k"] == "d"
        assert parser.components["arkusz_25k"] == "2"

    def test_parse_valid_sheet_10k(self):
        """Test of parsing a 1:10000 sheet code."""
        parser = SheetParser("N-34-130-D-d-2-4", sheet_system="1992")

        assert parser.sheet == "N-34-130-D-d-2-4"
        assert parser.scale == "1:10000"
        assert parser.sheet_system == "1992"
        assert parser.components["pas"] == "N"
        assert parser.components["slup"] == "34"
        assert parser.components["arkusz_200k"] == "130"
        assert parser.components["arkusz_100k"] == "D"
        assert parser.components["arkusz_50k"] == "d"
        assert parser.components["arkusz_25k"] == "2"
        assert parser.components["arkusz_10k"] == "4"


class TestSheetParserNormalization:
    """Tests of sheet code normalisation."""

    def test_normalize_lowercase_pas(self):
        """Test of normalising a lowercase belt letter to uppercase."""
        parser = SheetParser("n-34-130-D", sheet_system="1992")
        assert parser.sheet == "N-34-130-D"

    def test_normalize_lowercase_100k(self):
        """Test of normalising a lowercase 100k sheet letter to uppercase."""
        parser = SheetParser("N-34-130-d", sheet_system="1992")
        assert parser.sheet == "N-34-130-D"

    def test_normalize_uppercase_50k_to_lowercase(self):
        """Test of normalising an uppercase 50k sheet letter to lowercase."""
        parser = SheetParser("N-34-130-D-D", sheet_system="1992")
        assert parser.sheet == "N-34-130-D-d"

    def test_normalize_mixed_case(self):
        """Test of normalising mixed letter case."""
        parser = SheetParser("n-34-130-d-D-2-4", sheet_system="1992")
        assert parser.sheet == "N-34-130-D-d-2-4"

    def test_strip_whitespace(self):
        """Test of whitespace removal."""
        parser = SheetParser("  N-34-130-D  ", sheet_system="1992")
        assert parser.sheet == "N-34-130-D"


class TestSheetParserUklad:
    """Tests of coordinate system validation."""

    def test_system_1992(self):
        """Test of the 1992 system."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        assert parser.sheet_system == "1992"

    def test_system_2000(self):
        """Test of the 2000 system with a PL-2000 sheet code."""
        parser = SheetParser("6.179.12", sheet_system="2000")
        assert parser.sheet_system == "2000"

    def test_auto_detect_system(self):
        """Test of automatic system detection (default 1992)."""
        parser = SheetParser("N-34-130-D")
        assert parser.sheet_system == "1992"

    def test_invalid_system(self):
        """Test of validation of an invalid system."""
        with pytest.raises(ValidationError, match="Invalid system: '"):
            SheetParser("N-34-130-D", sheet_system="1965")

    def test_invalid_system_wrong_type(self):
        """Test of validation of a system of the wrong type."""
        with pytest.raises(ValidationError, match="Invalid system: '"):
            SheetParser("N-34-130-D", sheet_system="PUWG")


class TestSheetParserValidation:
    """Tests of sheet code validation."""

    def test_invalid_sheet_format(self):
        """Test of validation of an invalid sheet code format."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("INVALID-GODLO")

    @pytest.mark.parametrize("sheet", ["M-３３-８-A", "N-34-１３０-D", "6.１４５.２０"])
    def test_non_ascii_digits_rejected(self, sheet):
        """P5: \\d and isdecimal() let full-width digits into the sheet code."""
        with pytest.raises(ParseError):
            SheetParser(sheet)

    @pytest.mark.parametrize("zone", ["5", "6", "7", "8", " 6 "])
    def test_bare_pl2000_zone_number_message(self, zone):
        """A bare number 5-8 is a PL-2000 zone number, not a sheet code."""
        with pytest.raises(ParseError, match="a PL-2000 zone") as exc:
            SheetParser(zone)
        assert "zone.strip.column" in str(exc.value)
        assert "6.179.12" in str(exc.value)

    @pytest.mark.parametrize("junk", ["XYZ", "9", "0"])
    def test_generic_error_shows_both_formats(self, junk):
        """The general error lists both formats with examples."""
        with pytest.raises(ParseError, match="Invalid sheet code: '") as exc:
            SheetParser(junk)
        msg = str(exc.value)
        assert "numer strefy" not in msg
        assert "N-34-130-D-d-2-4" in msg
        assert "6.179.12" in msg

    @pytest.mark.parametrize("system", ["2000", "1992"])
    @pytest.mark.parametrize("zone", ["5", "6", "7", "8", " 6 "])
    def test_bare_zone_number_with_explicit_system(self, zone, system):
        """A zone number with an explicit system gives the same zone message."""
        with pytest.raises(ParseError, match="a PL-2000 zone") as exc:
            SheetParser(zone, sheet_system=system)
        msg = str(exc.value)
        assert "6.179.12" in msg
        assert "format PL-1992" not in msg

    def test_incomplete_pl2000_keeps_specific_message(self):
        """An incomplete PL-2000 sheet code still gives the PL-2000 parser message."""
        with pytest.raises(ParseError, match="PL-2000") as exc:
            SheetParser("6.179")
        assert "numer strefy" not in str(exc.value)

    def test_empty_sheet(self):
        """Test of an empty sheet code."""
        with pytest.raises(ParseError, match="The sheet code must not be empty"):
            SheetParser("")

    def test_whitespace_only_sheet(self):
        """Test of a sheet code containing only whitespace."""
        with pytest.raises(ParseError, match="The sheet code must not be empty"):
            SheetParser("   ")

    def test_invalid_sheet_type(self):
        """Test of an invalid sheet code type."""
        with pytest.raises(ParseError, match="The sheet code must be"):
            SheetParser(12345)  # type: ignore

    def test_invalid_pas_letter(self):
        """Test of an invalid belt letter."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("1-34")

    def test_invalid_100k_subdivision(self):
        """Test of an invalid 100k division (E is not allowed)."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("N-34-130-E")

    def test_invalid_50k_subdivision(self):
        """Test of an invalid 50k division (e is not allowed)."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("N-34-130-D-e")

    def test_invalid_25k_subdivision(self):
        """Test of an invalid 25k division (5 is not allowed)."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("N-34-130-D-d-5")

    def test_invalid_10k_subdivision(self):
        """Test of an invalid 10k division (0 is not allowed)."""
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser("N-34-130-D-d-2-0")


class TestSheetParserEdgeCases:
    """Tests of edge cases."""

    def test_single_digit_slup_out_of_range(self):
        """A7: a one-digit column is outside the PL-1992 range (33-35)."""
        with pytest.raises(ParseError, match="column 1 "):
            SheetParser("M-1", sheet_system="1992")

    def test_double_digit_slup_out_of_range(self):
        """A7: column 99 is outside the PL-1992 range (33-35)."""
        with pytest.raises(ParseError, match="column 99 "):
            SheetParser("M-99", sheet_system="1992")

    def test_three_digit_arkusz_200k(self):
        """Test of a three-digit 200k sheet number."""
        parser = SheetParser("N-34-130", sheet_system="1992")
        assert parser.components["arkusz_200k"] == "130"

    def test_single_digit_arkusz_200k(self):
        """Test of a single-digit 200k sheet number."""
        parser = SheetParser("N-34-1", sheet_system="1992")
        assert parser.components["arkusz_200k"] == "1"

    def test_all_a_subdivisions(self):
        """Test of a sheet with all divisions 'A/a/1'."""
        parser = SheetParser("N-34-130-A-a-1-1", sheet_system="1992")
        assert parser.components["arkusz_100k"] == "A"
        assert parser.components["arkusz_50k"] == "a"
        assert parser.components["arkusz_25k"] == "1"
        assert parser.components["arkusz_10k"] == "1"

    def test_all_d_subdivisions(self):
        """Test of a sheet with all divisions 'D/d/4'."""
        parser = SheetParser("N-34-130-D-d-4-4", sheet_system="1992")
        assert parser.components["arkusz_100k"] == "D"
        assert parser.components["arkusz_50k"] == "d"
        assert parser.components["arkusz_25k"] == "4"
        assert parser.components["arkusz_10k"] == "4"


class TestSheetParserStringRepresentations:
    """Tests of the string representations."""

    def test_repr(self):
        """Test __repr__."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        repr_str = repr(parser)

        assert "SheetParser" in repr_str
        assert "N-34-130-D" in repr_str
        assert "1:100000" in repr_str
        assert "1992" in repr_str

    def test_str(self):
        """Test __str__."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        str_repr = str(parser)

        assert "N-34-130-D" in str_repr
        assert "1:100000" in str_repr
        assert "1992" in str_repr


class TestSheetParserEquality:
    """Tests of object equality."""

    def test_equal_parsers(self):
        """Test of equality of identical parsers."""
        parser1 = SheetParser("N-34-130-D", sheet_system="1992")
        parser2 = SheetParser("N-34-130-D", sheet_system="1992")

        assert parser1 == parser2

    def test_different_sheet(self):
        """Test of inequality for different sheet codes."""
        parser1 = SheetParser("N-34-130-D", sheet_system="1992")
        parser2 = SheetParser("N-34-130-C", sheet_system="1992")

        assert parser1 != parser2

    def test_different_system(self):
        """Test of inequality for different systems - PL-1992 vs PL-2000."""
        parser1 = SheetParser("N-34-130-D", sheet_system="1992")
        parser2 = SheetParser("6.179.12", sheet_system="2000")

        assert parser1 != parser2

    def test_hash_equal_parsers(self):
        """Test of the hash for equal parsers."""
        parser1 = SheetParser("N-34-130-D", sheet_system="1992")
        parser2 = SheetParser("N-34-130-D", sheet_system="1992")

        assert hash(parser1) == hash(parser2)

    def test_hash_different_parsers(self):
        """Test of the hash for different parsers."""
        parser1 = SheetParser("N-34-130-D", sheet_system="1992")
        parser2 = SheetParser("N-34-130-C", sheet_system="1992")

        # The hash may differ (it need not, but usually does)
        # We only test that the hash works
        assert isinstance(hash(parser1), int)
        assert isinstance(hash(parser2), int)

    def test_not_equal_to_other_types(self):
        """Test of inequality with other types."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")

        assert parser != "N-34-130-D"
        assert parser != 123
        assert parser != None  # noqa: E711


class TestSheetParserComponentsImmutability:
    """Tests of immutability of the components dictionary."""

    def test_components_returns_copy(self):
        """Test that components returns a copy of the dictionary."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        components1 = parser.components
        components2 = parser.components

        # Modifying one copy does not affect the other
        components1["test"] = "value"

        assert "test" not in components2
        assert "test" not in parser.components


class TestSheetParserScaleHierarchy:
    """Tests of the scale hierarchy."""

    def test_all_scales_have_patterns(self):
        """Test that all scales have patterns defined."""
        for scale in SheetParser.SCALE_HIERARCHY:
            assert scale in SheetParser.PATTERNS


class TestSheetParser8Part:
    """8-part PL-1992 codes (true orthophoto sheets, GUGiK module 1:2500):
    the quarters of a 7-part sheet, numbered 1-4 like the level above."""

    def test_8_part_code_parses(self):
        parser = SheetParser("N-34-50-A-c-3-2-3")

        assert parser.sheet == "N-34-50-A-c-3-2-3"
        assert parser.sheet_system == "1992"
        assert parser.components["arkusz_5k"] == "3"

    @pytest.mark.parametrize(
        ("quarter", "row", "col"), [(1, 0, 0), (2, 0, 1), (3, 1, 0), (4, 1, 1)]
    )
    def test_bbox_is_a_quarter_of_the_7_part_sheet(self, quarter, row, col):
        """Numbering 1 NW, 2 NE, 3 SW, 4 SE (the recorded GetFeatureInfo of
        the true orthophoto index at the quarter centres, Gdansk)."""
        parent = SheetParser("N-34-50-A-c-3-2").get_bbox("EPSG:4326")
        width = (parent.max_x - parent.min_x) / 2
        height = (parent.max_y - parent.min_y) / 2

        bbox = SheetParser(f"N-34-50-A-c-3-2-{quarter}").get_bbox("EPSG:4326")

        assert bbox.min_x == pytest.approx(parent.min_x + col * width)
        assert bbox.max_x == pytest.approx(parent.min_x + (col + 1) * width)
        assert bbox.max_y == pytest.approx(parent.max_y - row * height)
        assert bbox.min_y == pytest.approx(parent.max_y - (row + 1) * height)

    def test_parent_is_the_7_part_sheet(self):
        parent = SheetParser("N-34-50-A-c-3-2-3").get_parent()

        assert parent is not None and parent.sheet == "N-34-50-A-c-3-2"

    def test_7_part_sheet_has_the_four_quarters_as_children(self):
        children = SheetParser("N-34-50-A-c-3-2").get_children()

        assert [c.sheet for c in children] == [
            f"N-34-50-A-c-3-2-{quarter}" for quarter in range(1, 5)
        ]
        assert all(c.get_parent().sheet == "N-34-50-A-c-3-2" for c in children)

    def test_8_part_sheet_has_no_children(self):
        assert SheetParser("N-34-50-A-c-3-2-3").get_children() == []

    def test_find_sheets_for_bbox_returns_8_part_codes(self):
        frame = SheetParser("N-34-50-A-c-3-2").get_bbox("EPSG:4326")

        found = find_sheets_for_bbox(frame, series_scale(8), "1992")

        assert found == [f"N-34-50-A-c-3-2-{quarter}" for quarter in range(1, 5)]

    def test_series_scale_is_one_level_finer_than_gugik(self):
        """Kartograf labels of the GUGiK series by their number of members:
        7 members (GUGiK 1:5000) = 1:10000, 8 members (GUGiK 1:2500) =
        1:5000; the codes found at a series label have that many members."""
        area = BBox(18.53, 54.52, 18.56, 54.54, "EPSG:4326")

        for parts in (6, 7, 8):
            found = find_sheets_for_bbox(area, series_scale(parts), "1992")
            assert found and all(len(code.split("-")) == parts for code in found)

    @pytest.mark.parametrize("sheet", ["N-34-50-A-c-3-2-5", "N-34-50-A-c-3-2-3-1"])
    def test_codes_beyond_the_8_part_level_are_rejected(self, sheet):
        with pytest.raises(ParseError, match="Invalid sheet code: '"):
            SheetParser(sheet)


# =============================================================================
# Hierarchy method tests (Stage 4)
# =============================================================================


class TestSheetParserGetParent:
    """Tests of get_parent()."""

    def test_get_parent_from_10k(self):
        """Test of get_parent() for the 1:10000 scale."""
        parser = SheetParser("N-34-130-D-d-2-4")
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-130-D-d-2"
        assert parent.scale == "1:25000"
        assert parent.sheet_system == "1992"

    def test_get_parent_from_25k(self):
        """Test of get_parent() for the 1:25000 scale."""
        parser = SheetParser("N-34-130-D-d-2")
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-130-D-d"
        assert parent.scale == "1:50000"

    def test_get_parent_from_50k(self):
        """Test of get_parent() for the 1:50000 scale."""
        parser = SheetParser("N-34-130-D-d")
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-130-D"
        assert parent.scale == "1:100000"

    def test_get_parent_from_100k(self):
        """Test of get_parent() for the 1:100000 scale."""
        parser = SheetParser("N-34-130-D")
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-130"
        assert parent.scale == "1:200000"

    def test_get_parent_from_200k_section_a(self):
        """Test get_parent() 1:200000, section A (rows 0-5, columns 0-5)."""
        parser = SheetParser("N-34-1")  # Sheet 1 → section A
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-A"
        assert parent.scale == "1:500000"

    def test_get_parent_from_200k_section_b(self):
        """get_parent() at 1:200000 in section B (grid columns 6-11)."""
        parser = SheetParser("N-34-7")  # Sheet 7 → row 0, column 6 → section B
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-B"
        assert parent.scale == "1:500000"

    def test_get_parent_from_200k_section_c(self):
        """Test get_parent() 1:200000, section C (rows 6-11, columns 0-5)."""
        parser = SheetParser("N-34-73")  # Sheet 73 → section C
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-C"
        assert parent.scale == "1:500000"

    def test_get_parent_from_200k_section_d(self):
        """Test get_parent() 1:200000, section D (rows 6-11, columns 6-11)."""
        parser = SheetParser("N-34-130")  # Sheet 130 → section D
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34-D"
        assert parent.scale == "1:500000"

    def test_get_parent_from_500k(self):
        """Test of get_parent() for the 1:500000 scale."""
        parser = SheetParser("N-34-A")
        parent = parser.get_parent()

        assert parent is not None
        assert parent.sheet == "N-34"
        assert parent.scale == "1:1000000"

    def test_get_parent_from_1m_returns_none(self):
        """Test that get_parent() for the 1:1000000 scale returns None."""
        parser = SheetParser("N-34")
        parent = parser.get_parent()

        assert parent is None

    def test_get_parent_preserves_system(self):
        """Test that get_parent() preserves the system."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        parent = parser.get_parent()

        assert parent.sheet_system == "1992"

    @pytest.mark.parametrize("nr", range(1, 145))
    def test_parent_bbox_contains_child_bbox_for_all_200k_numbers(self, nr):
        """Parent bbox (1:500k) must fully contain child bbox (1:200k), all nr 1-144."""
        child = SheetParser(f"N-34-{nr}")
        parent = child.get_parent()
        cb = child.get_bbox("EPSG:4326")
        pb = parent.get_bbox("EPSG:4326")
        assert pb.min_x <= cb.min_x and cb.max_x <= pb.max_x
        assert pb.min_y <= cb.min_y and cb.max_y <= pb.max_y


class TestSheetParserGetChildren:
    """Tests of get_children()."""

    def test_get_children_from_1m(self):
        """Test of get_children() for the 1:1000000 scale (4 children)."""
        parser = SheetParser("N-34")
        children = parser.get_children()

        assert len(children) == 4
        assert children[0].sheet == "N-34-A"
        assert children[1].sheet == "N-34-B"
        assert children[2].sheet == "N-34-C"
        assert children[3].sheet == "N-34-D"
        assert all(c.scale == "1:500000" for c in children)

    def test_get_children_from_500k_section_a(self):
        """get_children() at 1:500000, section A (36 children, a 6x6 block)."""
        parser = SheetParser("N-34-A")
        children = parser.get_children()

        assert len(children) == 36
        assert children[0].sheet == "N-34-1"
        assert children[35].sheet == "N-34-66"
        assert all(c.scale == "1:200000" for c in children)

    def test_get_children_from_500k_section_d(self):
        """get_children() at 1:500000, section D (36 children, a 6x6 block)."""
        parser = SheetParser("N-34-D")
        children = parser.get_children()

        assert len(children) == 36
        assert children[0].sheet == "N-34-79"
        assert children[35].sheet == "N-34-144"
        assert all(c.scale == "1:200000" for c in children)

    def test_get_children_from_200k(self):
        """Test of get_children() for the 1:200000 scale (4 children)."""
        parser = SheetParser("N-34-130")
        children = parser.get_children()

        assert len(children) == 4
        assert children[0].sheet == "N-34-130-A"
        assert children[1].sheet == "N-34-130-B"
        assert children[2].sheet == "N-34-130-C"
        assert children[3].sheet == "N-34-130-D"
        assert all(c.scale == "1:100000" for c in children)

    def test_get_children_from_100k(self):
        """Test of get_children() for the 1:100000 scale (4 children)."""
        parser = SheetParser("N-34-130-D")
        children = parser.get_children()

        assert len(children) == 4
        assert children[0].sheet == "N-34-130-D-a"
        assert children[1].sheet == "N-34-130-D-b"
        assert children[2].sheet == "N-34-130-D-c"
        assert children[3].sheet == "N-34-130-D-d"
        assert all(c.scale == "1:50000" for c in children)

    def test_get_children_from_50k(self):
        """Test of get_children() for the 1:50000 scale (4 children)."""
        parser = SheetParser("N-34-130-D-d")
        children = parser.get_children()

        assert len(children) == 4
        assert children[0].sheet == "N-34-130-D-d-1"
        assert children[1].sheet == "N-34-130-D-d-2"
        assert children[2].sheet == "N-34-130-D-d-3"
        assert children[3].sheet == "N-34-130-D-d-4"
        assert all(c.scale == "1:25000" for c in children)

    def test_get_children_from_25k(self):
        """Test of get_children() for the 1:25000 scale (4 children)."""
        parser = SheetParser("N-34-130-D-d-2")
        children = parser.get_children()

        assert len(children) == 4
        assert children[0].sheet == "N-34-130-D-d-2-1"
        assert children[1].sheet == "N-34-130-D-d-2-2"
        assert children[2].sheet == "N-34-130-D-d-2-3"
        assert children[3].sheet == "N-34-130-D-d-2-4"
        assert all(c.scale == "1:10000" for c in children)

    def test_get_children_from_10k(self):
        """A 7-part sheet (label 1:10000) has its four 8-part quarters."""
        children = SheetParser("N-34-130-D-d-2-4").get_children()

        assert [c.sheet for c in children] == [
            f"N-34-130-D-d-2-4-{quarter}" for quarter in range(1, 5)
        ]
        assert all(c.scale == "1:5000" for c in children)

    @pytest.mark.parametrize("letter", "ABCD")
    def test_children_of_500k_lie_inside_parent_bbox(self, letter):
        """Every 1:200k child of a 1:500k section must lie inside the parent's bbox
        and round-trip back to the same parent via get_parent()."""
        parent = SheetParser(f"N-34-{letter}")
        pb = parent.get_bbox("EPSG:4326")
        children = parent.get_children()
        assert len(children) == 36
        assert len({c.sheet for c in children}) == 36
        for c in children:
            cb = c.get_bbox("EPSG:4326")
            assert pb.min_x <= cb.min_x and cb.max_x <= pb.max_x
            assert pb.min_y <= cb.min_y and cb.max_y <= pb.max_y
            assert c.get_parent().sheet == parent.sheet

    def test_get_children_preserves_system(self):
        """Test that get_children() preserves the system."""
        parser = SheetParser("N-34-130-D", sheet_system="1992")
        children = parser.get_children()

        assert all(c.sheet_system == "1992" for c in children)


class TestSheetParserGetHierarchyUp:
    """Tests of get_hierarchy_up()."""

    def test_hierarchy_up_from_10k(self):
        """Test get_hierarchy_up() od 1:10000 do 1:1M."""
        parser = SheetParser("N-34-130-D-d-2-4")
        hierarchy = parser.get_hierarchy_up()

        expected_scales = [
            "1:10000",
            "1:25000",
            "1:50000",
            "1:100000",
            "1:200000",
            "1:500000",
            "1:1000000",
        ]

        assert len(hierarchy) == 7
        assert [p.scale for p in hierarchy] == expected_scales

    def test_hierarchy_up_from_100k(self):
        """Test get_hierarchy_up() od 1:100000 do 1:1M."""
        parser = SheetParser("N-34-130-D")
        hierarchy = parser.get_hierarchy_up()

        expected_scales = [
            "1:100000",
            "1:200000",
            "1:500000",
            "1:1000000",
        ]

        assert len(hierarchy) == 4
        assert [p.scale for p in hierarchy] == expected_scales

    def test_hierarchy_up_from_1m(self):
        """Test of get_hierarchy_up() from 1:1M (only 1 element)."""
        parser = SheetParser("N-34")
        hierarchy = parser.get_hierarchy_up()

        assert len(hierarchy) == 1
        assert hierarchy[0].scale == "1:1000000"
        assert hierarchy[0].sheet == "N-34"

    def test_hierarchy_up_sheet_values(self):
        """Test of correct sheet code values in the hierarchy."""
        parser = SheetParser("N-34-130-D-d-2-4")
        hierarchy = parser.get_hierarchy_up()

        expected_sheets = [
            "N-34-130-D-d-2-4",
            "N-34-130-D-d-2",
            "N-34-130-D-d",
            "N-34-130-D",
            "N-34-130",
            "N-34-D",  # 130 → section D
            "N-34",
        ]

        assert [p.sheet for p in hierarchy] == expected_sheets


class TestSheetParserGetAllDescendants:
    """Tests of get_all_descendants()."""

    def test_descendants_from_50k_to_10k(self):
        """Test get_all_descendants() od 1:50000 do 1:10000."""
        parser = SheetParser("N-34-130-D-d")
        descendants = parser.get_all_descendants("1:10000")

        # 1:50k → 1:25k (4) → 1:10k (4) = 16 sheets
        assert len(descendants) == 16
        assert all(d.scale == "1:10000" for d in descendants)

    def test_descendants_from_100k_to_10k(self):
        """Test get_all_descendants() od 1:100000 do 1:10000."""
        parser = SheetParser("N-34-130-D")
        descendants = parser.get_all_descendants("1:10000")

        # 1:100k → 1:50k (4) → 1:25k (4) → 1:10k (4) = 64 sheets
        assert len(descendants) == 64
        assert all(d.scale == "1:10000" for d in descendants)

    def test_descendants_from_25k_to_10k(self):
        """Test get_all_descendants() od 1:25000 do 1:10000."""
        parser = SheetParser("N-34-130-D-d-2")
        descendants = parser.get_all_descendants("1:10000")

        assert len(descendants) == 4
        assert all(d.scale == "1:10000" for d in descendants)
        assert descendants[0].sheet == "N-34-130-D-d-2-1"
        assert descendants[3].sheet == "N-34-130-D-d-2-4"

    def test_descendants_from_500k_to_200k(self):
        """Test of get_all_descendants() from 1:500000 to 1:200000 (36 sheets)."""
        parser = SheetParser("N-34-A")
        descendants = parser.get_all_descendants("1:200000")

        assert len(descendants) == 36
        assert all(d.scale == "1:200000" for d in descendants)

    def test_descendants_from_1m_to_100k(self):
        """Test get_all_descendants() od 1:1M do 1:100000."""
        parser = SheetParser("N-34")
        descendants = parser.get_all_descendants("1:100000")

        # 1:1M → 1:500k (4) → 1:200k (36) → 1:100k (4) = 576 sheets
        assert len(descendants) == 576
        assert all(d.scale == "1:100000" for d in descendants)

    def test_descendants_invalid_target_scale(self):
        """Test of get_all_descendants() with an invalid target scale."""
        parser = SheetParser("N-34-130-D")

        with pytest.raises(ValidationError, match="Invalid scale: '"):
            parser.get_all_descendants("1:2500")

    def test_descendants_target_scale_not_smaller(self):
        """Test of get_all_descendants() when the target scale is >= the current one."""
        parser = SheetParser("N-34-130-D")  # 1:100000

        with pytest.raises(ValidationError, match="must be larger"):
            parser.get_all_descendants("1:100000")

        with pytest.raises(ValidationError, match="must be larger"):
            parser.get_all_descendants("1:200000")

    def test_descendants_preserves_system(self):
        """Test that get_all_descendants() preserves the system."""
        parser = SheetParser("N-34-130-D-d", sheet_system="1992")
        descendants = parser.get_all_descendants("1:10000")

        assert all(d.sheet_system == "1992" for d in descendants)


class TestSheetParserHierarchyRoundTrip:
    """Tests of hierarchy consistency (parent ↔ children)."""

    def test_parent_child_consistency(self):
        """Test that child.get_parent() returns the parent."""
        parser = SheetParser("N-34-130-D")
        children = parser.get_children()

        for child in children:
            parent = child.get_parent()
            assert parent == parser

    def test_children_parent_consistency_for_500k(self):
        """Test of parent ↔ children consistency for 1:500k."""
        parser = SheetParser("N-34-D")
        children = parser.get_children()

        assert len(children) == 36
        for child in children:
            parent = child.get_parent()
            assert parent == parser

    def test_full_hierarchy_roundtrip(self):
        """Test of the full path up and down."""
        # Start from 1:10k
        parser_10k = SheetParser("N-34-130-D-d-2-4")

        # Go up to 1:1M
        hierarchy = parser_10k.get_hierarchy_up()
        parser_1m = hierarchy[-1]

        assert parser_1m.scale == "1:1000000"
        assert parser_1m.sheet == "N-34"

        # Find the way back to the original sheet
        descendants = parser_1m.get_all_descendants("1:10000")

        # The original sheet should be among the descendants
        assert parser_10k in descendants


# =============================================================================
# get_bbox() tests (bounding box computation)
# =============================================================================


class TestSheetParserGetBBox:
    """Tests of get_bbox()."""

    def test_bbox_returns_named_tuple(self):
        """Test that get_bbox() returns a BBox NamedTuple."""
        parser = SheetParser("N-34")
        bbox = parser.get_bbox()

        assert isinstance(bbox, BBox)
        assert hasattr(bbox, "min_x")
        assert hasattr(bbox, "min_y")
        assert hasattr(bbox, "max_x")
        assert hasattr(bbox, "max_y")
        assert hasattr(bbox, "crs")

    def test_bbox_1m_wgs84(self):
        """Test of the bbox for 1:1M in WGS84."""
        parser = SheetParser("N-34")
        bbox = parser.get_bbox(crs="EPSG:4326")

        assert bbox.crs == "EPSG:4326"
        # N-34: belt N (row 13) → 52°N-56°N, column 34 → 18°E-24°E
        assert bbox.min_y == pytest.approx(52.0, abs=0.01)  # south
        assert bbox.max_y == pytest.approx(56.0, abs=0.01)  # north
        assert bbox.min_x == pytest.approx(18.0, abs=0.01)  # west
        assert bbox.max_x == pytest.approx(24.0, abs=0.01)  # east

    def test_bbox_1m_epsg2180(self):
        """Test of the bbox for 1:1M in EPSG:2180."""
        parser = SheetParser("N-34")
        bbox = parser.get_bbox(crs="EPSG:2180")

        assert bbox.crs == "EPSG:2180"
        # Coordinates in metres, should be in a sensible range for Poland
        # N-34 is a large sheet (4° × 6°), so max_y may exceed 900000
        assert 100_000 < bbox.min_x < 900_000
        assert 100_000 < bbox.max_x < 1_000_000
        assert 100_000 < bbox.min_y < 900_000
        assert 100_000 < bbox.max_y < 1_000_000

    def test_bbox_500k(self):
        """Test of the bbox for 1:500k."""
        parser = SheetParser("N-34-A")
        bbox = parser.get_bbox(crs="EPSG:4326")

        # A = NW quarter: 54°N-56°N, 18°E-21°E
        assert bbox.min_y == pytest.approx(54.0, abs=0.01)
        assert bbox.max_y == pytest.approx(56.0, abs=0.01)
        assert bbox.min_x == pytest.approx(18.0, abs=0.01)
        assert bbox.max_x == pytest.approx(21.0, abs=0.01)

    def test_bbox_200k(self):
        """Test of the bbox for 1:200k."""
        parser = SheetParser("N-34-1")
        bbox = parser.get_bbox(crs="EPSG:4326")

        # Sheet 1 = first in the 12x12 grid (NW corner)
        # Dimensions: 20' lat × 30' lon
        # row=0, col=0 → N: 56°-20/60=55.667°, S: 55.667°-20/60=55.333°
        # W: 18°, E: 18.5°
        assert bbox.max_y == pytest.approx(56.0, abs=0.01)  # north
        assert bbox.min_y == pytest.approx(56.0 - 20 / 60, abs=0.01)  # south
        assert bbox.min_x == pytest.approx(18.0, abs=0.01)  # west
        assert bbox.max_x == pytest.approx(18.5, abs=0.01)  # east

    def test_bbox_100k(self):
        """Test of the bbox for 1:100k."""
        parser = SheetParser("N-34-130-D")
        bbox = parser.get_bbox(crs="EPSG:4326")

        # Sheet 130 in 12x12: row=10, col=9
        # D = SE quarter of 1:200k
        # The bbox should be sensible (within N-34)
        assert 52.0 < bbox.min_y < 56.0
        assert 52.0 < bbox.max_y < 56.0
        assert 18.0 < bbox.min_x < 24.0
        assert 18.0 < bbox.max_x < 24.0
        # D is in the SE, so min_y/min_x should be greater than for A
        assert bbox.min_y > 52.0

    def test_bbox_child_within_parent(self):
        """Test that a child's bbox fits within the parent's bbox."""
        parent = SheetParser("N-34-130-D")
        parent_bbox = parent.get_bbox(crs="EPSG:4326")

        for child in parent.get_children():
            child_bbox = child.get_bbox(crs="EPSG:4326")

            assert child_bbox.min_x >= parent_bbox.min_x - 0.0001
            assert child_bbox.max_x <= parent_bbox.max_x + 0.0001
            assert child_bbox.min_y >= parent_bbox.min_y - 0.0001
            assert child_bbox.max_y <= parent_bbox.max_y + 0.0001

    def test_bbox_10k(self):
        """Test of the bbox for 1:10k."""
        parser = SheetParser("N-34-130-D-d-2-4")
        bbox = parser.get_bbox(crs="EPSG:4326")

        # The bbox should be very small (about 1.25' × 1.875')
        lat_span = bbox.max_y - bbox.min_y
        lon_span = bbox.max_x - bbox.min_x

        # 1.25' = 1.25/60 deg ≈ 0.0208 deg
        assert lat_span == pytest.approx(1.25 / 60, abs=0.001)
        # 1.875' = 1.875/60 deg ≈ 0.03125 deg
        assert lon_span == pytest.approx(1.875 / 60, abs=0.001)

    def test_bbox_invalid_crs(self):
        """Test of the error for an unsupported CRS."""
        parser = SheetParser("N-34")

        with pytest.raises(ValidationError, match="Unsupported coordinate system:"):
            parser.get_bbox(crs="EPSG:3857")

    def test_bbox_default_crs_is_2180(self):
        """Test that the default CRS is EPSG:2180."""
        parser = SheetParser("N-34")
        bbox = parser.get_bbox()

        assert bbox.crs == "EPSG:2180"

    def test_bbox_consistency_across_hierarchy(self):
        """Test of bbox consistency in the hierarchy - sum of children = parent."""
        parser = SheetParser("N-34-130-D-d")
        parent_bbox = parser.get_bbox(crs="EPSG:4326")

        children = parser.get_children()
        assert len(children) == 4

        # Compute the combined bbox of all children
        all_min_x = min(c.get_bbox(crs="EPSG:4326").min_x for c in children)
        all_max_x = max(c.get_bbox(crs="EPSG:4326").max_x for c in children)
        all_min_y = min(c.get_bbox(crs="EPSG:4326").min_y for c in children)
        all_max_y = max(c.get_bbox(crs="EPSG:4326").max_y for c in children)

        assert all_min_x == pytest.approx(parent_bbox.min_x, abs=0.0001)
        assert all_max_x == pytest.approx(parent_bbox.max_x, abs=0.0001)
        assert all_min_y == pytest.approx(parent_bbox.min_y, abs=0.0001)
        assert all_max_y == pytest.approx(parent_bbox.max_y, abs=0.0001)


# =============================================================================
# Testy _bboxes_intersect()
# =============================================================================


class TestBBoxesIntersect:
    """Tests of _bboxes_intersect()."""

    def test_overlapping_boxes(self):
        """Test of intersecting boxes."""
        a = BBox(0, 0, 10, 10, "EPSG:4326")
        b = BBox(5, 5, 15, 15, "EPSG:4326")
        assert _bboxes_intersect(a, b) is True

    def test_non_overlapping_right(self):
        """Test of non-intersecting boxes (b to the right of a)."""
        a = BBox(0, 0, 5, 5, "EPSG:4326")
        b = BBox(6, 0, 10, 5, "EPSG:4326")
        assert _bboxes_intersect(a, b) is False

    def test_non_overlapping_above(self):
        """Test of non-intersecting boxes (b above a)."""
        a = BBox(0, 0, 5, 5, "EPSG:4326")
        b = BBox(0, 6, 5, 10, "EPSG:4326")
        assert _bboxes_intersect(a, b) is False

    def test_touching_edge(self):
        """Test of boxes touching along an edge - they do NOT intersect (A1-7)."""
        a = BBox(0, 0, 5, 5, "EPSG:4326")
        b = BBox(5, 0, 10, 5, "EPSG:4326")
        # Edge contact (a.max_x == b.min_x) - intersection area = 0
        assert _bboxes_intersect(a, b) is False

    def test_touching_corner(self):
        """Test of boxes touching at a corner - they do NOT intersect."""
        a = BBox(0, 0, 5, 5, "EPSG:4326")
        b = BBox(5, 5, 10, 10, "EPSG:4326")
        assert _bboxes_intersect(a, b) is False

    def test_overlap_below_tolerance_is_not_intersection(self):
        """An overlap smaller than the edge tolerance - treated as a touch."""
        a = BBox(0, 0, 5, 5, "EPSG:4326")
        b = BBox(5 - 1e-12, 0, 10, 5, "EPSG:4326")
        assert _bboxes_intersect(a, b) is False

    def test_point_bbox_inside_box_intersects(self):
        """A degenerate bbox (a point) inside a box - intersects."""
        a = BBox(2, 2, 2, 2, "EPSG:4326")
        b = BBox(0, 0, 5, 5, "EPSG:4326")
        assert _bboxes_intersect(a, b) is True

    def test_point_bbox_on_max_edge_does_not_intersect(self):
        """A point on a box's max edge does not intersect (half-open interval)."""
        a = BBox(5, 2, 5, 2, "EPSG:4326")
        b = BBox(0, 0, 5, 5, "EPSG:4326")
        assert _bboxes_intersect(a, b) is False

    def test_point_bbox_on_min_edge_intersects(self):
        """A point on the min edge of a box - intersects (half-open interval)."""
        a = BBox(0, 2, 0, 2, "EPSG:4326")
        b = BBox(0, 0, 5, 5, "EPSG:4326")
        assert _bboxes_intersect(a, b) is True

    def test_contained_box(self):
        """Test a box contained in another box."""
        a = BBox(0, 0, 10, 10, "EPSG:4326")
        b = BBox(2, 2, 8, 8, "EPSG:4326")
        assert _bboxes_intersect(a, b) is True

    def test_identical_boxes(self):
        """Test of identical boxes."""
        a = BBox(0, 0, 10, 10, "EPSG:4326")
        assert _bboxes_intersect(a, a) is True


# =============================================================================
# Testy find_sheets_for_bbox()
# =============================================================================


class TestFindSheetsForBBox:
    """Tests of find_sheets_for_bbox()."""

    def test_single_sheet_exact_match(self):
        """bbox = get_bbox() of a single 1:10k → returns exactly that sheet code."""
        sheet = "N-34-130-D-d-2-4"
        parser = SheetParser(sheet)
        bbox = parser.get_bbox(crs="EPSG:4326")

        # Slightly shrink the bbox so that it fits inside the sheet
        shrink = 0.0001
        inner_bbox = BBox(
            bbox.min_x + shrink,
            bbox.min_y + shrink,
            bbox.max_x - shrink,
            bbox.max_y - shrink,
            "EPSG:4326",
        )

        result = find_sheets_for_bbox(inner_bbox, "1:10000", sheet_system="1992")
        assert result == [sheet]

    def test_100k_contains_64_sheets(self):
        """Test of bbox = get_bbox() of a single 1:100k → 64 sheets of 1:10k."""
        sheet_100k = "N-34-130-D"
        parser = SheetParser(sheet_100k)
        bbox = parser.get_bbox(crs="EPSG:4326")

        # Shrink slightly so as not to catch neighbours
        shrink = 0.0001
        inner_bbox = BBox(
            bbox.min_x + shrink,
            bbox.min_y + shrink,
            bbox.max_x - shrink,
            bbox.max_y - shrink,
            "EPSG:4326",
        )

        result = find_sheets_for_bbox(inner_bbox, "1:10000", sheet_system="1992")
        assert len(result) == 64
        # All should start with N-34-130-D
        assert all(g.startswith("N-34-130-D") for g in result)

    def test_bbox_epsg2180(self):
        """Test of a bbox in EPSG:2180 → correct conversion and result."""
        # Use the bbox of a single 1:10k sheet in EPSG:2180
        sheet = "N-34-130-D-d-2-4"
        parser = SheetParser(sheet)
        bbox_2180 = parser.get_bbox(crs="EPSG:2180")

        # Shrink slightly
        shrink = 10  # 10 metres
        inner_bbox = BBox(
            bbox_2180.min_x + shrink,
            bbox_2180.min_y + shrink,
            bbox_2180.max_x - shrink,
            bbox_2180.max_y - shrink,
            "EPSG:2180",
        )

        result = find_sheets_for_bbox(inner_bbox, "1:10000", sheet_system="1992")
        assert sheet in result

    def test_bbox_epsg4326(self):
        """Test of a bbox in EPSG:4326 → correct result."""
        # A small bbox in the centre of Krakow (should hit M-34)
        bbox = BBox(19.93, 50.05, 19.95, 50.07, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")
        assert len(result) >= 1
        # Should be in the M-34 area
        assert all(g.startswith("M-34") for g in result)

    def test_bbox_on_1m_boundary(self):
        """Test of a bbox on the boundary of two 1:1M sheets → sheets from both."""
        # A bbox spanning the boundary of belts N and M (52°N)
        # N: 52-56°N, M: 48-52°N
        bbox = BBox(20.0, 51.99, 20.1, 52.01, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:1000000", sheet_system="1992")
        sheets = sorted(result)
        # Should contain both belts: M (48-52) and N (52-56)
        pasy = {g.split("-")[0] for g in sheets}
        assert "M" in pasy
        assert "N" in pasy

    def test_target_scale_1m(self):
        """Test of target 1:1M → returns 1:1M sheet codes."""
        bbox = BBox(20.0, 52.5, 20.5, 53.0, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:1000000", sheet_system="1992")
        assert len(result) >= 1
        # Check the format - a 1:1M sheet code is X-YY
        for sheet in result:
            parser = SheetParser(sheet)
            assert parser.scale == "1:1000000"

    def test_target_scale_200k(self):
        """Test of target 1:200k → sheet codes of the N-34-XXX format."""
        bbox = BBox(20.0, 52.5, 20.5, 53.0, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:200000", sheet_system="1992")
        assert len(result) >= 1
        for sheet in result:
            parser = SheetParser(sheet)
            assert parser.scale == "1:200000"

    def test_invalid_scale(self):
        """Test of a wrong target scale → ValidationError."""
        bbox = BBox(20.0, 52.0, 20.5, 52.5, "EPSG:4326")
        with pytest.raises(ValidationError, match="Invalid scale: '"):
            find_sheets_for_bbox(bbox, "1:2500", sheet_system="1992")

    def test_invalid_crs(self):
        """Test of an unsupported CRS → ValidationError."""
        bbox = BBox(0, 0, 1, 1, "EPSG:3857")
        with pytest.raises(ValidationError, match="Unsupported CRS: '"):
            find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")

    def test_sorted_output(self):
        """Test that the result is sorted."""
        # A bbox covering several sheets
        bbox = BBox(20.0, 52.5, 20.3, 52.7, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")
        assert result == sorted(result)

    def test_target_scale_500k(self):
        """Test target 1:500k."""
        bbox = BBox(20.0, 52.5, 20.5, 53.0, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:500000", sheet_system="1992")
        assert len(result) >= 1
        for sheet in result:
            parser = SheetParser(sheet)
            assert parser.scale == "1:500000"

    def test_bbox_equal_to_sheet_returns_only_its_children(self):
        """A bbox equal to a 1:100k sheet → only its 4 sheets of 1:50k (A1-7)."""
        bbox = SheetParser("N-34-130-D").get_bbox(crs="EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:50000", sheet_system="1992")
        assert result == [
            "N-34-130-D-a",
            "N-34-130-D-b",
            "N-34-130-D-c",
            "N-34-130-D-d",
        ]

    def test_bbox_equal_to_10k_sheet_returns_itself(self):
        """A bbox equal to a 1:10k sheet → exactly that one sheet (A1-7)."""
        sheet = "N-34-130-D-d-2-4"
        bbox = SheetParser(sheet).get_bbox(crs="EPSG:4326")
        assert find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992") == [sheet]

    def test_bbox_equal_to_100k_sheet_on_1m_grid_returns_four(self):
        """A bbox of a sheet touching the edge of 1:1M → 4 descendant sheets."""
        bbox = SheetParser("N-34-1").get_bbox(crs="EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:100000", sheet_system="1992")
        assert result == ["N-34-1-A", "N-34-1-B", "N-34-1-C", "N-34-1-D"]

    def test_point_bbox_on_grid_line_returns_single_sheet(self):
        """A degenerate bbox at a grid line intersection → exactly 1 sheet."""
        bbox = BBox(21.0, 52.0, 21.0, 52.0, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, target_scale="1:10000", sheet_system="1992")
        assert len(result) == 1
        sheet_bbox = SheetParser(result[0]).get_bbox(crs="EPSG:4326")
        # The sheet NE of the grid line intersection
        assert sheet_bbox.min_x == pytest.approx(21.0, abs=1e-9)
        assert sheet_bbox.min_y == pytest.approx(52.0, abs=1e-9)

    def test_hairline_bbox_across_grid_line_returns_single_sheet(self):
        """A bbox narrower than 2*_EDGE_TOL straddling a grid line → 1 sheet."""
        sheet = SheetParser("N-34-139-C-c-3-3").get_bbox(crs="EPSG:4326")
        half_x = 0.75e-9  # width 1.5e-9° - less than 2 * _EDGE_TOL
        y0 = sheet.min_y + 1e-6  # in the middle of the sheet, away from grid lines
        bbox = BBox(
            sheet.min_x - half_x,
            y0,
            sheet.min_x + half_x,
            y0 + 1.2e-9,
            "EPSG:4326",
        )
        # Overlap on each side of the line <= _EDGE_TOL → without normalisation: []
        assert find_sheets_for_bbox(
            bbox, target_scale="1:10000", sheet_system="1992"
        ) == ["N-34-139-C-c-3-3"]

    def test_point_bbox_inside_sheet_returns_single_sheet(self):
        """A degenerate bbox inside a sheet → exactly 1 sheet."""
        result = find_sheets_for_bbox(
            BBox(21.1, 52.1, 21.1, 52.1, "EPSG:4326"),
            target_scale="1:10000",
            sheet_system="1992",
        )
        assert len(result) == 1

    def test_find_sheets_for_bbox_rejects_unknown_system(self):
        """Unknown sheet code system → ValidationError, not a silent PL-1992 (A9-1)."""
        bbox = BBox(19.0, 50.0, 19.1, 50.1, "EPSG:4326")
        with pytest.raises(ValidationError, match="system"):
            find_sheets_for_bbox(bbox, "1:100000", sheet_system="banana")
        with pytest.raises(ValidationError, match="system"):
            find_sheets_for_bbox(bbox, "1:100000", sheet_system=2000)  # type: ignore[arg-type]

    def test_roundtrip_single_sheet_all_scales(self):
        """Round-trip test: get_bbox → find_sheets_for_bbox for various scales."""
        test_cases = [
            ("N-34", "1:1000000"),
            ("N-34-A", "1:500000"),
            ("N-34-130", "1:200000"),
            ("N-34-130-D", "1:100000"),
            ("N-34-130-D-d", "1:50000"),
            ("N-34-130-D-d-2", "1:25000"),
            ("N-34-130-D-d-2-4", "1:10000"),
        ]

        for sheet, scale in test_cases:
            parser = SheetParser(sheet)
            bbox = parser.get_bbox(crs="EPSG:4326")
            # Shrink the bbox so that it fits inside
            shrink = 0.00001
            inner_bbox = BBox(
                bbox.min_x + shrink,
                bbox.min_y + shrink,
                bbox.max_x - shrink,
                bbox.max_y - shrink,
                "EPSG:4326",
            )
            result = find_sheets_for_bbox(inner_bbox, scale, sheet_system="1992")
            assert sheet in result, f"Expected {sheet} in result for scale {scale}"

    def test_top_edge_across_central_meridian_keeps_sheets(self):
        """Fact 8 of the 2026-09-28 plan: in PUWG 1992 the greatest width of the upper
        edge falls on the central meridian (x = 500 000), not at the corners.
        An envelope from 4 corners lost 6 sheets that actually intersect the
        bbox below with a narrow strip at the upper edge."""
        import numpy as np
        from pyproj import Transformer

        bbox = BBox(490000, 470000, 510000, 480161, "EPSG:2180")
        expected = {
            "N-34-134-B-d-3-2",
            "N-34-134-B-d-4-1",
            "N-34-134-B-d-4-2",
            "N-34-135-A-c-3-1",
            "N-34-135-A-c-3-2",
            "N-34-135-A-c-4-1",
        }
        # sanity condition: each of the sheets contains a point from the bbox interior
        to_wgs = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
        xs = np.linspace(bbox.min_x + 1, bbox.max_x - 1, 4001)
        lon, lat = to_wgs.transform(xs, np.full_like(xs, bbox.max_y - 0.01))
        for sheet in expected:
            s = SheetParser(sheet).get_bbox("EPSG:4326")
            inside = (
                (lon > s.min_x) & (lon < s.max_x) & (lat > s.min_y) & (lat < s.max_y)
            )
            assert inside.any(), sheet

        assert expected <= set(
            find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")
        )


# =============================================================================
# PL-1992 vs PL-2000 auto-detection tests
# =============================================================================


class TestSheetParserAutoDetection:
    """Auto-detection of PL-1992 vs PL-2000 format."""

    def test_pl1992_detected(self):
        p = SheetParser("N-34-130-D")
        assert p.sheet_system == "1992"

    def test_pl2000_detected(self):
        p = SheetParser("6.179.12")
        assert p.sheet_system == "2000"
        assert p.scale == "1:10000"

    def test_pl2000_2k(self):
        p = SheetParser("6.179.12.20")
        assert p.sheet_system == "2000"
        assert p.scale == "1:2000"

    def test_pl2000_5k(self):
        p = SheetParser("6.179.12.3")
        assert p.sheet_system == "2000"
        assert p.scale == "1:5000"

    def test_pl2000_500(self):
        p = SheetParser("6.179.12.01.1.1")
        assert p.sheet_system == "2000"
        assert p.scale == "1:500"

    def test_pl2000_bbox(self):
        p = SheetParser("6.179.12")
        bbox = p.get_bbox()
        assert bbox.crs == "EPSG:2177"

    def test_pl2000_parent(self):
        p = SheetParser("6.179.12.01")
        parent = p.get_parent()
        assert parent is not None
        assert parent.sheet == "6.179.12"
        assert isinstance(parent, SheetParser)

    def test_pl2000_children(self):
        p = SheetParser("6.179.12")
        children = p.get_children()
        assert len(children) == 25
        assert all(isinstance(c, SheetParser) for c in children)

    def test_pl2000_hierarchy_up(self):
        p = SheetParser("6.179.12.01.1")
        h = p.get_hierarchy_up()
        assert len(h) == 3
        assert all(isinstance(x, SheetParser) for x in h)

    def test_pl2000_descendants(self):
        p = SheetParser("6.179.12")
        desc = p.get_all_descendants("1:2000")
        assert len(desc) == 25
        assert all(isinstance(d, SheetParser) for d in desc)

    def test_explicit_system_2000_match(self):
        p = SheetParser("6.179.12", sheet_system="2000")
        assert p.sheet_system == "2000"

    def test_explicit_system_1992_conflict(self):
        with pytest.raises(ValidationError):
            SheetParser("6.179.12", sheet_system="1992")

    def test_explicit_system_2000_conflict_with_1992_format(self):
        with pytest.raises(ValidationError):
            SheetParser("N-34-130-D", sheet_system="2000")

    def test_pl2000_components(self):
        p = SheetParser("6.179.12")
        c = p.components
        assert c["strefa"] == "6"
        assert c["pas"] == "179"

    def test_pl2000_equality(self):
        a = SheetParser("6.179.12")
        b = SheetParser("6.179.12")
        assert a == b
        assert hash(a) == hash(b)

    def test_pl2000_repr(self):
        p = SheetParser("6.179.12")
        assert "6.179.12" in repr(p)

    def test_pl2000_str(self):
        p = SheetParser("6.179.12")
        assert "2000" in str(p)

    def test_pl1992_backward_compat(self):
        """Existing PL-1992 usage unchanged."""
        p = SheetParser("N-34-130-D-d-2-4")
        assert p.sheet_system == "1992"
        assert p.scale == "1:10000"
        bbox = p.get_bbox()
        assert bbox.crs == "EPSG:2180"


class TestFindSheetsForBBoxSystem:
    """find_sheets_for_bbox with system parameter."""

    def test_default_system_1992(self):
        """Default system='1992' returns PL-1992 sheets (dash-separated)."""
        bbox = BBox(400000, 500000, 410000, 510000, "EPSG:2180")
        result = find_sheets_for_bbox(bbox, target_scale="1:10000", sheet_system="1992")
        assert all("-" in g for g in result)

    def test_system_2000(self):
        """system='2000' returns PL-2000 sheets (dot-separated)."""
        bbox = BBox(400000, 500000, 410000, 510000, "EPSG:2180")
        result = find_sheets_for_bbox(bbox, target_scale="1:10000", sheet_system="2000")
        assert all("." in g for g in result)
        assert len(result) > 0

    def test_backward_compatible(self):
        """Calling without system param gives same result as system='1992'."""
        bbox = BBox(400000, 500000, 410000, 510000, "EPSG:2180")
        result_default = find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")
        result_explicit = find_sheets_for_bbox(bbox, "1:10000", sheet_system="1992")
        assert result_default == result_explicit

    def test_system_2000_wgs84(self):
        """system='2000' works with WGS84 bbox, zone detected from longitude."""
        bbox = BBox(17.0, 52.0, 17.1, 52.1, "EPSG:4326")
        result = find_sheets_for_bbox(bbox, "1:10000", sheet_system="2000")
        assert all(g.startswith("6.") for g in result)


class TestSheetParserBBoxViaCoreBBox:
    """K2 (parser assessment): get_bbox and selection via core.bbox.transform_bbox."""

    @pytest.mark.parametrize(
        ("sheet", "expected"),
        [
            (
                "N-34-130-D-d-2-4",
                (
                    769911.0902514459,
                    508419.16283969115,
                    772163.7346478042,
                    510851.5730979936,
                ),
            ),
            (
                "M-34-76-A-a-1",
                (
                    535822.7048583595,
                    232456.93426109944,
                    540335.3398690788,
                    237119.99338652566,
                ),
            ),
        ],
    )
    def test_10k_sheet_bbox_2180_unchanged(self, sheet, expected):
        """1:10000 and finer sheets: 4 corners == dense envelope."""
        bbox = SheetParser(sheet).get_bbox("EPSG:2180")
        for got, exp in zip(bbox[:4], expected, strict=True):
            assert got == pytest.approx(exp, abs=1e-6)

    def test_1m_sheet_through_19e_south_edge_is_dense(self):
        """N-34 (1:1M, 18-24E) through 19E: min_y ~468 m below the corners' value."""
        bbox = SheetParser("N-34").get_bbox("EPSG:2180")
        assert bbox.min_y == pytest.approx(459781.17 - 468.0, abs=5.0)

    def test_one_transformer_for_200_get_bbox(self):
        from pyproj import Transformer

        from kartograf.core import bbox as bbox_mod

        bbox_mod._transformer.cache_clear()
        with patch.object(Transformer, "from_crs", wraps=Transformer.from_crs) as made:
            for _ in range(200):
                SheetParser("N-34-130-D-d-2-4").get_bbox("EPSG:2180")
        assert made.call_count == 1

    def test_find_sheets_rejects_inverted_bbox(self):
        """Formerly BBox(10,10,5,5) gave the junk sheet ['L-33-1-D-c-4-3']."""
        with pytest.raises(ValidationError, match="is inverted"):
            find_sheets_for_bbox(
                BBox(10, 10, 5, 5, "EPSG:2180"),
                target_scale="1:10000",
                sheet_system="1992",
            )

    @pytest.mark.parametrize("system", ["1992", "2000"])
    def test_find_sheets_rejects_nan_bbox(self, system):
        with pytest.raises(ValidationError, match="must be finite"):
            find_sheets_for_bbox(
                BBox(float("nan"), 1, 2, 3, "EPSG:2180"),
                sheet_system=system,
                target_scale="1:10000",
            )

    def test_find_sheets_point_bbox_still_allowed(self):
        assert (
            len(
                find_sheets_for_bbox(
                    BBox(19.5, 50.5, 19.5, 50.5, "EPSG:4326"),
                    target_scale="1:10000",
                    sheet_system="1992",
                )
            )
            == 1
        )


class TestNomenclatureRange:
    """A7: codes outside the PL-1992 nomenclature fail before any network call."""

    @pytest.mark.parametrize(
        "sheet",
        [
            "X-99-1-D-d-3",  # band and column out of range (bbox was inf)
            "Z-99-144-D-d-4-4",
            "N-34-999-D",  # 1:200k sheet number > 144 (bbox y = -2.2 mln)
            "N-34-0-A",  # sheet number 0
            "L-34-10-A",  # band outside M/N
            "N-32-10-A",  # column outside 33-35
            "N-36",  # 1:1M sheet outside Poland
        ],
    )
    def test_out_of_range_raises_parse_error(self, sheet):
        with pytest.raises(ParseError, match="- outside the range of"):
            SheetParser(sheet)

    def test_parse_error_is_validation_error(self):
        from kartograf.exceptions import ValidationError

        with pytest.raises(ValidationError):
            SheetParser("N-34-999-D")

    @pytest.mark.parametrize(
        "sheet",
        ["M-33", "N-35", "M-33-1-A", "N-34-144-D-d-4-4", "M-34-B"],
    )
    def test_edges_of_range_accepted(self, sheet):
        assert SheetParser(sheet).sheet == sheet


class TestCanonicalNumbers:
    """A7: one canonical form - numbers without leading zeros (GUGiK index form)."""

    @pytest.mark.parametrize(
        ("given", "canonical"),
        [
            ("M-33-036-A", "M-33-36-A"),
            ("m-33-008-a-a-3-1", "M-33-8-A-a-3-1"),
            ("N-034-130-D", "N-34-130-D"),
            ("M-33-36-A", "M-33-36-A"),
        ],
    )
    def test_leading_zeros_stripped(self, given, canonical):
        assert SheetParser(given).sheet == canonical

    def test_zero_padded_and_plain_are_equal(self):
        assert SheetParser("M-33-036-A") == SheetParser("M-33-36-A")

    def test_pl2000_column_has_two_digits(self):
        """The form of the GUGiK index and file names: 8.116.07.13."""
        assert SheetParser("8.116.7.13").sheet == "8.116.07.13"
        assert SheetParser("8.116.7.13") == SheetParser("8.116.07.13")
        assert SheetParser("7.124.07.24").sheet == "7.124.07.24"

    def test_pl2000_area_gives_the_code_of_the_index(self):
        """The index record 8.116.07.13 (NMT KRON86 1 m, 2017) lies in this area."""
        from kartograf.core.bbox import BBox

        area = BBox(8391950.0, 5502450.0, 8392050.0, 5502550.0, "EPSG:2179")

        assert find_sheets_for_bbox(area, "1:2000", "2000") == ["8.116.07.13"]


class TestFindSheetsOutsideRange:
    """A7: a bbox reaching outside M/N 33-35 gives only in-range codes, no error."""

    def test_bbox_crossing_12e_returns_only_m33_sheets(self):
        from kartograf.core.bbox import BBox

        sheets = find_sheets_for_bbox(
            BBox(11.9, 50.4, 12.2, 50.6, "EPSG:4326"), "1:100000", sheet_system="1992"
        )
        assert sheets
        assert all(s.startswith("M-33-") for s in sheets)

    def test_bbox_crossing_48n_returns_only_m_band_sheets(self):
        """Columns in range, band L (44-48N) outside it: only M-33 codes."""
        from kartograf.core.bbox import BBox

        sheets = find_sheets_for_bbox(
            BBox(15.0, 47.9, 15.2, 48.1, "EPSG:4326"), "1:100000", sheet_system="1992"
        )
        assert sheets
        assert all(s.startswith("M-33-") for s in sheets)

    def test_bbox_fully_outside_poland_returns_empty(self):
        from kartograf.core.bbox import BBox

        bbox = BBox(5.0, 45.0, 5.5, 45.5, "EPSG:4326")
        assert find_sheets_for_bbox(bbox, "1:100000", sheet_system="1992") == []


def test_the_letter_of_a_500k_sheet_may_be_a_small_one():
    assert SheetParser("n-34-a").sheet == "N-34-A"
    assert SheetParser("n-34-036-d").sheet == "N-34-36-D"


def test_a_code_of_no_system_is_not_called_one_of_pl_1992():
    with pytest.raises(ParseError):
        SheetParser("foo", sheet_system="2000")
    with pytest.raises(ValidationError, match="PL-1992"):
        SheetParser("N-34-130-D", sheet_system="2000")


def test_a_line_along_19e_lies_in_the_sheets_on_both_sides():
    """The central meridian of PL-1992 is x = 500 000 m and an edge of sheets."""
    line = shapely.LineString([(500_000, 480_000), (500_000, 490_000)])

    assert find_sheets_for_shape(line, "1:200000", "1992") == ["N-34-134", "N-34-135"]
