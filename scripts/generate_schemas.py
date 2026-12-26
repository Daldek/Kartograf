"""Generate ``src/kartograf/schemas/``: the JSON Schema of every document (AGI-4.1).

A document is a dataclass (``kartograf.serialization.Document``): its keys, their types
and their descriptions are the annotations and the docstrings of the code, so the
schema is written from them. The sidecar (``kartograf-meta/1``) is written from
``ResultMetadata``, and what only an older file has is added here; the marker of a store
has no class and stands here whole. No schema closes its objects (DAT-6.1). Documents
of Nogat's own schemas (the envelope, an error, the catalog) are left out. A test
(``tests/contract/test_schemas.py``) compares the files with this output.

Usage::

    uv run scripts/generate_schemas.py            # write the files
    uv run scripts/generate_schemas.py --check    # fail when a file is stale
"""

import argparse
import dataclasses
import importlib
import inspect
import json
import pkgutil
import re
import sys
import types
import typing
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "src" / "kartograf" / "schemas"
BASE = "https://raw.githubusercontent.com/Daldek/Kartograf/main/src/kartograf/schemas"
NOGATS = {
    "kartograf-command-list/1",
    "kartograf-commands/1",
    "kartograf-error/1",
    "kartograf-result/1",
}
_TEXT = {"type": "string"}
_MOMENT = {"type": "string", "format": "date-time"}
_NULL = {"type": "null"}
_NUMBER_OR_NULL = {"type": ["number", "null"]}
_LINES = {"type": "array", "items": _TEXT}


def file_name(schema: str) -> str:
    """Return the file of a schema id: ``kartograf-plan-1.schema.json``."""
    return f"{schema.replace('/', '-')}.schema.json"


# --- the texts of a class -------------------------------------------------------------


def _prose(lines: list[str]) -> str:
    """Return lines of a docstring as one text, without markup and references."""
    text = re.sub(r"`{1,2}([^`]+)`{1,2}", r"\1", " ".join(" ".join(lines).split()))
    return re.sub(
        r" \((?:[^()]*?)(?:ADR-|ARCHITECTURE|spec |kartograf-)[^()]*\)", "", text
    )


def _summary(cls: type) -> str:
    """Return the first paragraph of the docstring of a class."""
    return _prose((inspect.getdoc(cls) or "").split("\n\n", 1)[0].splitlines())


def _attributes(cls: type) -> dict[str, str]:
    """Return the texts of the section ``Attributes`` of a docstring by name."""
    doc = inspect.getdoc(cls) or ""
    _, found, section = doc.partition("Attributes\n----------\n")
    texts: dict[str, list[str]] = {}
    names: list[str] = []
    for line in section.splitlines() if found else ():
        if re.match(r"-{3,}$", line):
            break
        if line[:1].strip():
            head = line.partition(" : ")[0]
            names = [name.strip() for name in head.split(",")]
        elif line.strip():
            for name in names:
                texts.setdefault(name, []).append(line.strip())
    return {name: _prose(lines) for name, lines in texts.items()}


# --- the types ------------------------------------------------------------------------


