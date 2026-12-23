"""Map edits exported by the offline editor.

A changes file is a proposal. It carries no write token, and each record keeps the
version its author saw, so an edit never silently replaces somebody else's.
Node positions live in a separate file and never enter the map history.
"""
import json
import re

KIND = 'feature-atlas-map-changes'
LAYOUT_KIND = 'feature-atlas-layout'
LAYOUT = 'feature-atlas-layout.json'
LIMIT = 512 << 10
MAX_RECORDS = 500
MAX_NODES = 10_000
RANGE = 100_000
_RECORD_LIMIT = 16384                # Same limit as a single native record.
_REQUIRED = {'id', 'title', 'links', 'status'}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def _row(value):
    need(isinstance(value, dict) and set(value) in (_REQUIRED, _REQUIRED | {'source'}), 'invalid record fields')
    need(isinstance(value['id'], str) and isinstance(value['links'], list)
         and all(isinstance(x, str) for x in value['links']), 'invalid record id or links')
    need(len(json.dumps(value, ensure_ascii=False).encode('utf-8')) <= _RECORD_LIMIT, 'record too large')
    # The native engine stores links in this order and rejects any other.
    return dict(value, links=sorted(value['links']))


def _nodes(value):
    need(isinstance(value, dict) and len(value) <= MAX_NODES, 'invalid layout nodes')
    for key, point in value.items():
        need(0 < len(key) <= 200 and isinstance(point, list) and len(point) == 2
             and all(type(n) is int and abs(n) <= RANGE for n in point), 'invalid layout position')
    return value


def parse(value, project):
    """Check the shape only. The native engine still validates every record."""
    need(isinstance(value, dict) and set(value) == {'version', 'kind', 'project', 'base', 'records', 'layout'}
         and type(value['version']) is int and value['version'] == 1 and value['kind'] == KIND,
         'expected a version 1 changes file from the Feature Atlas editor')
    need(value['project'] == project, 'changes belong to another project')
    base = value['base']
    need(isinstance(base, dict) and set(base) == {'revision', 'map_digest'} and type(base['revision']) is int
         and isinstance(base['map_digest'], str) and re.fullmatch('[0-9a-f]{64}', base['map_digest']),
         'invalid changes base')
    need(isinstance(value['records'], list) and len(value['records']) <= MAX_RECORDS, 'invalid or too many records')
    records, seen = [], set()
    for item in value['records']:
        need(isinstance(item, dict) and set(item) == {'before', 'after'}, 'invalid change')
        after = _row(item['after'])
        before = None if item['before'] is None else _row(item['before'])
        need(before is None or before['id'] == after['id'], 'a change cannot rename a feature ID')
        need(after['id'] not in seen, 'duplicate feature in changes')
        seen.add(after['id'])
        records.append({'before': before, 'after': after})
    layout = value['layout']
    if layout is not None:
        need(isinstance(layout, dict) and set(layout) == {'nodes'}, 'invalid layout')
        layout = {'nodes': _nodes(layout['nodes'])}
    return dict(value, records=records, layout=layout)


def pending(changes, store, anchors):
    """Records still to write, ordered so that every link target already exists."""
    rows, conflicts = [], []
    for item in changes['records']:
        fid = item['after']['id']
        if store.get(fid) == item['after']:
            continue  # Applied earlier. Repeating the file is harmless.
        if store.get(fid) != item['before']:
            conflicts.append(fid)
        rows.append(item['after'])
    need(not conflicts, 'changed in the map after the editor opened: ' + ', '.join(conflicts)
         + '. Nothing was written. Open a new editor and redo these edits')
    known, ordered = set(store) | set(anchors), []
    coming = {row['id'] for row in rows}
    for row in rows:
        for link in row['links']:
            need(link in known or link in coming, 'unknown link target: ' + link)
    while rows:
        ready = [row for row in rows if known.issuperset(row['links'])]
        need(ready, 'new features link to each other in a loop: ' + ', '.join(row['id'] for row in rows)
             + '. Save one direction first')
        ordered += ready
        known.update(row['id'] for row in ready)
        rows = [row for row in rows if row not in ready]
    return ordered


def claims_source(row, store):
    """Does this edit point a feature at evidence the map did not already record?"""
    old = store.get(row['id'], {})
    return row['status'] == 'source' and (old.get('status'), old.get('source')) != ('source', row.get('source'))


def describe(rows, store):
    result = []
    for row in rows:
        old = store.get(row['id'])
        item = {'feature': row['id'], 'change': 'updated' if old else 'added'}
        for key in ('title', 'status', 'source'):
            if (old or {}).get(key) != row.get(key):
                item[key] = {'before': (old or {}).get(key), 'after': row.get(key)}
        before = set(old['links']) if old else set()
        item['links_added'] = sorted(set(row['links']) - before)
        item['links_removed'] = sorted(before - set(row['links']))
        result.append(item)
    return result


def read_layout(root_fd, project):
    """Return saved node positions, or None when this project has no layout yet."""
    from test_evidence import read_sidecar
    try:
        value = read_sidecar(root_fd, LAYOUT, LIMIT)
    except FileNotFoundError:
        return None
    need(isinstance(value, dict) and set(value) == {'version', 'kind', 'project', 'nodes'}
         and type(value['version']) is int and value['version'] == 1 and value['kind'] == LAYOUT_KIND,
         LAYOUT + ' is not a Feature Atlas layout')
    need(value['project'] == project, LAYOUT + ' belongs to another project')
    return _nodes(value['nodes'])


def layout_bytes(project, nodes, known):
    kept = {key: nodes[key] for key in sorted(nodes) if key in known}
    lines = ',\n'.join('    ' + json.dumps(k, ensure_ascii=False) + ': ' + json.dumps(v) for k, v in kept.items())
    # One node per line keeps Git diffs readable when a few boxes move.
    data = ('{\n  "version": 1,\n  "kind": "' + LAYOUT_KIND + '",\n  "project": ' + json.dumps(project)
            + ',\n  "nodes": {' + ('\n' + lines + '\n  ' if kept else '') + '}\n}\n').encode('utf-8')
    need(len(data) <= LIMIT, 'layout size limit')
    return data
