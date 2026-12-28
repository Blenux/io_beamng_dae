"""Import a whole BeamNG vehicle from its .pc config / JBeam part tree —
assembles all flexbody meshes with their materials, glowmap tags, and
part grouping. Reuses the DAE importer per-mesh."""

import bpy
import os
import json
from bpy.props import StringProperty, EnumProperty, BoolProperty
from bpy_extras.io_utils import ImportHelper

from ..core.vehicle_config import (
    scan_pc_configs, load_pc, scan_parts, merge_config, merge_config_ctx,
    collect_flexbodies, collect_files, resolve_vehicle_dir, scan_vehicles,
    scan_mod_vehicles, build_pc_parts, all_slot_rows, collect_jbeam)


def _game_vehicles_root(context):
    prefs = context.preferences.addons.get(__package__.split('.')[0])
    try:
        vd = prefs.preferences.game_vehicles_dir if prefs else ""
        return vd if vd and os.path.isdir(vd) else ""
    except Exception:
        return ""


def _resolved_vdir(self, context):
    root = _game_vehicles_root(context)
    target = self.vehicle_dir
    if self.vehicle != "_pick":
        # Enum values are resolvable tokens (abs path / modzip| / name).
        target = self.vehicle \
            if (self.vehicle.startswith("modzip|")
                or os.path.isabs(self.vehicle)) \
            else os.path.join(root, self.vehicle)
    return resolve_vehicle_dir(target or self.filepath or "", root)


def _user_dir(context):
    prefs = context.preferences.addons.get(__package__.split('.')[0])
    try:
        ud = prefs.preferences.user_dir if prefs else ""
        return ud if ud and os.path.isdir(ud) else ""
    except Exception:
        return ""


def _vehicle_map(context):
    """{name: resolvable token} — game root, then user vehicles, then
    user mods (later entries override, matching VFS mount order)."""
    out = {}
    root = _game_vehicles_root(context)
    if root:
        out.update(scan_vehicles(root))
    udir = _user_dir(context)
    if udir:
        uveh = os.path.join(udir, "vehicles")
        if os.path.isdir(uveh):
            out.update(scan_vehicles(uveh))
        out.update(scan_mod_vehicles(os.path.join(udir, "mods")))
    return out


_META_CACHE = {}


def _scan_meta(vdir):
    """Cached per-vehicle scan for the options panel: (parts_idx,
    pc_configs, has_skins, glow_maps). JBeam scans are slow on big
    vehicles — cache avoids rescanning on every panel redraw."""
    if vdir not in _META_CACHE:
        parts_idx, pcs, has_skins, glows = {}, {}, False, {}
        try:
            parts_idx = scan_parts(vdir)
            pcs = scan_pc_configs(vdir)
            has_skins = any(
                (p.get("slotType") or "").startswith("skin")
                or p.get("slotType") == "paint_design"
                for p in parts_idx.values())
            from ..core.glowmap import collect_glowmaps
            glows = collect_glowmaps(vdir) or {}
        except Exception:
            pass
        _META_CACHE[vdir] = (parts_idx, pcs, has_skins, glows)
    return _META_CACHE[vdir]


def _skin_items(self, context):
    """Detected skin/paint_design parts for the picked vehicle — the user
    picks a skin NAME, the importer maps it back to the part that fills
    the skin slot (matching how the game's skin picker works)."""
    items = [("_default", "Config default",
              "Use the config's skin picks")]
    vdir = _resolved_vdir(self, context)
    if not vdir:
        return items
    parts_idx, _pcs, _skins, _glows = _scan_meta(vdir)
    seen = set()
    for name, p in sorted(parts_idx.items()):
        st = p.get("slotType") or ""
        if st == "paint_design" or st.startswith("skin"):
            label = name.split("_skin_", 1)[-1] if "_skin_" in name else name
            if name not in seen:
                seen.add(name)
                items.append((name, label, p.get("slotType") or ""))
    return items


def _vehicle_items(self, context):
    items = [("_pick", "Choose dir...", "Browse a vehicle dir or .pc file")]
    for n, tok in _vehicle_map(context).items():
        items.append((tok, n, ""))
    return items


def _pc_items(self, context):
    items = [("_defaults", "Slot defaults", "Assemble from jbeam slot defaults")]
    vdir = _resolved_vdir(self, context)
    if vdir:
        for n in scan_pc_configs(vdir):
            items.append((n, n, os.path.join(vdir, "pc", n)))
    return items


