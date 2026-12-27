# ADR-074: New sidecars have the names of the data model

**Date:** 2026-12-25
**Status:** Accepted
**Amends:** [ADR-072](0072-old-names-live-for-one-minor-release.md) (decision 6: the names in `request`; the time of the old names has ended), [ADR-067](0067-emodnet-bathymetry-and-coastline-of-the-european-seas.md) (the codes of LAT and MSL), [ADR-062](0062-camels-pl-catchments-and-gauging-stations.md) and [ADR-064](0064-provider-lines-of-gugik-soilgrids-and-cuzk.md) (where the lines stand)
**Standard:** Nogat DAT-1.1, DAT-1.2, DAT-2.3, DAT-2.4, DAT-3.1, DAT-5.1, DAT-5.2, DAT-6.1, DAT-7.2; AGI-4.1

**Context:** The ecosystem has one name for one thing. Kartograf's sidecars had others: the display name of a provider,
`version` for the provider's edition, `bbox_crs`, EPSG codes of a depth for the heights above LAT, the provider's lines as
one joined text, and a raster of heights named its horizontal system alone. Every reader learned the present names first.

**Options considered:**
- (a) `kartograf-meta/2`. Every reader would have to learn a second number for fields it already reads by both names -
  rejected.
- (b) The old names beside the new ones in every file. The files stay for good, so the old names would too - rejected.
- (c) New files with the present names alone, old files as they are, and one view of both (chosen).

**Decision:**
1. **A new sidecar** has the id of the provider (`GUGIK`, the second part of the dataset key), `release` and `crs` in
   `request`, the key of the system of heights (`LAT` and `MSL` by name, an EPSG code otherwise), moments with `Z`, and the
   lines in `attribution` and `terms_notice`. `license.attribution` stays, the same lines joined: a program that knows no
   arrays finds them there. The other documents have the same names.
2. **A stored file is never rewritten.** `Sidecar` gives both forms in the present names; its `request` also has `bbox_crs`
   and `version`, with the values of `crs` and `release`, for the programs that read them. `raw` is the file.
3. **A new raster of heights has both systems** as one compound CRS (`EPSG:2180+9651`): the cutouts of GUGiK and every
   GeoTIFF of ČÚZK. The cells stay. A program must take the horizontal part itself: `to_epsg()` gives nothing for a
   compound CRS. A raster fetched again by `--force` therefore becomes a new version once; no other command fetches it.
4. **Every document has a JSON Schema in the package** (`kartograf/schemas/`), written from the classes and their docstrings
   by `scripts/generate_schemas.py`. No schema closes its objects. That of the sidecar takes a file of either form.
5. **The old names of commands and options are gone,** with `kartograf.renames`, `keys` of `config show` and the plan file
   of `--check --plan`. `--bbox` needs `--crs`.

**Consequences:**
- EPSG gives HAT as a height (`EPSG:5872`), so its code is its key. MSL is not yet given with the years that define it:
  EMODnet does not say them.
- The day of the first release with these names begins the mixed store. Nothing is recomputed for it.
