"""The hydrologic group of a texture class is Hydrolog's table (ADR-069)."""

import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from kartograf.hydrology.hsg import (
    HSG_VALUES,
    TEXTURE_CLASSES,
    TEXTURE_HSG_VERSION,
    TEXTURE_TO_HSG,
    texture_to_hsg_array,
)

FROZEN = Path(__file__).parents[1] / "fixtures" / "hydrolog"


def test_the_table_and_its_version_are_those_of_hydrolog() -> None:
    record = json.loads((FROZEN / "texture_hsg.json").read_text(encoding="utf-8"))
    body = (FROZEN / "texture_hsg.csv").read_bytes()
    assert hashlib.sha256(body).hexdigest() == record["sha256"]
    hydrolog = {
        name: row["hsg"]
        for row in csv.DictReader(body.decode("utf-8").splitlines())
        for name in row["texture_classes"].split()
    }

    assert (hydrolog, record["formula_version"]) == (
        TEXTURE_TO_HSG,
        TEXTURE_HSG_VERSION,
    ), f"the table of Hydrolog {record['source']['commit'][:8]} differs"


def test_the_array_of_codes_follows_the_table() -> None:
    names = list(TEXTURE_CLASSES)

    codes = texture_to_hsg_array(np.array([0, *TEXTURE_CLASSES.values()]))

    assert set(names) == set(TEXTURE_TO_HSG)
    assert codes.tolist() == [0, *(HSG_VALUES[TEXTURE_TO_HSG[n]] for n in names)]
