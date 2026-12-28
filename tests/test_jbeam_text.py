"""Tests for io_beamng_dae.core.jbeam_text — span-finding and surgical
structure-table splicing into .jbeam source text."""

from io_beamng_dae.core import jbeam_text as jt


DOC = """// vehicle comment
{
    "veh_body": {
        "information": {"authors": "x"},  // inline comment
        "nodes": [
            ["id", "posX", "posY", "posZ", "nodeWeight"],
            ["n1", 0, 0, 0, 1.5],
            ["n2", 1, 0, 0, 2.0],
        ],
        "beams": [["id1:", "id2:"], ["n1", "n2"]],
        "variables": {"width": 2},
    },
    "veh_wheel": {
        "nodes": [["id","posX","posY","posZ"],["w1",0,0,0]],
    },
}
"""


def test_find_part_and_table_spans():
    ps = jt.find_part_span(DOC, "veh_body")
    assert ps and DOC[ps[0]] == "{" and DOC[ps[1] - 1] == "}"
    ts = jt.find_table_span(DOC, ps, "nodes")
    assert ts and DOC[ts[0]] == "[" and DOC[ts[1] - 1] == "]"
    # the table span is the array value, not the key
    assert "posX" in DOC[ts[0]:ts[1]]
    assert "id" in DOC[ts[0]:ts[1]]


def test_missing_spans_return_none():
    assert jt.find_part_span(DOC, "nosuch") is None
    ps = jt.find_part_span(DOC, "veh_body")
    assert jt.find_table_span(DOC, ps, "nosuch") is None


def test_replace_tables_preserves_everything_else():
    rows = [["id", "posX", "posY", "posZ"],
            ["n1", 5, 0, 0], ["n2", 1, 0, 0], ["n3", 0, 0, 1]]
    out = jt.replace_tables(DOC, "veh_body", {"nodes": rows})
    assert out is not None
    assert "// vehicle comment" in out
    assert "// inline comment" in out
    assert '"variables": {"width": 2}' in out
    assert '["n1", 5, 0, 0]' in out
    assert '["n3", 0, 0, 1]' in out
    assert "nodeWeight" not in out.split('"nodes"')[1].split("]")[0]
    # untouched sections verbatim
    assert '"beams": [["id1:", "id2:"], ["n1", "n2"]]' in out
    assert '"veh_wheel"' in out


def test_replace_tables_only_touches_named_part():
    rows = [["id", "posX", "posY", "posZ"], ["w1", 9, 9, 9]]
    out = jt.replace_tables(DOC, "veh_wheel", {"nodes": rows})
    assert out is not None
    assert '["w1", 9, 9, 9]' in out
    # veh_body section still verbatim
    assert '["n1", 0, 0, 0, 1.5]' in out


def test_replace_tables_fallback_on_missing():
    assert jt.replace_tables(DOC, "nosuch", {"nodes": []}) is None
    assert jt.replace_tables(DOC, "veh_body", {"nosuch": []}) is None


def test_implicit_outer_braces():
    doc = '"p": {\n    "nodes": [["id","posX"],["n1",0]],\n}\n'
    rows = [["id", "posX"], ["n1", 7]]
    out = jt.replace_tables(doc, "p", {"nodes": rows})
    assert out is not None
    assert '["n1", 7]' in out


def test_strings_and_comments_inside_arrays():
    doc = ('{"p": {\n'
           '    "nodes": [\n'
           '        ["id", "posX"], // header note\n'
           '        ["n1", 0], /* block */ ["n2", 1],\n'
           '        ["na}]", 2],\n'
           '    ],\n'
           '    "beams": [],\n'
           '}\n}')
    out = jt.replace_tables(doc, "p", {"nodes": [["id", "posX"], ["n1", 3]]})
    assert out is not None
    assert '["n1", 3]' in out
    # table comments die with the replaced array (documented) — but the
    # surrounding doc survives
    assert '"beams": []' in out
