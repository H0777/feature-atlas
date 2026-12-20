"""Optional, explicit symbol anchors stored separately from the original map."""
import json
import os
if os.name == 'nt':
    import winfs as os
import re
import stat

import bridge
import living_map

MAX_BYTES = 65536
MAX_BINDINGS = 500
_KINDS = frozenset(('callable', 'method', 'type', 'symbol'))


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate symbol binding field')
        result[key] = value
    return result


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def load(root_fd, name):
    """Return a single target per feature (v1), or lists of targets (v2).

    The list representation distinguishes an intentional extra file in v2
    from an inconsistent file in a legacy binding. A sidecar never expands
    the selected analysis scope.
    """
    if (not isinstance(name, str) or '/' in name or not name.lower().endswith('.json')
            or bridge.source_key(name) != name):
        raise ValueError('symbol binding must be a root-level regular JSON file')
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_BYTES:
            raise ValueError('symbol binding file must be regular, single-link and at most 65536 bytes')
        with os.fdopen(os.dup(fd), 'rb') as stream:
            data = stream.read(MAX_BYTES + 1)
        after = os.fstat(fd)
        live = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        if len(data) != before.st_size or _signature(before) != _signature(after) or _signature(after) != _signature(live):
            raise ValueError('symbol binding file changed while reading')
    finally:
        os.close(fd)
    try:
        doc = json.loads(data.decode('utf-8'), object_pairs_hook=_object)
    except RecursionError as exc:
        raise ValueError('invalid nested symbol binding schema') from exc
    if (not isinstance(doc, dict) or set(doc) != {'version', 'bindings'}
            or type(doc['version']) is not int or doc['version'] not in (1, 2)
            or not isinstance(doc['bindings'], list) or len(doc['bindings']) > MAX_BINDINGS):
        raise ValueError('invalid symbol binding schema')
    multiple = doc['version'] == 2
    result = {}
    seen = set()
    for row in doc['bindings']:
        if not isinstance(row, dict):
            raise ValueError('invalid symbol binding entry')
        file_target = multiple and set(row) == {'feature', 'file'}
        if not file_target and set(row) != {'feature', 'file', 'label', 'kind', 'line'}:
            raise ValueError('invalid symbol binding entry')
        feature = row['feature']
        if (not isinstance(feature, str) or not re.fullmatch(living_map.ID, feature)
                or (not multiple and feature in result)):
            raise ValueError('invalid or duplicate symbol binding feature')
        spec = {**row, 'file': bridge.source_key(row['file'])}
        if not file_target:
            label = row['label']
            if (not isinstance(label, str) or not 1 <= len(label) <= 180
                    or not label.isprintable() or label != label.strip()
                    or not isinstance(row['kind'], str) or row['kind'] not in _KINDS
                    or type(row['line']) is not int or not 1 <= row['line'] <= 1_000_000_000):
                raise ValueError('invalid symbol binding target')
        if multiple:
            key = tuple(sorted(spec.items()))
            if key in seen:
                raise ValueError('duplicate binding target')
            seen.add(key)
            result.setdefault(feature, []).append(spec)
        else:
            result[feature] = spec
    return result
