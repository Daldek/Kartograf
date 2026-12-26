"""A failed unit of a request: ``failed`` of the reports and of the plan.

Its ``kind`` stands for a registry code (``FAILURE_CODES``, ERR §4).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

FailureKind = Literal[
    "no_coverage",
    "year_out_of_range",
    "download",
    "country",
    "skipped_incomplete",
    "resolution_mismatch",
    "broken_version",
]

# The registry code (and ``details.reason``) a failed unit of each ``kind`` stands
# for: the states of the data are ``no_data`` (the same names as the exception
# classes ``NoCoverageError`` and ``YearRangeError``), a grid of another cell size
# than its record declares is ``data_error`` (``ResolutionMismatchError``, ADR-060),
# a failed transfer or country is ``source_unavailable`` (ERR §4).
FAILURE_CODES: Mapping[FailureKind, tuple[str, str | None]] = {
    "no_coverage": ("no_data", "no_coverage"),
    "year_out_of_range": ("no_data", "year_out_of_range"),
    "skipped_incomplete": ("no_data", "skipped_incomplete"),
    "resolution_mismatch": ("data_error", "resolution_mismatch"),
    "broken_version": ("data_error", "broken_version"),
    "download": ("source_unavailable", None),
    "country": ("source_unavailable", None),
}


@dataclass(frozen=True)
class UnitFailure:
    """A failed part of the request (country, sheet set or tile set).

    ``kind``: ``no_coverage`` (no data at the source), ``year_out_of_range``
    (data, but none of the requested years - the code of ``YearRangeError``),
    ``resolution_mismatch`` (the grid has another cell size than its index record
    declares, nothing written - ``ResolutionMismatchError``), ``broken_version`` (the
    current version in the store is broken - ``BrokenVersionError``), ``download``
    (network, server) or ``country`` (the country part of the request failed).
    """

    unit: str
    country: str
    error: str
    kind: FailureKind

    @property
    def code(self) -> str:
        """Return the registry code of the failure (``FAILURE_CODES``)."""
        return FAILURE_CODES[self.kind][0]

    @property
    def reason(self) -> str | None:
        """Return the ``details.reason`` of the failure (``None``: none)."""
        return FAILURE_CODES[self.kind][1]
