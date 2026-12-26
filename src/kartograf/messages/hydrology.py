"""Messages of the hydrologic soil groups (HSG)."""

from kartograf.messages import Text

MESSAGES = {
    # ``hydrology.hsg``.
    "class_a": Text(
        "High infiltration - sandy soils, low runoff potential",
        "Duża infiltracja - gleby piaszczyste, mały potencjał spływu",
    ),
    "class_b": Text(
        "Moderate infiltration - sandy loams, moderate runoff",
        "Umiarkowana infiltracja - gliny piaszczyste, umiarkowany spływ",
    ),
    "class_c": Text(
        "Low infiltration - loams, silts and clay loams, high runoff",
        "Mała infiltracja - gliny, pyły i gliny ilaste, duży spływ",
    ),
    "class_d": Text(
        "Very low infiltration - clay soils, very high runoff",
        "Bardzo mała infiltracja - gleby ilaste, bardzo duży spływ",
    ),
    "hsg_output_files": Text(
        "inputs in <DIR>/soil/..., HSG in <DIR>/hsg/...",
        "wejścia w <KATALOG>/soil/..., HSG w <KATALOG>/hsg/...",
    ),
    "root_is_store_dir": Text(
        "--root is a store directory (since 0.8.0); for a file outside the store "
        "use hsg_from_rasters",
        "--root to katalog magazynu (od 0.8.0); plik poza magazynem: hsg_from_rasters",
    ),
    "exactly_one_selection": Text(
        "Give exactly one selection: --sheet, --bbox or --geometry",
        "Podaj dokładnie jeden wybór: --sheet, --bbox albo --geometry",
    ),
    "depth_with_depth_rule": Text(
        "Give exactly one of --depth and --depth-rule: the rule reads the layers "
        "of 0-100cm itself",
        "Podaj dokładnie jedno z --depth i --depth-rule: reguła sama czyta warstwy "
        "0-100cm",
    ),
    "depth_rule_not_allowed": Text(
        "Unknown --depth-rule '{value}'; allowed: {rules:join}",
        "Nieznana --depth-rule '{value}'; dozwolone: {rules:join}",
    ),
    "hsg_calculation": Text("HSG calculation", "obliczenie HSG"),
    "plan_requires_upgrade": Text(
        "The update plan requires --upgrade",
        "Plan aktualizacji wymaga --upgrade",
    ),
    "hsg_all_nodata": Text(
        "{relative_to}: HSG has no data at all - clay, sand and silt are zeros "
        "(SoilGrids has no data: sea, water, built-up areas, rock, ice); check --bbox",
        "{relative_to}: HSG w całości bez danych - clay, sand i silt są zerami "
        "(SoilGrids nie ma danych: morze, woda, zabudowa, skały, lód); sprawdź --bbox",
    ),
    "hsg_older_computation": Text(
        "{path}: the stored HSG is of {stored}, this Kartograf computes with "
        "{current}: it is computed again, as a new version",
        "{path}: zapisany HSG ma {stored}, ten Kartograf liczy z {current}: raster "
        "jest liczony ponownie, jako nowa wersja",
    ),
    "hsg_older_computation_kept": Text(
        "{path}: the HSG kept is of {stored}, this Kartograf computes with "
        "{current}: the plan leaves the HSG out; make a new plan or run without one",
        "{path}: pozostawiony HSG ma {stored}, ten Kartograf liczy z {current}: plan "
        "pomija HSG; zrób nowy plan albo uruchom bez planu",
    ),
    "computation_not_recorded": Text(
        "a computation version that is not recorded",
        "nieodnotowaną wersję obliczenia",
    ),
    "computation_named": Text(
        "computation version {version} with the texture table {table}",
        "wersję obliczenia {version} z tabelą uziarnienia {table}",
    ),
    "unknown_texture_class": Text(
        "Unknown USDA texture class '{value}'; allowed: {classes:join}",
        "Nieznana klasa uziarnienia USDA '{value}'; dozwolone: {classes:join}",
    ),
    "amount_no_number": Text(
        "{name} must be a number, not {type}",
        "{name} musi być liczbą, a jest typu {type}",
    ),
    "amount_outside_range": Text(
        "{name} must be a finite number, zero or more (got {value})",
        "{name} musi być skończoną liczbą nie mniejszą od zera (podano {value})",
    ),
    "amounts_all_zero": Text(
        "clay, sand and silt are all zero: that is no soil",
        "clay, sand i silt są równe zeru: to nie jest gleba",
    ),
    "cell_negative": Text(
        "{name} has the negative amount {value} in a cell with data: a fill value "
        "must be the nodata value of its raster",
        "{name} ma ujemną zawartość {value} w komórce z danymi: wartość wypełnienia "
        "musi być wartością nodata rastra",
    ),
    "stat_nodata_description": Text(
        "No data: cells without input values (class 0)",
        "Brak danych: komórki bez wartości wejść (klasa 0)",
    ),
    "no_true_area": Text(
        "The areas of the HSG raster {path} cannot be given: {why}",
        "Nie można podać powierzchni rastra HSG {path}: {why}",
    ),
    "area_no_crs": Text("it has no CRS", "raster nie ma układu współrzędnych"),
    "area_not_placed": Text(
        "its CRS ({crs}) does not say where on the Earth it lies",
        "jego układ ({crs}) nie mówi, gdzie na Ziemi leży raster",
    ),
    "area_not_earth": Text(
        "its CRS ({crs}) is not of the Earth",
        "jego układ ({crs}) nie jest układem Ziemi",
    ),
    "area_rotated": Text(
        "it is rotated in a geographic CRS ({crs})",
        "raster jest obrócony w układzie geograficznym ({crs})",
    ),
    "area_outside_domain": Text(
        "a part of it lies outside the domain of its projection ({crs})",
        "jego część leży poza dziedziną odwzorowania ({crs})",
    ),
    "grid_crs_not_metres": Text(
        "crs must be a projected coordinate system in metres, as pixel_m is "
        "(got {crs})",
        "crs musi być układem płaskim w metrach, jak pixel_m (podano {crs})",
    ),
    "input_no_crs": Text(
        "The raster has no coordinate system: {path}",
        "Raster nie ma układu współrzędnych: {path}",
    ),
    "pixel_m_not_positive": Text(
        "pixel_m must be positive (got {pixel_m})",
        "pixel_m musi być dodatni (podano {pixel_m})",
    ),
}
