"""Messages of the old names in their time after a renaming (``kartograf.renames``)."""

from kartograf.messages import Text

MESSAGES = {
    "old_name": Text(
        "deprecated: {old} is now {new}; the old name works until {release}, which "
        "removes it",
        "deprecated: {old} to teraz {new}; stara nazwa działa do wydania {release}, "
        "które ją usuwa",
    ),
    "bbox_without_crs": Text(
        "deprecated: --bbox without --crs is read in {crs}; from {release} --bbox "
        "needs --crs",
        "deprecated: --bbox bez --crs jest w {crs}; od wydania {release} --bbox "
        "wymaga --crs",
    ),
    "check_plan": Text(
        "deprecated: --check --plan writes a file; from {release} --check writes "
        "nothing: keep the plan with --check --json > FILE",
        "deprecated: --check --plan zapisuje plik; od wydania {release} --check nic "
        "nie zapisuje: zachowaj plan przez --check --json > PLIK",
    ),
    "sheet_without_flag": Text(
        "deprecated: the sheet code of sheet parse is now --sheet; the code without "
        "the flag works until {release}",
        "deprecated: godło w sheet parse podaje teraz --sheet; godło bez flagi działa "
        "do wydania {release}",
    ),
    "both_names": Text(
        "{old} is the old name of {new}: give {new} only",
        "{old} to stara nazwa {new}: podaj tylko {new}",
    ),
    "help_header": Text(
        "Old names, deprecated, until {release}:",
        "Stare nazwy (deprecated), do wydania {release}:",
    ),
    "help_line": Text("  {old}: use {new}", "  {old}: użyj {new}"),
}
