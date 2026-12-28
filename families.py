"""Part families: each one turns its own params into named parts, with its own checks and preview views.

A family module provides build(spec) -> (d, {part: build123d Part}), design_checks(d) -> (errors, warnings),
views(d) for the 4-view preview PNG, and assembly(d) for the 3D viewer. The rest of partgen (export, mesh
checks, slicing, queueing) doesn't know which family it's handling.
"""
from types import SimpleNamespace

import bar_clip, checks, enclosure, plate

FAMILIES = {
    "enclosure": SimpleNamespace(build=enclosure.build, design_checks=checks.design_checks,
                                 views=enclosure.views, assembly=enclosure.assembly),
    "plate": SimpleNamespace(build=plate.build, design_checks=plate.design_checks,
                             views=plate.views, assembly=plate.assembly),
    "bar_clip": SimpleNamespace(build=bar_clip.build, design_checks=bar_clip.design_checks,
                                views=bar_clip.views, assembly=bar_clip.assembly),
}


def get(spec):
    return FAMILIES[spec["family"]]
