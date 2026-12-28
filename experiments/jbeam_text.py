"""EXPERIMENTAL — JBeam text-editor tools. NOT FOR RELEASE.

Adds a 'JBeam' sidebar in the Text Editor:
  * auto CPP-language syntax colors for .jbeam/.pc/.materials.json
  * SJSON lint (click errors to jump to line)
  * Structure outline (parts/sections jump list)
  * Minimap overlay in the editor corner

Run manually inside Blender:
    import sys
    sys.path.insert(0, '/mnt/nvme0n1/git/io_beamng_dae_python/experiments')
    import jbeam_text
    jbeam_text.register()
"""

import bpy
import os
import re
import sys
import gpu
import blf
from gpu_extras.batch import batch_for_shader

_EXTS = (".jbeam", ".pc", ".materials.json", ".info.json")

def _sjson():
    try:
        from io_beamng_dae.vendor.beamng_materials import _sjson
        return _sjson
    except Exception:
        sys.path.insert(
            0, "/mnt/nvme0n1/git/io_beamng_dae_python/io_beamng_dae/vendor")
        from beamng_materials import _sjson
        return _sjson


def _is_jbeam_text(text):
    if not text:
        return False
    fp = getattr(text, "filepath", "")
    return any(fp.endswith(e) or text.name.endswith(e) for e in _EXTS)


def _lint(text):
    """(errors[(line,col,msg)], parsed_dict)."""
    body = "\n".join(l.body for l in text.lines)
    try:
        d = _sjson().parse(body)
        return [], d if isinstance(d, dict) else {}
    except Exception as e:
        m = re.search(r"line[ :](\d+)", str(e))
        return [((int(m.group(1)) if m else 1), 0, str(e))], {}


def _outline(d):
    """(label, line_hint) rows from parsed jbeam — part names + sections."""
    out = []
    for k, v in d.items():
        out.append(("part", k))
        if isinstance(v, dict):
            for sec in ("slots", "slots2", "flexbodies", "nodes", "beams",
                        "triangles", "props", "refNodes"):
                if sec in v:
                    out.append(("sec", "  " + sec))
    return out


class ApplyBeamngTheme(bpy.types.Operator):
    """Set text-editor syntax colors to the BeamNG palette (VS Code
    Dark+ / fork jbeam lexer)."""
    bl_idname = "text.jbeam_theme"
    bl_label = "Apply BeamNG Colors"

    # VS Code Dark+ hex → hex strings, mapped to theme.text_editor
    PAL = {
        "syntax_builtin": "#569CD6",  # sections/keys blue
        "syntax_string": "#CE9178",   # strings orange
        "syntax_numbers": "#B5CEA8",  # numbers pale green
        "syntax_comment": "#6A9955",  # comments green
        "syntax_special": "#DCDCAA",  # punctuation gold
        "syntax_symbols": "#D4D4D4",  # braces/ops gray
        "syntax_reserved": "#4EC9B0", # constants teal
        "line_numbers": "#858390",
    }

    def execute(self, context):
        _apply_beamng_theme(context)
        self.report({"INFO"}, "BeamNG colors applied")
        return {"FINISHED"}


def _apply_beamng_theme(context):
    te = context.preferences.themes[0].text_editor
    for attr, hexs in ApplyBeamngTheme.PAL.items():
        c = getattr(te, attr)
        c.r = int(hexs[1:3], 16) / 255
        c.g = int(hexs[3:5], 16) / 255
        c.b = int(hexs[5:7], 16) / 255


class JumpToLine(bpy.types.Operator):
    bl_idname = "text.jbeam_jump"
    bl_label = "Jump"
    line: bpy.props.IntProperty()

    def execute(self, context):
        t = context.space_data.text
        if t:
            t.current_line_index = max(0, self.line - 1)
        return {"FINISHED"}


