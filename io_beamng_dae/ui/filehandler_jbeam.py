"""FileHandler for .jbeam/.pc/.materials.json drag-and-drop → text editor."""

import bpy
from bpy_extras.io_utils import poll_file_object_drop


class IO_FH_jbeam(bpy.types.FileHandler):
    bl_idname = "IO_FH_jbeam"
    bl_label = "BeamNG JBeam/Config"
    bl_import_operator = "text.beamng_open_jbeam"
    bl_file_extensions = ".jbeam;.pc;.materials.json;.info.json"

    @classmethod
    def poll_drop(cls, context):
        return poll_file_object_drop(context)


classes = (IO_FH_jbeam,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
