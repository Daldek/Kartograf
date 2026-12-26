"""Messages of the availability report (``kartograf.download.availability``)."""

from kartograf.messages import Text

MESSAGES = {
    # ``download.availability``.
    "country_auto": Text(
        "auto (PL and CZ parts by the rectangular country envelopes in one report)",
        "auto (części PL i CZ wg prostokątnych obwiedni krajów w jednym raporcie)",
    ),
    "cz_no_years": Text(
        "CZ (CUZK) does not publish survey years - --year/--years apply "
        "only to PL (the CZ report gives the file publication date)",
        "CZ (CUZK) nie publikuje lat nalotu - --year/--years dotyczą "
        "tylko PL (raport CZ podaje datę publikacji plików)",
    ),
    "no_land": Text(
        "the area has no PL land (territorial sea or area outside the state boundary) "
        "- there is no land to cover, so every combination is complete (complete: "
        "yes) with no promise of data to download",
        "obszar nie ma lądu PL (morze terytorialne albo obszar poza granicą państwa) "
        "- nie ma lądu do pokrycia, więc każda kombinacja jest kompletna (komplet: "
        "tak) bez obietnicy danych do pobrania",
    ),
    "reason_sheet": Text(
        "sheet codes outside the PL-1992/PL-2000 sheet systems",
        "godła spoza układów arkuszy PL-1992/PL-2000",
    ),
    "reason_url": Text("no https URL of the file", "bez adresu https pliku"),
    "reason_crs": Text("no CRS", "bez układu współrzędnych"),
    "reason_file": Text(
        "record format inconsistent with the file",
        "format rekordu niezgodny z plikiem",
    ),
    "reason_format": Text(
        "format not in the variant registry",
        "format spoza rejestru wariantów",
    ),
    "reason_registry": Text(
        "variant not in the registry (resolution or vertical CRS)",
        "wariant spoza rejestru (rozdzielczość albo układ wysokości)",
    ),
    "auto_part_failed": Text(
        "--country auto: could not check the {code} part ({failure}) - the report "
        "covers only {countries}",
        "--country auto: nie udało się sprawdzić części {code} ({failure}) - raport "
        "obejmuje tylko {countries}",
    ),
    "product_required": Text(
        "--product required: {choices}",
        "--product wymagane: {choices}",
    ),
    "product_unknown": Text(
        "--product {product!r}: unknown value - available: {choices}",
        "--product {product!r}: nieznana wartość - dostępne: {choices}",
    ),
    "too_many_packages": Text(
        "{count} packages to ask about ({units} units, {releases} releases and "
        "formats), at most {limit} in one report: take a smaller area, one unit "
        "(--teryt) or fewer years (--year/--years)",
        "{count} paczek do sprawdzenia ({units} jednostek, {releases} wydań i "
        "formatów), najwyżej {limit} w jednym raporcie: podaj mniejszy obszar, jedną "
        "jednostkę (--teryt) albo mniej lat (--year/--years)",
    ),
    "no_release_in_years": Text(
        "--product {product} has no release of these years; it has: {available}",
        "--product {product} nie ma wydania z tych lat; ma: {available}",
    ),
    "one_unit_area": Text(
        "give exactly one area: --teryt, --sheet, --bbox or --geometry",
        "podaj dokładnie jeden obszar: --teryt, --sheet, --bbox albo --geometry",
    ),
    "teryt_digits": Text(
        "--teryt {teryt!r}: the packages of this product need a code of {digits} "
        "digits",
        "--teryt {teryt!r}: paczki tego produktu wymagają kodu o {digits} cyfrach",
    ),
    "no_county": Text(
        "the area intersects no county of PRG",
        "obszar nie przecina żadnego powiatu PRG",
    ),
    "unit_no_outline": Text(
        "PRG gave no usable boundary of unit {teryt}",
        "PRG nie podał poprawnej granicy jednostki {teryt}",
    ),
    "unit_unknown": Text(
        "--teryt {teryt}: PRG has no such unit",
        "--teryt {teryt}: PRG nie ma takiej jednostki",
    ),
    "orto_pl_only": Text(
        "imagery availability reports the orthophotomap of PL only (got {country}): "
        "CUZK publishes its newest sheets, without years",
        "imagery availability podaje tylko ortofotomapę PL (podano {country}): CUZK "
        "publikuje najnowsze arkusze, bez lat",
    ),
    "country_required_area": Text(
        "--country required with --bbox/--geometry: {country_choices}",
        "--country wymagane z --bbox/--geometry: {country_choices}",
    ),
    "country_unsupported": Text(
        "--country {country!r}: the availability report covers: {country_choices}",
        "--country {country!r}: raport dostępności obejmuje: {country_choices}",
    ),
    "sheet_country_mismatch": Text(
        "Sheet code '{sheet}' belongs to system {name} (country {country}), but "
        "--country {country_2} was given",
        "Godło '{sheet}' należy do systemu {name} (kraj {country}), a podano "
        "--country {country_2}",
    ),
    "availability_report": Text("availability report", "raport dostępności"),
    "area_no_country": Text(
        "the area does not intersect the extent of any known country (PL, CZ)",
        "obszar nie przecina zasięgu żadnego znanego kraju (PL, CZ)",
    ),
    "auto_narrowed_to_pl": Text(
        "--country auto -> pl ({years} applies only to PL)",
        "--country auto -> pl ({years} dotyczy tylko PL)",
    ),
    "layer_no_features": Text(
        "{name}: layer has no features",
        "{name}: warstwa bez obiektów",
    ),
    "index_no_vintage": Text(
        "{flags}: GUGiK sheet index {name} has no vintage {year_range_label} - "
        "available vintages: {available}",
        "{flags}: skorowidz GUGiK {name} nie ma rocznika {year_range_label} - "
        "dostępne roczniki: {available}",
    ),
    "name_file_suffix": Text("{name}, .{suffix} file", "{name}, plik .{suffix}"),
    "unsupported_slot_summary": Text(
        "{shown} {vertical_crs} ({years}; sheets: {slot_sheets_count}) - {reason_text}",
        "{shown} {vertical_crs} ({years}; arkusze: {slot_sheets_count}) - "
        "{reason_text}",
    ),
    "unsupported_records_notice": Text(
        "The GUGiK sheet index also has records for the area that Kartograf does not "
        "download: {parts:join(; )}",
        "Skorowidz GUGiK ma dla obszaru też rekordy, których Kartograf nie pobiera: "
        "{parts:join(; )}",
    ),
    "cz_have_singular": Text("does not have", "nie ma"),
    "cz_are_singular": Text("is", "jest"),
    "cz_have_plural": Text("do not have", "nie mają"),
    "cz_are_plural": Text("are", "są"),
    "cz_models_list": Text("{models:join( and )}", "{models:join( i )}"),
    "cz_service_only": Text(
        "{names} {have} CUZK sheet files (the report does not cover them) - {are} "
        "available for the whole of CZ as a cutout (--cutout), as a TM33 tile from "
        "the ImageServer service (--sheet, e.g. 302_5550) and as LAZ (--product laz "
        "--model {models})",
        "{names} {have} plików arkuszy CUZK (raport ich nie obejmuje) - {are} dla "
        "całego CZ jako wycinek (--cutout), kafel TM33 z usługi ImageServer (--sheet, "
        "np. 302_5550) i LAZ (--product laz --model {models})",
    ),
}
