"""Data-only adapter for the pinned Graphify sequential parser's cache hooks.

Installed only inside a disposable worker. Store structural identifiers, source
locations and resolver inputs before Graphify merges files. Never replay a
finished subgraph. Unknown records (including rationale nodes, raw strings,
expressions or diagnostics) cause that file to be parsed again on the next edit.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re


MAX_FACT_BYTES = 8 << 20
_IDENT = re.compile(r"[\w.]+(?:\(\))?|\*")
_NODE = frozenset(('id', 'label', 'file_type', 'source_file', 'source_location',
                   'origin_file', '_callable', '_callable_class', 'metadata'))
_EDGE = frozenset(('source', 'target', 'source_file', 'source_location', 'relation',
                   'confidence', 'confidence_score', 'weight', 'context', 'metadata',
                   'target_file', '_python_import_module', '_python_import_bindings',
                   '_python_import_module_binding', '_python_import_marker_only',
                   'local_alias', 'type_only'))
_CALL = frozenset(('caller_nid', 'callee', 'is_member_call', 'source_file', 'source_location',
                   'receiver', '_python_receiver_shadowed', '_python_call_site'))


def _ident(v):
    return isinstance(v, str) and len(v) <= 256 and _IDENT.fullmatch(v) is not None


def _field(key, value, name):
    if key in ('source_file', 'origin_file'):
        return value in (name, None, '')
    if key == 'source_location':
        return value in (None, '') or isinstance(value, str) and re.fullmatch(r'L\d{1,9}', value)
    if key == 'metadata':
        return (isinstance(value, dict) and value.keys() <= {'type_path', 'swift_plain_return'}
                and all(_ident(v) or type(v) is bool for v in value.values()))
    if key == '_python_call_site':
        return (isinstance(value, list) and len(value) == 2 and
                all(type(v) is int and 0 <= v <= 1 << 20 for v in value))
    if key == '_python_import_bindings':
        return (isinstance(value, list) and
                all(isinstance(pair, list) and len(pair) == 2 and all(map(_ident, pair))
                    for pair in value))
    if key in ('weight', 'confidence_score'):
        return type(value) in (float, int)
    if key in ('_callable', '_callable_class', 'type_only', 'is_member_call',
               '_python_import_module_binding', '_python_import_marker_only',
               '_python_receiver_shadowed'):
        return type(value) is bool
    if key == 'receiver' and value in (None, ''):
        return True
    if key == 'target' and value == '':
        return True
    if key == 'label' and value == Path(name).name:
        return True
    return _ident(value)


class FileFacts:
    """Validate the small reusable subset on both sides of the JSON boundary."""

    def __init__(self, previous, names, make_id):
        self.previous = previous
        self.names = frozenset(names)
        self.make_id = make_id
        self.next = {}
        self.reused = 0
        self.budget = MAX_FACT_BYTES

    def _convert(self, path, data, root, loading):
        if Path(path).is_absolute():
            # Never cache file identities that embed an ephemeral worker path.
            raise ValueError
        name = Path(path).as_posix()
        if name not in self.names or not isinstance(data, dict):
            raise ValueError
        # Round-trip before parent resolvers modify the parser's dicts in place.
        candidate = json.loads(json.dumps(data, allow_nan=False))
        if not candidate.keys() <= {'nodes', 'edges', 'raw_calls', 'go_imports', 'go_type_table'}:
            raise ValueError
        table = candidate.get('go_type_table')
        if os.name == 'nt' and isinstance(table, dict) and isinstance(table.get('path'), str):
            table['path'] = table['path'].replace(chr(92), '/')
        if 'go_type_table' in candidate and candidate['go_type_table'] != {
                'path': name, 'table': {}, 'package_vars': {}, 'package_path': None}:
            raise ValueError
        if (candidate.get('go_imports', {}) != {} or not candidate.get('nodes')
                or not isinstance(candidate.get('edges'), list)):
            raise ValueError
        for field, allowed, required in (
                ('nodes', _NODE, {'id', 'label', 'source_file'}),
                ('edges', _EDGE, {'source', 'target', 'relation', 'source_file'}),
                ('raw_calls', _CALL, {'caller_nid', 'callee', 'source_file'})):
            values = candidate.get(field, [])
            if not isinstance(values, list):
                raise ValueError
            for row in values:
                if not isinstance(row, dict) or not required <= row.keys() <= allowed:
                    raise ValueError
                if os.name == 'nt':
                    for key in ('source_file', 'origin_file'):
                        if isinstance(row.get(key), str):
                            row[key] = row[key].replace(chr(92), '/')
                if field == 'nodes' and row.get('file_type') != 'code':
                    raise ValueError
                if field != 'nodes' and row.get('source_file') != name:
                    raise ValueError
                if field == 'edges' and not row.get('target') and (
                        'target_file' not in row and row.get('relation') != '_python_import_marker'):
                    raise ValueError
                # Python import IDs include the ephemeral corpus path. Freeze
                # only a verified relative path and recreate the pinned ID
                # from this worker's corpus before the global resolution pass.
                if 'target_file' in row:
                    if path.suffix != '.py' or row['relation'] not in ('imports', 'imports_from'):
                        raise ValueError
                    target = row['target_file']
                    if loading:
                        if target not in self.names or row['target'] != '':
                            raise ValueError
                    else:
                        if row['target'] != self.make_id(target):
                            raise ValueError
                        target = Path(target).relative_to(root).as_posix()
                        if target not in self.names:
                            raise ValueError
                        row['target_file'], row['target'] = target, ''
                for k, v in row.items():
                    if k != 'target_file' and not _field(k, v, name):
                        raise ValueError
                if loading:
                    if 'target_file' in row:
                        row['target_file'] = str(root / row['target_file'])
                        row['target'] = self.make_id(row['target_file'])
                    if '_python_import_bindings' in row:
                        row['_python_import_bindings'] = list(map(tuple, row['_python_import_bindings']))
                    if '_python_call_site' in row:
                        row['_python_call_site'] = tuple(row['_python_call_site'])
        return candidate

    def _keep(self, name, candidate):
        size = len(json.dumps({name: candidate}, separators=(',', ':'), allow_nan=False))
        if size <= self.budget:
            self.next[name] = candidate
            self.budget -= size

    def load(self, path, root, **kwargs):
        name = Path(path).as_posix()
        if name not in self.previous:
            return None
        try:
            frozen = self.previous[name]
            parsed = self._convert(path, frozen, root, True)
            self._keep(name, frozen)
        except (KeyError, TypeError, ValueError, RecursionError):
            return None
        self.reused += 1
        return parsed

    def save(self, path, result, root, **kwargs):
        try:
            self._keep(Path(path).as_posix(), self._convert(path, result, root, False))
        except (KeyError, TypeError, ValueError, RecursionError):
            pass  # Unrecognized metadata is deliberately never persisted.