class SetSyntax(bpy.types.Operator):
    bl_idname = "text.jbeam_set_syntax"
    bl_label = "Set CPP Syntax"

    def execute(self, context):
        t = context.space_data.text
        if t and _is_jbeam_text(t):
            context.space_data.show_syntax_highlight = True
            self.report({"INFO"}, "Syntax highlight on")
        return {"FINISHED"}


class InsertTemplate(bpy.types.Operator):
    bl_idname = "text.jbeam_template"
    bl_label = "Insert Template"
    kind: bpy.props.StringProperty()

    TPL = {
        "nodes": '"nodes": [\n  ["id", "posX", "posY", "posZ"],\n],\n',
        "beams": '"beams": [\n  ["id1:", "id2:"],\n],\n',
        "triangles": '"triangles": [\n  ["id1", "id2", "id3"],\n],\n',
        "flexbodies": '"flexbodies": [\n  ["mesh", "[group]:", '
                      '"nonFlexMaterials"],\n],\n',
        "slots2": '"slots2": [\n  ["name", "allowTypes", "denyTypes", '
                  '"default", "description"],\n],\n',
    }

    def execute(self, context):
        t = context.space_data.text
        if t:
            t.write(self.TPL.get(self.kind, ""))
        return {"FINISHED"}


class TEXT_PT_jbeam(bpy.types.Panel):
    bl_label = "JBeam"
    bl_space_type = 'TEXT_EDITOR'
    bl_region_type = 'UI'
    bl_category = "JBeam"

    def draw(self, context):
        lay = self.layout
        t = context.space_data.text
        if not _is_jbeam_text(t):
            lay.label(text="Not a jbeam/.pc text block")
            return
        lay.operator("text.jbeam_set_syntax", text="Syntax highlight on")
        lay.operator("text.jbeam_theme", text="Apply BeamNG Colors")

        _key = (t.name, len(t.lines), t.current_line_index)
        if getattr(_lint, "cache", None) and _lint.cache[0] == _key:
            errors, d = _lint.cache[1]
        else:
            errors, d = _lint(t)
            _lint.cache = (_key, (errors, d))
        lay.label(text="Lint OK" if not errors else
                  f"{len(errors)} error(s)",
                  icon='CHECKMARK' if not errors else 'ERROR')
        for ln, col, msg in errors[:8]:
            lay.operator("text.jbeam_jump",
                         text=f"L{ln}: {msg[:60]}", icon='ERROR').line = ln

        if d:
            lay.label(text="Structure", icon='OUTLINER')
            for kind, label in _outline(d)[:40]:
                lay.label(text=label, icon='OBJECT_DATAMODE'
                          if kind == "part" else 'NONE')

        lay.operator("beamng.jbeam_sync_to_text",
                     text="Sync Mesh to Text", icon='FILE_REFRESH')
        lay.label(text="Insert", icon='ADD')
        row = lay.row(align=True)
        for k in ("nodes", "beams", "triangles", "flexbodies", "slots2"):
            row.operator("text.jbeam_template", text=k).kind = k

        lay.prop(context.scene, "jbeam_minimap", text="Minimap")
        lay.prop(context.scene, "jbeam_syntax", text="Syntax Colors")
        lay.prop(context.scene, "jbeam_sync", text="Live Sync")


