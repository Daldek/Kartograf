# ADR-070: The GUI leaves Kartograf

**Date:** 2026-12-24
**Status:** Accepted
**Supersedes in part:** [ADR-063](0063-gui-plans-scripts-and-a-read-only-server.md): decision 9 with errata 3 and 4, and the
daily totals of decision 8
**Standard:** Nogat ECO-120 (Latarnik is the front of a public deployment: the GUIs and their users' data, over the
tools' servers), AGI-6.13, DEV-2.6

**Context:** ADR-063 gave Kartograf a page of plans and scripts, served by `kartograf gui serve` beside the API of
`kartograf server`. The page moved to Latarnik, which serves the pages of the tools of a deployment, counts their use,
limits their visitors and has one regulamin for all of them. Its page of Kartograf asks `kartograf server` with a client's key
(ADR-063 amendment 2). A second page here would be the same code maintained twice.

**Options considered:**
- (a) Keeping `gui serve` for one computer. Two pages with one purpose, each with its copy of the map, the form and the
  guide - rejected.
- (b) A deprecated `gui serve` that only names the new place. It serves nobody: a person finds the page at its
  address - rejected.
- (c) Removing it (chosen).

**Decision:**
1. **`gui serve`, `serve_gui`, `GuiServed` (`kartograf-gui/1`), `kartograf.gui` and the extra `gui` are removed**, with
   the page, its copies of Nogat's kit and of MapLibre, `site.json`, the regulamin, and the settings only the page read
   (`basemaps`, `basemap_mirrors`, `basemap_extra`, `[nogat.operator]`).
2. **`kartograf server` counts no use.** Its daily totals (`<data_dir>/kartograf/stats.jsonl`) were those of a public
   GUI (DEV-15.11). Behind a front it sees one client; the front counts the visitors.
3. **`[nogat.gui]` names no host of the server.** Its hosts are `localhost`, the loopback addresses, `--host` and
   `allowed_hosts`, as those of the ecosystem's other servers.
4. **What a page needs stays**: `commands schema --form`, `commands format` and `commands parse`, the detached plan,
   `script generate`, the Polish texts in `i18n`, and every route of the server.

**Consequences:** A person on one computer has the command line (`--check`, `script generate`), Python and MCP; a page
needs a Latarnik. A change of an option of `elevation download` or `imagery download`, or of the documents above, reaches
the page: Latarnik's tests hold its use of the catalog. The gate has no browser tests.
The release waits for no deployment: a public page served by `gui serve` works on with its installed version until its
owner puts Latarnik in its place.