class _Schema:
    """The schema of one document: its keys, and ``$defs`` of the types it holds."""

    def __init__(self, names: Mapping[str, Any]) -> None:
        self.names = names
        self.defs: dict[str, Any] = {}

    def hints(self, cls: type) -> dict[str, Any]:
        """Return the types of the fields and the properties of a class."""
        known = {**self.names, **vars(sys.modules[cls.__module__])}
        hints = typing.get_type_hints(cls, globalns=known)
        for name, value in inspect.getmembers(cls):
            if isinstance(value, property) and value.fget is not None:
                hints[name] = typing.get_type_hints(value.fget, globalns=known).get(
                    "return", Any
                )
        return hints

    def of(self, hint: Any) -> dict[str, Any]:
        """Return the schema of a type, by the rules of ``serialization.encode``."""
        if isinstance(hint, typing.TypeAliasType):
            hint = hint.__value__
        if isinstance(hint, typing.TypeVar) or hint in (Any, object):
            return {}
        origin, args = typing.get_origin(hint), typing.get_args(hint)
        if origin is typing.Literal:
            return {"enum": list(args)}
        if origin in (typing.Union, types.UnionType):
            return either([self.of(arg) for arg in args])
        if origin in (tuple, list, frozenset, set):
            if origin is tuple and args[-1:] != (Ellipsis,):
                items = either([self.of(arg) for arg in args])
                return {
                    "type": "array",
                    "items": items,
                    "minItems": len(args),
                    "maxItems": len(args),
                }
            return {"type": "array", "items": self.of(args[0])}
        if origin is not None and issubclass(origin, Mapping):
            values = self.of(args[1])
            return {"type": "object"} | (
                {"additionalProperties": values} if values else {}
            )
        for kinds, schema in (
            ((bool,), {"type": "boolean"}),
            ((int,), {"type": "integer"}),
            ((float,), {"type": "number"}),
            ((datetime,), _MOMENT),
            ((str, Path), _TEXT),
            ((type(None),), _NULL),
            ((dict,), {"type": "object"}),
        ):
            if hint in kinds:
                return dict(schema)
        if dataclasses.is_dataclass(hint) or hint.__name__ in _ENCODED:
            return self.reference(hint)
        raise TypeError(f"no schema for {hint!r}")

    def reference(self, cls: type) -> dict[str, Any]:
        """Return a reference to the type ``cls``, which is written into ``$defs``."""
        name = cls.__name__
        if name not in self.defs:
            self.defs[name] = {}  # a type may hold itself
            own = _ENCODED.get(name)
            self.defs[name] = own(self, cls) if own else self.object(cls)
        return {"$ref": f"#/$defs/{name}"}

    def object(self, cls: type) -> dict[str, Any]:
        """Return the schema of a dataclass, every field of it."""
        keys = [f.name for f in dataclasses.fields(cls) if f.metadata.get("json", True)]
        omitted = {"raw"} if (cls.__name__, self.names["_doc"]) in _OMITTED else set()
        return self.keys(cls, [key for key in keys if key not in omitted])

    def keys(self, cls: type, keys: list[str]) -> dict[str, Any]:
        """Return the schema of an object with ``keys`` of ``cls``, all required."""
        hints, texts = self.hints(cls), _attributes(cls)
        properties = {}
        for key in keys:
            schema = self.of(hints[key])
            if key.endswith("_at") and schema == _TEXT:
                schema = dict(_MOMENT)
            if key in texts:
                schema = {**schema, "description": texts[key]}
            properties[key] = schema
        return {
            "type": "object",
            "description": _summary(cls),
            "required": keys,
            "properties": properties,
        }


_OMITTED = {("Sidecar", "kartograf-store-entries/1")}
"""The types that a document writes without their field ``raw``."""


