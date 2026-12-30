"""Messages of the providers: GUGiK (PL), CUZK (CZ), CORINE and SoilGrids."""

from kartograf.messages import Text

MESSAGES = {
    # ``providers.base``.
    "unknown_format": Text("Unknown format: {format}", "Nieznany format: {format}"),
    # ``providers.corine``.
    "capabilities_not_xml": Text(
        "{what}: GetCapabilities is not XML: {error}",
        "{what}: GetCapabilities nie jest XML: {error}",
    ),
    "wms_raster_layer_missing": Text(
        "{what}: the EEA WMS service has no raster layer 'Corine Land Cover {year} "
        "raster' (layers: {named}); the preview for this year is not available - "
        "change --year, or omit --format for the GeoTIFF (it needs a CLMS account)",
        "{what}: usługa WMS EEA nie ma warstwy rastrowej 'Corine Land Cover {year} "
        "raster' (warstwy: {named}); podgląd tego roku jest niedostępny - zmień "
        "--year albo pomiń --format, by pobrać GeoTIFF (wymaga konta CLMS)",
    ),
    "clms_credentials_missing": Text(
        "CORINE {year} as a GeoTIFF needs the key of a CLMS account, there is none: "
        "put its JSON in {file}, or name its file in CLMS_CREDENTIALS_FILE. Without an "
        "account: --format PNG, the preview (a picture, no class codes)",
        "CORINE {year} jako GeoTIFF wymaga klucza konta CLMS, a nie ma go: zapisz jego "
        "JSON w {file} albo wskaż jego plik w CLMS_CREDENTIALS_FILE. Bez konta: "
        "--format PNG, podgląd (obraz bez kodów klas)",
    ),
    "clms_credentials_unusable": Text(
        "CORINE {year} as a GeoTIFF needs the key of a CLMS account: {problem}. "
        "Without an account: --format PNG, the preview (a picture, no class codes)",
        "CORINE {year} jako GeoTIFF wymaga klucza konta CLMS: {problem}. Bez konta: "
        "--format PNG, podgląd (obraz bez kodów klas)",
    ),
    "clms_credentials_hint": Text(
        "Register at https://land.copernicus.eu (CLMS, the Copernicus Land Monitoring "
        "Service) and generate an API key there; kartograf config show names the key "
        "file in use",
        "Załóż konto w https://land.copernicus.eu (CLMS, Copernicus Land Monitoring "
        "Service) i wygeneruj tam klucz API; plik klucza w użyciu podaje kartograf "
        "config show",
    ),
    "jwt_no_private_key": Text(
        "Failed to create the JWT assertion: private_key is missing",
        "Nie udało się utworzyć asercji JWT: brak private_key",
    ),
    "jwt_assertion_failed": Text(
        "Failed to create the JWT assertion: {error}",
        "Nie udało się utworzyć asercji JWT: {error}",
    ),
    "no_access_token": Text(
        "No access_token in the response: {result}",
        "Brak access_token w odpowiedzi: {result}",
    ),
    "token_exchange_failed": Text(
        "Token exchange failed: {error}",
        "Wymiana tokenu nie powiodła się: {error}",
    ),
    "year_not_available": Text(
        "--year {year}: not available for --product corine; available: {ys}",
        "--year {year}: niedostępne dla --product corine; dostępne: {ys}",
    ),
    "no_clms_dataset": Text(
        "CORINE {year}: no CLMS dataset (years: {clms_years})",
        "CORINE {year}: brak zbioru CLMS (lata: {clms_years})",
    ),
    "clms_catalogue_what": Text(
        "CORINE {year} CLMS catalogue",
        "CORINE {year} katalog CLMS",
    ),
    "response_not_json": Text(
        "{what}: response is not JSON: {error}",
        "{what}: odpowiedź nie jest JSON: {error}",
    ),
    "unexpected_record_count": Text(
        "{what}: expected 1 record of dataset {uid}, got {count}",
        "{what}: oczekiwano 1 rekordu zbioru {uid}, jest {count}",
    ),
    "record_no_release_version": Text(
        "{what}: record without characteristics_release_major_version",
        "{what}: rekord bez characteristics_release_major_version",
    ),
    "bbox_wrong_crs": Text(
        "bbox must be in EPSG:2180, got {crs}. Convert with: "
        "SheetParser.get_bbox(crs='EPSG:2180').",
        "bbox musi być w EPSG:2180, podano {crs}. Przelicz: "
        "SheetParser.get_bbox(crs='EPSG:2180').",
    ),
    "wms_image_transparent": Text(
        "CORINE {year} preview: the WMS image from {service} is fully transparent - "
        "the service has no CLC {year} data for this area (outside CORINE coverage or "
        "a country without this vintage); the version was not created, change --bbox "
        "or --year",
        "podgląd CORINE {year}: obraz WMS {service} jest w całości przezroczysty - "
        "usługa nie ma danych CLC {year} dla tego obszaru (poza zasięgiem CORINE albo "
        "kraj bez tego rocznika); wersja nie powstała, zmień --bbox albo --year",
    ),
    "proxy_task_failed": Text(
        "Task via proxy failed{reason}",
        "Zadanie przez proxy nie powiodło się{reason}",
    ),
    "clms_no_task_id": Text(
        "CLMS API did not return a TaskID: {result}",
        "API CLMS nie zwróciło TaskID: {result}",
    ),
    "proxy_download_failed": Text(
        "Failed to download the file via proxy",
        "Nie udało się pobrać pliku przez proxy",
    ),
    "clms_task_no_url": Text(
        "CLMS task finished without DownloadURL",
        "Zadanie CLMS zakończone bez DownloadURL",
    ),
    "clms_task_failed": Text(
        "CLMS task {status}: {detail}", "Zadanie CLMS {status}: {detail}"
    ),
    "clms_unknown_error": Text("unknown error", "nieznany błąd"),
    "clms_direct_needs_creds": Text(
        "CLMS direct mode requires clms_credentials",
        "Tryb bezpośredni CLMS wymaga clms_credentials",
    ),
    "clms_api_request_failed": Text(
        "CLMS API request failed: {error}",
        "Zapytanie API CLMS nie powiodło się: {error}",
    ),
    # ``providers.soilgrids``.
    "property_bdod": Text("bulk density", "gęstość objętościowa"),
    "property_cec": Text("cation exchange capacity", "pojemność sorpcyjna"),
    "property_clay": Text("clay", "ił"),
    "property_cfvo": Text("coarse fragments fraction", "frakcja szkieletowa"),
    "property_nitrogen": Text("total nitrogen", "azot całkowity"),
    "property_ocd": Text("organic carbon density", "gęstość węgla organicznego"),
    "property_ocs": Text(
        "organic carbon stock, depth 0-30cm only",
        "zasób węgla organicznego, tylko głębokość 0-30cm",
    ),
    "property_phh2o": Text("pH in water (H2O)", "pH w wodzie (H2O)"),
    "property_sand": Text("sand", "piasek"),
    "property_silt": Text("silt", "pył"),
    "property_soc": Text("organic carbon", "węgiel organiczny"),
    "property_description": Text("{name} ({units})", "{name} ({units})"),
    "unit_text": Text(
        "in the file {mapped}; {conventional} = value / {divisor}",
        "w pliku {mapped}; {conventional} = wartość / {divisor}",
    ),
    "stat_mean": Text("mean", "średnia"),
    "stat_q0_05": Text("5th percentile", "5. percentyl"),
    "stat_q0_5": Text("median", "mediana"),
    "stat_q0_95": Text("95th percentile", "95. percentyl"),
    "stat_uncertainty": Text(
        "prediction uncertainty ({unit_text}; unitless)",
        "niepewność predykcji ({unit_text}; bez jednostki)",
    ),
    "depth_description": Text(
        "depth interval below the surface",
        "przedział głębokości poniżej powierzchni",
    ),
    "label_property": Text("property", "właściwość"),
    "label_depth": Text("depth", "głębokość"),
    "for_property": Text(" for {property}", " dla {property}"),
    "label_stat": Text("statistic", "statystyka"),
    "invalid_layer_option": Text(
        "Invalid {label}: {value}. Available{where}: {allowed}",
        "Nieprawidłowa {label}: {value}. Dostępne{where}: {allowed}",
    ),
    "invalid_property": Text(
        "Invalid property: {property}. Available: {properties}",
        "Nieprawidłowa właściwość: {property}. Dostępne: {properties}",
    ),
    "edition_missing_in_title": Text(
        "SoilGrids GetCapabilities {property}: no edition in title {title!r} "
        "(expected 'SoilGrids250m <edition> - ...')",
        "SoilGrids GetCapabilities {property}: brak wydania w tytule {title!r} "
        "(oczekiwano 'SoilGrids250m <wydanie> - ...')",
    ),
    # ``providers.cuzk.client``.
    "query_description": Text("Query {url}", "Zapytanie {url}"),
    "query_failed": Text(
        "Query {url} failed: {error}",
        "Zapytanie {url} nieudane: {error}",
    ),
    "arcgis_error": Text(
        "ArcGIS error for {url}: {data_error}",
        "Błąd ArcGIS dla {url}: {data_error}",
    ),
    "service_gone": Text(
        "CUZK no longer has the service {url} (404, Service not found): the provider "
        "removed or renamed it, so trying again does not help",
        "CUZK nie ma już usługi {url} (404, Service not found): dostawca ją usunął lub "
        "zmienił jej nazwę, więc ponowienie nie pomoże",
    ),
    "service_gone_files": Text(
        "{error}. The same heights are published as sheet files: --sheet with an SM5 "
        "code instead of --bbox or --geometry; kartograf elevation availability lists "
        "the codes of the area",
        "{error}. Te same wysokości są w plikach arkuszy: --sheet z godłem SM5 zamiast "
        "--bbox lub --geometry; godła obszaru podaje kartograf elevation availability",
    ),
    "service_gone_laz": Text(
        "{error}. The same model is published as a point cloud: --product laz --model "
        "{model}",
        "{error}. Ten sam model jest w chmurze punktów: --product laz --model {model}",
    ),
    "export_tiling_crs_mismatch": Text(
        "exportImage requires bbox.crs == image_sr (bbox: {crs}, image_sr: "
        "{image_sr}) - normalise the bbox to the output CRS before export",
        "exportImage wymaga bbox.crs == image_sr (bbox: {crs}, image_sr: "
        "{image_sr}) - znormalizuj bbox do układu wyjściowego przed eksportem",
    ),
    "export_not_tiff": Text(
        "exportImage did not return a TIFF (start of response: {snippet!r}) [{url}]",
        "exportImage nie zwrócił TIFF (początek odpowiedzi: {snippet!r}) [{url}]",
    ),
    "crs_overwrite_failed": Text(
        "exportImage: failed to write the position and {image_sr} in {output_path}: "
        "{error}",
        "exportImage: nie udało się zapisać położenia i {image_sr} w {output_path}: "
        "{error}",
    ),
    "export_other_grid": Text(
        "exportImage answered with another grid than asked for (width, height, "
        "bounds): {got} instead of {wanted}",
        "exportImage odpowiedział inną siatką niż zamówiona (szerokość, wysokość, "
        "granice): {got} zamiast {wanted}",
    ),
    "zip_unexpected_file_count": Text(
        "ZIP {url}: expected exactly 1 file '{unzip_single}', found {names_count}",
        "ZIP {url}: oczekiwano dokładnie 1 pliku '{unzip_single}', znaleziono "
        "{names_count}",
    ),
    "zip_corrupt": Text(
        "Corrupt ZIP from {url}: {error}",
        "Uszkodzony ZIP z {url}: {error}",
    ),
    "zip_extract_failed": Text(
        "Extracting ZIP {url} failed: {error}",
        "Rozpakowanie ZIP {url} nieudane: {error}",
    ),
    # ``providers.cuzk.laz``.
    "no_file_endpoint": Text(
        "Descriptor '{descriptor_key}' has no file endpoint {horizontal_crs}",
        "Deskryptor '{descriptor_key}' nie ma endpointu plików {horizontal_crs}",
    ),
    "sheet_outside_system": Text(
        "Sheet code '{sheet}' is outside the {system} system",
        "Godło '{sheet}' spoza systemu {system}",
    ),
    "openzu_file_unavailable": Text(
        "{error} - verify the sheet code in the KladyMapovychListu index (the sheet "
        "may be known to the index, but the openzu file is not available)",
        "{error} - zweryfikuj godło w indeksie KladyMapovychListu (arkusz może być "
        "znany indeksowi, ale plik openzu niedostępny)",
    ),
    # ``providers.cuzk.raster``.
    "no_kron86_transform": Text(
        "No transformation Bpv (EPSG:8357) -> KRON86 (EPSG:9650) - GUGiK grids are "
        "not public",
        "Brak transformacji Bpv (EPSG:8357) -> KRON86 (EPSG:9650) - siatki GUGiK nie "
        "są publiczne",
    ),
    "bbox_gtiff_only": Text(
        "CuzkRasterProvider.download_bbox supports only GTiff (requested: {format})",
        "CuzkRasterProvider.download_bbox obsługuje tylko GTiff (żądano: {format})",
    ),
    "no_cuzk_file": Text(
        "{sheet} ({model}, {vertical_crs}) has no CUZK file - ImageServer tile "
        "without a cheap source signal",
        "{sheet} ({model}, {vertical_crs}) nie ma pliku CUZK - kafel z ImageServer "
        "bez taniego sygnału źródła",
    ),
    "raster_no_crs": Text(
        "Raster {label} has no CRS - cannot determine (lon, lat) required by the "
        "vertical operation",
        "Raster {label} nie ma CRS - nie da się wyznaczyć (lon, lat) wymaganych przez "
        "operację pionową",
    ),
    "raster_no_geotransform": Text(
        "Raster {label} has no usable geotransform (identity/non-rectangular) - "
        "cannot determine (lon, lat) for the vertical operation",
        "Raster {label} nie ma użytecznej geotransformacji "
        "(jednostkowa/nieprostokątna) - nie da się wyznaczyć (lon, lat) dla operacji "
        "pionowej",
    ),
    "crs_write_failed": Text(
        "failed to write CRS {crs} to {path}: {error}",
        "nie udało się wpisać CRS {crs} w {path}: {error}",
    ),
    # ``providers.cuzk.ruian``.
    "ruian_feature_bad_kod": Text(
        "RUIAN {layer_url}: feature without a valid 'kod' field: {attrs}",
        "RUIAN {layer_url}: obiekt bez poprawnego pola 'kod': {attrs}",
    ),
    "ruian_code_not_6_digits": Text(
        "RUIAN {layer_url}: katastralni uzemi code does not match the 6-digit "
        "pattern: {code!r}",
        "RUIAN {layer_url}: kod katastralniho uzemi spoza wzorca 6 cyfr: {code!r}",
    ),
    "ku_missing_name_field": Text(
        "RUIAN {layer_url}: katastralni uzemi {code} without field 'nazev'",
        "RUIAN {layer_url}: katastralni uzemi {code} bez pola 'nazev'",
    ),
    # ``providers.cuzk.sheets``.
    "sm5_hint": Text(
        "expected 2 or 4 capital letters + 2 digits, e.g. CTES96, AS91",
        "oczekiwano 2 albo 4 wielkich liter + 2 cyfr, np. CTES96, AS91",
    ),
    "invalid_sm5_code": Text(
        "Invalid SM5 sheet code: '{mapnom}' ({sm5_hint})",
        "Niepoprawne godło SM5: '{mapnom}' ({sm5_hint})",
    ),
    "sm5_sheet_not_found": Text(
        "SM5 sheet '{mapnom}' does not exist in the KladyMapovychListu index (layer "
        "{sm5_layer})",
        "Arkusz SM5 '{mapnom}' nie istnieje w indeksie KladyMapovychListu (warstwa "
        "{sm5_layer})",
    ),
    "invalid_cuzk_sheet": Text(
        "Invalid CUZK sheet designation: '{mapnom}' (letters, digits and '-' allowed, "
        "e.g. 0510-D-11)",
        "Niepoprawne oznaczenie arkusza CUZK: '{mapnom}' (dozwolone litery, cyfry i "
        "'-', np. 0510-D-11)",
    ),
    "sheet_not_found": Text(
        "Sheet '{code}' does not exist in the KladyMapovychListu index (layer {layer})",
        "Arkusz '{code}' nie istnieje w indeksie KladyMapovychListu (warstwa {layer})",
    ),
    "bbox_crs_mismatch": Text(
        "{method} requires a bbox in {expected_crs} (the service returns geometries "
        "in this CRS, and the intersection filter requires a common CRS), got: {crs}",
        "{method} wymaga bbox w {expected_crs} (usługa zwraca geometrie w tym "
        "układzie, a filtr przecięć wymaga wspólnego CRS), otrzymano: {crs}",
    ),
    "feature_no_rings": Text(
        "Feature without 'rings' geometry in the KladyMapovychListu response: "
        "{attributes}",
        "Feature bez geometrii 'rings' w odpowiedzi KladyMapovychListu: {attributes}",
    ),
    "feature_no_mapnom": Text(
        "Feature without MAPNOM attribute in the KladyMapovychListu response: "
        "{feature}",
        "Feature bez atrybutu MAPNOM w odpowiedzi KladyMapovychListu: {feature}",
    ),
    "skip_bad_cache_entry": Text(
        "Skipping unusable sheet_cache entry ({error}): {payload}",
        "Pomijam niezdatny wpis sheet_cache ({error}): {payload}",
    ),
    # ``providers.pl.bdot10k``.
    "class_adja": Text(
        "Administrative division units",
        "Jednostki podziału administracyjnego",
    ),
    "class_adms": Text("Localities", "Miejscowości"),
    "class_bubd": Text("Buildings", "Budynki"),
    "class_buhd": Text("Hydrotechnical structures", "Budowle hydrotechniczne"),
    "class_buib": Text("Other structures", "Inne budowle"),
    "class_buin": Text("Engineering structures", "Budowle inżynierskie"),
    "class_buit": Text("Other technical installations", "Inne urządzenia techniczne"),
    "class_busp": Text("Sports structures", "Budowle sportowe"),
    "class_butr": Text("Transport installations", "Urządzenia transportowe"),
    "class_buuo": Text(
        "Road, railway and water reinforcements",
        "Umocnienia drogowe, kolejowe i wodne",
    ),
    "class_buwt": Text("Tall technical structures", "Wysokie budowle techniczne"),
    "class_buzm": Text("Earthworks", "Budowle ziemne"),
    "class_buzt": Text("Technical reservoirs", "Zbiorniki techniczne"),
    "class_kuho": Text("Hotel service complexes", "Kompleksy usług hotelarskich"),
    "class_kuhu": Text("Bazaars and marketplaces", "Bazary i targowiska"),
    "class_kuko": Text("Transport complexes", "Kompleksy komunikacyjne"),
    "class_kumn": Text("Residential estates", "Osiedla mieszkaniowe"),
    "class_kuos": Text("Educational complexes", "Kompleksy oświatowe"),
    "class_kuoz": Text(
        "Healthcare and social care complexes",
        "Kompleksy ochrony zdrowia i opieki społecznej",
    ),
    "class_kupg": Text(
        "Industrial and commercial complexes",
        "Kompleksy przemysłowo-gospodarcze",
    ),
    "class_kupw": Text("Military training grounds", "Poligony wojskowe"),
    "class_kusc": Text(
        "Religious complexes and cemeteries",
        "Kompleksy sakralne i cmentarze",
    ),
    "class_kusk": Text(
        "Sports and recreation complexes",
        "Kompleksy sportowe i rekreacyjne",
    ),
    "class_kuza": Text(
        "Historic and heritage complexes",
        "Kompleksy zabytkowo-historyczne",
    ),
    "class_oikm": Text("Transport-related objects", "Obiekty związane z komunikacją"),
    "class_oimk": Text("Wetlands", "Mokradła"),
    "class_oior": Text("Landmark objects", "Obiekty o znaczeniu orientacyjnym"),
    "class_oipr": Text("Natural objects", "Obiekty przyrodnicze"),
    "class_oisz": Text("Reed beds", "Szuwary"),
    "class_ptgn": Text("Wasteland", "Grunty nieużytkowe"),
    "class_ptkm": Text("Transport areas", "Tereny komunikacyjne"),
    "class_ptlz": Text("Forest areas", "Tereny leśne"),
    "class_ptnz": Text("Undeveloped areas", "Tereny niezabudowane"),
    "class_ptrk": Text("Shrub vegetation", "Roślinność krzewiasta"),
    "class_ptso": Text("Storage sites", "Składowiska"),
    "class_pttr": Text("Agricultural land", "Tereny rolne"),
    "class_ptut": Text("Permanent crops", "Uprawy trwałe"),
    "class_ptwp": Text("Surface waters", "Wody powierzchniowe"),
    "class_ptwz": Text("Excavations and spoil heaps", "Wyrobiska i zwałowiska"),
    "class_ptzb": Text("Built-up areas", "Tereny zabudowane"),
    "class_rtlw": Text("Elevation lines", "Linie wysokościowe"),
    "class_rtpw": Text("Elevation points", "Punkty wysokościowe"),
    "class_skdr": Text("Roads", "Drogi"),
    "class_skjz": Text("Carriageways", "Jezdnie"),
    "class_skpp": Text("Crossings", "Przeprawy"),
    "class_skrp": Text(
        "Pedestrian and cycle routes",
        "Ciągi ruchu pieszego i rowerowego",
    ),
    "class_skrw": Text("Roundabouts and road junctions", "Ronda i węzły drogowe"),
    "class_sktr": Text("Tracks and track systems", "Tory i zespoły torów"),
    "class_suln": Text("Power lines", "Linie elektroenergetyczne"),
    "class_supr": Text("Pipelines", "Przewody rurowe"),
    "class_swkn": Text("Canals", "Kanały"),
    "class_swrm": Text("Drainage ditches", "Rowy melioracyjne"),
    "class_swrs": Text("Rivers and streams", "Rzeki i strumienie"),
    "class_tcon": Text("Natura 2000 areas", "Obszary Natura 2000"),
    "class_tcpk": Text("Landscape parks", "Parki krajobrazowe"),
    "class_tcpn": Text("National parks", "Parki narodowe"),
    "class_tcrz": Text("Nature reserves", "Rezerwaty"),
    "layers_required": Text(
        "--layers: provide at least one BDOT10k layer code (4 letters, e.g. PTWP, "
        "SWRS)",
        "--layers: podaj co najmniej jeden kod warstwy BDOT10k (4 litery, np. PTWP, "
        "SWRS)",
    ),
    "layers_empty_code": Text(
        "--layers: empty layer code (extra comma?); provide BDOT10k codes separated "
        "by commas (4 letters, e.g. PTWP,SWRS)",
        "--layers: pusty kod warstwy (nadmiarowy przecinek?); podaj kody BDOT10k po "
        "przecinku (4 litery, np. PTWP,SWRS)",
    ),
    "layers_invalid_codes": Text(
        "Invalid BDOT10k layer codes: {bad} (4 letters, e.g. PTWP, SWRS)",
        "Nieprawidłowe kody warstw BDOT10k: {bad} (4 litery, np. PTWP, SWRS)",
    ),
    "layers_unknown_classes": Text(
        "--layers {unknown}: no such classes in BDOT10k; available: {bdot10k_classes}",
        "--layers {unknown}: brak takich klas w BDOT10k; dostępne: {bdot10k_classes}",
    ),
    "invalid_teryt_code": Text(
        "Invalid TERYT code: {code}",
        "Nieprawidłowy kod TERYT: {code}",
    ),
    "unsupported_format": Text(
        "Unsupported format: {format}. Use 'GPKG' or 'SHP'",
        "Nieobsługiwany format: {format}. Użyj 'GPKG' albo 'SHP'",
    ),
    "layer_filter_gpkg_only": Text(
        "The BDOT10k layer filter works only with GPKG",
        "Filtr warstw BDOT10k działa tylko z GPKG",
    ),
    "keep_raw_gpkg_only": Text(
        "keep_raw applies only to GPKG (SHP is already the original ZIP)",
        "keep_raw dotyczy tylko GPKG (SHP to już oryginalny ZIP)",
    ),
    "raw_path_needs_keep_raw": Text(
        "raw_path requires keep_raw=True",
        "raw_path wymaga keep_raw=True",
    ),
    "unknown_voivodeship_code": Text(
        "Unknown voivodeship code: {woj_code}. Available codes: {keys}",
        "Nieznany kod województwa: {woj_code}. Dostępne kody: {keys}",
    ),
    "area_no_county": Text(
        "{what}: the area does not intersect any county (PRG)",
        "{what}: obszar nie przecina żadnego powiatu (PRG)",
    ),
    "area_multiple_counties": Text(
        "{what}: the area intersects {teryts_count} counties ({teryts}); use "
        "download_landcover(product='bdot10k', bbox=..., root=...) or download "
        "each county via --teryt",
        "{what}: obszar przecina {teryts_count} powiaty ({teryts}); użyj "
        "download_landcover(product='bdot10k', bbox=..., root=...) albo pobierz "
        "każdy powiat przez --teryt",
    ),
    "no_gpkg_in_zip": Text(
        "No GPKG files in ZIP. Contents: {namelist}",
        "Brak plików GPKG w ZIP. Zawartość: {namelist}",
    ),
    "package_missing_class_files": Text(
        "the BDOT10k package has no files for classes {absent} (no objects of these "
        "classes in the county)",
        "paczka BDOT10k nie ma plików klas {absent} (brak obiektów tych klas w "
        "powiecie)",
    ),
    "raw_zip_save_failed": Text(
        "Failed to save the original BDOT10k ZIP {name}: {error}; previous "
        "{output_gpkg_name} (if any) unchanged",
        "Nie udało się zapisać oryginalnego ZIP BDOT10k {name}: {error}; poprzedni "
        "{output_gpkg_name} (jeśli był) bez zmian",
    ),
    "invalid_zip_file": Text(
        "Invalid ZIP file: {error}",
        "Nieprawidłowy plik ZIP: {error}",
    ),
    "package_extract_failed": Text(
        "Failed to extract or save the BDOT10k package ({name}): {error}",
        "Nie udało się rozpakować ani zapisać paczki BDOT10k ({name}): {error}",
    ),
    "no_files_to_merge": Text("No files to merge", "Brak plików do scalenia"),
    "table_in_multiple_files": Text(
        "BDOT10k package: table {table_name} occurs in more than one file ({name}) - "
        "merging would lose data",
        "Paczka BDOT10k: tabela {table_name} występuje w więcej niż jednym pliku "
        "({name}) - scalenie zgubiłoby dane",
    ),
    # ``providers.pl.gugik``.
    "index_other_variant_hint": Text(
        "The GUGiK sheet index has this sheet in {describe} {vertical_crs} - use "
        "{flags}",
        "Skorowidz GUGiK ma ten arkusz w {describe} {vertical_crs} - użyj {flags}",
    ),
    "unsupported_record_format": Text(
        "{file_format} ({extension} file)",
        "{file_format} (plik {extension})",
    ),
    "no_format": Text("no format", "bez formatu"),
    "only_unsupported_records_hint": Text(
        "The GUGiK sheet index has only records for this sheet that Kartograf does "
        "not download: {unsupported} (record format inconsistent with the file or a "
        "variant outside the registry)",
        "Skorowidz GUGiK ma dla tego arkusza tylko rekordy, których Kartograf nie "
        "pobiera: {unsupported} (format rekordu niezgodny z plikiem albo wariant "
        "spoza rejestru)",
    ),
    "no_data_for_sheet": Text(
        "No {describe} data for {sheet} (PL-{sheet_system} system, {vertical_crs})",
        "Brak danych {describe} dla {sheet} (układ PL-{sheet_system}, {vertical_crs})",
    ),
    "vertical_crs_check_skipped": Text(
        "{sheet}: vertical CRS {vertical_crs} was not checked (hint skipped, service "
        "skipped until the end of the task): {error}",
        "{sheet}: nie sprawdzono układu {vertical_crs} (podpowiedź pominięta, usługa "
        "pomijana do końca zadania): {error}",
    ),
    "wcs_only_1m_grid": Text(
        "WCS download (download_bbox) is available only for the {product} 1m grid - "
        "download {describe} via download() (sheets)",
        "Pobieranie WCS (download_bbox) jest dostępne tylko dla siatki {product} 1m - "
        "{describe} pobierz przez download() (arkusze)",
    ),
    "wcs_format_unsupported": Text(
        "Unsupported WCS format: '{format}'. Supported formats: {keys}",
        "Nieobsługiwany format WCS: '{format}'. Obsługiwane formaty: {keys}",
    ),
    "wcs_withdrawn": Text(
        "WCS {product} 1m for {vertical_crs} is not available (service withdrawn by "
        "GUGiK). Download sheets by sheet code.",
        "WCS {product} 1m dla {vertical_crs} nie jest dostępny (usługa wycofana przez "
        "GUGiK). Pobierz arkusze przez godło.",
    ),
    # ``providers.pl.gugik_laz``.
    "tile_unknown_xy_crs": Text(
        "Tile {sheet}: unrecognised uklad_xy {crs!r} (expected 'PL-1992' or "
        "'PL-2000:S5'..'S8')",
        "Kafel {sheet}: nierozpoznany uklad_xy {crs!r} (oczekiwano 'PL-1992' albo "
        "'PL-2000:S5'..'S8')",
    ),
    "area_crs_not_2180": Text(
        "area must be in EPSG:2180, got {crs}",
        "obszar musi być w EPSG:2180, podano {crs}",
    ),
    "tile_unknown_xy_crs_skipped": Text(
        "Tile {sheet}: unrecognised uklad_xy {crs!r} - skipped",
        "Kafel {sheet}: nierozpoznany uklad_xy {crs!r} - pominięty",
    ),
    "unsupported_vertical_crs_init": Text(
        "Unsupported vertical CRS: '{vertical_crs}'. Supported: {indexes}",
        "Nieobsługiwany układ wysokości: '{vertical_crs}'. Obsługiwane: {indexes}",
    ),
    "provider_name": Text("GUGiK LAZ (point cloud)", "GUGiK LAZ (chmura punktów)"),
    "year_excludes_range": Text(
        "year is mutually exclusive with min_year/max_year",
        "year wyklucza się z min_year/max_year",
    ),
    "bbox_crs_not_2180": Text(
        "bbox must be in EPSG:2180, got {crs}. Convert it first (e.g. "
        "SheetParser.get_bbox(crs='EPSG:2180')).",
        "bbox musi być w EPSG:2180, podano {crs}. Najpierw przelicz (np. "
        "SheetParser.get_bbox(crs='EPSG:2180')).",
    ),
    "unsupported_vertical_crs": Text(
        "Unsupported vertical CRS: '{vcrs}'. Supported: {indexes}",
        "Nieobsługiwany układ wysokości: '{vcrs}'. Obsługiwane: {indexes}",
    ),
    "vintage_not_in_service": Text(
        "vintage {lo} does not exist in service {vcrs} (available: {years})",
        "rocznik {lo} nie istnieje w usłudze {vcrs} (dostępne: {years})",
    ),
    "range_no_vintage": Text(
        "range {label} has no vintage in service {vcrs} (available: {years})",
        "przedział {label} nie ma rocznika w usłudze {vcrs} (dostępne: {years})",
    ),
    "unit_area_tiles": Text("area tiles", "kafli obszaru"),
    "subject_laz_tiles": Text("LAZ tiles", "kafli LAZ"),
    "wfs_axis_order_mismatch": Text(
        "WFS {layer}: server returned {returned} {returned:plural(tile|tiles)}, none "
        "intersects the requested bbox - axis order mismatch (report a bug)",
        "WFS {layer}: serwer zwrócił {returned} {returned:plural(kafel|kafle|kafli)}, "
        "żaden nie przecina żądanego bboxa - niezgodność kolejności osi (zgłoś błąd)",
    ),
    # ``providers.pl.gugik_orto``.
    "no_wms_sheet_index": Text(
        "Source {key_value} has no WMS sheet index",
        "Źródło {key_value} nie ma skorowidza arkuszy WMS",
    ),
    "coverage_single_wcs_service": Text(
        "--coverage {coverage!r}: --product {product} has a single cutout WCS service "
        "({notes}) - omit --coverage",
        "--coverage {coverage!r}: --product {product} ma jedną usługę WCS wycinka "
        "({notes}) - bez --coverage",
    ),
    "coverage_required_cutout": Text(
        "--coverage required with --cutout --product {product}: {coverage_choices}",
        "--coverage wymagane z --cutout --product {product}: {coverage_choices}",
    ),
    "coverage_unknown_value": Text(
        "--coverage {coverage!r}: unknown value - available: {coverage_choices}",
        "--coverage {coverage!r}: nieznana wartość - dostępne: {coverage_choices}",
    ),
    "resolution_required_cutout": Text(
        "--resolution required with --cutout --product {product} (cutout pixel): "
        "{labels}",
        "--resolution wymagane z --cutout --product {product} (piksel wycinka): "
        "{labels}",
    ),
    "resolution_unavailable_cutout": Text(
        "--resolution {resolution!r}: not available for the {variant} orthophoto "
        "cutout - available: {labels}",
        "--resolution {resolution!r}: niedostępne dla wycinka ortofotomapy {variant} "
        "- dostępne: {labels}",
    ),
    "product_no_wcs_cutout": Text(
        "--product {product} has no WCS cutout - omit --coverage and --resolution",
        "--product {product} nie ma wycinka WCS - pomiń --coverage i --resolution",
    ),
    "resolution_needs_coverage": Text(
        "--resolution --product {product} applies only to the WCS cutout - give "
        "--coverage: {coverage_choices}",
        "--resolution --product {product} dotyczy tylko wycinka WCS - podaj "
        "--coverage: {coverage_choices}",
    ),
    "direction_not_oblique": Text(
        "--direction applies only to oblique orthophoto - --product {product} has no "
        "directions",
        "--direction dotyczy tylko orto ukośnej - --product {product} nie ma kierunków",
    ),
    "direction_unknown": Text(
        "--product {product}: direction {direction!r} - available: {codes}",
        "--product {product}: kierunek {direction!r} - dostępne: {codes}",
    ),
    "product_with_direction": Text(
        "--product {product} (direction {direction})",
        "--product {product} (kierunek {direction})",
    ),
    "orto_no_data_for_sheet": Text(
        "No data {what} for {sheet} (PL-{sheet_system} system)",
        "Brak danych {what} dla {sheet} (układ PL-{sheet_system})",
    ),
    "wcs_area_cutout_only": Text(
        "--product {product}: WCS area only as a cutout (give the cutout resolution)",
        "--product {product}: obszar WCS tylko jako wycinek (podaj resolution wycinka)",
    ),
    "wcs_cutout_gtiff_only": Text(
        "WCS cutout (coverage) is GTiff only - got format {format!r}; for PNG/JPEG "
        "use the provider without coverage",
        "Wycinek WCS (coverage) jest tylko GTiff - podano format {format!r}; "
        "PNG/JPEG: provider bez coverage",
    ),
    "wcs_cutout_color_only": Text(
        "WCS orthophoto cutout has only the {default_color} composition - got "
        "color={color!r}",
        "wycinek WCS ortofotomapy ma tylko kompozycję {default_color} - podano "
        "color={color!r}",
    ),
    "no_orthophoto_for_sheet": Text(
        "No {color} orthophoto for {sheet} (PL-{sheet_system} system){variants_note}",
        "Brak ortofotomapy {color} dla {sheet} (układ PL-{sheet_system})"
        "{variants_note}",
    ),
    "sheet_variants_available": Text(
        ". Available variants of this sheet: {variants}",
        ". Dostępne warianty tego arkusza: {variants}",
    ),
    "unsupported_image_product": Text(
        "Unsupported PL image product: {product}",
        "Nieobsługiwany produkt obrazów PL: {product}",
    ),
    "direction_oblique_only": Text(
        "--direction applies only to oblique orthophoto - --product orto has no "
        "directions",
        "--direction dotyczy tylko orto ukośnej - --product orto nie ma kierunków",
    ),
    # ``providers.pl.prg``.
    "prg_query_counties": Text("PRG query (counties)", "zapytanie PRG (powiaty)"),
    "invalid_county_teryt": Text(
        "PRG WFS: invalid county TERYT code {code!r}",
        "PRG WFS: nieprawidłowy kod TERYT powiatu {code!r}",
    ),
    "response_not_xml": Text(
        "PRG WFS: response is not XML: {error}",
        "PRG WFS: odpowiedź nie jest XML: {error}",
    ),
    "service_error": Text(
        "PRG WFS: service error ({tag}): {text}",
        "PRG WFS: błąd usługi ({tag}): {text}",
    ),
    "no_2d_point_list": Text(
        "PRG WFS: no two-dimensional GML point list",
        "PRG WFS: brak dwuwymiarowej listy punktów GML",
    ),
    "invalid_point_list": Text(
        "PRG WFS: invalid GML point list",
        "PRG WFS: nieprawidłowa lista punktów GML",
    ),
    "polygon_no_exterior": Text(
        "PRG WFS: polygon without an exterior ring",
        "PRG WFS: wielokąt bez zewnętrznego pierścienia",
    ),
    "incomplete_returned": Text(
        "PRG WFS: incomplete response for {layer} (numberReturned={returned})",
        "PRG WFS: niepełna odpowiedź {layer} (numberReturned={returned})",
    ),
    "incomplete_matched": Text(
        "PRG WFS: incomplete response for {layer} (numberMatched={matched})",
        "PRG WFS: niepełna odpowiedź {layer} (numberMatched={matched})",
    ),
    "no_layer_geometry": Text(
        "PRG WFS: no geometry for {layer}",
        "PRG WFS: brak geometrii {layer}",
    ),
    "empty_multisurface": Text(
        "PRG WFS: empty MultiSurface geometry for {layer}",
        "PRG WFS: pusta geometria MultiSurface {layer}",
    ),
    "unknown_geometry": Text(
        "PRG WFS: unknown geometry for {layer}: {tag}",
        "PRG WFS: nieznana geometria {layer}: {tag}",
    ),
    "prg_query_layer": Text("PRG query ({layer})", "zapytanie PRG ({layer})"),
    "no_national_boundary": Text(
        "PRG WFS: no national boundary",
        "PRG WFS: brak granicy państwa",
    ),
    "inconsistent_response": Text(
        "PRG WFS: inconsistent response: numberReturned={returned_attr}, codes {found}",
        "PRG WFS: niespójna odpowiedź: numberReturned={returned_attr}, kodów {found}",
    ),
    "incomplete_county_list": Text(
        "PRG WFS: incomplete county list ({returned} of {matched}) - reduce the area",
        "PRG WFS: niepełna lista powiatów ({returned} z {matched}) - zmniejsz obszar",
    ),
    "unknown_county_count": Text("an unknown number", "nieznanej liczby"),
    # ``providers.pl.skorowidz``.
    "no_coverage_hints": Text("{text}. {hints:join(; )}", "{text}. {hints:join(; )}"),
    "record_no_https_url": Text(
        "Layer {layer}: skipped record without HTTPS URL",
        "Warstwa {layer}: pominięto rekord bez URL HTTPS",
    ),
    "invalid_sheet_code": Text(
        "Layer {layer}: invalid sheet code {code!r}",
        "Warstwa {layer}: nieprawidłowe godło {code!r}",
    ),
    "record_year_outside_partition": Text(
        "Layer {layer}: record {sheet} has year {record_year} outside the layer "
        "partition",
        "Warstwa {layer}: rekord {sheet} ma rok {record_year} poza partycją warstwy",
    ),
    "record_no_crs_resolution": Text(
        "Layer {layer}: record {sheet} without CRS or resolution - skipped",
        "Warstwa {layer}: rekord {sheet} bez układu lub rozdzielczości - pominięto",
    ),
    "ogc_exception_report": Text(
        "{description}: OGC exception report: {excerpt}",
        "{description}: raport wyjątku OGC: {excerpt}",
    ),
    "not_sheet_index_template": Text(
        "{description}: response is not a GUGiK sheet index template",
        "{description}: odpowiedź nie jest szablonem skorowidza GUGiK",
    ),
    "cached_no_coverage": Text(
        "No data for {sheet} (from metadata cache)",
        "Brak danych dla {sheet} (z cache metadanych)",
    ),
    "missing_index_endpoint": Text(
        "No sheet index endpoint for {product}, {variant}",
        "Brak endpointu skorowidza dla {product}, {variant}",
    ),
    "no_campaign": Text("No campaign for {sheet}", "Brak kampanii {sheet}"),
    "descendant_sheet_available": Text(
        "Available descendant {sheet} - use --scale {scale}",
        "Dostępny potomek {sheet} - użyj --scale {scale}",
    ),
    "index_other_system_hint": Text(
        "The sheet index has this area in PL-{system}: {sheet} ({scale}) - use this "
        "sheet code or {flags}",
        "Skorowidz ma ten obszar w PL-{system}: {sheet} ({scale}) - użyj tego godła "
        "lub {flags}",
    ),
    # ``providers.pl.skorowidz_wfs``.
    "incomplete_result": Text("the result would be incomplete", "wynik byłby niepełny"),
    "error_incomplete": Text("{error} - {incomplete}", "{error} - {incomplete}"),
    "wfs_exception_report": Text(
        "{description}: OGC exception report: {details} - {incomplete}",
        "{description}: raport wyjątku OGC: {details} - {incomplete}",
    ),
    "sheet_error": Text("{sheet}: {error}", "{sheet}: {error}"),
    "type_pattern_mismatch": Text(
        "Feature type {text} of family {layer_prefix} does not match the pattern "
        "<prefix><year> - NOT queried",
        "Typ obiektu {text} z rodziny {layer_prefix} nie pasuje do wzorca "
        "<prefiks><rok> - NIE odpytywany",
    ),
    "wfs_response_unreadable": Text(
        "{description}: WFS response unreadable: {error} - {incomplete}",
        "{description}: odpowiedź WFS nieczytelna: {error} - {incomplete}",
    ),
    "no_feature_types": Text(
        "{description}: no feature types {prefix}<year> - {incomplete}",
        "{description}: brak typów obiektów {prefix}<rok> - {incomplete}",
    ),
    "types_shown_label": Text(
        "{types_count} types {prefix}",
        "{types_count} typów {prefix}",
    ),
    "wfs_paging_loop": Text(
        "WFS {endpoint}: paging loop - {incomplete}",
        "WFS {endpoint}: pętla stronicowania - {incomplete}",
    ),
    "wfs_getfeature_page": Text(
        "WFS GetFeature {shown} (page {page})",
        "WFS GetFeature {shown} (strona {page})",
    ),
    "not_feature_collection": Text(
        "{description}: response is not a feature collection ({localname}) - "
        "{incomplete}",
        "{description}: odpowiedź nie jest kolekcją obiektów ({localname}) - "
        "{incomplete}",
    ),
    "number_returned_mismatch": Text(
        "{description}: numberReturned={returned!r}, features {found_count} - "
        "{incomplete}",
        "{description}: numberReturned={returned!r}, obiektów {found_count} - "
        "{incomplete}",
    ),
    "feature_repeated_page": Text(
        "{description}: feature {key_value} repeated from the previous page - server "
        "paging inconsistent - {incomplete}",
        "{description}: obiekt {key_value} powtórzony z poprzedniej strony - "
        "stronicowanie serwera niespójne - {incomplete}",
    ),
    "next_page_outside_service": Text(
        "{description}: next page outside the service ({following}) - {incomplete}",
        "{description}: strona next spoza usługi ({following}) - {incomplete}",
    ),
    "year_outside_partition": Text(
        "Layer {layer}: record {sheet} has year {year} outside the layer partition",
        "Warstwa {layer}: rekord {sheet} ma rok {year} poza partycją warstwy",
    ),
}
