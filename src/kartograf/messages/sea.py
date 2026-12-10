"""Messages of the sea products (``download.sea``, ``sources.sea``; ADR-067)."""

from kartograf.messages import Text

MESSAGES = {
    "product_required": Text(
        "--product is required: {choices}",
        "--product jest wymagane: {choices}",
    ),
    "unknown_product": Text(
        "--product {product}: sea download has {choices}",
        "--product {product}: sea download ma {choices}",
    ),
    "one_selection": Text(
        "Give exactly one of {flags} (--product {product})",
        "Podaj dokładnie jedno z {flags} (--product {product})",
    ),
    "selection_not_for_product": Text(
        "{flag} does not select a file of --product {product}; it takes {flags}",
        "{flag} nie wybiera pliku --product {product}; ten produkt przyjmuje {flags}",
    ),
    "format_not_for_product": Text(
        "--format applies only to --product bathymetry: --product {product} is "
        "published in one format",
        "--format dotyczy tylko --product bathymetry: --product {product} ma jeden "
        "format publikacji",
    ),
    "dataset_bathymetry": Text(
        "EMODnet's DTM",
        "DTM EMODnet",
    ),
    "dataset_coastline": Text(
        "EMODnet's coastline",
        "Linia brzegowa EMODnet",
    ),
    "unknown_version": Text(
        "--version {version}: {dataset} has no release Kartograf knows under this "
        "version (--product {product}); it reads {versions}. A newer release is read "
        "by the Kartograf release that adds it after checking its layout",
        "--version {version}: {dataset} nie ma wydania o tej wersji znanego "
        "Kartografowi (--product {product}); czytane są {versions}. Nowsze wydanie "
        "czyta wydanie Kartografa, które je dodaje po sprawdzeniu jego układu",
    ),
    "refused_version": Text(
        "--version {version}: {dataset} {version} (https://doi.org/{doi}) is not "
        "read: {refusal}; Kartograf reads {versions}",
        "--version {version}: {dataset} {version} (https://doi.org/{doi}) nie jest "
        "czytane: {refusal}; Kartograf czyta {versions}",
    ),
    "coastline_2024_refusal": Text(
        "its only download is one ZIP of 2.6 GB whose inner archives are compressed, "
        "so no range request reads the coastline of one level (the 2022 release keeps "
        "each level stored)",
        "jego jedyny plik do pobrania to ZIP 2,6 GB, którego wewnętrzne archiwa są "
        "skompresowane, więc żadne zapytanie o zakres nie czyta linii jednego poziomu "
        "(wydanie 2022 przechowuje każdy poziom bez kompresji)",
    ),
    "vertical_crs_required": Text(
        "--vertical-crs is required: {values} (--product {product})",
        "--vertical-crs jest wymagane: {values} (--product {product})",
    ),
    "unknown_vertical_crs": Text(
        "--vertical-crs {value}: --product {product} has {values}",
        "--vertical-crs {value}: --product {product} ma {values}",
    ),
    "bbox_type": Text(
        "--bbox must be a BBox with its CRS, got {kind}",
        "--bbox musi być BBox z układem, otrzymano {kind}",
    ),
    "geometry_type": Text(
        "--geometry must be the path of a geometry file, got {kind}",
        "--geometry musi być ścieżką pliku geometrii, otrzymano {kind}",
    ),
    "cutout_lat_only": Text(
        "--vertical-crs {value}: a cutout of an area is LAT, the reference of "
        "EMODnet's grid on ERDDAP; MSL is published as the ESRI ASCII tiles only "
        "(--tile with --vertical-crs MSL --format ASC)",
        "--vertical-crs {value}: wycinek obszaru jest w LAT, układzie siatki EMODnet "
        "w ERDDAP; MSL jest publikowany tylko jako kafle ESRI ASCII (--tile z "
        "--vertical-crs MSL --format ASC)",
    ),
    "cutout_format": Text(
        "--format {value}: a cutout of an area is NETCDF (every layer of the DTM); "
        "other formats are those of the published tiles (--tile)",
        "--format {value}: wycinek obszaru to NETCDF (wszystkie warstwy DTM); inne "
        "formaty mają opublikowane kafle (--tile)",
    ),
    "outside_extent": Text(
        "The area {west}..{east} E, {south}..{north} N is not within the grid of "
        "EMODnet's DTM of the European seas (36 W to 43 E, 15 N to 90 N): give an "
        "area within it",
        "Obszar {west}..{east} E, {south}..{north} N nie leży w siatce DTM EMODnet "
        "mórz Europy (36 W do 43 E, 15 N do 90 N): podaj obszar wewnątrz niej",
    ),
    "cutout_too_large": Text(
        "A cutout of {cells} cells ({size_text}) is over the limit of {limit} cells: "
        "give a smaller area or download its tiles with --tile ({tiles})",
        "Wycinek {cells} komórek ({size_text}) przekracza limit {limit} komórek: podaj "
        "mniejszy obszar albo pobierz jego kafle przez --tile ({tiles})",
    ),
    "unknown_tile": Text(
        "--tile {value}: DTM {version} has the tiles {tiles} (rows A-H from 90 N, "
        "columns 1-8 from 36 W)",
        "--tile {value}: DTM {version} ma kafle {tiles} (wiersze A-H od 90 N, kolumny "
        "1-8 od 36 W)",
    ),
    "tile_format_required": Text(
        "--format is required for a tile in {vertical_crs}: {formats}",
        "--format jest wymagane dla kafla w {vertical_crs}: {formats}",
    ),
    "unknown_format": Text(
        "--format {value}: a tile in {vertical_crs} is published as {formats}",
        "--format {value}: kafel w {vertical_crs} jest publikowany jako {formats}",
    ),
    "unknown_region": Text(
        "--region {value}: the coastline {version} covers {regions}",
        "--region {value}: linia brzegowa {version} obejmuje {regions}",
    ),
    "erddap_not_netcdf": Text(
        "{url}: ERDDAP answered {content_type} instead of NetCDF: {text}",
        "{url}: ERDDAP odpowiedział {content_type} zamiast NetCDF: {text}",
    ),
    "not_netcdf": Text(
        "{url}: the answer is not a NetCDF-3 file",
        "{url}: odpowiedź nie jest plikiem NetCDF-3",
    ),
    "cutout_grid": Text(
        "{url}: the NetCDF holds {columns} x {rows} cells, not the {expected_columns} "
        "x {expected_rows} asked for",
        "{url}: NetCDF ma {columns} x {rows} komórek, nie zamówione "
        "{expected_columns} x {expected_rows}",
    ),
    "not_zip": Text(
        "{url}: the tile is not a ZIP",
        "{url}: kafel nie jest plikiem ZIP",
    ),
    "tile_member": Text(
        "{url}: the ZIP holds no {extension} file ({members})",
        "{url}: ZIP nie zawiera pliku {extension} ({members})",
    ),
    "layout_hint": Text(
        "a release of another layout is read by the Kartograf release that checked "
        "it; the release: https://doi.org/{doi}",
        "wydanie o innym układzie czyta wydanie Kartografa, które je sprawdziło; "
        "wydanie: https://doi.org/{doi}",
    ),
    "zip_length": Text(
        "EMODnet's coastline {version}: the ZIP {url} has {length} bytes, not the "
        "{expected} of the release Kartograf knows - another layout, nothing written",
        "Linia brzegowa EMODnet {version}: ZIP {url} ma {length} bajtów, nie "
        "{expected} wydania znanego Kartografowi - inny układ, nic nie zapisano",
    ),
    "member_missing": Text(
        "EMODnet's coastline {version}: {count} members of the ZIP are named "
        "{member} instead of one - another layout, nothing written",
        "Linia brzegowa EMODnet {version}: {count} członków ZIP ma nazwę {member} "
        "zamiast jednego - inny układ, nic nie zapisano",
    ),
    "member_differs": Text(
        "EMODnet's coastline {version}: {member} has {size} bytes with CRC {crc32}, "
        "not the {expected_size} bytes with CRC {expected_crc32} of the release "
        "Kartograf knows - another file, nothing written",
        "Linia brzegowa EMODnet {version}: {member} ma {size} bajtów z CRC {crc32}, "
        "nie {expected_size} bajtów z CRC {expected_crc32} wydania znanego "
        "Kartografowi - inny plik, nic nie zapisano",
    ),
    "member_method": Text(
        "EMODnet's coastline {version}: {member} is packed by method {method} or "
        "encrypted - another layout, nothing written",
        "Linia brzegowa EMODnet {version}: {member} jest spakowany metodą {method} "
        "albo zaszyfrowany - inny układ, nic nie zapisano",
    ),
    "member_size": Text(
        "EMODnet's coastline {version} in {vertical_crs}: the member {member} "
        "({size_text}, {transfer} to transfer) of the ZIP {url} ({zip_size}) is read "
        "by range requests",
        "Linia brzegowa EMODnet {version} w {vertical_crs}: członek {member} "
        "({size_text}, {transfer} do przesłania) ZIP {url} ({zip_size}) jest czytany "
        "zapytaniami o zakres",
    ),
    "tile_size": Text(
        "EMODnet's DTM {version}: the tile {tile} ({format}, {vertical_crs}) is "
        "{size_text}, from {url}",
        "DTM EMODnet {version}: kafel {tile} ({format}, {vertical_crs}) ma "
        "{size_text}, z {url}",
    ),
    "cutout_size": Text(
        "EMODnet's DTM {version}: a cutout of {columns} x {rows} cells ({size_text}) "
        "from the ERDDAP grid {erddap}",
        "DTM EMODnet {version}: wycinek {columns} x {rows} komórek ({size_text}) z "
        "siatki ERDDAP {erddap}",
    ),
    "reference_bathymetry_lat": Text(
        "Elevations in metres relative to the Lowest Astronomical Tide (LAT), "
        "negative below it, as EMODnet publishes the DTM (EPSG:5861 is LAT as a "
        "depth). Its source grids keep the datum each provider states: in the Baltic "
        "mostly the Baltic Sea Chart Datum 2000, close to mean sea level (ADR-067)",
        "Wysokości w metrach względem najniższego pływu astronomicznego (LAT), "
        "ujemne poniżej niego, jak EMODnet publikuje DTM (EPSG:5861 to LAT jako "
        "głębokość). Siatki źródłowe zachowują układ podany przez dostawcę: na "
        "Bałtyku głównie Baltic Sea Chart Datum 2000, bliski średniemu poziomowi "
        "morza (ADR-067)",
    ),
    "reference_bathymetry_msl": Text(
        "Elevations in metres relative to mean sea level (MSL), negative below it: "
        "EMODnet added the LAT-MSL difference of Deltares' GTSM tide model to its LAT "
        "grid (ESRI ASCII tiles only); where the datum of a source grid was not LAT, "
        "as in most of the Baltic, the difference was added to data that were not "
        "LAT (ADR-067)",
        "Wysokości w metrach względem średniego poziomu morza (MSL), ujemne poniżej "
        "niego: EMODnet dodał do swojej siatki w LAT różnicę LAT-MSL z modelu pływów "
        "GTSM Deltares (tylko kafle ESRI ASCII); gdzie siatka źródłowa nie była w "
        "LAT, jak na większości Bałtyku, różnicę dodano do danych, które nie były w "
        "LAT (ADR-067)",
    ),
    "reference_coastline_lat": Text(
        "The coastline at the level of the Lowest Astronomical Tide (LAT), derived "
        "by Deltares from satellite images and the GTSM tide model",
        "Linia brzegowa na poziomie najniższego pływu astronomicznego (LAT), "
        "wyznaczona przez Deltares z obrazów satelitarnych i modelu pływów GTSM",
    ),
    "reference_coastline_msl": Text(
        "The coastline at mean sea level (MSL), derived by Deltares from satellite "
        "images and the GTSM tide model",
        "Linia brzegowa na średnim poziomie morza (MSL), wyznaczona przez Deltares z "
        "obrazów satelitarnych i modelu pływów GTSM",
    ),
    "reference_coastline_hat": Text(
        "The coastline at the level of the Highest Astronomical Tide (HAT), derived "
        "by Deltares from satellite images and the GTSM tide model",
        "Linia brzegowa na poziomie najwyższego pływu astronomicznego (HAT), "
        "wyznaczona przez Deltares z obrazów satelitarnych i modelu pływów GTSM",
    ),
}