def _minimap_draw():
    """Token-colored minimap — fork geometry: left of the scrollbar,
    fixed chars-per-line scale, 2px lines (text_intern.hh BLX layout)."""
    for area in bpy.context.screen.areas:
        if area.type != 'TEXT_EDITOR':
            continue
        sd = area.spaces.active
        t = sd.text
        if not t or not _is_jbeam_text(t):
            return
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        if not region:
            return
        w, h, n = region.width, region.height, len(t.lines)
        # fork: min(5*widget_unit, winx/3); widget_unit ~ 20px here
        mw = min(100, w // 3)
        # fork: clear of the editor scrollbar (V2D right scroll ~ 15px)
        x0 = w - mw - 24
        # fork: 2px per line, compress if file exceeds region height
        lh = 2.0 if n * 2 <= h else h / max(n, 1)
        if lh < 0.75:
            return  # file too large to be readable — skip
        # fixed chars-per-line: 120 chars spans the full minimap width
        cpl = 120.0
        verts, cols = [], []
        for i, l in enumerate(t.lines):
            y = h - (i + 1) * lh
            if y + lh < 0:
                break  # below region — stop (lines are top-down)
            line = l.body
            if not line.strip():
                continue
            for s_, e_, c in _syntax_spans(line):
                sx = x0 + (s_ / cpl) * mw
                ex = x0 + (e_ / cpl) * mw
                if sx >= x0 + mw:
                    break  # token past minimap width
                ex = min(ex, x0 + mw)
                verts += [(sx, y), (ex, y), (ex, y + lh - 0.5), (sx, y + lh - 0.5)]
                cols += [(c[0], c[1], c[2], c[3] * 1.6)] * 4

        # viewport marker over the visible range
        vis_top = int(sd.top)
        vis_bot = min(n, vis_top + int(sd.visible_lines))
        vy0 = h - vis_top * lh
        vy1 = h - vis_bot * lh
        verts += [(x0 - 2, vy1), (x0 + mw + 2, vy1),
                  (x0 + mw + 2, vy0), (x0 - 2, vy0)]
        cols += [(1.0, 1.0, 1.0, 0.10)] * 4
        verts += [(x0 - 2, vy0 - 1), (x0 + mw + 2, vy0 - 1),
                  (x0 + mw + 2, vy0), (x0 - 2, vy0)]
        cols += [(1.0, 1.0, 1.0, 0.4)] * 4

        if not verts:
            return
        shader = gpu.shader.from_builtin('SMOOTH_COLOR')
        batch = batch_for_shader(shader, 'TRIS',
                                 {"pos": _tris_verts(verts),
                                  "color": _tris_cols(cols)})
        shader.bind()
        batch.draw(shader)
        return


def _tris_verts(quads):
    out = []
    for i in range(0, len(quads), 4):
        q = quads[i:i + 4]
        out += [q[0], q[1], q[2], q[0], q[2], q[3]]
    return out


def _tris_cols(quads):
    out = []
    for i in range(0, len(quads), 4):
        q = quads[i:i + 4]
        out += [q[0], q[1], q[2], q[0], q[2], q[3]]
    return out


_minimap_state = {"handler": None}


def _toggle_minimap(scene):
    space = bpy.types.SpaceTextEditor
    if scene.jbeam_minimap and _minimap_state["handler"] is None:
        _minimap_state["handler"] = space.draw_handler_add(
            _minimap_draw, (), 'WINDOW', 'POST_PIXEL')
    elif not scene.jbeam_minimap and _minimap_state["handler"] is not None:
        space.draw_handler_remove(_minimap_state["handler"], 'WINDOW')
        _minimap_state["handler"] = None


def _mm_cb(self, context):
    _toggle_minimap(context.scene)


classes = (ApplyBeamngTheme, JumpToLine, SetSyntax, InsertTemplate, TEXT_PT_jbeam)


def register():
    bpy.types.Scene.jbeam_minimap = bpy.props.BoolProperty(
        name="Minimap", default=False, update=_mm_cb)
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    _toggle_minimap_off = None
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.jbeam_minimap


# -- SJSON token underlay (experimental syntax colors) --

_TOK = re.compile(
    r'("(?:[^"\\]|\\.)*")'          # strings/keys
    r'|(//.*|#.*)'                 # comments
    r'|(-?\d+\.?\d*(?:e[+-]?\d+)?)'  # numbers
    r'|(true|false|null)'          # literals
    r'|([\[\]{}=,])'               # punctuation
)


_font_state = {"id": None, "tried": False}


def _mono_font():
    """DejaVu Sans Mono ≈ Blender's editor font metrics; falls back to
    the default UI font (proportional — colors still work, alignment
    degrades slightly)."""
    if _font_state["tried"]:
        return _font_state["id"]
    _font_state["tried"] = True
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                 "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
                 "/usr/share/fonts/dejavu/DejaVuSansMono.ttf"):
        if os.path.isfile(path):
            try:
                _font_state["id"] = blf.load(path)
                return _font_state["id"]
            except Exception:
                pass
    _font_state["id"] = 0
    return _font_state["id"]

