"""Surgical text edits for .jbeam buffers — replace only a part's
structure-table arrays in the original text so comments, formatting and
untouched sections survive a mesh->text sync. Locating a table span is
best-effort: callers keep a full-rewrite fallback when it can't be found."""

import json

_WS = " \t\r\n"


def _skip_ws(text, i, end):
    while i < end and text[i] in _WS:
        i += 1
    return i


def _skip_string(text, i, end):
    """index after the closing quote of the string starting at i."""
    q = text[i]
    i += 1
    while i < end:
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == q:
            return i + 1
        i += 1
    return end


def _skip_line_comment(text, i, end):
    j = text.find("\n", i, end)
    return end if j < 0 else j


def _skip_block_comment(text, i, end):
    j = text.find("*/", i + 2, end)
    return end if j < 0 else j + 2


def _balanced_end(text, i, end):
    """index after the bracket-balanced span starting at text[i] ({ or [)."""
    pairs = {"{": "}", "[": "]"}
    stack = [pairs[text[i]]]
    i += 1
    while i < end and stack:
        c = text[i]
        if c in "\"'":
            i = _skip_string(text, i, end)
            continue
        if c == "/" and i + 1 < end and text[i + 1] in "/*":
            i = _skip_block_comment(text, i, end) \
                if text[i + 1] == "*" else _skip_line_comment(text, i, end)
            continue
        if c in pairs:
            stack.append(pairs[c])
        elif c == stack[-1]:
            stack.pop()
        i += 1
    return i if not stack else -1


def _find_key(text, key, i, end, depth=1):
    """(key_start, value_start) for a "key": at brace-depth `depth`
    within [i, end); None when absent."""
    d = 0
    while i < end:
        c = text[i]
        if c in "\"'":
            j = _skip_string(text, i, end)
            if d == depth and c == '"' \
                    and text[i + 1:j - 1] == key:
                k = _skip_ws(text, j, end)
                if k < end and text[k] in ":=":
                    return i, _skip_ws(text, k + 1, end)
            i = j
            continue
        if c == "/" and i + 1 < end and text[i + 1] in "/*":
            i = _skip_block_comment(text, i, end) \
                if text[i + 1] == "*" else _skip_line_comment(text, i, end)
            continue
        if c in "{[":
            d += 1
        elif c in "}]":
            d -= 1
            if d < depth - 1:
                return None
        i += 1
    return None


def _top_level_span(text):
    """(start, end) of the top-level { } object; for files without outer
    braces the implicit-object range."""
    end = len(text)
    i = 0
    while i < end:
        if text[i] in _WS:
            i += 1
            continue
        if text[i] == "/" and i + 1 < end and text[i + 1] == "/":
            i = _skip_line_comment(text, i, end)
            continue
        if text[i] == "/" and i + 1 < end and text[i + 1] == "*":
            i = _skip_block_comment(text, i, end)
            continue
        break
    if i < end and text[i] == "{":
        j = _balanced_end(text, i, end)
        if j > 0:
            return i, j
    return 0, len(text)


def find_part_span(text, part):
    """(start, end) of the top-level "part" object's { } span."""
    lo, hi = _top_level_span(text)
    hit = _find_key(text, part, lo, hi,
                    depth=1 if text[lo] == "{" else 0)
    if not hit:
        return None
    _ks, vs = hit
    if vs < hi and text[vs] == "{":
        j = _balanced_end(text, vs, hi)
        if j > 0:
            return vs, j
    return None


def find_table_span(text, part_span, table):
    """(start, end) of "table": [...] array text within a part span."""
    hit = _find_key(text, table, part_span[0], part_span[1])
    if not hit:
        return None
    _ks, vs = hit
    if vs < part_span[1] and text[vs] == "[":
        j = _balanced_end(text, vs, part_span[1])
        if j > 0:
            return vs, j
    return None


def format_table(rows):
    """JBeam-style compact table text: header + one row per line."""
    lines = ["["]
    for r in rows:
        lines.append("    " + json.dumps(list(r)) + ",")
    if lines[-1].endswith(","):
        lines[-1] = lines[-1][:-1]
    lines.append("]")
    return "\n".join(lines)


def replace_tables(text, part, tables):
    """Splice {table_name: rows} into `part`'s object in `text`.
    Returns the edited text, or None when a table can't be located —
    caller should fall back to a full rewrite then."""
    pspan = find_part_span(text, part)
    if not pspan:
        return None
    # Apply from the end backwards so earlier spans stay valid.
    edits = []
    for name, rows in tables.items():
        tspan = find_table_span(text, pspan, name)
        if tspan is None:
            return None
        edits.append((tspan, format_table(rows)))
    out = text
    for (lo, hi), rep in sorted(edits, reverse=True):
        out = out[:lo] + rep + out[hi:]
    return out
