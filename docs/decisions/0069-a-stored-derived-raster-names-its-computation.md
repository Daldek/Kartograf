# ADR-069: A stored derived raster names its computation and is reused only by the same one

**Date:** 2026-12-24
**Status:** Accepted
**Amends:** [ADR-036](../DECISIONS.md#adr-036-versioned-store) (D33) and [ADR-061](0061-hsg-from-the-least-permeable-layer.md) (decision 4): when an HSG version is reused
**Standard:** Nogat 1.12: CMP-2.9 (`computation_version`), DEV-10.1 (offline tests)

**Context:** An HSG raster is the one raster of the store that Kartograf computes. Its version was reused when the
SHA-256 of its inputs were the same. Erratum 1 of
[ADR-025](../DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit) corrected the
class limits in 0.8.2, but a raster stored before was returned again and again, also with `--force`: in a
national raster of the least permeable layer 71,987 of 20.4 million cells with data (0.35 %) stayed in B instead of C. Every later correction would have
missed the stored rasters in the same way, without a word.

**Options considered:**
- (a) Comparing `kartograf_version` of the sidecar. Every release would compute every raster again, although most
  releases do not touch the computation - rejected.
- (b) A list of the releases with a fault. It has to be kept by hand and says nothing of the next one - rejected.
- (c) A flag that forces the computation. The user has to know of the fault - rejected.
- (d) The version of the computation in the sidecar and in the match (chosen).

**Decision:**
1. **What is recorded.** The sidecar of an HSG raster (`calculate_hsg`, `hsg_from_rasters`) has
   `extra.computation_version`: `HSG_COMPUTATION_VERSION`, the version `soil hsg` publishes
   ([ADR-068](0068-true-areas-of-the-soil-groups.md)). One number serves both: a change of the statistics alone
   computes the rasters again too, which costs a local run and no download, and no second number can be forgotten.
2. **In the file too.** The GeoTIFF has the tags `COMPUTATION_VERSION` and `TEXTURE_TABLE`. A version of the store is its content; a
   raster whose cells did not change would otherwise be the old version, with its old sidecar, and be computed on
   every run.
3. **The match.** A stored version is reused when its inputs, its computation and its texture table are the ones of the call. A
   sidecar without the version (every release up to 0.14.1) does not match: which of them are right cannot be told
   from the sidecar, and one computation settles it.
4. **An older raster is named.** The notice `older_computation` gives its path, its version and the current one:
   `info` when it is computed again (`calculate_hsg`, and `check_hsg`, whose plan has the position as `missing`),
   `warning` when a plan leaves the position out and the old raster is kept.
5. **The texture table is Hydrolog's.** The group of a USDA texture class is Hydrolog's table `texture_hsg`
   (its module `hydrolog.texture`). Kartograf does not
   depend on Hydrolog, so it keeps the data file (`_data/texture_hsg.csv`, no longer a dict and a second array in
   code) with Hydrolog's version of it, `TEXTURE_HSG_VERSION`. `tests/unit/test_texture_table.py` compares both
   with a frozen copy that names Hydrolog's commit. The sidecar has `extra.texture_table`, `texture_hsg/1`: a new
   version of the table computes the stored rasters again. The groups do not change: loam, silt loam and silt are B.
   A class outside the twelve is refused; it was B.
6. The old version stays in `versions/`: a version is never changed or deleted by a download.

**Erratum 1 (2026-12-24):** the table of decision 5 is Hydrolog's version 2 (`texture_hsg/2`), in which loam, silt
loam and silt are C ([ADR-025](../DECISIONS.md#adr-025-texture---hsg-mapping-and-the-canonical-usda-triangle-070-audit), erratum 3), and `HSG_COMPUTATION_VERSION` is 3. The match works as decided: a raster
made with version 1 is named by `older_computation` and computed again.

**Consequences:** The first `soil hsg` of every area after the upgrade computes its raster once more and stores a new
version; the standard path links to it. Consumers that pinned the SHA-256 of an HSG raster see a new version.
