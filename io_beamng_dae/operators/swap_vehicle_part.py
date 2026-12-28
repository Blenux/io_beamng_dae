"""Swap a part in an imported vehicle's .pc config — updates the stored
parts dict so the next .pc export reflects the change."""

import bpy
import json
from bpy.props import StringProperty


class SwapVehiclePart(bpy.types.Operator):
    bl_idname = "beamng.swap_vehicle_part"
    bl_label = "Swap Vehicle Part"
    bl_options = {'REGISTER', 'UNDO'}

    slot_id: StringProperty()
    part_name: StringProperty()

    def execute(self, context):
        cols = [c for c in bpy.data.collections if "bng_pc_parts" in c]
        if not cols:
            self.report({"ERROR"}, "No imported BeamNG vehicle")
            return {"CANCELLED"}
        col = cols[0]
        try:
            parts = json.loads(col.get("bng_pc_parts", "{}"))
        except Exception:
            parts = {}
        if self.part_name and self.part_name != "none":
            parts[self.slot_id] = self.part_name
        else:
            parts.pop(self.slot_id, None)
        col["bng_pc_parts"] = json.dumps(parts)
        self.report({"INFO"}, f"{self.slot_id} -> {self.part_name or 'none'}")
        return {"FINISHED"}


classes = (SwapVehiclePart,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
