"""Headless-Blender regression test for DAE export extraction.

Run inside Blender:
    blender -b --factory-startup --python tests/blender_export_regression.py
"""

import os
import sys
import traceback

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import bpy  # noqa: E402

from io_beamng_dae.core.mesh_extractor import MeshExtractor  # noqa: E402

_failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name}  {detail}")
        _failures.append(name)


def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)


def make_plane(name):
    mesh = bpy.data.meshes.new(name + '_mesh')
    mesh.from_pydata(
        [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)],
        [],
        [(0, 1, 2, 3)],
    )
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj, mesh


def test_positional_uv_order():
    clear_scene()
    obj, mesh = make_plane('uv_order_repro')
    main = mesh.uv_layers.new(name='Mesh_261-mesh-map-0')
    skin = mesh.uv_layers.new(name='Mesh_261-mesh-map-1')
    for data in main.data:
        data.uv = (0.11, 0.11)
    for data in skin.data:
        data.uv = (0.99, 0.99)

    for active in (skin, main):
        mesh.uv_layers.active = active
        extracted = MeshExtractor(
            apply_modifiers=False, active_uv_only=False).extract([obj])['meshes'][0]
        uv0_u = float(np.mean(extracted['uv0'][:, 0]))
        uv1_u = float(np.mean(extracted['uv1'][:, 0]))
        check(
            'uv order independent of active layer ({})'.format(active.name),
            abs(uv0_u - 0.11) < 1e-5 and abs(uv1_u - 0.99) < 1e-5,
            'uv0={} uv1={}'.format(uv0_u, uv1_u),
        )

    mesh.uv_layers.active = skin
    extracted = MeshExtractor(
        apply_modifiers=False, active_uv_only=True).extract([obj])['meshes'][0]
    active_u = float(np.mean(extracted['uv0'][:, 0]))
    check(
        'active_uv_only still exports active layer',
        abs(active_u - 0.99) < 1e-5 and 'uv1' not in extracted,
        'uv0={} keys={}'.format(active_u, sorted(extracted.keys())),
    )


def test_object_info_positional_uv_order():
    clear_scene()
    source, source_mesh = make_plane('uv_source_repro')
    main = source_mesh.uv_layers.new(name='Mesh_261-mesh-map-0')
    skin = source_mesh.uv_layers.new(name='Mesh_261-mesh-map-1')
    for data in main.data:
        data.uv = (0.11, 0.11)
    for data in skin.data:
        data.uv = (0.99, 0.99)

    target, _ = make_plane('uv_target_repro')
    group = bpy.data.node_groups.new('gn_object_info_repro', 'GeometryNodeTree')
    group.interface.new_socket(
        name='Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    group.interface.new_socket(
        name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    object_info = group.nodes.new('GeometryNodeObjectInfo')
    object_info.inputs['Object'].default_value = source
    out = group.nodes.new('NodeGroupOutput')
    group.links.new(object_info.outputs['Geometry'], out.inputs['Geometry'])
    modifier = target.modifiers.new('gn', 'NODES')
    modifier.node_group = group

    for active in (skin, main):
        source_mesh.uv_layers.active = active
        bpy.context.view_layer.update()
        extracted = MeshExtractor(
            apply_modifiers=True, active_uv_only=False).extract([target])['meshes'][0]
        uv0_u = float(np.mean(extracted['uv0'][:, 0]))
        uv1_u = float(np.mean(extracted['uv1'][:, 0]))
        check(
            'object-info uv order independent of source active layer ({})'.format(active.name),
            abs(uv0_u - 0.11) < 1e-5 and abs(uv1_u - 0.99) < 1e-5,
            'uv0={} uv1={}'.format(uv0_u, uv1_u),
        )


def make_geometry_nodes_material_repro():
    obj, base_mesh = make_plane('gn_material_repro')
    for polygon in base_mesh.polygons:
        polygon.material_index = 0

    mat_a = bpy.data.materials.new('GN_Mat_A')
    mat_b = bpy.data.materials.new('GN_Mat_B')

    group = bpy.data.node_groups.new('gn_materials_repro', 'GeometryNodeTree')
    group.interface.new_socket(
        name='Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    group.interface.new_socket(
        name='Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')

    nodes = group.nodes
    links = group.links
    out = nodes.new('NodeGroupOutput')
    join = nodes.new('GeometryNodeJoinGeometry')

    for index, mat in enumerate((mat_a, mat_b)):
        cube = nodes.new('GeometryNodeMeshCube')
        cube.inputs['Size'].default_value = (0.2, 0.2, 0.2)
        cube.location = (-300, index * 120)
        set_material = nodes.new('GeometryNodeSetMaterial')
        set_material.inputs['Material'].default_value = mat
        links.new(cube.outputs['Mesh'], set_material.inputs['Geometry'])
        links.new(set_material.outputs['Geometry'], join.inputs['Geometry'])
    links.new(join.outputs['Geometry'], out.inputs['Geometry'])

    modifier = obj.modifiers.new('gn', 'NODES')
    modifier.node_group = group
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def test_geometry_node_material_slots():
    clear_scene()
    obj = make_geometry_nodes_material_repro()
    data = MeshExtractor(apply_modifiers=True, active_uv_only=False).extract([obj])
    material_names = [material['name'] for material in data['materials']]
    check(
        'geometry-node materials extracted',
        set(material_names) == {'GN_Mat_A', 'GN_Mat_B'},
        str(material_names),
    )

    primitives = np.asarray(data['meshes'][0]['primitives'])
    material_ids = sorted(set(int(value) for value in primitives[:, 2]))
    check(
        'geometry-node material regions preserved',
        len(primitives) == 2 and material_ids == [0, 1],
        str(primitives.tolist()),
    )


def test_object_linked_material_slot():
    clear_scene()
    obj, mesh = make_plane('object_material_repro')
    data_material = bpy.data.materials.new('Data_Mat')
    object_material = bpy.data.materials.new('Object_Mat')
    mesh.materials.append(data_material)
    obj.material_slots[0].link = 'OBJECT'
    obj.material_slots[0].material = object_material

    for apply_modifiers in (False, True):
        data = MeshExtractor(
            apply_modifiers=apply_modifiers, active_uv_only=False).extract([obj])
        material_names = [material['name'] for material in data['materials']]
        check(
            'object-linked material slot used (apply_modifiers={})'.format(apply_modifiers),
            material_names == ['Object_Mat'],
            str(material_names),
        )


def main():
    test_positional_uv_order()
    test_object_info_positional_uv_order()
    test_geometry_node_material_slots()
    test_object_linked_material_slot()


try:
    main()
except Exception:
    traceback.print_exc()
    _failures.append('exception')

print('\n{}'.format(
    'EXPORT REGRESSION OK' if not _failures
    else 'EXPORT REGRESSION FAILED: ' + ', '.join(_failures)))
sys.exit(0 if not _failures else 1)
