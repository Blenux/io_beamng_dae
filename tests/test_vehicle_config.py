"""Tests for io_beamng_dae.core.vehicle_config — .pc config resolution,
part indexing and jbeam structure collection over synthetic vehicle
directories."""

import json
import os

from io_beamng_dae.core import vehicle_config as vc


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def _vehicle(tmp_path):
    """A two-part vehicle: main body with a wheel slot, wheel part with
    a tire slot. SJSON (trailing commas / comments) exercises the parser."""
    body = """{
        "veh_body": {
            "slotType": "main",
            "slots": [["type","default"],["wheel_front","veh_wheel","front wheel"]],
            "nodes": [["id","posX","posY","posZ"],["b1",0,0,0],["b2",1,0,0]],
            "beams": [["id1:","id2:"],["b1","b2"]],
            "flexbodies": [
                ["mesh","[group]:"],
                ["body_dae",["body_grp"]],
            ],
        },
    }"""
    wheel = """{
        "veh_wheel": {
            "slotType": "wheel",
            "slots2": [
                ["name","allowTypes","denyTypes","default","description"],
                ["tire",["tire"],[],"veh_tire",""],
            ],
            "nodes": [["id","posX","posY","posZ"],["w1",0,0,0]],
            "flexbodies": [
                ["mesh","[group]:"],
                {"deformGroup":"wheel_grp"},
                ["wheel_dae"],
            ],
        },
        "veh_tire": {
            "slotType": "tire",
            "nodes": [["id","posX","posY","posZ"],["t1",0,0,0]],
        },
    }"""
    _write(tmp_path / "veh_body.jbeam", body)
    _write(tmp_path / "veh_wheel.jbeam", wheel)
    return tmp_path


def test_load_and_scan_parts(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    assert set(idx) == {"veh_body", "veh_wheel", "veh_tire"}
    assert idx["veh_body"]["slotType"] == "main"
    assert idx["veh_wheel"]["slots2"][0][0] == "name"  # header row kept
    assert str(tmp_path) in idx["veh_body"]["file"]


def test_slot_entries_both_formats(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    entries = dict((s[0], s) for s in vc.slot_entries(idx))
    assert entries["wheel_front"] == ("wheel_front", "veh_wheel",
                                      "front wheel")
    assert entries["tire"] == ("tire", "veh_tire", "")


def test_merge_config_defaults(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    chosen = vc.merge_config(idx, {"parts": {}}, str(vdir))
    assert chosen == ["veh_body", "veh_wheel", "veh_tire"]


def test_merge_config_pc_override_and_none(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    chosen = vc.merge_config(
        idx, {"parts": {"wheel_front": "none"}}, str(vdir))
    assert chosen == ["veh_body"]


def test_merge_config_seeds_main_only_from_vehicle_dir(tmp_path):
    """A 'main' part living in vehicles/common must not seed when
    assembling this vehicle's config."""
    vdir = _vehicle(tmp_path / "vehicles" / "veh")
    common = tmp_path / "vehicles" / "common"
    _write(common / "common_prop.jbeam",
           '{"common_prop": {"slotType": "main", '
           '"nodes": [["id","posX","posY","posZ"],["c1",0,0,0]]}}')
    idx = vc.scan_parts(str(vdir), [str(common)])
    assert "common_prop" in idx
    chosen = vc.merge_config(idx, {"parts": {}}, str(vdir))
    assert "common_prop" not in chosen


def test_collect_flexbodies(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    chosen = ["veh_body", "veh_wheel"]
    pairs, name_to_part, meta = vc.collect_flexbodies(idx, chosen)
    assert set(pairs) == {("veh_body", "body_dae"),
                          ("veh_wheel", "wheel_dae")}
    assert name_to_part == {"body_dae": "veh_body",
                            "wheel_dae": "veh_wheel"}
    # the pending transform dict attaches to the following mesh row
    assert meta["wheel_dae"].get("deformGroup") == "wheel_grp"
    assert meta["body_dae"].get("[group]:") == ["body_grp"] or \
        meta["body_dae"] == {}


def test_collect_jbeam(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    structs = vc.collect_jbeam(idx, ["veh_body", "veh_wheel"])
    assert set(structs) == {"veh_body", "veh_wheel"}
    assert structs["veh_body"]["nodes"] == {"b1": (0, 0, 0),
                                            "b2": (1, 0, 0)}
    assert structs["veh_body"]["beams"] == [("b1", "b2")]
    assert structs["veh_wheel"]["nodes"] == {"w1": (0, 0, 0)}
    assert structs["veh_body"]["file"].endswith("veh_body.jbeam")


def test_build_pc_parts(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    chosen = ["veh_body", "veh_wheel", "veh_tire"]
    parts = vc.build_pc_parts(idx, chosen)
    assert parts == {"wheel_front": "veh_wheel", "tire": "veh_tire"}


def test_all_slot_rows(tmp_path):
    vdir = _vehicle(tmp_path)
    idx = vc.scan_parts(str(vdir))
    rows = dict((r[0], r) for r in vc.all_slot_rows(idx))
    assert rows["wheel_front"][2] == "veh_wheel"
    assert rows["tire"][1] == ["tire"]


def test_scan_pc_configs_and_load(tmp_path):
    vdir = _vehicle(tmp_path)
    _write(vdir / "pc" / "sport.pc",
           '{"model":"veh","configName":"Sport",'
           '"parts":{"wheel_front":"veh_wheel"}}')
    _write(vdir / "city.pc",
           '{"model":"veh","configName":"City","parts":{}}')
    pcs = vc.scan_pc_configs(str(vdir))
    assert set(pcs) == {"sport.pc", "city.pc"}
    pc = vc.load_pc(pcs["sport.pc"])
    assert pc["configName"] == "Sport"
    assert pc["parts"] == {"wheel_front": "veh_wheel"}


def test_resolve_vehicle_dir(tmp_path):
    vdir = _vehicle(tmp_path)
    assert vc.resolve_vehicle_dir(str(vdir)) == str(vdir)
    _write(vdir / "veh.pc", '{}')
    assert vc.resolve_vehicle_dir(str(vdir / "veh.pc")) == str(vdir)


def test_scan_vehicles(tmp_path):
    root = tmp_path / "vehicles"
    _vehicle(root / "veh_a")
    import zipfile
    with zipfile.ZipFile(root / "veh_b.zip", "w") as z:
        z.writestr("vehicles/veh_b/x.jbeam", "{}")
    out = vc.scan_vehicles(str(root))
    assert out["veh_a"] == str(root / "veh_a")
    assert out["veh_b"].endswith("veh_b.zip")


def test_collect_jbeam_weights(tmp_path):
    vdir = _vehicle(tmp_path)
    _write(vdir / "wpart.jbeam",
           '{"wp": {"nodes": [["id","posX","posY","posZ","nodeWeight"],'
           '["a",0,0,0,1.5],["b",1,0,0,2.5]]}}')
    idx = vc.scan_parts(str(vdir))
    structs = vc.collect_jbeam(idx, ["wp"])
    assert structs["wp"]["weights"] == {"a": 1.5, "b": 2.5}
