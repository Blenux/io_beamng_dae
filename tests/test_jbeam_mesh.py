"""Tests for io_beamng_dae.core.jbeam_mesh — jbeam table ↔ mesh-object
structure conversion used by both .jbeam and .pc vehicle import."""

import json
import types

from io_beamng_dae.core import jbeam_mesh


PART = {
    "nodes": [
        ["id", "posX", "posY", "posZ"],
        ["n1", 0.0, 0.0, 0.0],
        ["n2", 1.0, 0.0, 0.0],
        ["n3", 0.0, 1.0, 0.0],
        ["n4", 0.0, 0.0, 1.0],
    ],
    "beams": [
        ["id1:", "id2:"],
        ["n1", "n2"],
        ["--group--"],
        ["n2", "n3"],
    ],
    "triangles": [
        ["id1", "id2", "id3"],
        ["n1", "n2", "n3"],
    ],
    "quads": [
        ["id1", "id2", "id3", "id4"],
        ["n1", "n2", "n3", "n4"],
    ],
}


class _V:
    def __init__(self, index, co):
        self.index = index
        self.co = types.SimpleNamespace(x=co[0], y=co[1], z=co[2])


class _Ob(dict):
    pass


def _mkpoly(vs):
    ns = types.SimpleNamespace(vertices=list(vs))
    ns.edge_keys = [tuple(sorted((vs[i], vs[(i + 1) % len(vs)])))
                    for i in range(len(vs))]
    return ns


def _fake_object(nodes, beams, tris, quads, ids=None):
    verts = [_V(i, nodes[ids[i]]) for i in range(len(ids))]
    idix = {n: i for i, n in enumerate(ids)}
    me = types.SimpleNamespace(
        vertices=verts,
        edges=[types.SimpleNamespace(vertices=(idix[a], idix[b]))
               for a, b in beams],
        polygons=[_mkpoly([idix[n] for n in t]) for t in tris] +
                 [_mkpoly([idix[n] for n in q]) for q in quads])
    ob = _Ob(bng_jbeam=True, bng_node_ids=json.dumps(ids),
             bng_beam_pairs=json.dumps([list(b) for b in beams]))
    ob.data = me
    return ob


def test_parse_part_structure():
    s = jbeam_mesh.parse_part_structure(PART)
    assert s["nodes"] == {"n1": (0, 0, 0), "n2": (1, 0, 0),
                          "n3": (0, 1, 0), "n4": (0, 0, 1)}
    # header row and the "--group--" separator are dropped
    assert s["beams"] == [("n1", "n2"), ("n2", "n3")]
    assert s["tris"] == [("n1", "n2", "n3")]
    assert s["quads"] == [("n1", "n2", "n3", "n4")]


def test_parse_part_structure_skips_bad_rows():
    s = jbeam_mesh.parse_part_structure({
        "nodes": [["bad", "x", "y", "z"], ["n1", 1, 2, 3],
                  {"not": "a row"}, ["short"]],
        "beams": [["n1"], "notarow"],
    })
    assert s["nodes"] == {"n1": (1.0, 2.0, 3.0)}
    assert s["beams"] == []
    assert s["tris"] == [] and s["quads"] == []


def test_parse_part_structure_empty():
    s = jbeam_mesh.parse_part_structure({})
    assert s["nodes"] == {} and s["beams"] == []
    assert s["tris"] == [] and s["quads"] == []


def test_build_object(monkeypatch):
    made = {}

    class _Meshes:
        @staticmethod
        def new(name):
            me = types.SimpleNamespace(name=name)
            def fpd(verts, edges, faces):
                me.verts, me.faces = verts, faces
                me.vertices = [
                    types.SimpleNamespace(index=i,
                                          co=types.SimpleNamespace(
                                              x=c[0], y=c[1], z=c[2]))
                    for i, c in enumerate(verts)]
                me.polygons = [_mkpoly(list(f)) for f in faces]
                me.edges = [types.SimpleNamespace(vertices=tuple(e))
                            for e in edges]
            me.from_pydata = fpd
            made["mesh"] = me
            return me

    class _Objects:
        @staticmethod
        def new(name, me):
            ob = _Ob()
            ob.data = me
            return ob

    bpy = types.SimpleNamespace(
        data=types.SimpleNamespace(meshes=_Meshes, objects=_Objects))
    monkeypatch.setattr(jbeam_mesh, "bpy", bpy)

    s = jbeam_mesh.parse_part_structure(PART)
    ob = jbeam_mesh.build_object("testpart", s)
    me = made["mesh"]
    assert len(me.verts) == 4
    assert len(me.edges) == 2
    assert sorted(len(f) for f in me.faces) == [3, 4]
    assert ob["bng_jbeam"] is True
    assert set(json.loads(ob["bng_node_ids"])) == {"n1", "n2", "n3", "n4"}
    assert json.loads(ob["bng_beam_pairs"]) == [["n1", "n2"], ["n2", "n3"]]
    assert ob.display_type == 'WIRE'


def test_object_to_structure_round_trip():
    s = jbeam_mesh.parse_part_structure(PART)
    ids = list(s["nodes"])
    ob = _fake_object(s["nodes"], s["beams"], s["tris"], s["quads"], ids)
    out = jbeam_mesh.object_to_structure(ob)
    assert {r[0]: tuple(r[1:]) for r in out["nodes"]} == \
        {k: tuple(v) for k, v in s["nodes"].items()}
    assert {tuple(r) for r in out["beams"]} == set(s["beams"])
    assert [tuple(r) for r in out["triangles"]] == s["tris"]
    assert [tuple(r) for r in out["quads"]] == s["quads"]


