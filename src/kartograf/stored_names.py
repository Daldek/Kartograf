"""
The names of the data model in what Kartograf stored (Nogat DAT-1.1, DAT-10.1).

Kartograf writes the names of Nogat's data model: the id of a provider (DAT-2.3),
``release`` and ``crs`` in ``request`` (DAT-2.4, DAT-5.1), the key of a system of
heights (DAT-5.2) and the provider's lines as arrays (DAT-7.2). A stored file is never
rewritten (DAT-1.2), so a sidecar of Kartograf 0.17 and older keeps its display name of
the provider, ``version`` and ``bbox_crs``, its codes and the joined text of its lines.
``in_present_names`` gives each of them in the present names, and the reader behind it
knows one form. Where both names stand the present one counts.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final

_PROVIDERS: Final[Mapping[str, str]] = {
    "CAMELS-CZ (CHMU)": "CAMELSCHMU",
    "CAMELS-PL": "CAMELS",
    "Copernicus CLMS": "CLMS",
    "EMODnet": "EMODNET",
    "GUGiK": "GUGIK",
    "MaRu": "MARU",
    "PGW Wody Polskie": "PGW",
}
"""The id by the display name of a provider, where they differ."""

_HEIGHTS: Final[Mapping[str, str]] = {
    "PL-EVRF2007-NH": "EPSG:9651",
    # in a stored file the Polish system; the option of that name is a family of two
    "EVRF2007": "EPSG:9651",
    "PL-KRON86-NH": "EPSG:9650",
    "KRON86": "EPSG:9650",
    "Kronsztad86": "EPSG:9650",
    "Bpv": "EPSG:8357",
    "EPSG:5861": "LAT",  # in EPSG a depth, in EMODnet's files a height
    "EPSG:5714": "MSL",
}
"""The key of a system of heights by its older spellings and codes."""

OLD_REQUEST_NAMES: Final[Mapping[str, str]] = {"version": "release", "bbox_crs": "crs"}
"""The former names in ``request`` with the present ones."""


def provider_id(provider: str) -> str:
    """Return the id of a provider given by it or by its display name."""
    return _PROVIDERS.get(provider, provider)


def stored_lines(meta: Mapping[str, Any]) -> tuple[str, ...] | None:
    """Return the lines of the arrays ``attribution`` and ``terms_notice``, in order.

    ``None`` without an array ``attribution``: an older sidecar.
    """
    attribution, terms = meta.get("attribution"), meta.get("terms_notice")
    if not isinstance(attribution, list):
        return None
    rows = [*attribution, *(terms if isinstance(terms, list) else ())]
    return tuple(row for row in rows if isinstance(row, str) and row.strip())


def in_present_names(meta: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return a copy of a sidecar in the names of the data model."""
    changed: dict[str, Any] = {}
    if isinstance(provider := meta.get("provider"), str):
        changed["provider"] = provider_id(provider)
    if isinstance(height := meta.get("vertical_crs"), str):
        changed["vertical_crs"] = _HEIGHTS.get(height, height)
    request = meta.get("request")
    if isinstance(request, dict) and not OLD_REQUEST_NAMES.keys().isdisjoint(request):
        present = {k: v for k, v in request.items() if k not in OLD_REQUEST_NAMES}
        former = {
            new: request[old]
            for old, new in OLD_REQUEST_NAMES.items()
            if old in request
        }
        changed["request"] = former | present
    return {**meta, **changed}


def moment(value: object) -> datetime | None:
    """Return the moment of an RFC 3339 text in UTC, whatever its offset (DAT-3.1).

    A text without an offset is UTC; ``None`` for anything that is no moment.
    """
    if not isinstance(value, str):
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return found.replace(tzinfo=UTC) if found.tzinfo is None else found.astimezone(UTC)


def moment_key(value: object) -> str:
    """Return a text that orders moments as they followed; ``""`` for none."""
    found = moment(value)
    return "" if found is None else found.isoformat(timespec="microseconds")
