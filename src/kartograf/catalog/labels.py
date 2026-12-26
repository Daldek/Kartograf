"""The labels of the options: their names for a person (AGI-2.3 ``label``).

The page of a form (``commands schema --form``) gives them in English and in Polish, and
a form shows them in place of the options' names. An option is called the same in every
command. The texts are catalog messages of the area ``labels``.
"""

from collections.abc import Mapping
from typing import Final

from kartograf.messages import Message, message

LABELS: Final[Mapping[str, Message]] = {
    "all_campaigns": message("labels.all_campaigns"),
    "bbox": message("labels.bbox"),
    "check": message("labels.check"),
    "children": message("labels.children"),
    "command": message("labels.command"),
    "country": message("labels.country"),
    "coverage": message("labels.coverage"),
    "crs": message("labels.crs"),
    "cutout": message("labels.cutout"),
    "data_file": message("labels.data_file"),
    "depth": message("labels.depth"),
    "depth_rule": message("labels.depth_rule"),
    "descendants": message("labels.descendants"),
    "direct": message("labels.direct"),
    "direction": message("labels.direction"),
    "force": message("labels.force"),
    "form": message("labels.form"),
    "format": message("labels.format"),
    "full_sheet": message("labels.full_sheet"),
    "geometry": message("labels.geometry"),
    "hierarchy": message("labels.hierarchy"),
    "horizontal_crs": message("labels.horizontal_crs"),
    "host": message("labels.host"),
    "keep_raw": message("labels.keep_raw"),
    "ku": message("labels.ku"),
    "layer": message("labels.layer"),
    "layers": message("labels.layers"),
    "level": message("labels.level"),
    "limit": message("labels.limit"),
    "line": message("labels.line"),
    "lod": message("labels.lod"),
    "min_points_per_m2": message("labels.min_points_per_m2"),
    "model": message("labels.model"),
    "network": message("labels.network"),
    "no_browser": message("labels.no_browser"),
    "options": message("labels.options"),
    "output_dir": message("labels.output_dir"),
    "plan": message("labels.plan"),
    "port": message("labels.port"),
    "prj": message("labels.prj"),
    "product": message("labels.product"),
    "property": message("labels.property"),
    "region": message("labels.region"),
    "release": message("labels.release"),
    "resolution": message("labels.resolution"),
    "root": message("labels.root"),
    "scale": message("labels.scale"),
    "segment": message("labels.segment"),
    "sheet": message("labels.sheet"),
    "sheet_system": message("labels.sheet_system"),
    "shell": message("labels.shell"),
    "stat": message("labels.stat"),
    "summary": message("labels.summary"),
    "target": message("labels.target"),
    "teryt": message("labels.teryt"),
    "tile": message("labels.tile"),
    "units": message("labels.units"),
    "upgrade": message("labels.upgrade"),
    "vertical_crs": message("labels.vertical_crs"),
    "whole_country": message("labels.whole_country"),
    "workers": message("labels.workers"),
    "year": message("labels.year"),
    "years": message("labels.years"),
}
"""By the option's name; a new option needs an entry."""