def test_object_to_structure_fallback_ids():
    ids = ["n1", "n2"]
    ob = _fake_object({"n1": (0, 0, 0), "n2": (1, 0, 0)},
                      [("n1", "n2")], [], [], ids)
    ob["bng_node_ids"] = json.dumps(["only-one"])
    out = jbeam_mesh.object_to_structure(ob)
    # stored id list no longer matches the vertex count -> generated ids
    assert [r[0] for r in out["nodes"]] == ["n0", "n1"]
    assert [tuple(r) for r in out["beams"]] == [("n0", "n1")]


def _part_full():
    return {
        "information": {"authors": "x"},
        "nodes": [
            ["id", "posX", "posY", "posZ", "nodeWeight", "group"],
            ["--g_a--"],
            ["n1", 0, 0, 0, 1.5, "g_a"],
            ["n2", 1, 0, 0, 2.0, "g_a"],
            ["n9", 9, 9, 9, 3.0, "g_a"],
            {"nodeWeight": 1.0},
        ],
        "beams": [
            ["id1:", "id2:", "beamSpring"],
            ["n1", "n2", 5000],
            ["n2", "n1", 7000],
        ],
        "triangles": [
            ["id1:", "id2:", "id3:", "pressurePSI"],
            ["n1", "n2", "n3", 10],
        ],
        "other_table": [["a"], ["b"]],
    }


def test_merge_structure_preserves_columns():
    part = _part_full()
    s = {
        "nodes": [["n1", 5.0, 6.0, 7.0], ["n2", 1.0, 0, 0],
                  ["n3", 0, 0, 1.0]],
        "beams": [["n2", "n1"], ["n1", "n2"]],
        "triangles": [["n3", "n2", "n1"]],
        "quads": [],
    }
    jbeam_mesh.merge_structure(part, s)
    n = part["nodes"]
    # header + marker + trailing dict row all verbatim
    assert n[0] == ["id", "posX", "posY", "posZ", "nodeWeight", "group"]
    assert n[1] == ["--g_a--"]
    assert n[2] == ["n1", 5.0, 6.0, 7.0, 1.5, "g_a"]   # extra cols kept
    assert n[3] == ["n2", 1.0, 0, 0, 2.0, "g_a"]
    assert n[4] == {"nodeWeight": 1.0}
    # deleted node row gone, new node appended at end
    assert all(not (isinstance(r, list) and r and r[0] == "n9")
               for r in n)
    assert n[-1] == ["n3", 0, 0, 1.0]
    # beams keep beamSpring; both (n1,n2) directions matched as sets
    b = part["beams"]
    assert b[0] == ["id1:", "id2:", "beamSpring"]
    assert b[1] == ["n2", "n1", 5000] or b[1] == ["n1", "n2", 5000]
    assert b[1][2] == 5000 and b[2][2] == 7000
    # winding flip: set-matched, id cells rewritten, pressurePSI kept
    assert part["triangles"][1] == ["n3", "n2", "n1", 10]
    # unrelated table untouched
    assert part["other_table"] == [["a"], ["b"]]


def test_merge_structure_nonstandard_column_order():
    part = {"nodes": [["id", "group", "posX", "posY", "posZ"],
                      ["n1", "g", 0, 0, 0]]}
    s = {"nodes": [["n1", 1.0, 2.0, 3.0]], "beams": [],
         "triangles": [], "quads": []}
    jbeam_mesh.merge_structure(part, s)
    assert part["nodes"][1] == ["n1", "g", 1.0, 2.0, 3.0]


def test_merge_structure_empty_part():
    part = {}
    s = {"nodes": [["n1", 0, 0, 0], ["n2", 1, 0, 0]],
         "beams": [["n1", "n2"]], "triangles": [["n1", "n2", "n1"]],
         "quads": []}
    jbeam_mesh.merge_structure(part, s)
    assert part["nodes"][0] == ["id", "posX", "posY", "posZ"]
    assert part["nodes"][1:] == [["n1", 0, 0, 0], ["n2", 1, 0, 0]]
    assert part["beams"] == [["n1", "n2"]]
    assert part["triangles"] == [["n1", "n2", "n1"]]
    assert "quads" not in part


def test_merge_structure_drops_empty_tables():
    part = _part_full()
    s = {"nodes": [["n1", 0, 0, 0], ["n2", 1, 0, 0], ["n9", 9, 9, 9]],
         "beams": [], "triangles": [], "quads": []}
    jbeam_mesh.merge_structure(part, s)
    assert "triangles" not in part and "quads" not in part


def test_parse_part_structure_weights():
    part = {
        "nodes": [
            ["id", "posX", "posY", "posZ", "nodeWeight"],
            ["n1", 0, 0, 0, 1.5],
            ["n2", 1, 0, 0, 2.0],
        ],
    }
    s = jbeam_mesh.parse_part_structure(part)
    assert s["weights"] == {"n1": 1.5, "n2": 2.0}


def test_parse_part_structure_weights_optional():
    s = jbeam_mesh.parse_part_structure(PART)
    assert s["weights"] == {}


def test_structure_sig_changes_on_edit():
    ids = ["n1", "n2"]
    ob = _fake_object({"n1": (0, 0, 0), "n2": (1, 0, 0)},
                      [("n1", "n2")], [], [], ids)
    sig1 = jbeam_mesh.structure_sig(ob)
    assert sig1 == jbeam_mesh.structure_sig(ob)   # deterministic
    ob.data.vertices[0].co.x = 5.0
    assert jbeam_mesh.structure_sig(ob) != sig1   # dirty flag triggers
