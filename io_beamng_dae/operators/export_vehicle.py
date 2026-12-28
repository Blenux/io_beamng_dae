"""Export a BeamNG vehicle config (.pc) from an imported vehicle
collection — writes {format:2, model, parts, colors, vars}."""

import bpy
import os
import json
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper


def _vehicle_collections():
    return [c for c in bpy.data.collections
            if "bng_vehicle_model" in c]


class ExportVehiclePC(ExportHelper, bpy.types.Operator):
    bl_idname = "export_scene.beamng_vehicle_pc"
    bl_label = "BeamNG Vehicle Config (.pc)"
    filename_ext = ".pc"
    filter_glob: StringProperty(default="*.pc", options={'HIDDEN'})

    def execute(self, context):
        cols = _vehicle_collections()
        if not cols:
            self.report({"ERROR"}, "No imported BeamNG vehicle found")
            return {"CANCELLED"}
        col = cols[0]
        # Prefer the collection owning the active object when several
        # vehicles are imported.
        ob = context.active_object
        if ob:
            for c in cols:
                if ob.name in c.objects or any(
                        pc.name in c.objects for pc in ob.users_collection):
                    col = c
                    break
                if any(ob.name in sub.objects
                       for sub in c.children_recursive):
                    col = c
                    break
        try:
            parts = json.loads(col.get("bng_pc_parts", "{}"))
            colors = json.loads(col.get("bng_pc_colors", "[]"))
            vars_ = json.loads(col.get("bng_pc_vars", "{}"))
        except Exception as e:
            self.report({"ERROR"}, f"Corrupt config data: {e}")
            return {"CANCELLED"}
        model = col.get("bng_vehicle_model", "")
        pc = {
            "format": 2,
            "model": model,
            "parts": parts,
            "colors": colors,
            "vars": vars_,
            "information": {"authors": "io_beamng_dae"},
        }
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(pc, f, indent=2)
        except OSError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Wrote {self.filepath}")
        return {"FINISHED"}


classes = (ExportVehiclePC,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
