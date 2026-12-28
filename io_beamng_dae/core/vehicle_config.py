"""Vehicle .pc config + JBeam part-tree handling for the Import Vehicle
operator. Walks a vehicle dir for *.jbeam parts, merges a .pc config
(or defaults) into a slot->part selection, and collects the flexbody
mesh references the game would spawn."""

import os
import glob
import shutil
import tempfile
import zipfile
from ..vendor.beamng_materials import _sjson

_EXTRACT_ROOT = os.path.join(tempfile.gettempdir(), "io_beamng_dae_extract")


def resolve_vehicle_dir(path, vehicles_root=""):
    """Normalize a user-supplied vehicle location to a real directory.

    - dir containing *.jbeam / *.materials.json → itself
    - dir named 'pc'/'configs' (or a .pc file) → its vehicle parent
    - .zip (game vehicle package) → extract to temp, return tempdir
    - bare vehicle name → vehicles_root/<name>/ or <name>.zip
    """
    if path.startswith("modzip|"):
        _, zp, vn = path.split("|", 2)
        return resolve_vehicle_dir(_extract_mod_vehicle(zp, vn))

    path = os.path.normpath(path) if path else ""

    if os.path.isfile(path):
        if path.lower().endswith(".pc"):
            path = os.path.dirname(path)
        elif zipfile.is_zipfile(path):
            dest = os.path.join(_EXTRACT_ROOT,
                                os.path.splitext(os.path.basename(path))[0])
            if not os.path.isdir(dest):
                os.makedirs(dest, exist_ok=True)
                with zipfile.ZipFile(path) as z:
                    z.extractall(dest)
            path = dest
        else:
            path = os.path.dirname(path)

    if not os.path.isdir(path) and vehicles_root:
        for cand in (os.path.join(vehicles_root, path),
                     os.path.join(vehicles_root, path + ".zip")):
            if os.path.isdir(cand) or zipfile.is_zipfile(cand):
                return resolve_vehicle_dir(cand)

    def _has_content(d):
        return glob.glob(os.path.join(d, "*.jbeam")) \
            or glob.glob(os.path.join(d, "*.materials.json")) \
            or glob.glob(os.path.join(d, "*", "*.jbeam"))

    # Climb only out of known config subdirs (pc/, configs/, dynamicDecals/)
    while os.path.isdir(path) and not _has_content(path) \
            and os.path.basename(path) in ("pc", "configs", "dynamicDecals"):
        path = os.path.dirname(path)

    # Descend into extracted-zip layouts (vehicles/<name>/ inside the zip)
    if os.path.isdir(path) and not _has_content(path):
        for vsub in glob.glob(os.path.join(path, "vehicles", "*")):
            if os.path.isdir(vsub) and _has_content(vsub):
                path = vsub
                break

    return path


def scan_vehicles(vehicles_root):
    """{name: path} of vehicle dirs and zips under a content/vehicles dir."""
    out = {}
    if not vehicles_root or not os.path.isdir(vehicles_root):
        return out
    for e in sorted(os.listdir(vehicles_root)):
        p = os.path.join(vehicles_root, e)
        if os.path.isdir(p):
            out[e] = p
        elif e.endswith(".zip") and zipfile.is_zipfile(p):
            out[e[:-4]] = p
    return out


