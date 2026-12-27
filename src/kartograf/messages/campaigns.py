"""Messages of the PL sheet campaigns (``download.campaigns``, ``manager``)."""

from kartograf.messages import Text

MESSAGES = {
    "sheet_without_heights": Text(
        "{sheet}: the file of GUGiK has no height at all (every cell is nodata), "
        "as at the state border; it does not count as a full sheet",
        "{sheet}: plik GUGiK nie ma ani jednej wysokości (każda komórka to nodata), "
        "jak na granicy państwa; nie liczy się jako pełny arkusz",
    ),
    "sheet_from_xyz": Text(
        "{sheet}: GUGiK has this grid only as a list of points (ASCII XYZ GRID, flight "
        "of {date}); written as an ASC grid of the same cells and heights",
        "{sheet}: GUGiK ma tę siatkę tylko jako listę punktów (ASCII XYZ GRID, nalot z "
        "{date}); zapisano ją jako siatkę ASC o tych samych komórkach i wysokościach",
    ),
    # ``transport.xyz_grid``.
    "xyz_unreadable": Text(
        "{name}: not a readable list of points: {error}",
        "{name}: to nie jest czytelna lista punktów: {error}",
    ),
    "xyz_not_three_columns": Text(
        "the lines are not X Y Z", "wiersze nie mają postaci X Y Z"
    ),
    "xyz_not_finite": Text(
        "a coordinate or a height is not a finite number",
        "współrzędna lub wysokość nie jest liczbą skończoną",
    ),
    "xyz_not_one_file": Text(
        "{name}: the archive of a list of points holds {count} files, not one",
        "{name}: archiwum listy punktów ma {count} plików, a nie jeden",
    ),
    "xyz_not_a_grid": Text(
        "{name}: the points do not lie on one square grid, so they are no grid of "
        "heights; nothing was written",
        "{name}: punkty nie leżą na jednej siatce kwadratowej, więc nie są siatką "
        "wysokości; nic nie zapisano",
    ),
    "xyz_two_heights": Text(
        "{name}: two points give one cell different heights; nothing was written",
        "{name}: dwa punkty podają różne wysokości tej samej komórki; nic nie zapisano",
    ),
    # ``download.campaigns``.
    "format_zip": Text("ZIP archive", "archiwum ZIP"),
    "year_not_integer": Text(
        "{name} must be an integer 1900..2100, got {year!r}",
        "{name} musi być liczbą całkowitą 1900..2100, otrzymano {year!r}",
    ),
    "min_year_exceeds_max": Text(
        "{min_name} ({min_year}) must not be greater than {max_name} ({max_year})",
        "{min_name} ({min_year}) nie może być większy niż {max_name} ({max_year})",
    ),
    "year_label_single": Text("from year {min_year}", "z roku {min_year}"),
    "year_label_range": Text(
        "from years {min_year}-{max_year}", "z lat {min_year}-{max_year}"
    ),
    "year_label_from": Text("from {min_year} onwards", "od roku {min_year}"),
    "year_label_until": Text("up to {max_year}", "do roku {max_year}"),
    "years_hint": Text(
        "--years {years} ({year_range})", "--years {years} ({year_range})"
    ),
    "years_invalid": Text(
        "--years takes a year (2022), a range (2018-2022) or a range open at one end "
        "(2018-, -2022), within 1900..2100, or a list of them that leaves no year out; "
        "got {years!r}",
        "--years przyjmuje rok (2022), zakres (2018-2022) albo zakres otwarty z jednej "
        "strony (2018-, -2022), w granicach 1900..2100, albo ich listę bez luk; "
        "otrzymano {years!r}",
    ),
    "default_subject": Text("data", "danych"),
    "year_range_no_data": Text(
        "no {subject} {year_range_label} for {sheets_count} of {total} {unit} - "
        "nothing downloaded:",
        "brak {subject} {year_range_label} dla {sheets_count} z {total} {unit} - nic "
        "nie pobrano:",
    ),
    "year_partial_sheets": Text(
        "{year} (incomplete sheets only)",
        "{year} (tylko arkusze niepełne)",
    ),
    "sheet_available_vintages": Text(
        "  {sheet}{label_suffix}: available vintages {year_texts:join}",
        "  {sheet}{label_suffix}: dostępne roczniki {year_texts:join}",
    ),
    "sheets_more_count": Text(
        "  ... and {remaining} more",
        "  ... i {remaining} innych",
    ),
    "year_range_hint": Text(
        "Hint: {hints:join( or )}",
        "Podpowiedź: {hints:join( albo )}",
    ),
    "record_invalid_freshness": Text(
        "Sheet index record has an invalid freshness {date!r} (expected YYYY-MM-DD)",
        "Rekord skorowidza ma niepoprawną aktualność {date!r} (oczekiwano RRRR-MM-DD)",
    ),
    "record_vertical_crs_mismatch": Text(
        "{sheet}: sheet index record declares vertical CRS {declared}, but "
        "{vertical_crs} was requested (expected {expected}) - file was not "
        "downloaded: {url}",
        "{sheet}: rekord skorowidza deklaruje układ wysokości {declared}, a żądano "
        "{vertical_crs} (oczekiwano {expected}) - plik nie został pobrany: {url}",
    ),
    "campaign_format_unsupported": Text(
        "Campaign {dirname}: format {fmt!r} is unsupported (product: {default_ext})",
        "Kampania {dirname}: format {fmt!r} nieobsługiwany (produkt: {default_ext})",
    ),
    "no_format_verification": Text(
        "{name}: no format verification for {ext!r}",
        "{name}: brak weryfikacji formatu dla {ext!r}",
    ),
    "format_verify_read_failed": Text(
        "{name}: read for format verification: {error}",
        "{name}: odczyt do weryfikacji formatu: {error}",
    ),
    "file_format_mismatch": Text(
        "{name}: content is not {format_name} (header: {head_bytes!r})",
        "{name}: treść nie jest {format_name} (nagłówek: {head_bytes!r})",
    ),
    "coverage_measure_failed": Text(
        "{name}: failed to measure coverage: {error}",
        "{name}: nie udało się zmierzyć pokrycia: {error}",
    ),
    "asc_cell_count_mismatch": Text(
        "{name}: ASC has {count} cells, expected {expected}",
        "{name}: ASC ma {count} komórek, oczekiwano {expected}",
    ),
    "no_coverage_measurement": Text(
        "{name}: no coverage measurement for {ext!r}",
        "{name}: brak pomiaru pokrycia dla {ext!r}",
    ),
    "url_suffix_mismatch": Text(
        "Sheet index record URL does not end with sheet code {sheet} and suffix "
        "{suffix}: {url}",
        "URL rekordu skorowidza nie kończy się godłem {sheet} z przyrostkiem "
        "{suffix}: {url}",
    ),
    "url_missing_sheet_code": Text(
        "Sheet index record URL does not contain sheet code {sheet}: {url}",
        "URL rekordu skorowidza nie zawiera godła {sheet}: {url}",
    ),
    "asc_header_incomplete": Text(
        "{name}: incomplete ASC header (missing {error}) - cannot check extent of "
        "sheet {sheet}",
        "{name}: niepełny nagłówek ASC (brak {error}) - nie można sprawdzić zasięgu "
        "arkusza {sheet}",
    ),
    "sheet_extent_mismatch": Text(
        "{name}: file extent ({x0:.0f}, {y0:.0f}, {x1:.0f}, {y1:.0f}) does not match "
        "the frame of sheet {sheet} ({min_x:.0f}, {min_y:.0f}, {max_x:.0f}, "
        "{max_y:.0f}, {crs})",
        "{name}: zasięg pliku ({x0:.0f}, {y0:.0f}, {x1:.0f}, {y1:.0f}) nie pokrywa "
        "się z ramą godła {sheet} ({min_x:.0f}, {min_y:.0f}, {max_x:.0f}, "
        "{max_y:.0f}, {crs})",
    ),
    "cell_size_unreadable": Text(
        "{name}: cannot read the cell size of the grid ({error}) - cannot check it "
        "against the {declared_m:g} m of sheet {sheet}",
        "{name}: nie można odczytać rozmiaru oczka siatki ({error}) - nie można "
        "porównać go z {declared_m:g} m arkusza {sheet}",
    ),
    "resolution_mismatch": Text(
        "{name}: the grid has cells of {found_m:g} m, the index record of sheet "
        "{sheet} (flight {campaign}) declares {declared_m:g} m; nothing was written "
        "({url})",
        "{name}: siatka ma oczka {found_m:g} m, rekord skorowidza arkusza {sheet} "
        "(nalot {campaign}) deklaruje {declared_m:g} m; nic nie zapisano ({url})",
    ),
    "resolution_mismatch_hint": Text(
        "Choose another flight of the sheet with --year or --years; kartograf "
        "elevation availability lists its flights",
        "Wybierz inny nalot arkusza przez --year lub --years; kartograf "
        "elevation availability wypisuje jego naloty",
    ),
    "resolution_mismatch_hint_years": Text(
        "Choose another flight of the sheet with --year or --years: the index "
        "lists it also in {years:join}",
        "Wybierz inny nalot arkusza przez --year lub --years: skorowidz ma go "
        "także w latach {years:join}",
    ),
    # ``download.manager``.
    "year_excludes_bounds": Text(
        "--year excludes --years (--year Y is --years Y)",
        "--year wyklucza się z --years (--year Y to --years Y)",
    ),
    "error_item": Text("{name}: {error}", "{name}: {error}"),
    "sheet_problems": Text(
        "{sheet}: {problems:join(; )}", "{sheet}: {problems:join(; )}"
    ),
    "campaign_local": Text("{label} local", "{label} lokalna"),
    "campaign_to_download": Text("{dirname} to download", "{dirname} do pobrania"),
    "no_coverage_text": Text(
        "GUGiK has no data for any of the {total} {total:plural(sheet|sheets)} of the "
        "area",
        "GUGiK nie ma danych dla żadnego z {total} "
        "{total:plural(arkusza|arkuszy|arkuszy)} obszaru",
    ),
    "provider_no_campaigns": Text(
        "Provider {name} does not support campaigns "
        "(--all-campaigns/--years/--year/--full-sheet)",
        "Provider {name} nie obsługuje kampanii "
        "(--all-campaigns/--years/--year/--full-sheet)",
    ),
    "range_check_requirements": Text(
        "Range check requires PL campaigns and a year boundary",
        "Sprawdzenie przedziału wymaga kampanii PL i granicy roku",
    ),
    "year_check_failed": Text(
        "could not check the data year for {failed_count} of {sheets_count} "
        "{sheets_count:plural(sheet|sheets)} (sheet index error, not missing data): "
        "{names} - retry the download",
        "nie udało się sprawdzić roku danych dla {failed_count} z {sheets_count} "
        "{sheets_count:plural(arkusza|arkuszy|arkuszy)} (błąd skorowidza, nie brak "
        "danych): {names} - ponów pobranie",
    ),
    "link_error": Text("link {link}: {error}", "dowiązanie {link}: {error}"),
    "large_file_notice": Text(
        "{what} PL {sheet}: large file {url} - {size_text}",
        "{what} PL {sheet}: duży plik {url} - {size_text}",
    ),
    "campaigns_not_downloaded": Text(
        "{errors_count} of {chosen_count} campaigns not downloaded ({listing:join})",
        "nie pobrano {errors_count} z {chosen_count} kampanii ({listing:join})",
    ),
    "index_unavailable_unverified": Text(
        "{sheet}: GUGiK sheet index not available - used local version without "
        "checking for a newer one ({unverified_reason})",
        "{sheet}: skorowidz GUGiK niedostępny - użyto lokalnej wersji bez sprawdzenia "
        "nowszej ({unverified_reason})",
    ),
    "index_unavailable_many_sheets": Text(
        "GUGiK sheet index not available - used local versions without checking for a "
        "newer one for {sheets_count} {sheets_count:plural(sheet|sheets)} ({shown}) "
        "({unverified_reason})",
        "skorowidz GUGiK niedostępny - dla {sheets_count} "
        "{sheets_count:plural(arkusza|arkuszy|arkuszy)} użyto lokalnych wersji bez "
        "sprawdzenia nowszej ({shown}) ({unverified_reason})",
    ),
    "newer_campaign_available": Text(
        "newer campaign available for {sheets_count} "
        "{sheets_count:plural(sheet|sheets)} ({shown}) - used local versions; "
        "download with: --upgrade",
        "dostępna nowsza kampania dla {sheets_count} "
        "{sheets_count:plural(arkusza|arkuszy|arkuszy)} ({shown}) - użyto lokalnych "
        "wersji; pobierz: --upgrade",
    ),
    "campaign_sidecar_failed": Text(
        "Failed to write the mandatory sidecar of campaign {dirname}: {error}",
        "Nie udało się zapisać obowiązkowego sidecara kampanii {dirname}: {error}",
    ),
}
