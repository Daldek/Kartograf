"""The addresses the files of the registered sources come from.

A saved plan may come from elsewhere. A script that downloads its files is made only of
addresses of a source Kartograf knows (``is_source_address``).

An address ends with ``/`` and holds the scheme and the host, so another host, a port
or a user name never matches it. A host that serves the files of many owners (an object
store) has the directory of the source too; Zenodo, where anybody publishes, is not
here: the files of its sources are members of an archive, which no URL serves.
"""

from typing import Final
from urllib.parse import unquote, urlsplit

__all__ = ["FILE_ADDRESSES", "is_source_address"]

FILE_ADDRESSES: Final[tuple[str, ...]] = (
    # GUGiK, PGW Wody Polskie
    "https://mapy.geoportal.gov.pl/",
    "https://ogcapi.geoportal.gov.pl/",
    "https://opendata.geoportal.gov.pl/",
    "https://wody.isok.gov.pl/",
    # CUZK; its feeds name files at the former cuzk.cz too
    "https://ags.cuzk.gov.cz/",
    "https://atom.cuzk.gov.cz/",
    "https://geoportal.cuzk.gov.cz/",
    "https://openzu.cuzk.gov.cz/",
    "https://services.cuzk.gov.cz/",
    "https://atom.cuzk.cz/",
    "https://geoportal.cuzk.cz/",
    "https://openzu.cuzk.cz/",
    "https://services.cuzk.cz/",
    # EMODnet
    "https://downloads.emodnet-bathymetry.eu/",
    "https://erddap.emodnet.eu/",
    # the registers of the other countries
    "https://data.gov.lv/dati/",
    "https://inspire-wfs.maanmittauslaitos.fi/",
    "https://opendata.skgeodesy.sk/",
    "https://s3.pilw.io/rp-kemit-kataster/",
    "https://www.registrucentras.lt/",
)
"""The beginnings of the URLs a file may be downloaded from."""


def is_source_address(url: str) -> bool:
    """Say whether ``url`` is an address of a registered source (``FILE_ADDRESSES``).

    A path with ``.`` or ``..`` in it is none: a client resolves it, so it may leave the
    directory the address starts with.

    Examples
    --------
    >>> is_source_address("https://opendata.geoportal.gov.pl/NMT/a.asc")
    True
    >>> is_source_address("https://opendata.geoportal.gov.pl.example.org/a.asc")
    False
    """
    if not url.startswith(FILE_ADDRESSES) or "\\" in url:
        return False
    segments = unquote(urlsplit(url).path).split("/")
    return "." not in segments and ".." not in segments