_TOK_COL = {
    "str": (0.9, 0.6, 0.15, 0.13),
    "comment": (0.45, 0.75, 0.45, 0.13),
    "num": (0.4, 0.75, 0.9, 0.13),
    "lit": (0.85, 0.5, 0.85, 0.13),
    "punct": (0.65, 0.55, 0.95, 0.12),
    "key": (0.55, 0.7, 0.95, 0.15),
}


def _syntax_spans(line):
    """(col_start, col_end, color) per token — keys = string before ':'."""
    out = []
    for m in _TOK.finditer(line):
        s, e = m.start(), m.end()
        g1 = m.group(1)
        if g1 is not None:
            rest = line[e:].lstrip()
            c = _TOK_COL["key"] if rest.startswith(":") else \
                _TOK_COL["str"]
        elif m.group(2):
            c = _TOK_COL["comment"]
        elif m.group(3):
            c = _TOK_COL["num"]
        elif m.group(4):
            c = _TOK_COL["lit"]
        else:
            c = _TOK_COL["punct"]
        out.append((s, e, c))
    return out


def _syntax_draw():
    for area in bpy.context.screen.areas:
        if area.type != 'TEXT_EDITOR':
            continue
        sd = area.spaces.active
        t = sd.text
        if not t or not _is_jbeam_text(t):
            continue
        if not getattr(bpy.context.scene, "jbeam_syntax", False):
            return
        region = next((r for r in area.regions if r.type == 'WINDOW'),
                      None)
        if not region:
            continue
        # monospace metrics estimate — font_size px height, ~0.55 ratio
        fs = sd.font_size or 11
        lh = region.height / max(int(sd.visible_lines), 1)
        cw = max(3.0, fs * 0.62)
        # text starts after the line-number gutter (digits + padding)
        gutter = ((len(str(max(len(t.lines), 1))) + 2) * cw + 8
                  if sd.show_line_numbers else 8)
        top_line = int(sd.top)
        verts, cols = [], []
        for i in range(int(sd.visible_lines)):
            li = top_line + i
            if li >= len(t.lines):
                break
            line = t.lines[li].body
            y0 = region.height - (i + 1) * lh
            y1 = y0 + lh - 1
            for s, e, c in _syntax_spans(line):
                x0 = gutter + s * cw
                x1 = gutter + e * cw
                verts += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                cols += [c] * 4
        if not verts:
            continue
        shader = gpu.shader.from_builtin('SMOOTH_COLOR')
        batch = batch_for_shader(shader, 'TRIS',
                                 {"pos": _tris_verts(verts),
                                  "color": _tris_cols(cols)})
        shader.bind()
        batch.draw(shader)
        return


_syntax_state = {"handler": None}


def _syntax_cb(self, context):
    space = bpy.types.SpaceTextEditor
    if context.scene.jbeam_syntax and _syntax_state["handler"] is None:
        _syntax_state["handler"] = space.draw_handler_add(
            _syntax_draw, (), 'WINDOW', 'POST_PIXEL')
    elif not context.scene.jbeam_syntax \
            and _syntax_state["handler"] is not None:
        space.draw_handler_remove(_syntax_state["handler"], 'WINDOW')
        _syntax_state["handler"] = None


def _register_syntax():
    bpy.types.Scene.jbeam_syntax = bpy.props.BoolProperty(
        name="Syntax Colors", default=False, update=_syntax_cb)


_old_register = register
_old_unregister = unregister


