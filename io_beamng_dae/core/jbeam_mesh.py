"""JBeam structure ↔ Blender mesh helpers — shared by .pc vehicle import
and standalone .jbeam import/export."""

import bpy
import json


def parse_part_structure(part_dict):
    """{nodes:{id:(x,y,z)}, beams:[(a,b)], tris:[(a,b,c)],
    quads:[(a,b,c,d)]} from a raw jbeam part dict."""
    nodes, beams, tris, quads, weights = {}, [], [], [], {}
    wcol = -1
    for r in part_dict.get("nodes") or []:
        if isinstance(r, (list, tuple)) and r \
                and str(r[0]).rstrip(":") == "id":
            rl = [str(c).rstrip(":") for c in r]
            wcol = rl.index("nodeWeight") if "nodeWeight" in rl else -1
            continue
        if isinstance(r, (list, tuple)) and len(r) >= 4:
            try:
                nodes[str(r[0])] = (float(r[1]), float(r[2]), float(r[3]))
            except (ValueError, TypeError):
                continue
            if wcol >= 0 and len(r) > wcol:
                try:
                    weights[str(r[0])] = float(r[wcol])
                except (ValueError, TypeError):
                    pass
    for r in part_dict.get("beams") or []:
        if isinstance(r, (list, tuple)) and len(r) >= 2 \
                and str(r[0]).rstrip(":") != "id1":
            beams.append((str(r[0]), str(r[1])))
    for r in part_dict.get("triangles") or []:
        if isinstance(r, (list, tuple)) and len(r) >= 3 \
                and str(r[0]).rstrip(":") != "id1":
            tris.append(tuple(str(x) for x in r[:3]))
    for r in part_dict.get("quads") or []:
        if isinstance(r, (list, tuple)) and len(r) >= 4 \
                and str(r[0]).rstrip(":") != "id1":
            quads.append(tuple(str(x) for x in r[:4]))
    return {"nodes": nodes, "beams": beams, "tris": tris, "quads": quads,
            "weights": weights}


def build_object(name, s, wire=True):
    """Create a jbeam_* mesh object from a parsed structure dict."""
    nodes = s["nodes"]
    ids = list(nodes)
    idx = {n: i for i, n in enumerate(ids)}
    edges = [(idx[a], idx[b]) for a, b in s["beams"]
             if a in idx and b in idx]
    faces = [tuple(idx[n] for n in t)
             for t in s["tris"] if all(n in idx for n in t)]
    faces += [tuple(idx[n] for n in q)
              for q in s["quads"] if all(n in idx for n in q)]
    me = bpy.data.meshes.new("jbeam_" + name)
    me.from_pydata([nodes[i] for i in ids], edges, faces)
    ob = bpy.data.objects.new("jbeam_" + name, me)
    if wire:
        ob.display_type = 'WIRE'
    ob["bng_jbeam"] = True
    ob["bng_node_ids"] = json.dumps(ids)
    ob["bng_beam_pairs"] = json.dumps(
        [[a, b] for a, b in s["beams"] if a in idx and b in idx])
    if s.get("weights"):
        ob["bng_node_weights"] = json.dumps(s["weights"])
    ob["bng_struct_sig"] = structure_sig(ob)
    return ob


def object_to_structure(ob):
    """Reconstruct jbeam tables from a jbeam_* object."""
    me = ob.data
    ids = json.loads(ob.get("bng_node_ids", "[]"))
    if len(ids) != len(me.vertices):
        ids = [f"n{i}" for i in range(len(me.vertices))]
    # Resolved placement: slot-modifier ops bake the authored position
    # into mesh verts at import — invert back to raw via the stamped
    # provenance so authored posX/Y/Z (and $ cells upstream) stay
    # untouched by write-back.
    ops = json.loads(ob.get("bng_node_ops", "null") or "null")
    poff = json.loads(ob.get("bng_part_offset", "null") or "null")
    raw_pos = json.loads(ob.get("bng_raw_pos", "null") or "null")
    nodes = []
    for v in me.vertices:
        co = (v.co.x, v.co.y, v.co.z)
        if ops:
            from .node_ops import invert_pos
            hint = (raw_pos or {}).get(ids[v.index])
            hint_x = (hint[0] + (poff or (0, 0, 0))[0]) if hint else co[0]
            part_pos = invert_pos(ops, hint_x, co)
            if part_pos is None:
                part_pos = co          # unreachable — keep resolved
            co = part_pos
        if poff:
            co = (co[0] - poff[0], co[1] - poff[1], co[2] - poff[2])
        nodes.append([ids[v.index], round(co[0], 5), round(co[1], 5),
                      round(co[2], 5)])
    # Face boundaries auto-create mesh edges — only count an edge as a
    # beam when it's an authored pair or bounds no polygon.
    pairs = {frozenset(map(str, p))
             for p in json.loads(ob.get("bng_beam_pairs", "[]") or "[]")}
    boundary = {tuple(sorted(k)) for p in me.polygons
                for k in p.edge_keys}
    beams = []
    for e in me.edges:
        if e.vertices[0] >= len(ids) or e.vertices[1] >= len(ids):
            continue
        pair = (ids[e.vertices[0]], ids[e.vertices[1]])
        if frozenset(pair) in pairs or \
                tuple(sorted((e.vertices[0], e.vertices[1]))) \
                not in boundary:
            beams.append([pair[0], pair[1]])
    tris, quads = [], []
    for p in me.polygons:
        row = [ids[i] for i in p.vertices if i < len(ids)]
        if len(row) == 3:
            tris.append(row)
        elif len(row) == 4:
            quads.append(row)
    return {"nodes": nodes, "beams": beams,
            "triangles": tris, "quads": quads}


