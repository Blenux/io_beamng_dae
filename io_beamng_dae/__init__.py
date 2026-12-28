import os

bl_info = {
    "name": "BeamNG Collada Importer/Exporter",
    "author": "Blenux",
    "version": (2, 1, 1),
    "blender": (5, 0, 1),
    "location": "File > Import/Export > BeamNG Collada",
    "description": "Import and export .dae and .cdae mesh files plus full "
                   "materials pipeline",
    "doc_url": "https://github.com/Blenux/io_beamng_dae",
    "tracker_url": "https://github.com/Blenux/io_beamng_dae/issues",
    "category": "Import-Export",
}

import bpy
from bpy.props import StringProperty

from .nodes.beamng_material_node import (
    BeamNGStageSlot,
    BeamNGMaterialNode,
    NODE_OT_bng_add_layer,
    NODE_OT_bng_remove_layer,
    NODE_OT_bng_move_layer,
    NODE_OT_bng_compile_to_nodes,
)
from .core.paints import BeamNGVehiclePaintSlot, BeamNGVehiclePaints
from .operators.import_dae import ImportDAE
from .operators.export_dae import ExportDAE
from .operators.import_vehicle import ImportVehicle
from .operators.export_vehicle import ExportVehiclePC
from .operators.import_jbeam import ImportJbeam
from .operators.export_jbeam import ExportJbeam
from .operators.swap_vehicle_part import SwapVehiclePart
from .operators.open_jbeam_text import OpenJbeamText
from .operators.jbeam_ops import JbeamSyncToText, JbeamConnectSelected, JbeamRenameNode, JbeamFlipWinding, JbeamNodeInfo
from .operators.import_materials_json import ImportMaterialsJSON
from .operators.export_materials_json import ExportMaterialsJSON
from .ui.filehandler import IO_FH_dae_native
from .ui.filehandler_jbeam import IO_FH_jbeam
from .ui.filehandler_materials import IO_FH_materials_json
from .ui.import_panel import ImportDAEPanel
from .ui.export_panel import ExportDAEPanel
from .ui.export_materials_panel import ExportMaterialsJSONPanel
from .ui.import_materials_panel import ImportMaterialsJSONPanel


def menu_import(self, context):
    layout = self.layout
    layout.operator(ImportDAE.bl_idname, text="BeamNG Collada (.dae, .cdae)")
    layout.operator(ImportVehicle.bl_idname, text="BeamNG Vehicle (.pc)")
    layout.operator(ImportJbeam.bl_idname, text="BeamNG JBeam (.jbeam)")
    layout.operator(ImportMaterialsJSON.bl_idname, text="BeamNG Materials (.materials.json)")


def menu_export(self, context):
    layout = self.layout
    layout.operator(ExportDAE.bl_idname, text="BeamNG Collada (.dae, .cdae)")
    layout.operator(ExportVehiclePC.bl_idname, text="BeamNG Vehicle Config (.pc)")
    layout.operator(ExportJbeam.bl_idname, text="BeamNG JBeam (.jbeam)")
    layout.operator(ExportMaterialsJSON.bl_idname, text="BeamNG Materials (.materials.json)")


def _detect_game_vehicles_dir():
    """BeamNG.drive content/vehicles — Steam default locations. Local
    filesystem checks only; nothing is read beyond a directory-exists
    probe and nothing leaves the machine."""
    for p in (
        os.path.expanduser(
            "~/.local/share/Steam/steamapps/common/BeamNG.drive"
            "/content/vehicles"),
        os.path.expanduser(
            "~/Library/Application Support/Steam/steamapps/common"
            "/BeamNG.drive/content/vehicles"),
        "C:/Program Files (x86)/Steam/steamapps/common/BeamNG.drive"
        "/content/vehicles",
    ):
        try:
            if os.path.isdir(p):
                return p
        except OSError:
            pass
    return ""


def _detect_user_dir():
    """BeamNG.drive user path (vehicles/, mods/) — local probes only."""
    for p in (
        os.path.expanduser("~/Documents/BeamNG.drive"),
        os.path.expanduser("~/.local/share/BeamNG.drive"),
    ):
        try:
            if os.path.isdir(p):
                return p
        except OSError:
            pass
    return ""


class BeamNGAddonPreferences(bpy.types.AddonPreferences):
    """BeamNG content locations — the VFS mounts these so materials and
    textures resolve from game zips/extracted dirs (fork space_beamng)."""

    bl_idname = __package__

    game_vehicles_dir: StringProperty(
        name="Game Vehicles",
        description="BeamNG.drive content/vehicles directory — "
                    "vehicle zips and common.zip are mounted for "
                    "material/texture resolution",
        subtype='DIR_PATH',
        default=_detect_game_vehicles_dir(),
    )
    user_dir: StringProperty(
        name="User Path",
        description="BeamNG.drive user directory — vehicles/ and mods/ "
                    "override mounted game content",
        subtype='DIR_PATH',
        default=_detect_user_dir(),
    )


classes = (
    BeamNGAddonPreferences,
    # Property groups (before the node that uses them)
    BeamNGStageSlot,
    BeamNGVehiclePaintSlot,
    BeamNGVehiclePaints,
    # Node
    BeamNGMaterialNode,
    NODE_OT_bng_add_layer,
    NODE_OT_bng_remove_layer,
    NODE_OT_bng_move_layer,
    NODE_OT_bng_compile_to_nodes,
    # DAE operators
    ImportDAE,
    ExportDAE,
    ImportVehicle,
    ExportVehiclePC,
    ImportJbeam,
    ExportJbeam,
    SwapVehiclePart,
    OpenJbeamText,
    JbeamSyncToText,
    JbeamConnectSelected,
    JbeamRenameNode,
    JbeamFlipWinding,
    JbeamNodeInfo,
    # Materials JSON operators
    ImportMaterialsJSON,
    ExportMaterialsJSON,
    # File handlers
    IO_FH_dae_native,
    IO_FH_jbeam,
    IO_FH_materials_json,
    # Panels
    ImportDAEPanel,
    ExportDAEPanel,
    ExportMaterialsJSONPanel,
    ImportMaterialsJSONPanel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    from . import nodes
    nodes.register()

    from .ui import beamng_sidebar
    beamng_sidebar.register()

    bpy.types.Scene.bng_vehicle_paints = bpy.props.PointerProperty(
        type=BeamNGVehiclePaints)

    bpy.types.TOPBAR_MT_file_import.append(menu_import)
    bpy.types.TOPBAR_MT_file_export.append(menu_export)

    # EXPERIMENTAL — dev-only JBeam text tools. The experiments/ dir lives
    # outside the package, so it never ships in the addon zip.
    try:
        import importlib.util
        _exp = os.path.join(os.path.dirname(
            os.path.dirname(os.path.realpath(__file__))),
            "experiments", "jbeam_text.py")
        if os.path.isfile(_exp):
            _spec = importlib.util.spec_from_file_location(
                "io_beamng_dae_experiments.jbeam_text", _exp)
            _m = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(_m)
            _m.register()
            globals()["_jbeam_text_exp"] = _m
    except Exception:
        pass


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    bpy.types.TOPBAR_MT_file_export.remove(menu_export)

    del bpy.types.Scene.bng_vehicle_paints

    _m = globals().pop("_jbeam_text_exp", None)
    if _m:
        try:
            _m.unregister()
        except Exception:
            pass

    from .ui import beamng_sidebar
    beamng_sidebar.unregister()

    from . import nodes
    nodes.unregister()

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
