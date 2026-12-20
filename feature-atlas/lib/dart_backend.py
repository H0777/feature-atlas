"""Optional Dart analyzer. The worker receives only the selected Dart bytes on stdin."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

import graph_backend as base

_WORKER = Path(__file__).resolve().parents[1] / 'dart' / 'bin' / ('atlas_dart.exe' if os.name == 'nt' else 'atlas_dart')
_SCOPE = 'Dart analyzer resolved only selected sources and SDK libraries; external packages and dynamic calls may be missing.'
_PARTIAL = 'Dart analyzer reported errors; the structural graph is partial.'
_RELATIONS = {'imports', 'calls', 'contains', 'inherits', 'implements', 'mixes_in', 'instantiates'}
SUPPORTED = base.SUPPORTED


@lru_cache(maxsize=1)
def _windows_ready(binary, modified, size):
    # The Windows Server AppContainer can start the PE but deny the Dart VM
    # access to its embedded snapshot. Test startup before selecting it in
    # auto mode. Never retry outside confinement or send project data here.
    from win_guard import run_dart
    job = run_dart(binary, b'{"probe":true}')
    return job.returncode == 0 and job.stdout == b'atlas-dart-ready'


def available():
    if sys.platform not in ('linux', 'darwin', 'win32'):
        return False
    try:
        st = _WORKER.lstat()
        if not (stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and
                _WORKER.resolve() == _WORKER and os.access(_WORKER, os.X_OK)):
            return False
        # A checkout copied between hosts can contain a stale AOT binary.
        # Accept only the expected native architecture.
        with _WORKER.open('rb') as stream:
            if sys.platform == 'win32':
                header = stream.read(64)
                if len(header) != 64 or header[:2] != b'MZ':
                    return False
                stream.seek(int.from_bytes(header[60:], 'little'))
                if stream.read(6) != b'PE\x00\x00\x64\x86':
                    return False
                return _windows_ready(_WORKER, st.st_mtime_ns, st.st_size)
            header = stream.read(20)
        machine = os.uname().machine
        if sys.platform == 'linux':
            return (header.startswith(b'\x7fELF\x02\x01') and
                    int.from_bytes(header[18:20], 'little') ==
                    {'x86_64': 62, 'aarch64': 183}.get(machine))
        return (header.startswith(b'\xcf\xfa\xed\xfe') and
                int.from_bytes(header[4:8], 'little') ==
                {'x86_64': 0x01000007, 'arm64': 0x0100000c}.get(machine))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def _worker_id():
    if not available():
        return 'unavailable'
    with _WORKER.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


# The AOT binary includes the analyzer, Dart runtime and embedded SDK sources.
# Changing any of these inputs must invalidate previous graph/test fingerprints.
_ENGINE = base.ENGINE_ID + '/dart-analyzer-10.1.0-v1/' + _worker_id()


def _sources(root, names):
    if len(names) > base.MAX_FILES:
        raise ValueError('Dart file count limit exceeded; narrow the scope')
    root = Path(root).resolve(strict=True)
    darts, other, total = {}, [], 0
    for name in sorted(set(names)):
        path = Path(name)
        if (not name or len(name) > 4096 or not name.isprintable() or '\\' in name or
                path.is_absolute() or '..' in path.parts or name != path.as_posix() or
                (root / path).resolve() != root / path):
            raise ValueError('invalid snapshot path')
        if path.suffix.lower() not in SUPPORTED:
            continue
        item = root / path
        st = item.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError('snapshot source must be a regular, single-link file')
        total += st.st_size
        if st.st_size > base.MAX_FILE_BYTES or total > base.MAX_TOTAL_BYTES:
            raise ValueError('Dart input byte limit exceeded; narrow the scope')
        if path.suffix.lower() != '.dart':
            other.append(name)
            continue
        if path.suffix != '.dart':
            raise ValueError('Dart analyzer requires lowercase .dart extensions')
        with item.open('rb') as source:
            data = source.read(base.MAX_FILE_BYTES + 1)
        if len(data) != st.st_size:
            raise ValueError('snapshot size mismatch')
        try:
            darts[name] = data.decode('utf-8')
        except UnicodeDecodeError:
            raise ValueError('Dart analyzer requires UTF-8 source') from None
    return darts, other


def _project(doc, sources):
    err = 'invalid Dart analyzer output'
    if (not isinstance(doc, dict) or type(doc.get('partial')) is not bool or
            not isinstance(doc.get('nodes'), list) or not isinstance(doc.get('edges'), list) or
            len(doc['nodes']) > base.MAX_NODES or len(doc['edges']) > base.MAX_EDGES):
        raise ValueError(err)
    nodes, edges, counters = [], set(), Counter()
    for row in doc['nodes']:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError(err)
        path, kind, label, line = row
        if (not isinstance(path, str) or path not in sources or
                kind not in ('file', 'type', 'callable', 'method') or
                not isinstance(label, str) or not label or not label.isprintable() or
                type(line) is not int or not 1 <= line <= base.MAX_FILE_BYTES + 1):
            raise ValueError(err)
        key = (path, kind, label)
        identity = json.dumps([*key, counters[key]], separators=(',', ':')).encode()
        counters[key] += 1
        uid = 'd:' + hashlib.sha256(identity).hexdigest()
        if len(label) > base.MAX_LABEL:
            label = label[:base.MAX_LABEL - 1] + '…'
        nodes.append(dict(id=uid, file=path, kind=kind, label=label, line=line))
    for row in doc['edges']:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(err)
        src, dst, relation = row
        if (type(src) is not int or type(dst) is not int or
                not 0 <= src < len(nodes) or not 0 <= dst < len(nodes) or
                not isinstance(relation, str) or relation not in _RELATIONS):
            raise ValueError(err)
        edges.add((nodes[src]['id'], nodes[dst]['id'], relation))
    return {'nodes': nodes, 'edges': [dict(source=a, target=b, relation=r, confidence='EXTRACTED')
                                      for a, b, r in sorted(edges)],
            'warnings': [_SCOPE] + ([_PARTIAL] if doc['partial'] else [])}


def _analyze(sources, package):
    payload = json.dumps({'files': sources, 'package': package}, ensure_ascii=False).encode()
    try:
        if os.name == 'nt':
            import win_guard
            job = win_guard.run_dart(_WORKER, payload)
        else:
            job = subprocess.run([str(_WORKER)], input=payload, cwd='/',
                                 env={'HOME': '/', 'TMPDIR': '/', 'PATH': ''}, umask=0o077,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError('Offline Dart analyzer failed to start or timed out') from None
    if job.returncode or len(job.stdout) > base.MAX_GRAPH_BYTES:
        raise RuntimeError('Offline Dart analyzer failed; check the build and narrow the scope')
    try:
        doc = json.loads(job.stdout)
    except (ValueError, RecursionError):
        raise ValueError('invalid Dart analyzer output') from None
    return _project(doc, sources)


def for_package(name=None):
    """Bind an explicit package:NAME/ prefix to the selected lib/ only."""
    if name is not None and (not isinstance(name, str) or not re.fullmatch(r'[a-z_][a-z0-9_]{0,79}', name)):
        raise ValueError('expected a lowercase Dart package name, without path or prefix')

    def incremental(root, files, previous):
        if not available():
            raise RuntimeError('Offline Dart analyzer unavailable; build dart/bin/atlas_dart first')
        darts, others = _sources(root, files)
        if others:
            graph, facts, reused = base.extract.incremental(root, others, previous)
        else:
            graph, facts, reused = {'nodes': [], 'edges': []}, {}, 0
        if darts:
            resolved = _analyze(darts, name)
            for key in ('nodes', 'edges', 'warnings'):
                graph.setdefault(key, []).extend(resolved[key])
            if (len(graph['nodes']) > base.MAX_NODES or len(graph['edges']) > base.MAX_EDGES or
                    len(json.dumps(graph, ensure_ascii=False, separators=(',', ':')).encode()) > base.MAX_GRAPH_BYTES):
                raise ValueError('combined graph output limit exceeded; narrow the scope')
        return graph, facts, reused

    def extract(root, files):
        return incremental(root, files, {})[0]

    extract.incremental = incremental
    return _ENGINE + ('/package=' + name if name else ''), extract


ENGINE_ID, extract = for_package()
