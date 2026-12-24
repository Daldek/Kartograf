"""The committed interface snapshot is fresh (Nogat AGI-4.5).

``interface/`` is generated from Kartograf itself by ``scripts/generate_interface.py``
(the ``mcp`` and ``server`` extras, which the gate installs); this test fails while it
differs, naming the files: write it again with ``uv run scripts/generate_interface.py``.
"""

import importlib.util
import json
from pathlib import Path, PureWindowsPath
from types import ModuleType

import pytest

from kartograf import config

ROOT = Path(__file__).resolve().parents[2]


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "generate_interface", ROOT / "scripts" / "generate_interface.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_directories_of_windows_become_placeholders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Paths of a document have ``/``; data and state share one directory there."""
    home = PureWindowsPath(r"C:\Users\x\AppData\Local\nogat\nogat")
    values = {
        "data_dir": home,
        "cache_dir": home / "Cache",
        "state_dir": home,
        "root": home / "kartograf",
    }
    for key in ("data_dir", "cache_dir", "state_dir"):
        monkeypatch.setattr(config, f"default_{key}", lambda key=key: values[key])
    shown = {
        key: {"value": path.as_posix(), "source": "default"}
        for key, path in values.items()
    }
    generator = _generator()
    monkeypatch.setattr(generator, "_run", lambda argv: json.dumps({"keys": shown}))

    keys = generator._config(generator._reference())["keys"]

    assert {key: entry["default"] for key, entry in keys.items()} == {
        "data_dir": "<data_dir>",
        "cache_dir": "<cache_dir>",
        "state_dir": "<state_dir>",
        "root": "<data_dir>/kartograf",
    }


def test_interface_snapshot_is_fresh() -> None:
    stale = _generator().stale(ROOT / "interface")

    assert stale == [], (
        f"interface/ is stale: {', '.join(stale)}; "
        "run `uv run scripts/generate_interface.py`"
    )
