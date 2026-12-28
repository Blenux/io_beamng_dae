"""BeamNG slot node-modifier evaluation: nodeRotate##, nodeOffset## and
nodeMove## resolved against the variable scope, applied per node when a
part instance is placed into a slot. Ported from the suite's
intern/jbeam evaluator — the game's semantics:

  * ops keyed by numeric suffix apply in ascending order; each suffix's
    step is R(pivot) * T(offset) * T(move), accumulated as m = m * step
    (earlier suffixes outermost)
  * nodeOffset.x is mirrored by the sign of the node's (post part-offset)
    x — the transform is per-node, not one shared matrix
  * a part's own top-level "nodeOffset" applies before the slot ops
  * empty dicts clear an op at that suffix
"""

import math

_KINDS = (("nodeRotate", "rot"), ("nodeOffset", "off"), ("nodeMove", "mov"))
_STRIP_KEYS = frozenset({
    "name", "type", "allowTypes", "denyTypes", "default", "description",
    "variables", "coreSlot"})


def _op_key(key):
    """('rot'|'off'|'mov', suffix) or None."""
    for prefix, kind in _KINDS:
        if key.startswith(prefix):
            suf = key[len(prefix):]
            if suf.isdigit():
                return kind, int(suf)
            if suf == "":
                return kind, 0
    return None


# ─── Variable scope ──────────────────────────────────────────────────────────

def _eval_expr(expr, scope):
    """Minimal safe arithmetic for $= expressions: + - * / % ^ unary-,
    parentheses, $vars and a few math functions.  Returns None when the
    expression is not purely numeric — callers treat that as 'op not
    resolved' and leave the node untransformed rather than misplacing it."""
    import re

    def name_sub(m):
        v = scope.get(m.group(0)[1:])
        return repr(v) if isinstance(v, (int, float)) else "0"

    safe = re.sub(r"\$[A-Za-z_]\w*", name_sub, expr)
    if re.search(r"[^\d\s\.\+\-\*/%\^\(\),a-zA-Z_]", safe):
        return None
    funcs = {"min": min, "max": max, "abs": abs, "floor": math.floor,
             "ceil": math.ceil, "clamp": lambda v, a, b: max(a, min(b, v)),
             "sqrt": math.sqrt, "round": round}
    try:
        r = eval(safe.replace("^", "**"), {"__builtins__": {}}, funcs)  # noqa: S307
        return float(r) if isinstance(r, (int, float)) else None
    except Exception:
        return None


def resolve_num(v, scope):
    """Number, "$var", "$=expr" or numeric string → float or None."""
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        if v.startswith("$="):
            return _eval_expr(v[2:], scope)
        if v.startswith("$"):
            r = scope.get(v[1:])
            return float(r) if isinstance(r, (int, float)) else None
        try:
            return float(v)
        except ValueError:
            return None
    return None


def merge_variables(scope, vars_value):
    """variables section / slot-row 'variables' dict: rows ["$x", v],
    [name, v] or {name: v} entries — later entries may reference earlier
    ones via $."""
    rows = vars_value
    if isinstance(rows, dict):
        rows = [[k, v] for k, v in rows.items()]
    if not isinstance(rows, (list, tuple)):
        return
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        name = str(row[0])
        if name in ("name", "default"):
            continue
        key = name[1:] if name.startswith("$") else name
        val = row[1]
        if isinstance(val, str) and val.startswith("$"):
            r = resolve_num(val, scope)
            if r is not None:
                scope[key] = r
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            scope[key] = float(val)
        else:
            scope[key] = val


def compute_scope(part_vars_list, slot_opts_list, pc_vars):
    """part variables root→leaf, then .pc vars, then per-level slot-row
    'variables' resolved against the accumulated scope."""
    scope = {}
    for pv in part_vars_list:
        if pv is not None:
            merge_variables(scope, pv)
    for k, v in (pc_vars or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            scope[k] = float(v)
    for opts in slot_opts_list:
        if isinstance(opts, dict):
            merge_variables(scope, opts.get("variables"))
    return scope


# ─── Options merging ─────────────────────────────────────────────────────────

def merge_slot_options(parent, slot_opts):
    """tableMerge(parent, slotDef): slot row keys overwrite per key; the
    game's bookkeeping keys are stripped from the propagated dict."""
    import copy
    merged = copy.deepcopy(parent) if isinstance(parent, dict) else {}
    if isinstance(slot_opts, dict):
        merged.update(slot_opts)
    for k in _STRIP_KEYS:
        merged.pop(k, None)
    return merged


# ─── Op evaluation ───────────────────────────────────────────────────────────

def eval_node_ops(options, scope):
    """{suffix: {'rot':(x,y,z), 'pivot':(x,y,z), 'off':(...), 'mov':(...)}}
    — only kinds a suffix actually defines are present."""
    ops = {}
    if not isinstance(options, dict):
        return ops
    for key, val in options.items():
        m = _op_key(str(key))
        if not m or not isinstance(val, dict) or not val:
            continue
        kind, suffix = m
        op = ops.setdefault(suffix, {})
        if kind == "rot":
            op["rot"] = tuple(
                resolve_num(val.get(a, 0), scope) or 0.0
                for a in ("x", "y", "z"))
            op["pivot"] = tuple(
                resolve_num(val.get("p" + a, 0), scope) or 0.0
                for a in ("x", "y", "z"))
        else:
            op[kind] = tuple(
                resolve_num(val.get(a, 0), scope) or 0.0
                for a in ("x", "y", "z"))
    return ops


def part_node_offset(raw_part, scope):
    """Part-level "nodeOffset" dict → (x,y,z), evaluated in scope."""
    raw = raw_part.get("nodeOffset") if isinstance(raw_part, dict) else None
    if not isinstance(raw, dict):
        return (0.0, 0.0, 0.0)
    return tuple(resolve_num(raw.get(a, 0), scope) or 0.0
                 for a in ("x", "y", "z"))


# ─── 4x4 math (pure python — no mathutils so pytest covers it) ───────────────

def _mat_mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)]
            for r in range(4)]

