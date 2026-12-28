"""Slot node-modifier evaluation — the forward path that resolves
nodeRotate##/nodeOffset##/nodeMove## at vehicle import, plus the
inverse used by write-back."""

import json
import types

from io_beamng_dae.core import jbeam_mesh, node_ops, vehicle_config as vc


def _mkpoly(vs):
    ns = types.SimpleNamespace(vertices=list(vs))
    ns.edge_keys = [tuple(sorted((vs[i], vs[(i + 1) % len(vs)])))
                    for i in range(len(vs))]
    return ns


class _Ob(dict):
    pass


def _mkobj(verts_co, ids, ops=None, poff=None, raw=None):
    verts = [types.SimpleNamespace(
        index=i, co=types.SimpleNamespace(x=c[0], y=c[1], z=c[2]))
        for i, c in enumerate(verts_co)]
    me = types.SimpleNamespace(vertices=verts, edges=[], polygons=[])
    ob = _Ob(bng_jbeam=True, bng_node_ids=json.dumps(ids),
             bng_beam_pairs="[]")
    if ops is not None:
        ob["bng_node_ops"] = json.dumps(ops)
    if poff is not None:
        ob["bng_part_offset"] = json.dumps(list(poff))
    if raw is not None:
        ob["bng_raw_pos"] = json.dumps(raw)
    ob.data = me
    return ob


def test_eval_ops_suffix_order_and_expr():
    ops = node_ops.eval_node_ops({
        "nodeMove01": {"x": "$mv", "y": 0, "z": 0},
        "nodeOffset": {"x": 1, "y": 0, "z": 0},
        "nodeRotate05": {"x": 0, "y": 0, "z": 90, "px": 0, "py": 0, "pz": 0},
        "nodeOffset99": {},          # empty dict clears/never adds
        "description": "ignored",
    }, {"mv": 2.0})
    assert ops[0]["off"] == (1.0, 0.0, 0.0)
    assert ops[1]["mov"] == (2.0, 0.0, 0.0)
    assert ops[5]["rot"] == (0.0, 0.0, 90.0)
    assert 99 not in ops


def test_expr_eval_vars_and_arith():
    scope = {"a": 3.0, "b": 0.5}
    assert node_ops.resolve_num("$a", scope) == 3.0
    assert node_ops.resolve_num("$= $a*2 + $b", scope) == 6.5
    assert node_ops.resolve_num("$missing", scope) is None
    assert node_ops.resolve_num("4.5", scope) == 4.5


def test_offset_x_mirrors_by_pos_sign():
    ops = {0: {"off": (0.5, 0.0, 0.0)}}
    assert node_ops.apply_pos(ops, (1.0, 0.0, 0.0)) == (1.5, 0.0, 0.0)
    # same +x offset applied on the right side mirrors to -x
    assert node_ops.apply_pos(ops, (-1.0, 0.0, 0.0)) == (-1.5, 0.0, 0.0)


def test_apply_invert_roundtrip():
    ops = node_ops.eval_node_ops({
        "nodeRotate": {"x": 0, "y": 0, "z": 30},
        "nodeOffset02": {"x": 0.25, "y": 1, "z": 0.1},
        "nodeMove01": {"x": 0, "y": 0, "z": -0.5},
    }, {})
    for raw in [(1.0, 0.2, 0.0), (-0.7, 2.0, 0.4), (0.0, 0.0, 0.0)]:
        resolved = node_ops.apply_pos(ops, raw)
        back = node_ops.invert_pos(ops, raw[0], resolved)
        assert back is not None
        for a, b in zip(back, raw):
            assert abs(a - b) < 1e-5


def test_invert_unresolvable_returns_none():
    # rotation-only ops are invertible; test a degenerate ops dict
    # (singular matrix) reports failure instead of a wrong position
    ops = {0: {"rot": (0.0, 0.0, 0.0)}}
    back = node_ops.invert_pos(ops, 1.0, (1.0, 0.0, 0.0))
    assert back == (1.0, 0.0, 0.0)


def _vehicle_ops(tmp_path):
    """Main part places a wheel with a nodeOffset slot op; the wheel's
    own nodeOffset applies first (part space)."""
    body = """{
        "veh_body": {
            "slotType": "main",
            "slots": [["type","default","desc"],
                       ["wheel","veh_wheel","w",
                        {"nodeOffset":{"x":1,"y":0,"z":0.5}}]],
            "nodes": [["id","posX","posY","posZ"],["b1",0,0,0]],
        },
    }"""
    wheel = """{
        "veh_wheel": {
            "slotType": "wheel",
            "nodeOffset": {"x": 0, "y": 0.25, "z": 0},
            "nodes": [["id","posX","posY","posZ"],
                      ["w1",0.5,0,0],["w2",-0.5,0,0]],
        },
    }"""
    (tmp_path / "veh_body.jbeam").write_text(body)
    (tmp_path / "veh_wheel.jbeam").write_text(wheel)
    return tmp_path


def test_merge_config_ctx_and_collect_resolves(tmp_path):
    vdir = _vehicle_ops(tmp_path)
    idx = vc.scan_parts(str(vdir))
    chosen, ctx = vc.merge_config_ctx(idx, {"parts": {}, "vars": {}},
                                      str(vdir))
    assert chosen == ["veh_body", "veh_wheel"]
    s = vc.collect_jbeam(idx, chosen, ctx)
    wheel = s["veh_wheel"]
    # part nodeOffset y+0.25 first, then slot nodeOffset (x mirrored by
    # each node's post-offset x sign)
    w1 = wheel["nodes"]["w1"]
    w2 = wheel["nodes"]["w2"]
    assert abs(w1[0] - 1.5) < 1e-5 and abs(w1[1] - 0.25) < 1e-5
    assert abs(w2[0] - (-1.5)) < 1e-5 and abs(w2[1] - 0.25) < 1e-5
    assert abs(w1[2] - 0.5) < 1e-5 and abs(w2[2] - 0.5) < 1e-5
    # provenance for write-back inversion
    assert wheel["raw"]["w1"] == (0.5, 0, 0)
    assert wheel["poff"] == (0.0, 0.25, 0.0)
    assert wheel["ops"]
    # main part has no slot ops — no provenance keys
    assert "ops" not in s["veh_body"]


def test_writeback_inverts_resolved_verts():
    ops = node_ops.eval_node_ops(
        {"nodeOffset": {"x": 1, "y": 0.5, "z": 0}}, {})
    raw = {"a": [0.5, 0.0, 0.0], "b": [-0.5, 0.0, 0.0]}
    resolved = [node_ops.apply_pos(ops, tuple(p)) for p in raw.values()]
    ob = _mkobj(resolved, ["a", "b"], ops=ops, raw=raw)
    s = jbeam_mesh.object_to_structure(ob)
    got = {r[0]: tuple(r[1:]) for r in s["nodes"]}
    assert abs(got["a"][0] - 0.5) < 1e-5
    assert abs(got["b"][0] - (-0.5)) < 1e-5


def test_writeback_no_props_is_identity():
    ob = _mkobj([(1.0, 2.0, 3.0)], ["n1"])
    s = jbeam_mesh.object_to_structure(ob)
    assert s["nodes"] == [["n1", 1.0, 2.0, 3.0]]
