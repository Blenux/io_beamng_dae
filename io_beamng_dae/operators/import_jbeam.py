"""Import a standalone .jbeam file — creates jbeam structure meshes
(nodes/beams/triangles/quads) per part under a named collection."""

import bpy
import os
from bpy.props import StringProperty, BoolProperty
from bpy_extras.io_utils import ImportHelper

from ..core.jbeam_mesh import parse_part_structure, build_object
from ..vendor.beamng_materials import _sjson


class ImportJbeam(ImportHelper, bpy.types.Operator):
    bl_idname = "import_scene.beamng_jbeam"
    bl_label = "BeamNG JBeam (.jbeam)"
    bl_options = {"REGISTER", "UNDO", "PRESET"}
    filename_ext = ".jbeam"
    filter_glob: StringProperty(default="*.jbeam", options={'HIDDEN'})

    load_text: BoolProperty(
        name="Load in Text Editor", default=True,
        description="Also open the .jbeam in the Text Editor")

    def execute(self, context):
        try:
            d = _sjson.parse(open(self.filepath, encoding="utf-8",
                                  errors="replace").read())
        except Exception as e:
            self.report({"ERROR"}, f"Parse failed: {e}")
            return {"CANCELLED"}
        if not isinstance(d, dict) or not d:
            self.report({"ERROR"}, "No parts in file")
            return {"CANCELLED"}
        stem = os.path.splitext(os.path.basename(self.filepath))[0]
        # _jbeam suffix avoids colliding with .pc part collections
        name = stem + "_jbeam"
        coll = bpy.data.collections.get(name)
        if coll is None:
            coll = bpy.data.collections.new(name)
        if coll.name not in context.scene.collection.children:
            context.scene.collection.children.link(coll)
        made = 0
        for pname, part in d.items():
            if not isinstance(part, dict):
                continue
            s = parse_part_structure(part)
            if not s["nodes"]:
                continue
            ob = build_object(pname, s)
            ob["bng_part"] = pname
            ob["bng_jbeam_file"] = self.filepath
            coll.objects.link(ob)
            made += 1
        if self.load_text:
            existing = next((t for t in bpy.data.texts
                             if getattr(t, "filepath", "") == self.filepath),
                            None)
            if existing is None:
                try:
                    bpy.data.texts.load(self.filepath)
                except Exception:
                    pass
        self.report({"INFO"},
                    f"{name}: {made} jbeam part(s) imported")
        return {"FINISHED" if made else "CANCELLED"}


classes = (ImportJbeam,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
