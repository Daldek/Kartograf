"""
The present names of the data model in what Kartograf stored (Nogat DAT-1.1, DAT-10.1).

A sidecar is read by the names it was written with and by the present ones: the id of a
provider beside its display name (DAT-2.3), ``release`` for ``version`` and ``crs`` for
``bbox_crs`` in ``request`` (DAT-2.4, DAT-5.1), the key of a system of heights beside
its older spellings (DAT-5.2) and the provider's lines as arrays (DAT-7.2). Where both
stand the present one counts. ``in_old_names`` gives a sidecar in the names Kartograf
still writes, so every reader behind it knows one form. A stored file is never
rewritten.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Final

_PROVIDERS: Final[Mapping[str, str]] = {
    "CAMELS": "CAMELS-PL",
    "CLMS": "Copernicus CLMS",
    "EMODNET": "EMODnet",
    "GUGIK": "GUGiK",
    "MARU": "MaRu",
    "PGW": "PGW Wody Polskie",
}
"""The display name by the id of a provider, where they differ."""

_HEIGHTS: Final[Mapping[str, str]] = {
    "PL-EVRF2007-NH": "EPSG:9651",
    # in a stored file the Polish system; the option of that name is a family of two
    "EVRF2007": "EPSG:9651",
    "PL-KRON86-NH": "EPSG:9650",
    "KRON86": "EPSG:9650",
    "Kronsztad86": "EPSG:9650",
    "Bpv": "EPSG:8357",
    "LAT": "EPSG:5861",
    "MSL": "EPSG:5714",
}
"""The code Kartograf writes by the other spellings of a system of heights."""

_REQUEST: Final[Mapping[str, str]] = {"release": "version", "crs": "bbox_crs"}
"""The present names in ``request`` with the ones Kartograf writes."""


def provider_name(provider: str) -> str:
    """Return the display name of a provider given by it or by its id."""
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


def in_old_names(meta: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return a copy of a sidecar in the names Kartograf writes."""
    changed: dict[str, Any] = {}
    if isinstance(provider := meta.get("provider"), str):
        changed["provider"] = provider_name(provider)
    if isinstance(height := meta.get("vertical_crs"), str):
        changed["vertical_crs"] = _HEIGHTS.get(height, height)
    request = meta.get("request")
    if isinstance(request, dict) and not _REQUEST.keys().isdisjoint(request):
        renamed = {k: v for k, v in request.items() if k not in _REQUEST}
        changed["request"] = renamed | {
            old: request[new] for new, old in _REQUEST.items() if new in request
        }
    if (lines := stored_lines(meta)) is not None:
        license = meta.get("license")
        changed["license"] = {
            **(license if isinstance(license, dict) else {}),
            "attribution": "\n".join(lines),
        }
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
