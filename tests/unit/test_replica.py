"""``kartograf-replica.json`` makes a root a read-only copy of a store (DAT-8.1)."""

import json

import pytest

from kartograf import (
    REPLICA_MARKER,
    ConflictError,
    describe_store,
    init_store,
    list_segments,
)
from kartograf.cli.commands import main
from kartograf.testing import build_fixture_store

SHEET = "N-34-130-D-d-2-4"
VARIANT = ["--resolution", "1m", "--vertical-crs", "EVRF2007"]
DOWNLOADS = {
    "elevation": ["--product", "nmt", "--sheet", SHEET, *VARIANT],
    "landcover": ["--product", "bdot10k", "--teryt", "1465"],
    "soil": ["--sheet", SHEET, "--property", "clay", "--depth", "0-5cm"]
    + ["--stat", "mean"],
    "hydro": ["--product", "camels", "--country", "pl", "--whole-country"],
    "sea": ["--product", "coastline", "--region", "europe", "--vertical-crs", "MSL"],
    "cadastre": ["--product", "map", "--teryt", "1261"],
}


@pytest.fixture
def replica(tmp_path, monkeypatch):
    """A store with its copy's marker, whatever that holds; no request may leave."""
    build_fixture_store(tmp_path)
    (tmp_path / REPLICA_MARKER).write_text("")

    def refuse(self, request, **kwargs):
        raise AssertionError(f"a request left: {request.url}")

    monkeypatch.setattr("requests.adapters.HTTPAdapter.send", refuse)
    return tmp_path


def _files(root):
    return {p: p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("group", DOWNLOADS)
def test_a_download_refuses_a_copy_before_any_request(group, replica, capsys):
    before = _files(replica)

    argv = [group, "download", *DOWNLOADS[group], "--root", str(replica), "--json"]
    assert main(argv) == 4
    error = json.loads(capsys.readouterr().err.splitlines()[-1])

    assert (error["code"], error["details"]["reason"]) == ("conflict", "replica")
    assert _files(replica) == before


@pytest.mark.parametrize("group", DOWNLOADS)
def test_its_plan_lists_the_conflict(group, replica, capsys):
    argv = [group, "download", *DOWNLOADS[group], "--root", str(replica)]

    assert main([*argv, "--check", "--json"]) == 0
    (item,) = json.loads(capsys.readouterr().out)["result"]["items"]

    assert (item["action"], item["reason"]) == ("conflict", "replica")


def test_hsg_and_init_refuse_it_too(replica, capsys):
    hsg = ["soil", "hsg", "--sheet", SHEET, "--depth", "0-5cm"]

    assert main([*hsg, "--root", str(replica), "--json"]) == 4
    assert json.loads(capsys.readouterr().err)["details"]["reason"] == "replica"
    with pytest.raises(ConflictError) as caught:
        init_store(replica)
    assert caught.value.reason == "replica"


def test_a_copy_without_the_marker_of_a_store_is_a_copy(tmp_path):
    (tmp_path / REPLICA_MARKER).write_text("{}")

    with pytest.raises(ConflictError) as caught:
        init_store(tmp_path)

    assert caught.value.reason == "replica"


def test_the_reads_do_not_mind(replica, capsys):
    segment = list_segments(replica)[0]

    assert describe_store(replica).replica is True
    listing = ["store", "list", "--root", str(replica), "--segment", segment]
    assert main([*listing, "--limit", "5", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["entries"]
    (replica / REPLICA_MARKER).unlink()
    assert describe_store(replica).replica is False


def test_a_marker_that_is_a_link_to_nothing_protects_the_copy(tmp_path):
    (tmp_path / REPLICA_MARKER).symlink_to(tmp_path / "gone")

    with pytest.raises(ConflictError) as caught:
        init_store(tmp_path)

    assert caught.value.reason == "replica"
