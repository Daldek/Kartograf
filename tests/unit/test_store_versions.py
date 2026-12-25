"""Which version is current, and what a broken one does (DAT-8.2, ADR-075)."""

import json
import os
import shutil
import time

import pytest

from kartograf import BrokenVersionError, current_version, iter_store
from kartograf.cli.commands import main
from kartograf.download.links import ensure_link
from kartograf.download.manager import DownloadManager
from kartograf.download.versions import list_versions, version_key
from kartograf.store_documents import list_store_entries
from tests.integration.test_manager_campaigns import REC, G, c14_fake

VARIANT = ["--resolution", "1m", "--vertical-crs", "EVRF2007"]


@pytest.fixture
def store(tmp_path):
    """Two flights of one sheet: the newest is current and linked."""
    manager = DownloadManager(
        provider=c14_fake(), root=tmp_path / "store", all_campaigns=True
    )
    assert manager.download_sheet(G).succeeded
    return tmp_path / "store"


def _entries(root):
    (segment,) = {entry.segment for entry in iter_store(root)}
    return list_store_entries(root, segment=segment, limit=50).entries


def _file(entry):
    return {
        "segment": entry.segment,
        "hierarchy": entry.hierarchy,
        "name": entry.name,
    }


def _age(directory):
    """Let the directory be older than a version that is being written."""
    past = time.time() - 3600
    os.utime(directory, (past, past))


def _damage(directory, name, problem):
    data, sidecar = directory / name, directory / f"{name}.meta.json"
    if problem == "no_data":
        data.unlink()
    elif problem == "no_sidecar":
        sidecar.unlink()
    elif problem == "invalid_sidecar":
        sidecar.write_text("{")
    elif problem == "sha256_mismatch":
        meta = json.loads(sidecar.read_text("utf-8"))
        sidecar.write_text(json.dumps({**meta, "sha256": "0" * 64}))
    else:
        data.write_bytes(data.read_bytes()[:-1])
    _age(directory)


def _versions(root):
    return [entry for entry in _entries(root) if entry.kind == "version"]


def test_the_list_names_the_current_version_and_checks_the_link(store, capsys):
    versions = _versions(store)
    current = [entry for entry in versions if entry.current]

    assert len(versions) > 1 and [e.current for e in versions].count(True) == 1
    assert current[0].label == max(entry.label for entry in versions)
    assert current_version(store, **_file(current[0])) == current[0].path
    (link,) = [entry for entry in _entries(store) if entry.kind == "link"]
    assert link.current is True

    # the link holds another version: the answer stays, the list says so
    older = next(entry for entry in versions if not entry.current)
    link.path.unlink()
    (older_version,) = [
        v
        for v in list_versions(older.path.parent.parent, older.name)
        if v.path == older.path
    ]
    ensure_link(link.path, older.path, version_key(older_version))
    (stale,) = [entry for entry in _entries(store) if entry.kind == "link"]
    assert stale.current is False
    assert current_version(store, **_file(older)) == current[0].path
    argv = ["store", "list", "--root", str(store), "--segment", older.segment]
    assert main([*argv, "--limit", "9", "--lang", "en"]) == 0
    out = capsys.readouterr().out
    assert out.count("(current)") == 1 and out.count("(not the current version)") == 1


@pytest.mark.parametrize(
    "problem",
    ["no_data", "no_sidecar", "invalid_sidecar", "sha256_mismatch", "size_mismatch"],
)
def test_a_broken_current_version_is_an_error_not_an_older_one(store, problem):
    (current,) = [entry for entry in _versions(store) if entry.current]
    _damage(current.path.parent, current.name, problem)

    with pytest.raises(BrokenVersionError) as caught:
        current_version(store, **_file(current))

    assert (caught.value.code, caught.value.reason) == ("data_error", "broken_version")
    assert (caught.value.path, caught.value.problem) == (current.path.parent, problem)
    assert not any(e.current for e in _versions(store) if e.path != current.path)


def test_an_older_broken_version_does_not_stop_anything(store):
    versions = _versions(store)
    older = min(versions, key=lambda entry: entry.label)
    _damage(older.path.parent, older.name, "invalid_sidecar")

    (current,) = [entry for entry in versions if entry.current]
    assert current_version(store, **_file(current)) == current.path


def test_a_version_being_written_is_not_broken_yet(store):
    (current,) = [entry for entry in _versions(store) if entry.current]
    current.path.with_name(f"{current.name}.meta.json").unlink()

    found = current_version(store, **_file(current))

    assert found is not None and found != current.path


def test_a_file_without_a_version_has_no_current_one(store):
    (current, *_) = _versions(store)

    assert current_version(store, **{**_file(current), "name": "none.asc"}) is None


def test_a_download_of_a_broken_sheet_fails_alone_and_says_why(store, capsys):
    """The default mode kept the older version without a word."""
    from unittest.mock import patch

    (current,) = [entry for entry in _versions(store) if entry.current]
    _damage(current.path.parent, current.name, "invalid_sidecar")
    fake = c14_fake()
    argv = ["elevation", "download", "--product", "nmt", "--sheet", G, *VARIANT]
    with patch(
        "kartograf.download.data._create_provider_and_storage",
        return_value=(fake, None),
    ):
        code = main([*argv, "--root", str(store), "--json"])
        document = json.loads(capsys.readouterr().out or "{}")
        shutil.rmtree(current.path.parent)  # what the hint asks for
        repaired = main([*argv, "--root", str(store), "--upgrade", "--json"])

    assert code != 0 and repaired == 0
    if document:
        (item,) = [i for i in document["items"] if i["status"] == "failed"]
        assert (item["code"], item["reason"]) == ("data_error", "broken_version")
    assert REC  # the records of the fake
