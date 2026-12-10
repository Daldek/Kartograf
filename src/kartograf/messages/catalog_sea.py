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
        "Download EMODnet's bathymetry of an area or a tile, or its coastline of "
        "Europe",
        "Pobierz batymetrię EMODnet obszaru albo kafla albo linię brzegową Europy",
    ),
    "download_description": Text(
        "Bathymetry: a NetCDF cutout of an area (bbox, geometry) from the release's "
        "ERDDAP grid, LAT, every layer; or a published tile (tile) in LAT (NETCDF, "
        "TIFF, ASC) or MSL (ASC). Coastline: one level (LAT, MSL, HAT) of the 2022 "
        "release, read out of its ZIP by range requests. Never overwrites.",
        "Batymetria: wycinek NetCDF obszaru (--bbox, --geometry) z siatki wydania w "
        "ERDDAP, LAT, wszystkie warstwy; albo opublikowany kafel (--tile) w LAT "
        "(NETCDF, TIFF, ASC) albo MSL (ASC). Linia brzegowa: jeden poziom (LAT, MSL, "
        "HAT) wydania 2022, czytany z jego ZIP zapytaniami o zakres. Nigdy nie "
        "nadpisuje.",
    ),
    "area_result_description": Text(
        "Bathymetry only: the cells of the DTM grid the area overlaps (1/16 arc "
        "minute), one NetCDF cutout in LAT from EMODnet's ERDDAP; at most 10 million "
        "cells, within 36 W to 43 E, 15 N to 90 N.",
        "tylko batymetria: komórki siatki DTM, które obszar przecina (1/16 minuty "
        "kątowej), jeden wycinek NetCDF w LAT z ERDDAP EMODnet; najwyżej 10 mln "
        "komórek, w granicach 36 W - 43 E, 15 N - 90 N",
    ),
    "tile_description": Text(
        "Bathymetry only: a tile of the published European grid (A1 to H8: rows from "
        "90 N, columns from 36 W), its ZIP as published (approx. 80-260 MB).",
        "Tylko batymetria: kafel opublikowanej siatki europejskiej (A1 do H8: wiersze "
        "od 90 N, kolumny od 36 W), jego ZIP 1:1 (ok. 80-260 MB)",
    ),
    "region_description": Text(
        "Coastline only: the region of the coastline (the 2022 release has europe).",
        "Tylko linia brzegowa: region linii (wydanie 2022 ma europe)",
    ),
    "vertical_crs_description": Text(
        "Vertical reference (required): LAT for a cutout of an area; LAT or MSL for "
        "a tile (MSL is EMODnet's GTSM conversion, ESRI ASCII only); LAT, MSL or HAT "
        "for the level of the coastline.",
        "Układ wysokości (wymagany): LAT dla wycinka obszaru; LAT albo MSL dla kafla "
        "(MSL to przeliczenie EMODnet modelem GTSM, tylko ESRI ASCII); LAT, MSL albo "
        "HAT dla poziomu linii brzegowej",
    ),
    "format_description": Text(
        "Bathymetry only: a tile in LAT is NETCDF, TIFF or ASC (required), in MSL ASC; "
        "a cutout is NETCDF. Not given where one format fits.",
        "Tylko batymetria: kafel w LAT to NETCDF, TIFF albo ASC (wymagane), w MSL ASC; "
        "wycinek to NETCDF. Bez opcji, gdy pasuje jeden format",
    ),
    "version_description": Text(
        "The release (DTM 2024, coastline 2022); without it the newest the registry "
        "reads. A release the registry refuses (the coastline 2024) or does not know "
        "is an error that names the releases it reads.",
        "Wydanie (DTM 2024, linia brzegowa 2022); bez opcji najnowsze obsługiwane. "
        "Wydanie odrzucone (linia brzegowa 2024) albo nieznane to błąd, który podaje "
        "czytane wydania",
    ),
    "check_description": Text(
        "Signal: the release the registry pins; a file is current when a version was "
        "read from the requested release (no request; a tile's size from HEAD).",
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
        "Bathymetry is LAT unless a tile is MSL: say which in vertical_crs, and "
        "read extra.vertical_reference of the sidecar.",
        "Batymetria jest w LAT, chyba że kafel w MSL: podaj układ w --vertical-crs "
        "i czytaj extra.vertical_reference sidecara",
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
