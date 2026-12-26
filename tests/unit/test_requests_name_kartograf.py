"""Every request to a provider introduces Kartograf (Nogat DAT-9.3).

The requests are stopped where they would leave (``HTTPAdapter.send``), so each test
sees what the provider would.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
import requests

from kartograf import __version__
from kartograf._version import agent
from kartograf.auth.client import AuthProxyClient
from kartograf.auth.proxy import CLMSCredentials
from kartograf.core.bbox import BBox
from kartograf.download import collections, cz_contours, cz_orto, sea
from kartograf.providers.corine import CorineProvider
from kartograf.providers.cuzk.client import CuzkClient
from kartograf.providers.cuzk.laz import CuzkLazProvider
from kartograf.providers.cuzk.raster import CuzkRasterProvider
from kartograf.providers.soilgrids import SoilGridsProvider
from kartograf.transport.http import make_gugik_session

AREA = BBox(565000, 242000, 565500, 242500, "EPSG:2180")
KROVAK = BBox(-740000, -1040500, -739500, -1040000, "EPSG:5514")
URL = "https://example.test/file"


def _corine(directory: Path) -> None:
    CorineProvider(use_proxy=False).download_by_bbox(
        AREA, directory / "clc.png", year=2018, format="PNG"
    )


def _soilgrids(directory: Path) -> None:
    provider = SoilGridsProvider()
    provider.download_by_bbox(
        AREA, directory / "clay.tif", property="clay", depth="0-5cm", stat="mean"
    )


def _cuzk_raster(directory: Path) -> None:
    provider = CuzkRasterProvider("nmt", resolution="5m", vertical_crs="Bpv")
    provider.download_bbox(KROVAK, directory / "dmr.tif")


REQUESTS: dict[str, Callable[[Path], object]] = {
    "gugik": lambda _: make_gugik_session().get(URL),
    "collections": lambda _: collections._session().get(URL),
    "contours": lambda _: cz_contours._session().get(URL),
    "cz-orto": lambda _: cz_orto._session().get(URL),
    "sea": lambda _: sea._session().get(URL),
    "cuzk": lambda _: CuzkClient().query(URL, 0),
    "cuzk-raster": _cuzk_raster,
    "cuzk-laz": lambda _: (
        CuzkLazProvider("dmr5g", vertical_crs="Bpv")._sessions.get().get(URL)
    ),
    "corine": _corine,
    "soilgrids": _soilgrids,
    "clms-proxy": lambda _: AuthProxyClient()._session.get(URL),
}


@pytest.fixture
def sent(monkeypatch) -> list[str]:
    """The names the requests would have left with."""
    names: list[str] = []

    def send(self, request, **kwargs):
        names.append(request.headers.get("User-Agent", ""))
        raise requests.ConnectionError("stopped by the test")

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr("kartograf.transport.http.time.sleep", lambda seconds: None)
    return names


@pytest.mark.parametrize("ask", REQUESTS.values(), ids=REQUESTS)
def test_a_request_names_the_program_and_its_address(ask, sent, tmp_path, monkeypatch):
    monkeypatch.setattr(AuthProxyClient, "_instance", None)
    with pytest.raises(Exception, match=r".*"):
        ask(tmp_path)

    assert sent and set(sent) == {agent()}


def test_the_exchange_of_the_clms_token_names_the_program(sent, monkeypatch):
    monkeypatch.setattr("jwt.encode", lambda *args, **kwargs: "assertion")
    credentials = CLMSCredentials()
    credentials._credentials = {"token_uri": URL, "private_key": "k", "client_id": "c"}

    assert credentials.get_access_token() is None
    assert sent == [agent()]


def test_the_name_is_the_version_and_the_address_of_the_project():
    assert re.fullmatch(
        rf"kartograf/{re.escape(__version__)} \(\+https://github\.com/Daldek/Kartograf\)",
        agent(),
    )
