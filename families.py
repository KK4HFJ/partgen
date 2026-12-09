"""Part families: each one turns its own params into named parts, with its own checks and preview views.

A family module provides build(spec) -> (d, {part: build123d Part}), design_checks(d) -> (errors, warnings),
VIEWS for the 4-view preview PNG, and assembly(d) for the 3D viewer. The rest of partgen (export, mesh
checks, slicing, queueing) doesn't know which family it's handling.
"""
from types import SimpleNamespace

import checks, enclosure, plate

FAMILIES = {
    "enclosure": SimpleNamespace(build=enclosure.build, design_checks=checks.design_checks,
                                 VIEWS=enclosure.VIEWS, assembly=enclosure.assembly),
    "plate": SimpleNamespace(build=plate.build, design_checks=plate.design_checks,
                             VIEWS=plate.VIEWS, assembly=plate.assembly),
}


def get(spec):
    return FAMILIES[spec["family"]]
