"""Messages of the command catalog: the declarations of ``sea`` (ADR-067)."""

from kartograf.messages import Text

MESSAGES = {
    "group_summary": Text(
        "The European seas: EMODnet's bathymetry (DTM) and coastline",
        "Morza Europy: batymetria (DTM) i linia brzegowa EMODnet",
    ),
    "group_description": Text(
        "EMODnet Bathymetry's Digital Terrain Model of the European seas (1/16 arc "
        "minute, LAT, or MSL as published tiles) and its satellite-derived coastline "
        "of Europe (LAT, MSL, HAT) in the versioned store, each file with its release, "
        "DOI and vertical reference.",
        "Cyfrowy model terenu dna mórz Europy EMODnet Bathymetry (1/16 minuty "
        "kątowej, LAT albo MSL jako opublikowane kafle) i jego linia brzegowa Europy z "
        "obrazów satelitarnych (LAT, MSL, HAT) w magazynie wersji; każdy plik z "
        "wydaniem, DOI i układem wysokości.",
    ),
    "download_summary": Text(
        "Download EMODnet's sea bathymetry (an area or a tile) or coastline",
        "Pobierz batymetrię mórz EMODnet (obszar albo kafel) albo linię brzegową",
    ),
    "download_description": Text(
        "Bathymetry: a NetCDF cutout of an area in LAT (every layer) or a published "
        "tile (LAT NETCDF, TIFF or ASC; MSL ASC). Coastline: one level (LAT, MSL, HAT) "
        "of the 2022 release, read by range requests. Never overwrites.",
        "Batymetria: wycinek NetCDF obszaru w LAT (wszystkie warstwy) albo "
        "opublikowany kafel (LAT NETCDF, TIFF albo ASC; MSL ASC). Linia brzegowa: "
        "jeden poziom (LAT, MSL, HAT) wydania 2022, czytany zapytaniami o zakres. "
        "Nigdy nie nadpisuje.",
    ),
    "area_result_description": Text(
        "Bathymetry only: a NetCDF cutout in LAT of the DTM cells it overlaps (at "
        "most 10 million; 36 W-43 E, 15-90 N).",
        "tylko batymetria: wycinek NetCDF w LAT z komórek DTM, które przecina "
        "(najwyżej 10 mln; 36 W-43 E, 15-90 N)",
    ),
    "tile_description": Text(
        "Bathymetry only: a published tile as its ZIP (80-260 MB), A1-H8: rows of "
        "9.375 degrees from 90 N, columns of 9.875 from 36 W.",
        "Tylko batymetria: opublikowany kafel jako jego ZIP (80-260 MB), A1-H8: "
        "wiersze po 9,375 stopnia od 90 N, kolumny po 9,875 od 36 W",
    ),
    "region_description": Text(
        "Coastline only: the region (the 2022 release has europe).",
        "Tylko linia brzegowa: region (wydanie 2022 ma europe)",
    ),
    "vertical_crs_description": Text(
        "Vertical reference (required): LAT for a cutout, LAT or MSL (EMODnet's GTSM "
        "conversion, ASC) for a tile, LAT, MSL or HAT for the coastline.",
        "Układ wysokości (wymagany): LAT dla wycinka, LAT albo MSL (przeliczenie "
        "EMODnet modelem GTSM, ASC) dla kafla, LAT, MSL albo HAT dla linii brzegowej",
    ),
    "format_description": Text(
        "Bathymetry only: NETCDF, TIFF or ASC for a tile in LAT (required), ASC in "
        "MSL, NETCDF for a cutout; optional where one fits.",
        "Tylko batymetria: NETCDF, TIFF albo ASC dla kafla w LAT (wymagane), ASC w "
        "MSL, NETCDF dla wycinka; opcjonalne, gdy pasuje jeden",
    ),
    "version_description": Text(
        "The release (DTM 2024, coastline 2022); default: the newest the registry "
        "reads. Another one (coastline 2024 is refused) is an error naming those read.",
        "Wydanie (DTM 2024, linia brzegowa 2022); domyślnie najnowsze obsługiwane. "
        "Inne (linia brzegowa 2024 jest odrzucana) to błąd, który podaje czytane "
        "wydania",
    ),
    "check_description": Text(
        "Signal: the registry's release; current = a version read from it (no "
        "transfer; a tile's size from HEAD).",
        "Porównaj z wydaniem przypiętym w rejestrze bez pobierania: plik jest "
        "aktualny, gdy wersję przeczytano z żądanego wydania (bez zapytań; rozmiar "
        "kafla z HEAD); brakujący plik = do pobrania",
    ),
    "upgrade_description": Text(
        "Read the requested release when the store has no version of it, as without "
        "the flag; with --plan run the saved plan",
        "Przeczytaj żądane wydanie, gdy magazyn nie ma jego wersji, jak bez flagi; z "
        "--plan wykonaj zapisany plan",
    ),
    "force_description": Text(
        "Read the file again; the same content = unchanged, other content = a new "
        "version; nothing is overwritten",
        "Przeczytaj plik ponownie; ta sama treść = bez zmian, inna = nowa wersja; nic "
        "nie jest nadpisywane",
    ),
    "plan_description": Text(
        "{common}",
        "{common:skip}Z --check: zapisz plan aktualizacji (kartograf-plan/1); z "
        "--upgrade: wykonaj plan (pozycje zmienione od planu = błąd)",
    ),
    "rule_one_of": Text(
        "Give exactly one choice: --bbox, --geometry, --tile (bathymetry) or --region "
        "(coastline)",
        "Podaj dokładnie jedno: --bbox, --geometry, --tile (batymetria) albo --region "
        "(linia brzegowa)",
    ),
    "rule_tile_applies_only_bathymetry": Text(
        "--tile applies only to --product bathymetry",
        "--tile dotyczy tylko --product bathymetry",
    ),
    "rule_area_applies_only_bathymetry": Text(
        "--bbox and --geometry apply only to --product bathymetry",
        "--bbox i --geometry dotyczą tylko --product bathymetry",
    ),
    "rule_region_applies_only_coastline": Text(
        "--region applies only to --product coastline",
        "--region dotyczy tylko --product coastline",
    ),
    "rule_format_applies_only_bathymetry": Text(
        "--format applies only to --product bathymetry",
        "--format dotyczy tylko --product bathymetry",
    ),
    "rule_format_required_tile_lat": Text(
        "--format is required for a tile in LAT",
        "--format jest wymagane dla kafla w LAT",
    ),
    "download_rule": Text(
        "Read extra.vertical_reference of the sidecar: bathymetry is LAT unless a "
        "tile is MSL.",
        "Czytaj extra.vertical_reference sidecara: batymetria jest w LAT, chyba że "
        "kafel w MSL",
    ),
    "example_drogden_cutout": Text(
        "Bathymetry of the Drogden sill (the Sound) as a NetCDF cutout in LAT",
        "Batymetria progu Drogden (Sund) jako wycinek NetCDF w LAT",
    ),
    "example_szczecin_lagoon_cutout": Text(
        "Bathymetry of the Szczecin Lagoon with its German part, a cutout in LAT",
        "Batymetria Zalewu Szczecińskiego z częścią niemiecką, wycinek w LAT",
    ),
    "example_tile_netcdf": Text(
        "The published tile D5 (western Baltic) as NetCDF in LAT, release 2024",
        "Opublikowany kafel D5 (zachodni Bałtyk) jako NetCDF w LAT, wydanie 2024",
    ),
    "example_tile_msl": Text(
        "The published tile D6 (southern Baltic) as ESRI ASCII in MSL",
        "Opublikowany kafel D6 (południowy Bałtyk) jako ESRI ASCII w MSL",
    ),
    "example_coastline_msl": Text(
        "The coastline of Europe at mean sea level",
        "Linia brzegowa Europy na średnim poziomie morza",
    ),
}
