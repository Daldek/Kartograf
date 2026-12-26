"""Generate ``docs/FORMULAS.md`` and ``formulas/`` from the specs (Nogat CMP-2.6).

The specs are ``TIER_A`` of ``scripts/soil_formulas.py``, each with its card
``formulas/<name>.toml``, and ``TIER_B`` and ``DELEGATED`` of
``scripts/formula_specs.py``; ``tests/unit/test_cmp.py`` compares the files with this
output.

Usage::

    uv run python -m scripts.generate_formulas            # write the files
    uv run python -m scripts.generate_formulas --check    # fail when one is stale
"""

import argparse
import sys
from pathlib import Path

from scripts.formula_specs import DELEGATED, TIER_B
from scripts.nogat_formulas import card, formulas_markdown, to_toml
from scripts.soil_formulas import TIER_A

ROOT = Path(__file__).resolve().parent.parent
DOCUMENT = ROOT / "docs" / "FORMULAS.md"
CARDS = ROOT / "formulas"


def document() -> str:
    """Return the text of ``docs/FORMULAS.md``."""
    return formulas_markdown(
        TIER_A, TIER_B, delegated=DELEGATED, title="Formulas of Kartograf"
    )


def cards() -> dict[str, str]:
    """Return the text of each card by its file name."""
    return {f"{spec.name}.toml": to_toml(card(spec)) for spec in TIER_A}


def stale() -> list[str]:
    """Return the files that differ from the specs, a card of no spec among them."""
    wanted = {DOCUMENT: document(), **{CARDS / n: t for n, t in cards().items()}}
    found = {DOCUMENT, *CARDS.glob("*.toml")} | wanted.keys()
    return sorted(
        path.relative_to(ROOT).as_posix()
        for path in found
        if not path.is_file() or path.read_text(encoding="utf-8") != wanted.get(path)
    )


def main(argv: list[str] | None = None) -> int:
    """Write the files, or with ``--check`` fail when one is stale."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="do not write")
    args = parser.parse_args(argv)
    if args.check:
        behind = stale()
        if behind:
            print(f"{', '.join(behind)}: run python -m scripts.generate_formulas")
        return 1 if behind else 0
    DOCUMENT.write_text(document(), encoding="utf-8", newline="\n")
    CARDS.mkdir(exist_ok=True)
    for name, text in cards().items():
        (CARDS / name).write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
