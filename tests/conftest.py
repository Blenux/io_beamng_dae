"""Test fixtures — imports the addon's pure-Python modules without a
Blender runtime. The real ``io_beamng_dae/__init__.py`` pulls in bpy and
every operator, so a bare package module (with __path__ only) is
installed in its place; bpy/bmesh get minimal stubs for modules that
import them at top level."""

import os
import sys
import types

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_pkg = types.ModuleType("io_beamng_dae")
_pkg.__path__ = [os.path.join(REPO, "io_beamng_dae")]
sys.modules.setdefault("io_beamng_dae", _pkg)

for _name in ("bpy", "bmesh", "mathutils"):
    sys.modules.setdefault(_name, types.ModuleType(_name))