_IDENT = [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]


def _translate(x, y, z):
    m = [row[:] for row in _IDENT]
    m[0][3], m[1][3], m[2][3] = x, y, z
    return m


def _rot_mat(deg_x, deg_y, deg_z, pivot):
    """JBeam ZXY euler (Ry * Rx * Rz) about a pivot."""
    rx, ry, rz = (math.radians(d) for d in (deg_x, deg_y, deg_z))
    cx, sx, cy, sy, cz, sz = (math.cos(rx), math.sin(rx), math.cos(ry),
                              math.sin(ry), math.cos(rz), math.sin(rz))
    mx = [[1, 0, 0, 0], [0, cx, -sx, 0], [0, sx, cx, 0], [0, 0, 0, 1]]
    my = [[cy, 0, sy, 0], [0, 1, 0, 0], [-sy, 0, cy, 0], [0, 0, 0, 1]]
    mz = [[cz, -sz, 0, 0], [sz, cz, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    r = _mat_mul(my, _mat_mul(mx, mz))
    px, py, pz = pivot
    # T(pivot) * R * T(-pivot)
    return _mat_mul(_translate(px, py, pz),
                    _mat_mul(r, _translate(-px, -py, -pz)))


def _sign(x):
    return -1.0 if x < 0 else (1.0 if x > 0 else 0.0)


def node_ops_matrix(ops, pos_x):
    m = [row[:] for row in _IDENT]
    sx = _sign(pos_x)
    # Keys arrive as ints from eval_node_ops or strings after a JSON
    # round-trip through the object's bng_node_ops prop — int-sort so
    # "10" doesn't precede "2".
    for suffix in sorted(ops, key=lambda k: int(k)):
        op = ops[suffix]
        step = [row[:] for row in _IDENT]
        if "rot" in op:
            step = _mat_mul(step, _rot_mat(*op["rot"], op.get("pivot", (0.0, 0.0, 0.0))))
        if "off" in op:
            step = _mat_mul(step, _translate(sx * op["off"][0],
                                             op["off"][1], op["off"][2]))
        if "mov" in op:
            step = _mat_mul(step, _translate(*op["mov"]))
        m = _mat_mul(m, step)
    return m


def _mat_inv(m):
    """Gauss-Jordan inverse — 4x4 only, raises on singular."""
    n = 4
    aug = [m[r][:] + [1.0 if c == r else 0.0 for c in range(n)]
           for r in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            raise ValueError("singular")
        aug[col], aug[piv] = aug[piv], aug[col]
        f = aug[col][col]
        aug[col] = [v / f for v in aug[col]]
        for r in range(n):
            if r != col and aug[r][col]:
                f = aug[r][col]
                aug[r] = [v - f * aug[col][c] for c, v in enumerate(aug[r])]
    return [row[n:] for row in aug]


def _xform(m, p):
    x, y, z = p
    return (m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
            m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
            m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3])


def apply_pos(ops, pos):
    """resolved = M(sign(pos.x)) * pos"""
    if not ops:
        return pos
    return _xform(node_ops_matrix(ops, pos[0]), pos)


def invert_pos(ops, cur_raw_x, resolved):
    """raw whose forward transform lands on `resolved`, or None.  The
    matrix branches on sign(raw.x) so each candidate sign is tried and
    the first sign-consistent result wins."""
    if not ops:
        return resolved
    seen, cands = set(), []
    for s in (_sign(cur_raw_x), _sign(resolved[0]), -1.0, 0.0, 1.0):
        if s in seen:
            continue
        seen.add(s)
        cands.append(s)
        if len(cands) >= 3:
            break
    eps = 1e-9
    for s in cands:
        try:
            inv = _mat_inv(node_ops_matrix(ops, s))
        except ValueError:
            continue
        raw = _xform(inv, resolved)
        # A node sitting exactly on the mirror plane has an undefined
        # sign — inverse noise (±1e-17) must not fail the consistency
        # check, so |x| < eps counts as the 0 candidate.
        rs = _sign(raw[0]) if abs(raw[0]) >= eps else 0.0
        if rs == s:
            return raw
    return None
