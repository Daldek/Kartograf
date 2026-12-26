# ADR-078: The calls a download takes are rows on the page of a form

**Date:** 2026-12-26
**Status:** Accepted; extends [ADR-063](0063-gui-plans-scripts-and-a-read-only-server.md) (decision 1: the rules among the options as fields)
**Standard:** Nogat: AGI-2.3 (the options of a command as data), DOC-1.7 (the size of a page)

**Context:** A form that asks one question after another must know which values go together before it offers them.
`commands schema` gives each option its values and the rules between two options (`requires`, `applies_to`), but not that
a Polish cutout has a cell of 1 m alone, that Czech heights of a rectangle come only as a cutout, that the 100 m grid has
no height system and no years, or that `country=auto` refuses years for point clouds. Those were sentences in the
descriptions and errors of a call, so a page kept its own table of them and a test that compared it with Kartograf.

**Options considered:**
- (a) More rules of the kind there is (`applies_to`, `excludes`). They speak of two options at a time; the variants are
  relations of four or five.
- (b) JSON Schema with `oneOf` branches. The same content several times longer, and a form would have to solve it.
- (c) The variant registry as it is (`list-sources` has most of it). It does not know the cutouts, the years or what
  `auto` does, and it names channels, not calls.
- (d) Rows of values that go together, any with any (chosen).

**Decision:**
1. The page of a form (`commands schema --form`) of `elevation download` and `imagery download` has `combinations`: rows with
   `product`, `country`, `area`, `sheets`, `options` (one value of each, any with any) and `optional` (what may be added).
   An option another row names and this one does not is no part of the calls of the row.
2. The rows are read from the variant registry and the choices of the cutouts (`catalog/combinations.py`), not written
   by hand; which options a kind of call takes is stated there once.
3. They are on the page of a form only: the default page has 20,000 characters, of which `elevation download` uses
   17,400, and an agent has the check of a call.
4. `country=auto` has no rows of its own: a call follows a row of each country.
5. An option that takes a value for each country has `per_country: true`, on both pages.

**Consequences:**
- `tests/contract/test_combinations.py` compares the rows with `validate_command`: every call of a row is taken, with the
  options of `optional` and no other choice, and no call that differs in one value is taken unless another row has it.
- The rows say what a command takes, not what exists in an area: that is the availability report.
- `kartograf-commands/1` grows by two keys; the Nogat schema of the document allows them and does not name them yet.
- The other data commands have few options that depend on each other, which their rules say; they have no rows.
