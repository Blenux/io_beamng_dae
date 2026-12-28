"""Export jbeam_* objects to a .jbeam file — merges edited
nodes/beams/triangles/quads back into each part's ORIGINAL source dict
(via bng_jbeam_file), so variables, $= expressions, slots2, sounds,
controller, glowMap and unknown fields round-trip losslessly."""

import bpy
import os
import json
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper

from ..core.jbeam_mesh import object_to_structure, merge_structure


class ExportJbeam(ExportHelper, bpy.types.Operator):
    bl_idname = "export_scene.beamng_jbeam"
    bl_label = "BeamNG JBeam (.jbeam)"
    bl_options = {"REGISTER", "UNDO", "PRESET"}
    filename_ext = ".jbeam"
    filter_glob: StringProperty(default="*.jbeam", options={'HIDDEN'})

    def execute(self, context):
        objs = [o for o in context.selected_objects
                if o.get("bng_jbeam")] or \
               [o for o in bpy.data.objects if o.get("bng_jbeam")]
        if not objs:
            self.report({"ERROR"}, "No jbeam objects (bng_jbeam) found")
            return {"CANCELLED"}

        # Lossless merge: parse each source file's original dict and
        # replace ONLY the structure tables — variables, $= expressions,
        # slots2, sounds, controller, glowMap and unknown fields survive.
        from ..core.vehicle_config import _load
        sources = {}
        for ob in objs:
            f = ob.get("bng_jbeam_file", "")
            if f and f not in sources:
                sources[f] = _load(f) or {}
        parts = {}
        for ob in objs:
            pname = ob.get("bng_part") or ob.name.replace("jbeam_", "")
            f = ob.get("bng_jbeam_file", "")
            s = object_to_structure(ob)
            part = dict((sources.get(f) or {}).get(pname) or {})
            merge_structure(part, s)
            if not part.get("information"):
                part["information"] = {"authors": "io_beamng_dae",
                                       "name": pname}
            parts[pname] = part
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(parts, f, indent=2)
        except OSError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"},
                    f"Wrote {len(parts)} part(s) to "
                    f"{os.path.basename(self.filepath)}")
        return {"FINISHED"}


classes = (ExportJbeam,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
