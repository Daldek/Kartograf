# Kartograf: official spatial data for GIS and hydrology

## What it is

Kartograf downloads official spatial data for GIS and hydrology work: elevation models and point clouds, orthophotos, land cover, soils, boundaries, cadastre, water networks and other data of Poland and Czechia, state territories from the registers of five other European countries, and EMODnet's sea bathymetry and coastline. It keeps every download in a versioned store with its source, CRS and licence, or writes plain files. It offers a command line, a Python library, an MCP server and a read-only HTTP server that plans downloads and writes scripts for them. It is for GIS analysts, hydrologists, developers of hydrological tools and AI agents.

## Installation

Prerequisites: Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv tool install "kartograf @ git+https://github.com/Daldek/Kartograf.git@v0.17.0"
```

Check: `kartograf --version`.

## First use

```bash
# Inspect a sheet offline.
kartograf sheet parse --sheet N-34-139-C-a-3-1
# See what would be downloaded, without writing files.
kartograf elevation download --product nmt --sheet N-34-139-C-a-3-1 --resolution 1m --vertical-crs EVRF2007 --root ~/kartograf-data --check
# Download the sheet into a versioned store.
kartograf elevation download --product nmt --sheet N-34-139-C-a-3-1 --resolution 1m --vertical-crs EVRF2007 --root ~/kartograf-data
# Discover another command's options and allowed values.
kartograf commands schema --command "boundaries download"
```

Kartograf has no web page of its own: its page, on which a person marks an area on a map and takes away a command or a script, is served by Latarnik, the front of a deployment of the Nogat tools ([where the page is](https://github.com/Daldek/Kartograf/blob/main/docs/USAGE.md#116-the-page-plans-and-scripts-in-a-browser)).

## More

- [User guide](https://github.com/Daldek/Kartograf/blob/main/docs/USAGE.md): data sources, formats, attribution, settings, CLI, Python, MCP and HTTP.
- [Changelog](https://github.com/Daldek/Kartograf/blob/main/docs/CHANGELOG.md).
- [Licence](https://github.com/Daldek/Kartograf/blob/main/LICENSE).

MIT licence · Author: [Piotr de Bever](https://www.linkedin.com/in/piotr-de-bever/)
