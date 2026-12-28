"""Headless-Blender smoke test — run inside Blender:
    blender -b --factory-startup --python tests/blender_smoke.py

Exercises the real operator chain: .jbeam import -> mesh edit ->
sync-to-text -> .jbeam export, including column preservation and the
surgical text splice. Exits non-zero on failure."""

import json
import os
import sys
import tempfile
import traceback

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import bpy  # noqa: E402

JBEAM = """// header comment
{
    "veh_body": {
        "slotType": "main",
        "information": {"authors": "test", "name": "veh_body"},
        "nodes": [
            ["id", "posX", "posY", "posZ", "nodeWeight", "group"],
            ["n1", 0, 0, 0, 1.5, "g_a"],
            ["n2", 1, 0, 0, 2.0, "g_a"],
            ["n3", 0, 1, 0, 1.0, "g_a"],
        ],
        "beams": [
            ["id1:", "id2:", "beamSpring"],
            ["n1", "n2", 5000],
            ["n2", "n3", 7000],
        ],
        "triangles": [["id1","id2","id3"],["n1","n2","n3"]],
        "variables": {"width": 2},
    },
}
"""

_failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        _failures.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix="bng_smoke_")
    jpath = os.path.join(tmp, "veh.jbeam")
    with open(jpath, "w") as f:
        f.write(JBEAM)

    import io_beamng_dae
    io_beamng_dae.register()
    try:
        # ── import ──────────────────────────────────────────────────
        res = bpy.ops.import_scene.beamng_jbeam(
            filepath=jpath, load_text=True)
        check("import op finished", res == {"FINISHED"}, str(res))
        ob = next((o for o in bpy.data.objects if o.get("bng_jbeam")),
                  None)
        check("jbeam object created", ob is not None)
        if not ob:
            return
        check("node count", len(ob.data.vertices) == 3,
              str(len(ob.data.vertices)))
        # 2 beams + 1 face-boundary edge the tri auto-creates
        check("mesh edges", len(ob.data.edges) == 3,
              str(len(ob.data.edges)))
        check("weights prop", json.loads(ob["bng_node_weights"]) ==
              {"n1": 1.5, "n2": 2.0, "n3": 1.0},
              ob.get("bng_node_weights"))
        sig0 = ob["bng_struct_sig"]
        check("sig stamped", bool(sig0))

        # ── edit a vertex → dirty flag ──────────────────────────────
        ob.data.vertices[0].co.x = 5.0
        from io_beamng_dae.core.jbeam_mesh import structure_sig
        check("sig detects edit",
              structure_sig(ob) != sig0)

        # ── sync to text (surgical splice) ──────────────────────────
        text = next(t for t in bpy.data.texts
                    if getattr(t, "filepath", "") == jpath)
        res = bpy.ops.beamng.jbeam_sync_to_text()
        check("sync op finished", res == {"FINISHED"}, str(res))
        src = text.as_string()
        check("new pos spliced", '["n1", 5' in src)
        check("comment survives", "// header comment" in src)
        check("variables survive", '"width": 2' in src)
        check("extra node columns survive", '"nodeWeight"' in src)
        check("beamSpring survives", "beamSpring" in src)
        check("sig re-stamped", ob["bng_struct_sig"] != sig0 and
              structure_sig(ob) == ob["bng_struct_sig"])

        # ── export ──────────────────────────────────────────────────
        epath = os.path.join(tmp, "out.jbeam")
        res = bpy.ops.export_scene.beamng_jbeam(filepath=epath)
        check("export op finished", res == {"FINISHED"}, str(res))
        out = json.load(open(epath))
        body = out["veh_body"]
        n1 = next(r for r in body["nodes"]
                  if isinstance(r, list) and r and r[0] == "n1")
        check("exported pos", n1[1:4] == [5.0, 0, 0], str(n1))
        check("exported extra cols",
              n1[4] == 1.5 and n1[5] == "g_a", str(n1))
        check("exported beam cols", body["beams"][1][2] == 5000,
              str(body["beams"][1]))
        real_beams = [r for r in body["beams"]
                      if isinstance(r, list) and len(r) >= 2
                      and not str(r[0]).endswith(":")]
        check("no phantom beams", len(real_beams) == 2,
              str(real_beams))
        check("exported variables", body["variables"] == {"width": 2})
        check("exported slotType", body["slotType"] == "main")

        # ── jbeam info op (mass readout) ────────────────────────────
        bpy.context.view_layer.objects.active = ob
        res = bpy.ops.beamng.jbeam_node_info()
        check("info op finished", res == {"FINISHED"}, str(res))
    finally:
        io_beamng_dae.unregister()


try:
    main()
except Exception:
    traceback.print_exc()
    _failures.append("exception")

print(f"\n{'SMOKE OK' if not _failures else 'SMOKE FAILED: ' + ', '.join(_failures)}")
sys.exit(0 if not _failures else 1)
