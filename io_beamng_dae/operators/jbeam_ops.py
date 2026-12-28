"""JBeam structure ops — operate on jbeam_* objects (nodes=verts,
beams=edges, tris/quads=faces). Node ids tracked via the object's
bng_node_ids prop (JSON list aligned to vertex indices)."""

import bpy
import json
import bmesh
from bpy.props import StringProperty


def _jbeam_mesh(ob):
    return ob and ob.type == 'MESH' and ob.get("bng_jbeam")


class JbeamSyncToText(bpy.types.Operator):
    """Write edited jbeam structure (nodes/beams/tris) from mesh objects
    back into their text blocks — merges only the structure tables,
    keeping slots2/sounds/variables etc. untouched."""
    bl_idname = "beamng.jbeam_sync_to_text"
    bl_label = "Sync Mesh to Text"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return any(o.get("bng_jbeam") for o in bpy.data.objects)

    def execute(self, context):
        from ..core.jbeam_mesh import (
            object_to_structure, merge_structure, structure_sig)
        from ..vendor.beamng_materials import _sjson
        objs = [o for o in context.selected_objects
                if o.get("bng_jbeam")] or \
               [o for o in bpy.data.objects if o.get("bng_jbeam")]
        by_file = {}
        for ob in objs:
            f = ob.get("bng_jbeam_file", "")
            if f:
                by_file.setdefault(f, []).append(ob)
        written = 0
        for fpath, obs in by_file.items():
            text = next((t for t in bpy.data.texts
                         if getattr(t, "filepath", "") == fpath), None)
            if text is None:
                continue
            try:
                d = _sjson.parse(text.as_string())
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            touched = []
            synced = []
            for ob in obs:
                pname = ob.get("bng_part") or \
                    ob.name.replace("jbeam_", "")
                part = d.get(pname)
                if not isinstance(part, dict):
                    continue
                tables = [k for k in
                          ("nodes", "beams", "triangles", "quads")
                          if k in part]
                st = object_to_structure(ob)
                merge_structure(part, st)
                touched.append((pname, tables))
                synced.append(ob)
                written += 1
            for ob in synced:
                ob["bng_struct_sig"] = structure_sig(ob)
            line, char = text.current_line_index, text.current_character
            from ..core.jbeam_text import replace_tables
            src = text.as_string()
            for pname, tables in touched:
                part = d[pname]
                edited = replace_tables(src, pname, {
                    k: part.get(k, []) for k in
                    ("nodes", "beams", "triangles", "quads")
                    if k in part or k in tables})
                if edited is None:
                    break
                src = edited
            else:
                edited = src
            if edited is None:
                edited = json.dumps(d, indent=1)
            text.clear()
            text.write(edited)
            text.cursor_set(line, character=char)
        self.report({"INFO"}, f"{written} part(s) synced to text")
        return {"FINISHED" if written else "CANCELLED"}


class JbeamConnectSelected(bpy.types.Operator):
    """Create a beam (edge) between the two selected jbeam nodes."""
    bl_idname = "beamng.jbeam_connect_selected"
    bl_label = "Connect Nodes (Beam)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH' and \
            _jbeam_mesh(context.active_object)

    def execute(self, context):
        ob = context.active_object
        me = ob.data
        bm = bmesh.from_edit_mesh(me)
        sel = [v for v in bm.verts if v.select]
        if len(sel) != 2:
            self.report({"ERROR"}, "Select exactly 2 nodes")
            return {"CANCELLED"}
        if any(e for e in bm.edges
               if {e.verts[0].index, e.verts[1].index}
               == {sel[0].index, sel[1].index}):
            self.report({"ERROR"}, "Beam already exists")
            return {"CANCELLED"}
        bm.edges.new(sel)
        bmesh.update_edit_mesh(me)
        ids = json.loads(ob.get("bng_node_ids", "[]") or "[]")
        pairs = json.loads(ob.get("bng_beam_pairs", "[]") or "[]")
        if sel[0].index < len(ids) and sel[1].index < len(ids):
            pairs.append([ids[sel[0].index], ids[sel[1].index]])
            ob["bng_beam_pairs"] = json.dumps(pairs)
        return {"FINISHED"}


class JbeamRenameNode(bpy.types.Operator):
    """Rename the selected jbeam node's id (writes bng_node_ids)."""
    bl_idname = "beamng.jbeam_rename_node"
    bl_label = "Rename Node"
    bl_options = {"REGISTER", "UNDO"}
    new_name: StringProperty(name="Node ID")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and \
            _jbeam_mesh(context.active_object)

    def invoke(self, context, event):
        ob = context.active_object
        sel = [v.index for v in ob.data.vertices if v.select]
        if len(sel) != 1:
            self.report({"ERROR"}, "Select exactly 1 node")
            return {"CANCELLED"}
        ids = json.loads(ob.get("bng_node_ids", "[]"))
        if sel[0] < len(ids):
            self.new_name = ids[sel[0]]
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ob = context.active_object
        sel = [v.index for v in ob.data.vertices if v.select]
        ids = json.loads(ob.get("bng_node_ids", "[]"))
        if sel and sel[0] < len(ids) and self.new_name:
            ids[sel[0]] = self.new_name
            ob["bng_node_ids"] = json.dumps(ids)
        return {"FINISHED"}


class JbeamFlipWinding(bpy.types.Operator):
    """Flip triangle winding (reversed normals) on selected jbeam tris."""
    bl_idname = "beamng.jbeam_flip_winding"
    bl_label = "Flip Winding"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH' and \
            _jbeam_mesh(context.active_object)

    def execute(self, context):
        me = context.active_object.data
        bm = bmesh.from_edit_mesh(me)
        for f in bm.faces:
            if f.select:
                f.normal_flip()
        bmesh.update_edit_mesh(me)
        return {"FINISHED"}


class JbeamNodeInfo(bpy.types.Operator):
    """Show jbeam stats + node id of the active selection."""
    bl_idname = "beamng.jbeam_node_info"
    bl_label = "JBeam Info"

    @classmethod
    def poll(cls, context):
        return _jbeam_mesh(context.active_object)

    def execute(self, context):
        ob = context.active_object
        me = ob.data
        ids = json.loads(ob.get("bng_node_ids", "[]"))
        sel = [v.index for v in me.vertices if v.select]
        sel_ids = [ids[i] for i in sel if i < len(ids)]
        w = json.loads(ob.get("bng_node_weights", "{}") or "{}")
        sel_mass = sum(w.get(i, 0.0) for i in sel_ids)
        mass = f" | sel mass: {sel_mass:g} kg" if sel_ids else             (f" | mass: {sum(w.values()):g} kg" if w else "")
        self.report(
            {"INFO"},
            f"{ob.name}: {len(me.vertices)} nodes, {len(me.edges)} beams, "
            f"{len(me.polygons)} tris" + mass +
            (f" | sel: {', '.join(sel_ids)}" if sel_ids else ""))
        return {"FINISHED"}


classes = (JbeamSyncToText, JbeamConnectSelected, JbeamRenameNode,
           JbeamFlipWinding, JbeamNodeInfo)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