class ImportVehicle(bpy.types.Operator, ImportHelper):
    bl_idname = "import_scene.beamng_vehicle"
    bl_label = "Import BeamNG Vehicle"
    bl_options = {"REGISTER", "UNDO", "PRESET"}
    filename_ext = ".pc"
    filter_glob: StringProperty(default="*.pc;*.jbeam", options={'HIDDEN'})

    vehicle: EnumProperty(
        name="Vehicle", items=_vehicle_items,
        description="Vehicle from the game vehicles dir (dir or zip)")
    vehicle_dir: StringProperty(
        name="Vehicle Dir", subtype='DIR_PATH',
        description="Vehicle root (dir, .pc file, or .zip)")
    config: EnumProperty(
        name="Config", items=_pc_items,
        description=".pc config to assemble")
    skin_slots: StringProperty(
        name="Skin Slots", default="",
        description="Skin material slots (same as DAE import)")
    skin: EnumProperty(
        name="Skin", items=lambda s, c: _skin_items(s, c),
        description="Skin/paint variant from the vehicle's skin parts")
    glow_map: StringProperty(
        name="Glow Map", default="",
        description="Glow remap override; empty auto-fills from JBeam glowMap")
    group_by_part: BoolProperty(
        name="Group by Part", default=True,
        description="Parent each part's meshes under a per-part collection")
    import_occupants: BoolProperty(
        name="Import Occupants", default=False,
        description="Import NPC occupant rigs (seat_occupant slot — runtime "
                    "passengers, not part of the vehicle asset)")
    import_jbeam: BoolProperty(
        name="Import JBeam", default=True,
        description="Import jbeam structure (nodes/beams/triangles) as "
                    "wireframe meshes per part")
    import_jbeam_text: BoolProperty(
        name="Load JBeam Files", default=True,
        description="Load the imported parts' .jbeam source files into "
                    "the Text Editor")

    def invoke(self, context, event):
        if self.vehicle != "_pick":
            self.vehicle_dir = self.vehicle \
                if (self.vehicle.startswith("modzip|")
                    or os.path.isabs(self.vehicle)) \
                else os.path.join(_game_vehicles_root(context),
                                  self.vehicle)
        elif self.filepath and not self.vehicle_dir:
            self.vehicle_dir = os.path.dirname(os.path.abspath(self.filepath))
        return super().invoke(context, event)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "vehicle")
        if self.vehicle == "_pick":
            layout.prop(self, "vehicle_dir")

        vdir = _resolved_vdir(self, context)
        meta = _scan_meta(vdir) if vdir else None
        if meta:
            parts_idx, pcs, has_skins, glows = meta
            nflex = sum(len(p.get("flexbodies") or [])
                        for p in parts_idx.values())
            bits = [f"{len(parts_idx)} parts", f"{nflex} flexbodies"]
            if pcs:
                bits.append(f"{len(pcs)} configs")
            if has_skins:
                bits.append("skins")
            if glows:
                bits.append(f"{len(glows)} glow entries")
            layout.label(text=" · ".join(bits), icon='INFO')
            if pcs:
                layout.prop(self, "config")
            if has_skins:
                layout.prop(self, "skin")
            if glows:
                glow_col = layout.column()
                glow_col.prop(self, "glow_map", text="Glow Map (auto)")
        layout.prop(self, "import_occupants")
        layout.prop(self, "import_jbeam")
        if self.import_jbeam:
            layout.prop(self, "import_jbeam_text")
        layout.prop(self, "group_by_part")

    def _config_path(self, vdir):
        if self.config == "_defaults":
            return ""
        return scan_pc_configs(vdir).get(self.config, "")

    def execute(self, context):
        vdir = _resolved_vdir(self, context)
        if not os.path.isdir(vdir):
            self.report({"ERROR"}, "Vehicle dir not found")
            return {"CANCELLED"}

        # vehicles/common holds shared parts (wheels, tires, plates) —
        # the game indexes parts globally, so include it in the index.
        root = _game_vehicles_root(context)
        # User vehicles/common (plain dir) and game common.zip both feed
        # the shared part index — user entries win via scan order.
        common_dirs = []
        udir = _user_dir(context)
        if udir:
            uc = os.path.join(udir, "vehicles", "common")
            if os.path.isdir(uc):
                common_dirs.append(uc)
        if root:
            c = resolve_vehicle_dir(os.path.join(root, "common"), root)
            if os.path.isdir(c):
                common_dirs.append(c)
        if not common_dirs:
            c = os.path.join(os.path.dirname(vdir), "common")
            if os.path.isdir(c):
                common_dirs.append(c)
        parts_idx = scan_parts(vdir, common_dirs)
        # A .pc filepath always wins over the config enum (covers
        # programmatic bpy.ops calls and direct file picks).
        pc_path = self._config_path(vdir)
        if not pc_path and self.filepath.lower().endswith(".pc") \
                and os.path.isfile(self.filepath):
            pc_path = self.filepath
        pc = load_pc(pc_path) if pc_path else \
            {"model": os.path.basename(vdir), "parts": {},
             "colors": [], "vars": {}, "configName": "defaults"}
        # Skin enum override — find the slot whose allowTypes match the
        # skin part's slotType and swap its pick.
        if self.skin != "_default":
            st = (parts_idx.get(self.skin) or {}).get("slotType") or ""
            if st:
                for slot_id, allow, _d in all_slot_rows(parts_idx):
                    if st in (allow or []) or slot_id == st:
                        pc["parts"][slot_id] = self.skin
                        break
        chosen, slot_ctx = merge_config_ctx(parts_idx, pc, vdir)
        if not self.import_occupants:
            chosen = [p for p in chosen
                      if (parts_idx.get(p) or {}).get("slotType")
                      != "seat_occupant"
                      and "occupant" not in p.lower()]
        pairs, name_to_part, mesh_meta = collect_flexbodies(
            parts_idx, chosen)
        files = collect_files(vdir, name_to_part, common_dirs)
        if not files:
            self.report({"ERROR"}, "No flexbody meshes found for config")
            return {"CANCELLED"}

        model = pc["model"] or os.path.basename(vdir)
        # Reuse an existing vehicle collection so reimports / part swaps
        # merge into the same node instead of spawning .001 duplicates.
        model_coll = bpy.data.collections.get(model)
        if model_coll is None:
            model_coll = bpy.data.collections.new(model)
        if model_coll.name not in context.scene.collection.children:
            context.scene.collection.children.link(model_coll)
        scene = context.scene
        scene["bng_vehicle_model"] = model
        scene["bng_vehicle_dir"] = vdir
        scene["bng_vehicle_config"] = self.config if \
            self.config != "_defaults" else "defaults"
        scene["bng_vehicle_parts"] = json.dumps(chosen)

        imported = 0
        skipped = []
        for fpath, mapped_names in files.items():
            before = set(bpy.data.objects)
            try:
                bpy.ops.import_scene.dae_native(
                    filepath=fpath,
                    import_materials_json=True,
                    skin_slots=self.skin_slots,
                    glow_map=self.glow_map,
                )
            except Exception as e:
                skipped.append(f"{os.path.basename(fpath)} ({e})")
                continue
            new = [o for o in bpy.data.objects if o not in before]
            if not new:
                continue
            # Keep only the config's flexbodies — a .dae carries every
            # variant mesh; the .pc picks a subset. Unmapped files (cdae
            # fallback) keep everything since names can't be verified.
            if mapped_names:
                keep = [o for o in new
                        if o.name.split(".")[0] in name_to_part
                        or o.name in name_to_part]
                for ob in new:
                    if ob not in keep:
                        bpy.data.objects.remove(ob, do_unlink=True)
                new = keep
            if not new:
                continue
            imported += 1
            for ob in new:
                mname = ob.name if ob.name in name_to_part else \
                    ob.name.split(".")[0]
                pname = name_to_part.get(ob.name) or \
                    name_to_part.get(ob.name.split(".")[0])
                ob["bng_part"] = pname or ""
                t = mesh_meta.get(mname) or {}
                pos, rot, scl = t.get("pos") or {}, t.get("rot") or {}, \
                    t.get("scale") or {}
                if pos or rot or scl:
                    from mathutils import Vector, Euler
                    import math
                    ob.location = Vector((pos.get("x", 0), pos.get("y", 0),
                                          pos.get("z", 0)))
                    ob.rotation_euler = Euler(tuple(
                        math.radians(rot.get(k, 0))
                        for k in ("x", "y", "z")))
                    if scl:
                        ob.scale = Vector((scl.get("x", 1), scl.get("y", 1),
                                           scl.get("z", 1)))
                grp = t.get("deformGroup") or t.get("group")
                if grp:
                    ob["bng_deformgroup"] = str(grp)
                if not self.group_by_part:
                    for c in ob.users_collection:
                        c.objects.unlink(ob)
                    model_coll.objects.link(ob)
                    continue
                coll_name = pname or os.path.basename(fpath)
                # Scope part collections to this vehicle only — a global
                # name lookup would hijack unrelated collections.
                if coll_name == model:
                    part_coll = model_coll
                else:
                    part_coll = model_coll.children.get(coll_name)
                    if part_coll is None:
                        part_coll = bpy.data.collections.new(coll_name)
                        model_coll.children.link(part_coll)
                for c in ob.users_collection:
                    c.objects.unlink(ob)
                part_coll.objects.link(ob)

        # JBeam structure — nodes/beams/tris as wireframe meshes per part,
        # under a <model>_jbeam collection (hidden siblings of the meshes).
        if self.import_jbeam or self.import_jbeam_text:
            jstructs = collect_jbeam(parts_idx, chosen, slot_ctx)
        if self.import_jbeam and jstructs:
            if jstructs:
                jcol = bpy.data.collections.new(model + "_jbeam")
                model_coll.children.link(jcol)
                for pname, s in jstructs.items():
                    nodes = s["nodes"]
                    ids = list(nodes)
                    idx = {n: i for i, n in enumerate(ids)}
                    me = bpy.data.meshes.new("jbeam_" + pname)
                    edges = [(idx[a], idx[b]) for a, b in s["beams"]
                             if a in idx and b in idx]
                    faces = [tuple(idx[n] for n in t)
                             for t in s["tris"] if all(n in idx for n in t)]
                    faces += [tuple(idx[n] for n in q)
                              for q in s["quads"]
                              if all(n in idx for n in q)]
                    me.from_pydata([nodes[i] for i in ids], edges, faces)
                    ob = bpy.data.objects.new("jbeam_" + pname, me)
                    ob.display_type = 'WIRE'
                    ob["bng_part"] = pname
                    ob["bng_jbeam"] = True
                    ob["bng_node_ids"] = json.dumps(ids)
                    ob["bng_beam_pairs"] = json.dumps(
                        [[a, b] for a, b in s["beams"]
                         if a in idx and b in idx])
                    ob["bng_jbeam_file"] = s["file"]
                    if s.get("weights"):
                        ob["bng_node_weights"] = json.dumps(s["weights"])
                    if s.get("ops"):
                        ob["bng_node_ops"] = json.dumps(s["ops"])
                    if s.get("poff"):
                        ob["bng_part_offset"] = json.dumps(
                            list(s["poff"]))
                    if s.get("raw"):
                        ob["bng_raw_pos"] = json.dumps(s["raw"])
                    from ..core.jbeam_mesh import structure_sig
                    ob["bng_struct_sig"] = structure_sig(ob)
                    jcol.objects.link(ob)

        # Populate the text editor with the jbeam sources for imported
        # parts — one datablock per file, syntax highlight on.
        if self.import_jbeam_text and jstructs:
            for fpath in sorted({s["file"] for s in jstructs.values()}):
                if not any(getattr(t, "filepath", "") == fpath
                           for t in bpy.data.texts):
                    try:
                        t = bpy.data.texts.load(fpath)
                        t.use_module = False
                        pass
                    except Exception:
                        pass

        # Apply .pc colors to paint_design slot materials (index order
        # matches the game's paint slot assignment).
        colors = (pc or {}).get("colors") or []
        if colors:
            paint_mats = []
            for slot_id, allow, _d in all_slot_rows(parts_idx):
                if "paint_design" in (allow or []):
                    for pname in chosen:
                        cp = parts_idx.get(pname) or {}
                        if cp.get("slotType") in (allow or []):
                            paint_mats.append(pname)
            seen = set()
            for pname in paint_mats:
                if pname in seen:
                    continue
                seen.add(pname)
                ci = len(seen) - 1
                if ci >= len(colors):
                    break
                c = colors[ci]
                hexcol = c.get("color") if isinstance(c, dict) else c
                if not hexcol:
                    continue
                for ob in model_coll.all_objects:
                    if ob.get("bng_part") != pname:
                        continue
                    for slot in ob.material_slots:
                        m = slot.material
                        if m:
                            m["bng_pc_color"] = str(hexcol)
                            try:
                                import colorsys
                                h = str(hexcol).lstrip("#")
                                r, g, b = (int(h[i:i + 2], 16) / 255
                                           for i in (0, 2, 4))
                                m.diffuse_color = (r, g, b, 1.0)
                            except Exception:
                                pass

        # Stash the resolved config on the collection for .pc export /
        # part-swap workflows.
        try:
            model_coll["bng_vehicle_model"] = model
            model_coll["bng_vehicle_dir"] = vdir
            model_coll["bng_pc_name"] = pc.get("configName", "") \
                if isinstance(pc, dict) else ""
            # Verbatim .pc picks are the export source of truth — only
            # user-modified slots get rewritten. The resolved map (all
            # slots incl. defaults) is kept for part-swap lookups.
            orig_parts = (pc or {}).get("parts") or {}
            model_coll["bng_pc_parts"] = json.dumps(
                orig_parts if orig_parts
                else build_pc_parts(parts_idx, chosen))
            model_coll["bng_pc_resolved"] = json.dumps(
                build_pc_parts(parts_idx, chosen))
            model_coll["bng_pc_colors"] = json.dumps(
                (pc or {}).get("colors") or [])
            model_coll["bng_pc_vars"] = json.dumps(
                (pc or {}).get("vars") or {})
        except Exception:
            pass

        msg = f"{model}: {imported} mesh files imported"
        if skipped:
            msg += f", {len(skipped)} skipped ({'; '.join(skipped[:5])})"
            self.report({"WARNING"}, msg)
        else:
            self.report({"INFO"}, msg)
        return {"FINISHED"}


classes = (ImportVehicle,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
