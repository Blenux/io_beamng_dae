"""Open a .jbeam/.pc/.materials.json file in the Text Editor — loads it
into a text datablock and switches to the Text Editor workspace."""

import bpy
import os
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper

JBEAM_EXTS = (".jbeam", ".pc", ".materials.json", ".info.json")


class OpenJbeamText(ImportHelper, bpy.types.Operator):
    bl_idname = "text.beamng_open_jbeam"
    bl_label = "Open BeamNG File (Text Editor)"
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".jbeam"
    filter_glob: StringProperty(
        default="*.jbeam;*.pc;*.materials.json;*.info.json",
        options={'HIDDEN'})

    def execute(self, context):
        path = self.filepath
        if not os.path.isfile(path):
            self.report({"ERROR"}, "File not found")
            return {"CANCELLED"}
        existing = next((t for t in bpy.data.texts
                         if getattr(t, "filepath", "") == path), None)
        t = existing or bpy.data.texts.load(path)
        # plain .jbeam name (official addon style); colors come from the
        # JBeam panel's Syntax Colors overlay, not a lexer trick.
        for area in context.screen.areas:
            if area.type == 'TEXT_EDITOR':
                area.spaces.active.text = t
                area.spaces.active.show_syntax_highlight = True
                break
        else:
            ctx_area = context.area
            if ctx_area and ctx_area.type in ('VIEW_3D', 'TEXT_EDITOR'):
                ctx_area.type = 'TEXT_EDITOR'
                ctx_area.spaces.active.text = t
                ctx_area.spaces.active.show_syntax_highlight = True
        self.report({"INFO"}, f"Opened {os.path.basename(path)}")
        return {"FINISHED"}


classes = (OpenJbeamText,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
