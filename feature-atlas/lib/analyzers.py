"""Reviewed, bundled adapters. Never discover modules in a project or user config."""
from dataclasses import dataclass
import hashlib
import importlib
import json
from pathlib import Path


@dataclass(frozen=True)
class Plugin:
    extensions: tuple[str, ...]
    grammar: str
    family: str = ''


PLUGINS = {
    'python': Plugin(('.py',), 'python'),
    'typescript': Plugin(('.ts', '.tsx', '.mts', '.cts'), 'typescript', 'ecma'),
    'javascript': Plugin(('.js', '.jsx', '.mjs', '.cjs'), 'javascript', 'ecma'),
    'java': Plugin(('.java',), 'java'),
    'kotlin': Plugin(('.kt',), 'kotlin'),
    'swift': Plugin(('.swift',), 'swift'),
    'go': Plugin(('.go',), 'go'),
    'rust': Plugin(('.rs',), 'rust'),
    'dart': Plugin(('.dart',), ''),
}
BY_SUFFIX = {s: k for k, p in PLUGINS.items() for s in p.extensions}
if len(BY_SUFFIX) != sum(len(p.extensions) for p in PLUGINS.values()):
    raise ValueError('duplicate analyzer extension')


def load(names):
    """Import adapters from the trusted lib directory before sealing the worker."""
    return {name: importlib.import_module('plugin_' + name).Adapter()
            for name in names if PLUGINS[name].grammar}


def sources(key):
    module = 'plugin_' + key if PLUGINS[key].grammar else 'dart_backend'
    return (module, 'plugin_api_ecma') if PLUGINS[key].family == 'ecma' else (module,)


def installed(key):
    return all(Path(__file__).with_name(name + '.py').is_file() for name in sources(key))


def catalog(dart, parsers):
    import graph_backend as base
    return {k: dict(extensions=list(p.extensions),
                    available=parsers and installed(k) and (bool(p.grammar) or dart),
                    backend=('tree-sitter-' + p.grammar + '==' + base._PINS['tree-sitter-' + p.grammar]
                             if p.grammar else 'dart-analyzer'))
            for k, p in PLUGINS.items()}


def select(names, package=None, *, flow=False):
    import graph_backend as base
    import dart_backend
    chosen = set(names)
    if not chosen or chosen - PLUGINS.keys() - {'auto'} or ('auto' in chosen and len(names) != 1):
        raise ValueError('choose auto alone or one or more named analyzers')
    if 'auto' in chosen:
        chosen = {k for k in PLUGINS if installed(k)}
        if not dart_backend.available():
            chosen.remove('dart')
    if not all(installed(k) for k in chosen):
        raise ValueError('selected analyzer is missing from this installation')
    if package is not None and 'dart' not in chosen:
        raise ValueError('--dart-package requires the available Dart analyzer')
    if 'dart' in chosen and not dart_backend.available():
        raise ValueError('Dart analyzer unavailable. Build the local helper first.')
    dart_id, native = dart_backend.for_package(package) if 'dart' in chosen else ('', None)
    adapters = sorted(chosen - {'dart'})
    digest = hashlib.sha256(json.dumps([base.ENGINE_ID, base._PINS, adapters, dart_id], sort_keys=True).encode())
    modules = {'analyzers', 'plugin_api', 'symbol_graph', 'graph_backend'}
    if flow:
        modules.add("flow_facts")
    for key in chosen:
        modules.update(sources(key))
    for name in sorted(modules):
        digest.update(hashlib.sha256(Path(__file__).with_name(name + '.py').read_bytes()).digest())

    def incremental(root, files, previous):
        other, ast, dart = [], [], []
        for path in files:
            key = BY_SUFFIX.get(Path(path).suffix.lower())
            (other if key not in chosen else dart if key == 'dart' else ast).append(path)
        result, facts, reused = base.extract_incremental(root, other, previous)

        def merge(graph):
            for field in ('nodes', 'edges', 'warnings'):
                result.setdefault(field, []).extend(graph.get(field, ()))

        if ast:
            active = sorted({BY_SUFFIX[Path(path).suffix.lower()] for path in ast})
            merge(base.extract_incremental(root, ast, {}, plugins=active,flow=flow)[0])
        if dart:
            graph = native(root, dart)
            for node in graph['nodes']:
                node['analyzer'] = 'dart'
            merge(graph)
        if (len(result['nodes']) > base.MAX_NODES or len(result['edges']) > base.MAX_EDGES
                or len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()) > base.MAX_GRAPH_BYTES):
            raise ValueError('combined analyzer output limit exceeded; narrow the scope')
        return result, facts, reused

    def extract(root, files):
        return incremental(root, files, {})[0]

    extract.incremental = incremental
    return 'atlas-plugins-v1/' + digest.hexdigest(), extract