def structure_sig(ob):
    """Content hash of the object's structure — compared against the
    bng_struct_sig prop stamped at import/sync to flag unsynced edits."""
    import hashlib
    s = object_to_structure(ob)
    return hashlib.md5(
        json.dumps(s, sort_keys=True, default=list).encode()
    ).hexdigest()


def _is_header(r):
    return str(r[0]).rstrip(":") in ("id", "id1") if r else False


def _merge_elem_rows(orig, wanted, ncols):
    """Splice wanted element rows into an existing table. Surviving
    elements keep their original row — every column past the id cells
    (beamSpring, deformGroup, breakGroup, ...) is preserved — with the
    id cells rewritten to the current order (unordered match also covers
    tri winding flips). Removed elements' rows drop, new rows append,
    header/marker/dict rows pass through untouched."""
    pool = [list(w)[:ncols] for w in wanted
            if isinstance(w, (list, tuple)) and len(w) >= ncols]
    out = []
    for r in orig:
        if not isinstance(r, (list, tuple)) or len(r) < ncols \
                or _is_header(r):
            out.append(r)
            continue
        key = set(str(x) for x in r[:ncols])
        hit = next((i for i, w in enumerate(pool)
                    if set(str(x) for x in w) == key), None)
        if hit is None:
            continue
        w = pool.pop(hit)
        new = list(r)
        new[:ncols] = [str(x) for x in w]
        out.append(new)
    out += pool
    return out


def merge_structure(part, s):
    """Merge an object_to_structure() result into a part dict in place —
    structure tables only, all other keys and every extra row column
    (nodeWeight, group, collision, beamSpring, ...) survive."""
    pos_cols = [1, 2, 3]
    rows = part.get("nodes") or []
    has_header = False
    for r in rows:
        if isinstance(r, (list, tuple)) and r \
                and str(r[0]).rstrip(":") == "id":
            has_header = True
            rl = [str(c).rstrip(":") for c in r]
            if all(c in rl for c in ("posX", "posY", "posZ")):
                pos_cols = [rl.index(c) for c in ("posX", "posY", "posZ")]
            break
    wanted = {str(w[0]): list(w) for w in s["nodes"]
              if isinstance(w, (list, tuple)) and w}
    out, used = [], set()
    for r in rows:
        if isinstance(r, (list, tuple)) and r and str(r[0]) in wanted:
            w = wanted[str(r[0])]
            new = list(r)
            for c, v in zip(pos_cols, w[1:4]):
                while len(new) <= c:
                    new.append(None)
                new[c] = v
            out.append(new)
            used.add(str(r[0]))
        elif isinstance(r, (list, tuple)) and len(r) >= 4 \
                and str(r[0]).rstrip(":") != "id":
            continue
        else:
            out.append(r)
    out += [w for w in s["nodes"] if str(w[0]) not in used]
    if not has_header:
        out.insert(0, ["id", "posX", "posY", "posZ"])
    part["nodes"] = out
    part["beams"] = _merge_elem_rows(part.get("beams") or [], s["beams"], 2)
    if s["triangles"]:
        part["triangles"] = _merge_elem_rows(
            part.get("triangles") or [], s["triangles"], 3)
    else:
        part.pop("triangles", None)
    if s["quads"]:
        part["quads"] = _merge_elem_rows(
            part.get("quads") or [], s["quads"], 4)
    else:
        part.pop("quads", None)