def register():
    _register_syntax()
    _register_sync()
    _old_register()
    try:
        _apply_beamng_theme(bpy.context)
    except Exception:
        pass
    _sync_toggle(bpy.context.scene)


def unregister():
    if _syntax_state["handler"] is not None:
        bpy.types.SpaceTextEditor.draw_handler_remove(
            _syntax_state["handler"], 'WINDOW')
        _syntax_state["handler"] = None
    _sync_toggle(None)
    for attr in ("jbeam_syntax", "jbeam_sync"):
        if hasattr(bpy.types.Scene, attr):
            delattr(bpy.types.Scene, attr)
    _old_unregister()


# -- live text→mesh sync (official addon pattern, our flavor) --

import hashlib as _hashlib

_last_texts = {}


def _rebuild_objects_for(text):
    """Rebuild jbeam objects whose bng_jbeam_file matches this text."""
    from io_beamng_dae.core.jbeam_mesh import parse_part_structure
    from io_beamng_dae.vendor.beamng_materials import _sjson
    try:
        d = _sjson.parse(text.as_string())
    except Exception:
        return 0
    if not isinstance(d, dict):
        return 0
    fpath = text.filepath
    count = 0
    for ob in bpy.data.objects:
        if not ob.get("bng_jbeam") or \
                ob.get("bng_jbeam_file") != fpath:
            continue
        pname = ob.get("bng_part") or ob.name.replace("jbeam_", "")
        part = d.get(pname)
        if not isinstance(part, dict):
            continue
        s = parse_part_structure(part)
        if not s["nodes"]:
            continue
        nodes = s["nodes"]
        ids = list(nodes)
        idx = {n: i for i, n in enumerate(ids)}
        old_me = ob.data
        me = bpy.data.meshes.new(old_me.name)
        edges = [(idx[a], idx[b]) for a, b in s["beams"]
                 if a in idx and b in idx]
        faces = [tuple(idx[n] for n in t)
                 for t in s["tris"] if all(n in idx for n in t)]
        faces += [tuple(idx[n] for n in q)
                  for q in s["quads"] if all(n in idx for n in q)]
        me.from_pydata([nodes[i] for i in ids], edges, faces)
        ob.data = me
        bpy.data.meshes.remove(old_me)
        ob["bng_node_ids"] = json.dumps(ids)
        ob["bng_beam_pairs"] = json.dumps(
            [[a, b] for a, b in s["beams"] if a in idx and b in idx])
        count += 1
    return count


def _sync_tick():
    scene = bpy.context.scene
    if scene is None or not getattr(scene, "jbeam_sync", False):
        return 0.5  # sync off — keep polling but do nothing
    known = {ob.get("bng_jbeam_file")
             for ob in bpy.data.objects if ob.get("bng_jbeam")}
    for t in bpy.data.texts:
        if getattr(t, "filepath", "") not in known:
            continue
        h = _hashlib.md5(t.as_string().encode()).hexdigest()
        prev = _last_texts.get(t.name)
        if prev is not None and prev != h:
            n = _rebuild_objects_for(t)
            if n:
                print(f"[jbeam-sync] {t.name}: {n} object(s) rebuilt")
        _last_texts[t.name] = h
    return 0.5


_sync_state = {"on": False}


def _sync_toggle(scene, context=None):
    import bpy.app as _app
    if scene and getattr(scene, "jbeam_sync", False) and not _sync_state["on"]:
        _app.timers.register(_sync_tick, first_interval=1.0)
        _sync_state["on"] = True
    elif not (scene and getattr(scene, "jbeam_sync", False)) and _sync_state["on"]:
        try:
            _app.timers.unregister(_sync_tick)
        except Exception:
            pass
        _sync_state["on"] = False


def _sync_cb(self, context):
    _sync_toggle(context.scene)


def _register_sync():
    bpy.types.Scene.jbeam_sync = bpy.props.BoolProperty(
        name="Live Sync", default=True, update=_sync_cb)