def _load(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            d = _sjson.parse(f.read())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def scan_pc_configs(vehicle_dir):
    """{basename: path} for every .pc config under the vehicle dir."""
    out = {}
    for pat in ("*.pc", "pc/*.pc", "configs/*.pc"):
        for p in sorted(glob.glob(os.path.join(vehicle_dir, pat))):
            out[os.path.basename(p)] = p
    return out


def load_pc(path):
    """Normalized .pc config dict."""
    d = _load(path)
    return {
        "model": d.get("model", ""),
        "parts": dict(d.get("parts") or {}),
        "colors": list(d.get("colors") or []),
        "vars": dict(d.get("vars") or {}),
        "configName": d.get("configName", ""),
    }


def scan_parts(vehicle_dir, common_dir=""):
    """{partName: {slotType, file, slots, flexbodies}} from every
    *.jbeam under the vehicle dir, plus vehicles/common (shared parts —
    wheels, tires, plates — resolve globally in the game)."""
    out = {}
    extra = common_dir if isinstance(common_dir, (list, tuple)) \
        else ([common_dir] if common_dir else [])
    roots = [vehicle_dir] + [d for d in extra if d]
    for root in roots:
        for p in sorted(glob.glob(os.path.join(root, "**", "*.jbeam"),
                                 recursive=True)):
            for name, part in _load(p).items():
                if not isinstance(part, dict):
                    continue
                out.setdefault(name, {
                    "slotType": part.get("slotType", ""),
                    "file": p,
                    "slots": part.get("slots") or [],
                    "slots2": part.get("slots2") or [],
                    "flexbodies": part.get("flexbodies") or [],
                    "variables": part.get("variables") or [],
                })
    return out


def slot_entries(parts_idx):
    """Every declared slot: [(slot_id, default_part, description)]."""
    out = []
    for _name, p in parts_idx.items():
        for s in p["slots"]:
            if isinstance(s, (list, tuple)) and s and s[0] != "type":
                out.append((s[0], s[1] if len(s) > 1 else "",
                            s[2] if len(s) > 2 else ""))
            elif isinstance(s, dict):
                out.append((s.get("type", ""), s.get("default", ""),
                            s.get("description", "")))
        # slots2: [['name','allowTypes','denyTypes','default','description'],...]
        for s in p.get("slots2") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "name":
                out.append((s[0], s[3] if len(s) > 3 else "",
                            s[4] if len(s) > 4 else ""))
    return out


def merge_config(parts_idx, pc, vehicle_dir=""):
    """Part names the config resolves to. .pc picks seed the selection,
    then each chosen part's own declared sub-slots expand recursively
    (pick = pc override or the slot's default). With no .pc, seed from
    the vehicle's own main-type parts. 'none' slots are skipped."""
    sel = dict(pc.get("parts") or {}) if pc else {}
    chosen, queue = [], []

    def _add(p):
        if p and p != "none" and p not in chosen:
            chosen.append(p)
            queue.append(p)

    # The main/body part is implicit — .pc never lists it; always seed
    # the vehicle's own main-type parts (common's standalone props are
    # excluded by the file-scope check).
    for name, p in parts_idx.items():
        if p["slotType"] in ("main", "body") \
                and (not vehicle_dir or p["file"].startswith(vehicle_dir)):
            _add(name)
    for part in sel.values():
        _add(part)

    def _slot_parts(part):
        p = parts_idx.get(part, {})
        for s in p.get("slots") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "type":
                yield s[0], (s[1] if len(s) > 1 else "")
            elif isinstance(s, dict):
                yield s.get("type", ""), s.get("default", "")
        for s in p.get("slots2") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "name":
                yield s[0], (s[3] if len(s) > 3 else "")

    while queue:
        pname = queue.pop(0)
        for slot_id, default in _slot_parts(pname):
            _add(sel.get(slot_id) or default)
    return chosen


def _slot_row(s):
    """(slot_id, default, options) for one slot row — v1 lists carry the
    options dict as the last element, dict rows are their own options."""
    if isinstance(s, dict):
        return s.get("type", ""), s.get("default", ""), s
    if isinstance(s, (list, tuple)) and s:
        opts = s[-1] if isinstance(s[-1], dict) else None
        return s[0], (s[1] if len(s) > 1 else ""), opts or {}
    return "", "", {}


def _slot_rows(p):
    """(slot_id, default, options) for every slot declared by a part."""
    for s in p.get("slots") or []:
        sid, d, o = _slot_row(s)
        if sid and sid != "type":
            yield sid, d, o
    for s in p.get("slots2") or []:
        if isinstance(s, (list, tuple)) and s and s[0] != "name":
            opts = s[-1] if isinstance(s[-1], dict) else {}
            yield s[0], (s[3] if len(s) > 3 else ""), opts


def merge_config_ctx(parts_idx, pc, vehicle_dir=""):
    """merge_config + slot placement context: {part_name: {"options":
    merged_slot_options, "scope": variable_scope}} for every chosen
    part.  Options merge root→leaf like the game's tableMerge; the
    scope stacks part variables, .pc vars and per-level slot 'variables'
    so nodeRotate##/nodeOffset##/nodeMove## evaluate resolved."""
    from .node_ops import merge_slot_options, compute_scope
    sel = dict(pc.get("parts") or {}) if pc else {}
    pc_vars = dict(pc.get("vars") or {}) if pc else {}
    chosen, ctx, queue = [], {}, []

    def _add(p, merged_opts, part_vars, slot_opts):
        if not p or p == "none" or p in chosen:
            return
        chosen.append(p)
        queue.append((p, merged_opts, part_vars, slot_opts))

    for name, p in parts_idx.items():
        if p["slotType"] in ("main", "body")                 and (not vehicle_dir or p["file"].startswith(vehicle_dir)):
            _add(name, {}, [], [])
    for slot_id, part in sel.items():
        _add(part, {}, [], [])

    while queue:
        pname, merged_opts, part_vars, slot_opts = queue.pop(0)
        rec = parts_idx.get(pname) or {}
        # Scope: part vars root→leaf (incl. this part), then .pc vars,
        # then each ancestor slot ROW's 'variables' — the raw row dict
        # chain, not the merged ops dict (which strips bookkeeping).
        ctx[pname] = {
            "options": merged_opts,
            "scope": compute_scope(
                part_vars + [rec.get("variables")], slot_opts, pc_vars),
        }
        for slot_id, default, opts in _slot_rows(rec):
            pick = sel.get(slot_id) or default
            _add(pick, merge_slot_options(merged_opts, opts),
                 part_vars + [rec.get("variables")],
                 slot_opts + [opts])
    return chosen, ctx


def collect_flexbodies(parts_idx, chosen):
    """Flexbody mesh-name -> part name, plus ordered (part, mesh_name)
    pairs. jbeam flexbodies rows are tables: ['mesh','[group]:',...]
    header then data rows like ['covet_body',['covet_body']] — col0 is
    the mesh NAME inside a .dae, not a file path."""
    name_to_part = {}
    pairs = []
    meta = {}
    for pname in chosen:
        part = parts_idx.get(pname)
        if not part:
            continue
        pending_t = None
        for fb in part["flexbodies"]:
            if isinstance(fb, dict) and "mesh" not in fb:
                pending_t = fb
                continue
            if isinstance(fb, dict):
                mesh = fb.get("mesh") or ""
                t = fb
            elif isinstance(fb, (list, tuple)) and fb:
                mesh = fb[0]
                t = pending_t
                pending_t = None
            else:
                continue
            if not isinstance(mesh, str) or not mesh or mesh == "mesh":
                continue
            if mesh not in name_to_part:
                name_to_part[mesh] = pname
                pairs.append((pname, mesh))
                meta[mesh] = t or {}
            elif t:
                meta[mesh].update(t)
    return pairs, name_to_part, meta


def scan_mesh_names(dae_path):
    """Geometry + node names in a COLLADA file — cheap regex scan, no
    full parse."""
    import re
    try:
        text = open(dae_path, encoding="utf-8", errors="replace").read()
    except Exception:
        return set()
    return set(re.findall(r'<(?:geometry|node)[^>]*\bname="([^"]+)"', text))


def collect_files(vehicle_dir, name_to_part, common_dir=""):
    """{file: [mesh_names]} — map flexbody mesh names onto the .dae/.cdae
    files under the vehicle dir (and vehicles/common) that contain them."""
    files = {}
    extra = common_dir if isinstance(common_dir, (list, tuple)) \
        else ([common_dir] if common_dir else [])
    roots = [vehicle_dir] + [d for d in extra if d]
    dae_files = []
    for r in roots:
        dae_files += sorted(glob.glob(os.path.join(r, "**", "*.dae"),
                                     recursive=True))
    # mesh name -> file, from .dae headers
    for p in dae_files:
        for n in scan_mesh_names(p):
            if n in name_to_part:
                files.setdefault(p, []).append(n)
    # .cdae names aren't cheaply scannable — import them when any flexbody
    # name is still unmapped (they're the vehicle's own cdae variants)
    mapped = set()
    for names in files.values():
        mapped.update(names)
    leftover = [n for n in name_to_part if n not in mapped]
    if leftover:
        for r in roots:
            for p in sorted(glob.glob(os.path.join(r, "**", "*.cdae"),
                                      recursive=True)):
                # Skip .cdae twins of .dae sources — same content
                if os.path.isfile(os.path.splitext(p)[0] + ".dae"):
                    continue
                files.setdefault(p, [])
    return files


def build_pc_parts(parts_idx, chosen):
    """Recover {slotId: partName} for export — every slot whose chosen
    occupant is in `chosen` (matched by default name or allowTypes)."""
    chosen_set = set(chosen)
    out = {}

    def _pick(cands):
        for c in cands:
            if c in chosen_set:
                return c
        return None

    for _pname, p in parts_idx.items():
        for s in p.get("slots2") or []:
            if not (isinstance(s, (list, tuple)) and s and s[0] != "name"):
                continue
            sid = s[0]
            allow = s[1] if len(s) > 1 and isinstance(s[1], list) else []
            default = s[3] if len(s) > 3 else ""
            pick = _pick([default] + [c for c in chosen_set
                                      if (parts_idx.get(c) or {}).get("slotType") in allow])
            if pick and sid not in out:
                out[sid] = pick
        for s in p.get("slots") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "type":
                sid, default = s[0], (s[1] if len(s) > 1 else "")
            elif isinstance(s, dict):
                sid, default = s.get("type", ""), s.get("default", "")
            else:
                continue
            pick = _pick([default] + [c for c in chosen_set
                                      if (parts_idx.get(c) or {}).get("slotType") == sid])
            if pick and sid not in out:
                out[sid] = pick
    return out


def all_slot_rows(parts_idx):
    """(slotId, allowTypes, default) for every slot declared by any part —
    both slots and slots2 formats."""
    for _name, p in parts_idx.items():
        for s in p.get("slots") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "type":
                yield s[0], [], (s[1] if len(s) > 1 else "")
            elif isinstance(s, dict):
                yield s.get("type", ""), [], s.get("default", "")
        for s in p.get("slots2") or []:
            if isinstance(s, (list, tuple)) and s and s[0] != "name":
                allow = s[1] if len(s) > 1 and isinstance(s[1], list) else []
                yield s[0], allow, (s[3] if len(s) > 3 else "")


def scan_mod_vehicles(mods_dir):
    """{veh_name: token} for vehicles inside user mods — 'modzip|<zip>|<name>'
    for zipped mods, plain dir path for mods/unpacked/. Mod entries override
    same-named game vehicles (last-mounted-wins, like the VFS)."""
    out = {}
    if not mods_dir or not os.path.isdir(mods_dir):
        return out
    for e in sorted(os.listdir(mods_dir)):
        p = os.path.join(mods_dir, e)
        if e.lower().endswith(".zip") and zipfile.is_zipfile(p):
            try:
                with zipfile.ZipFile(p) as z:
                    names = z.namelist()
            except Exception:
                continue
            vehs = set()
            for n in names:
                segs = n.replace("\\", "/").split("/")
                for i, s in enumerate(segs[:-2]):
                    if s == "vehicles":
                        vehs.add(segs[i + 1])
                        break
            for v in sorted(vehs):
                out[v] = "modzip|" + p + "|" + v
        elif os.path.isdir(p):
            # unpacked mod layouts: <mod>/vehicles/<name>
            uv = os.path.join(p, "vehicles")
            if os.path.isdir(uv):
                for v in os.listdir(uv):
                    vd = os.path.join(uv, v)
                    if os.path.isdir(vd):
                        out[v] = vd
            # mods/unpacked/<mod>/vehicles/<name>
            up = os.path.join(p, "unpacked")
            if os.path.isdir(up):
                for m in os.listdir(up):
                    muv = os.path.join(up, m, "vehicles")
                    if os.path.isdir(muv):
                        for v in os.listdir(muv):
                            vd = os.path.join(muv, v)
                            if os.path.isdir(vd):
                                out[v] = vd
    return out


def _extract_mod_vehicle(zip_path, veh_name):
    """Extract vehicles/<name>/ (+ vehicles/common/) from a mod zip to the
    shared temp root; returns the vehicle dir inside it."""
    stem = os.path.splitext(os.path.basename(zip_path))[0]
    dest = os.path.join(_EXTRACT_ROOT, "mods", stem)

    def _vehdir():
        for d in glob.glob(os.path.join(dest, "vehicles", "*")):
            if os.path.isdir(d) and \
                    os.path.basename(d).lower() == veh_name.lower():
                return d
        return os.path.join(dest, "vehicles", veh_name)

    vehdir = _vehdir()
    if os.path.isfile(os.path.join(vehdir, ".bng_extracted")):
        return vehdir
    want = ("vehicles/" + veh_name + "/").lower()
    common = "vehicles/common/"
    os.makedirs(vehdir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n.endswith("/"):
                continue
            nl = n.replace("\\", "/")
            low = nl.lower()
            if not (low.startswith(want) or low.startswith(common)):
                continue
            out = os.path.join(dest, *nl.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(n) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
    open(os.path.join(vehdir, ".bng_extracted"), "w").close()
    return _vehdir()


def collect_jbeam(parts_idx, chosen, ctx=None):
    """{part: {nodes:{id:(x,y,z)}, beams:[(a,b)], tris:[(a,b,c)],
    quads:[(a,b,c,d)]}} — jbeam structure re-parsed from each chosen
    part's source file (scan_parts doesn't retain it). With `ctx` from
    merge_config_ctx, node positions resolve like the game: part-level
    nodeOffset, then the slot's evaluated node ops — and each entry
    carries 'ops'/'poff'/'raw' provenance so write-back can invert."""
    from .node_ops import (eval_node_ops, part_node_offset, apply_pos)
    file_cache = {}
    out = {}
    for pname in chosen:
        rec = parts_idx.get(pname)
        if not rec:
            continue
        f = rec["file"]
        if f not in file_cache:
            file_cache[f] = _load(f)
        d = (file_cache[f] or {}).get(pname) or {}
        nodes, beams, tris, quads, weights = {}, [], [], [], {}
        wcol = -1
        for r in d.get("nodes") or []:
            if isinstance(r, (list, tuple)) and r \
                    and str(r[0]).rstrip(":") == "id":
                rl = [str(c).rstrip(":") for c in r]
                wcol = rl.index("nodeWeight") \
                    if "nodeWeight" in rl else -1
                continue
            if isinstance(r, (list, tuple)) and len(r) >= 4:
                try:
                    nodes[str(r[0])] = (float(r[1]), float(r[2]),
                                        float(r[3]))
                except (ValueError, TypeError):
                    continue
                if wcol >= 0 and len(r) > wcol:
                    try:
                        weights[str(r[0])] = float(r[wcol])
                    except (ValueError, TypeError):
                        pass
        for r in d.get("beams") or []:
            if isinstance(r, (list, tuple)) and len(r) >= 2 \
                    and not str(r[0]).endswith(":"):
                beams.append((str(r[0]), str(r[1])))
        for r in d.get("triangles") or []:
            if isinstance(r, (list, tuple)) and len(r) >= 3:
                tris.append(tuple(str(x) for x in r[:3]))
        for r in d.get("quads") or []:
            if isinstance(r, (list, tuple)) and len(r) >= 4:
                quads.append(tuple(str(x) for x in r[:4]))
        if nodes:
            entry = {"nodes": nodes, "beams": beams,
                     "tris": tris, "quads": quads, "file": f,
                     "weights": weights}
            c = (ctx or {}).get(pname)
            if c:
                ops = eval_node_ops(c["options"], c["scope"])
                poff = part_node_offset(d, c["scope"])
                if ops or any(poff):
                    entry["raw"] = dict(nodes)
                    entry["ops"] = ops
                    entry["poff"] = poff
                    nodes = {nid: apply_pos(
                        ops, (p[0] + poff[0], p[1] + poff[1],
                              p[2] + poff[2]))
                        for nid, p in nodes.items()}
                    entry["nodes"] = nodes
            out[pname] = entry
    return out