def either(schemas: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the schema of any of ``schemas``."""
    flat: list[dict[str, Any]] = []
    for schema in schemas:
        kinds = schema.get("type")
        alone = isinstance(kinds, list) and len(schema) == 1
        ones = [{"type": kind} for kind in kinds] if alone else [schema]
        for one in schema.get("anyOf", ones):
            if one not in flat:
                flat.append(one)
    if {} in flat:
        return {}
    if len(flat) == 1:
        return flat[0]
    if all(set(one) == {"type"} and isinstance(one["type"], str) for one in flat):
        return {"type": [one["type"] for one in flat]}
    return {"anyOf": flat}


# --- the types with a form of their own (``__json__``) --------------------------------


def _bbox(schema: _Schema, cls: type) -> dict[str, Any]:
    return {
        "type": "object",
        "description": "A box: min_x, min_y, max_x, max_y, x east and y north.",
        "required": ["bbox", "crs"],
        "properties": {
            "bbox": {
                "type": "array",
                "items": {"type": "number"},
                "minItems": 4,
                "maxItems": 4,
            },
            "crs": _TEXT,
        },
    }


def _optional(*keys: str) -> Any:
    """Return the form of a type that leaves out ``keys`` without a value."""

    def form(schema: _Schema, cls: type) -> dict[str, Any]:
        document = schema.object(cls)
        document["required"] = [k for k in document["required"] if k not in keys]
        return document

    return form


def _notice(schema: _Schema, cls: type) -> dict[str, Any]:
    document = schema.object(cls)
    document["properties"]["i18n"] = {
        "type": "object",
        "additionalProperties": _TEXT,
        "description": "The message in the other languages, by their codes.",
    }
    return document


def _unit_file(schema: _Schema, cls: type) -> dict[str, Any]:
    from kartograf.download.fetch import VersionedFile

    file = schema.object(VersionedFile)["properties"]
    statuses = [s for s in file["status"]["enum"] if s not in ("local", "reused")]
    properties = {
        "unit": _TEXT,
        "country": _TEXT,
        **{key: file[key] for key in ("path", "size_bytes", "sha256")},
        "status": {"enum": statuses},
        **{
            key: file[key]
            for key in ("label", "version_path", "newer", "unverified", "same_as")
        },
    }
    return {
        "type": "object",
        "description": "One file of the request; a file of the store has label and "
        "version_path too.",
        "required": ["unit", "country", "path", "size_bytes", "sha256", "status"],
        "properties": properties,
    }


def _tile(schema: _Schema, cls: type) -> dict[str, Any]:
    document = schema.object(cls)
    for key in ("min_x", "min_y", "max_x", "max_y"):
        document["properties"][key]["type"] = _NUMBER_OR_NULL["type"]
    document["required"].remove("survey_work_id")  # added: see `_ENCODED`
    return document


_ENCODED = {
    "BBox": _bbox,
    "LazTile": _tile,
    "Notice": _notice,
    "ResultItem": _optional("code", "reason", "message"),
    # Added to a document of the same number: that of an older release lacks it.
    "SegmentInfo": _optional("name_pl"),
    "StoreEntry": _optional("current"),
    "UnitFile": _unit_file,
}

_ADDED = {
    "kartograf-download/1": ("area_method",),
    "kartograf-plan/1": ("failed",),
    "kartograf-store-overview/1": ("replica", "notices"),
}
"""The keys of a document that one of an older release lacks."""


# --- the documents --------------------------------------------------------------------


def _head(schema: str, description: str) -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"{BASE}/{file_name(schema)}",
        "title": schema,
        "description": f"{description} Unknown fields are allowed.",
    }


def _document(
    schema: str, classes: tuple[type, ...], names: Mapping[str, Any]
) -> dict[str, Any]:
    """Return the schema of a document that any of ``classes`` writes."""
    writer = _Schema({**names, "_doc": schema})
    merged: dict[str, list[dict[str, Any]]] = {}
    texts: dict[str, str] = {}
    for cls in classes:
        hints, own = writer.hints(cls), _attributes(cls)
        keys = cls.JSON_KEYS or [  # type: ignore[attr-defined]
            f.name for f in dataclasses.fields(cls) if f.metadata.get("json", True)
        ]
        fill = cls.JSON_FILL  # type: ignore[attr-defined]
        for key in keys:
            if key in hints:
                found = writer.of(hints[key])
                if key.endswith("_at") and found == _TEXT:
                    found = dict(_MOMENT)
                merged.setdefault(key, []).append(found)
                if key in own:
                    texts.setdefault(key, own[key])
            elif fill[key] is None:
                merged.setdefault(key, []).append(_NULL)
            elif fill[key] == ():
                merged.setdefault(key, [])
            else:
                merged.setdefault(key, []).append({"const": fill[key]})
    properties: dict[str, Any] = {"schema": {"const": schema}}
    for key, found in merged.items():
        properties[key] = either(found) if found else {"type": "array"}
        if key in texts:
            properties[key] = {**properties[key], "description": texts[key]}
    return {
        **_head(schema, _summary(classes[0])),
        "type": "object",
        "required": [key for key in properties if key not in _ADDED.get(schema, ())],
        "properties": properties,
        **({"$defs": dict(sorted(writer.defs.items()))} if writer.defs else {}),
    }


def _meta(names: Mapping[str, Any]) -> dict[str, Any]:
    """Return the schema of a sidecar, of today and of an older Kartograf."""
    from kartograf.sources.sidecar import ResultMetadata

    schema = "kartograf-meta/1"
    writer = _Schema({**names, "_doc": schema})
    properties = writer.object(ResultMetadata)["properties"]
    old = "The name of Kartograf 0.17 and older for "
    texts = {
        "provider": "The id of the provider: GUGIK. An older file has its name.",
        "vertical_crs": "The key of the system of the heights: an EPSG code, LAT or "
        "MSL. An older file has EPSG:5861 and EPSG:5714 for the last two.",
        "attribution": "The lines of the provider. An older file has them in "
        "license.attribution alone.",
        "terms_notice": "The lines with the terms of the provider.",
        "sha256": "The SHA-256 of the data file.",
        "size_bytes": "The size of the data file.",
    }
    for key, text in texts.items():
        properties[key] = {**properties[key], "description": text}
    box = _bbox(writer, dict)["properties"]
    properties["request"] = {
        "type": "object",
        "description": "The request that gave the file, in the options of its command.",
        "properties": {
            "sheet": _TEXT,
            **box,
            "release": {**_TEXT, "description": "The provider's edition of the data."},
            "bbox_crs": {**_TEXT, "deprecated": True, "description": f"{old}crs."},
            "version": {**_TEXT, "deprecated": True, "description": f"{old}release."},
        },
    }
    properties["license"] = {
        "type": "object",
        "properties": {
            "id": _TEXT,
            "attribution": {
                **_TEXT,
                "description": "The lines of attribution and terms_notice, joined.",
            },
            "url": _TEXT,
        },
    }
    properties["schema"] = {"const": schema}
    return {
        **_head(
            schema,
            "The sidecar <file>.meta.json of a file in the store, as Kartograf writes "
            "it and as older versions wrote it.",
        ),
        "type": "object",
        "required": ["schema", "request", "downloaded_at", "kartograf_version"],
        "properties": {"schema": properties.pop("schema"), **properties},
        **({"$defs": dict(sorted(writer.defs.items()))} if writer.defs else {}),
    }


def _store() -> dict[str, Any]:
    """Return the schema of the marker of a store."""
    schema = "kartograf-store/1"
    return {
        **_head(schema, "The marker kartograf-store.json in the root of a store."),
        "type": "object",
        "required": ["schema", "tool", "created_at", "producer_version"],
        "properties": {
            "schema": {"const": schema},
            "tool": {"const": "kartograf"},
            "created_at": _MOMENT,
            "producer_version": _TEXT,
        },
    }


def schemas() -> dict[str, dict[str, Any]]:
    """Return every published schema by its id."""
    import kartograf
    from kartograf.serialization import SCHEMAS

    names: dict[str, Any] = {}
    for module in pkgutil.walk_packages(kartograf.__path__, "kartograf."):
        if module.name.endswith("__main__"):
            continue
        for name, value in vars(importlib.import_module(module.name)).items():
            if dataclasses.is_dataclass(value):
                names[name] = value
    documents = {
        schema: _document(schema, classes, names)
        for schema, classes in SCHEMAS.items()
        if schema not in NOGATS and classes[0].__module__.startswith("kartograf.")
    }
    documents["kartograf-meta/1"] = _meta(names)
    documents["kartograf-store/1"] = _store()
    return dict(sorted(documents.items()))


def render() -> dict[str, str]:
    """Return the text of every file of ``src/kartograf/schemas/`` by its name."""
    return {
        file_name(schema): json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        for schema, document in schemas().items()
    }


def main(argv: list[str] | None = None) -> int:
    """Write the files, or compare them with ``--check``."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail on a stale file")
    args = parser.parse_args(argv)
    files = render()
    if args.check:
        there = {path.name: path.read_text("utf-8") for path in FOLDER.glob("*.json")}
        stale = sorted(
            name for name in files | there if files.get(name) != there.get(name)
        )
        if stale:
            print(f"stale: {', '.join(stale)}; run scripts/generate_schemas.py")
        return 1 if stale else 0
    FOLDER.mkdir(exist_ok=True)
    for path in FOLDER.glob("*.json"):
        path.unlink()
    for name, text in files.items():
        (FOLDER / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files in {FOLDER.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
