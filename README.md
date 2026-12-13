# Kartograf: spatial data for GIS and hydrology

Kartograf downloads official spatial data for GIS and hydrology work: elevation, imagery,
land cover, soils and boundaries in Poland and Czechia, state territories from five
other European countries' registers, and EMODnet sea data. It offers a command-line tool,
Python library and a browser page for planning downloads; a versioned store keeps files
with their source, CRS and licence.

## Installation

1. Install Python 3.12 or newer, Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).
   Kartograf is not published on PyPI.
2. Install the released CLI from its Git tag:

   ```bash
   uv tool install "kartograf @ git+https://github.com/Daldek/Kartograf.git@v0.12.0"
   ```

3. Check the installation:

   ```bash
   kartograf --version
   ```

   It should print `kartograf 0.12.0`. To use the browser page instead, install
   the GUI extra from the same tag with
   `uv tool install "kartograf[gui] @ git+https://github.com/Daldek/Kartograf.git@v0.12.0"`,
   then run `kartograf gui serve` and open `http://127.0.0.1:8065/`
   (or let the command open it). The page plans downloads; it does not fetch files.

## First use

```bash
# Inspect a sheet offline.
kartograf sheet parse N-34-139-C-a-3-1
# See what would be downloaded, without writing files.
kartograf elevation download --product nmt --sheet N-34-139-C-a-3-1 --resolution 1m --vertical-crs EVRF2007 --root ~/kartograf-data --check
# Download the sheet into a versioned store.
kartograf elevation download --product nmt --sheet N-34-139-C-a-3-1 --resolution 1m --vertical-crs EVRF2007 --root ~/kartograf-data
# Discover another command's options and allowed values.
kartograf commands schema --command "boundaries download"
```

The commands use the network for plans and downloads; `sheet parse` is offline.
The [user guide](docs/USAGE.md) covers data sources, formats, attribution,
settings, CLI, Python, MCP, and the [browser-page steps](docs/USAGE.md#116-the-gui-plans-and-scripts-in-a-browser-gui-serve).
For changes in this release and on develop see the [changelog](docs/CHANGELOG.md).
Licence: [MIT](LICENSE).
