"""The addresses a script downloads from (``kartograf.sources.addresses``)."""

import dataclasses
import re
from collections.abc import Iterator

import pytest

from kartograf.source_info import SOURCE_GROUPS, list_sources
from kartograf.sources.addresses import FILE_ADDRESSES, is_source_address
from kartograf.sources.registry import get_source

# Hosts of the registry no file of a direct script comes from, and why.
NOT_DOWNLOADED = {
    "zenodo.org",  # the files are members of an archive; anybody publishes there
    "www.opengis.net",  # a namespace
}


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif dataclasses.is_dataclass(value):
        for field in dataclasses.fields(value):
            yield from _texts(getattr(value, field.name))
    elif isinstance(value, dict):
        for one in value.values():
            yield from _texts(one)
    elif isinstance(value, tuple | list | frozenset | set):
        for one in value:
            yield from _texts(one)


def test_every_host_of_the_registry_is_an_address_or_is_left_out_on_purpose():
    """A source added to the registry must be decided on here."""
    keys = {
        source.key
        for group in SOURCE_GROUPS
        for source in list_sources(group=group).sources
    }
    missing = {
        (key, url)
        for key in keys
        for text in _texts(get_source(key).channels)
        for url in re.findall(r"https?://[^\s\"{}]+", text)
        if not is_source_address(url + "/") and url.split("/")[2] not in NOT_DOWNLOADED
    }

    assert missing == set()


@pytest.mark.parametrize(
    "url",
    [
        "http://opendata.geoportal.gov.pl/a.asc",
        "https://opendata.geoportal.gov.pl",
        "https://opendata.geoportal.gov.pl.example.org/a.asc",
        "https://opendata.geoportal.gov.pl@example.org/a.asc",
        "https://opendata.geoportal.gov.pl:8443/a.asc",
        "https://me:key@opendata.geoportal.gov.pl/a.asc",
        "https://example.org/https://opendata.geoportal.gov.pl/a.asc",
        "https://zenodo.org/records/1/files/a.zip",
        "https://s3.pilw.io/another-bucket/a.zip",
        "https://s3.pilw.io/rp-kemit-kataster/../another-bucket/a.zip",
        "https://s3.pilw.io/rp-kemit-kataster/%2e%2E/another-bucket/a.zip",
        "https://s3.pilw.io/rp-kemit-kataster/..%2fanother-bucket/a.zip",
        "https://s3.pilw.io/rp-kemit-kataster/\\..\\another-bucket/a.zip",
    ],
)
def test_an_address_that_only_looks_like_a_source_is_none(url):
    assert not is_source_address(url)


def test_an_address_names_a_host_and_ends_its_path():
    assert all(re.fullmatch(r"https://[a-z0-9.-]+/(\S+/)?", a) for a in FILE_ADDRESSES)
