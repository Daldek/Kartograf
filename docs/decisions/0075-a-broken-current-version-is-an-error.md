# ADR-075: A broken current version is an error, a copy of a store is not written, and every request names Kartograf

**Date:** 2026-12-25
**Status:** Accepted
**Amends:** [ADR-036](../DECISIONS.md#adr-036-versioned-store) (D5: the default mode; a broken version), [ADR-045](../DECISIONS.md#adr-045-public-store-reading-api-for-archiwista) (`current_version`, `StoreEntry.current`), [ADR-054](0054-data-output-plain-mode-store-and-default-root.md) (what a write refuses)
**Standard:** Nogat DAT-8.1, DAT-8.2, DAT-9.3, DEV-13.2

**Context:** A version whose sidecar could not be read was skipped with a line in the log, so a command went on with an older
one and nobody saw it. The link at the standard path was believed, not checked. A copy of a store on another host could be
written like the store itself. SoilGrids, CORINE and the ImageServer of ČÚZK were asked under the name of a Python library,
and a provider that asked for an hour's pause was asked again after a minute.

**Options considered:**
- (a) Hash the current version before use. A sheet has tens of megabytes and an LAZ tile hundreds, and a command reads
  hundreds of them - rejected; the size is compared, which costs nothing.
- (b) Any broken version of a file is an error. An old one that nobody uses would stop the work - rejected.
- (c) A broken version counts when it may be the current one (chosen).

**Decision:**
1. **The current version** is the newest by the date of its label, then by the moment of its download. The link is set to it
   (also when an interrupted run left it on an earlier download of the same campaign) and is never asked for it.
2. **A broken version** (no data file, no sidecar, a sidecar that cannot be read or is that of other bytes, a file of another
   size) is the current one when the date of its label is not older than that of the newest valid version. Its order within a
   day cannot be known. Then the file is `data_error`, reason `broken_version`, with the directory and what is wrong; a sheet
   or a file of a list fails alone, a dataset read out of one release (CAMELS-PL, EMODnet) as a whole. A broken version of a campaign the command asks for counts too, whatever its date. An
   older one is skipped with a warning, as before.
3. **Data without a sidecar for less than a minute** are a version being written by another process, not a broken one.
4. **Kartograf repairs nothing on its own.** The operator restores the directory, or deletes it and runs the command again, or
   asks for the file with `--force` or `--upgrade`. Those fetch it: bytes of the sum in the name of the directory take the
   place of the damaged ones, with a new sidecar, and the version is `new`. Until the sidecar stands the version stays
   broken. Data without any sidecar are never replaced by other bytes, since another program may have put them there. A file
   that Kartograf computes from the store (HSG, the layers of an archive) is computed again.
5. **`store list` says which entry is current** and whether the link holds it; `current_version` is the same answer in the
   library. `iter_store` reads one directory at a time and leaves it open.
6. **`kartograf-replica.json` in a root** makes it a read-only copy, whatever the file holds, a link to nothing too. Every write and `store init`
   refuse it before any request (`conflict`, `replica`), a plan lists the conflict, reads do not mind. No command writes the file.
7. **Every request to a provider** goes out as `kartograf/<version> (+https://github.com/Daldek/Kartograf)`. Nogat's
   `nogat_http.py` decides what is sent again: 408 too, and nothing after a `Retry-After` of more than a minute.

**Consequences:**
- A copy needs the marker of the store beside that of the copy to be read as a store by `store_state`.
- A push that mirrors a store with deletion must leave `kartograf-replica.json` out, or it removes it.
