"""Two-pass, bounded, source-only symbol linker for trusted syntax adapters."""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import importlib
import json
from pathlib import Path
import posixpath

from analyzers import BY_SUFFIX, PLUGINS
from plugin_api import field, ident

SCOPE = 'Language plugins infer links within selected sources. Dynamic calls and external symbols may be missing.'
PARTIAL = 'Language plugins reported syntax errors. The graph is partial.'
AMBIGUOUS = 'Language plugins omitted ambiguous links.'


class Graph:
    def __init__(self, nodes, edges, label, limit):
        self.max_nodes, self.max_edges, self.max_label, self.limit = nodes, edges, label, limit
        self.nodes, self.edges, self.counts = {}, set(), Counter()
        self.warnings = {SCOPE}
        self.files, self.syntax, self.namespace, self.family = {}, {}, {}, {}
        self.symbols, self.aliases, self.bindings = defaultdict(set), defaultdict(set), defaultdict(set)
        self.parents, self.methods = defaultdict(set), defaultdict(set)
        self.imports, self.bases, self.calls, self.pending = [], [], [], []
        self.interfaces = set()
        self.arities = {}

    def add(self, path, kind, name, line, owner=''):
        if len(self.nodes) >= self.max_nodes:
            raise self.limit()
        key = path, kind, owner, name
        uid = 'p:' + hashlib.sha256(json.dumps((*key, self.counts[key])).encode()).hexdigest()
        self.counts[key] += 1
        label = ('.' if kind == 'method' else '') + name + ('()' if kind in ('method', 'callable') else '')
        self.nodes[uid] = dict(id=uid, file=path, line=line, kind=kind, label=label[:self.max_label],
                               analyzer=BY_SUFFIX[Path(path).suffix.lower()])
        return uid

    def edge(self, src, dst, relation, confidence='INFERRED'):
        if src and dst:
            self.edges.add((src, dst, relation, confidence))
            if len(self.edges) > self.max_edges:
                raise self.limit()

    def unique(self, options):
        if len(options) == 1:
            return next(iter(options))
        if options:
            self.warnings.add(AMBIGUOUS)

    def scan(self, path, tree, adapter, family):
        root = tree.root_node
        if root.has_error:
            self.warnings.add(PARTIAL)
        self.syntax[path], self.family[path], self.namespace[path] = adapter, family, ''
        unit = self.files[path] = self.add(path, 'file', Path(path).name, 1)
        stack = [(root, '', unit)]
        while stack:
            node, owner, src = stack.pop()
            if package := adapter.namespace(node):
                self.namespace[path] = package
            for module, symbol, alias in adapter.imports(node):
                if module:
                    self.imports.append((path, module, symbol, alias))
            if target := adapter.owner(node):
                owner = target
            is_type = node.type in adapter.types
            if is_type:
                name = ident(field(node, 'name'))
                if name:
                    owner = name
                    obj = self.add(path, 'type', name, node.start_point.row + 1)
                    self.edge(src, obj, 'contains', 'EXTRACTED')
                    self.symbols[path, name].add(obj)
                    if node.type in ('protocol_declaration', 'interface_declaration', 'trait_item'):
                        self.interfaces.add(obj)
                    src = obj
            if is_type or target:
                for relation, base in adapter.bases(node):
                    if owner and base:
                        self.bases.append((path, owner, relation, base))
            if name := adapter.function(node):
                kind = 'method' if owner else 'callable'
                fn = self.add(path, kind, name, node.start_point.row + 1, owner)
                self.arities[fn] = adapter.arity(node)
                if owner:
                    self.pending.append((path, owner, name, fn))
                else:
                    self.symbols[path, name].add(fn)
                    self.edge(src, fn, 'contains', 'EXTRACTED')
                if adapter.is_default(node):
                    self.symbols[path, 'default'].add(fn)
                src = fn
            elif is_type and adapter.is_default(node):
                self.symbols[path, 'default'].add(src)
            elif binding := adapter.binding(node):
                var, kind = binding
                if var:
                    if owner and var.startswith(('self.', 'this.')):
                        self.bindings[(path, owner), var.split('.', 1)[1]].add(kind)
                    else:
                        self.bindings[src, var].add(kind)
            if call := adapter.call(node):
                obj, name, new = call
                if name:
                    self.calls.append((path, src, owner, obj, name, new, adapter.arity(node)))
            if len(self.calls) + len(self.imports) + len(self.bindings) + len(self.bases) > self.max_edges * 2:
                raise self.limit()
            stack.extend((c, owner, src) for c in reversed(node.named_children))

    def by_stem(self, path, *candidates):
        found = self.unique({f for stem in candidates for f in self.stems.get((self.family[path], stem), ())})
        return (found,) if found else ()

    def lookup(self, path, name):
        if not name or '?' in name:
            return None
        direct = self.symbols.get((path, name))
        if direct:
            return self.unique(direct)
        prefix, dot, tail = name.rpartition('.')
        aliases = self.aliases.get((path, prefix if dot else name))
        if aliases:
            return self.unique({uid for f, original in aliases
                                for uid in self.symbols.get((f, tail if dot else original), ())})
        return self.unique(self.shared.get((self.group(path), name), ()))

    def group(self, path):
        mode = self.syntax[path].package
        return self.family[path], self.namespace[path], (posixpath.dirname(path) if mode == 'go' else '')

    def method(self, cls, name, arity, skip_self=False):
        # Search one inheritance depth at a time. Never select a random overload.
        current, seen = {cls}, set()
        for _ in range(64):
            if not current:
                return None
            if not skip_self:
                matches = {fn for key in current for fn in self.methods.get((key, name), ())}
                if arity is not None:
                    matches = {fn for fn in matches if self.arities[fn] in (None, arity)}
                if matches:
                    return self.unique(matches)
            skip_self = False
            seen.update(current)
            current = {base for key in current for base in self.parents.get(key, ())} - seen
        self.warnings.add(AMBIGUOUS)

    def link(self):
        self.groups, self.stems, self.packages, self.shared = (defaultdict(set) for _ in range(4))
        for path, family in self.family.items():
            self.groups[family].add(path)
            self.stems[family, posixpath.splitext(path)[0]].add(path)
            self.packages[family, self.namespace[path]].add(path)
        for (path, name), ids in self.symbols.items():
            if self.syntax[path].package:
                self.shared[self.group(path), name].update(ids)
        @lru_cache(maxsize=4096)
        def modules(path, module):
            return tuple(self.syntax[path].resolve(self, path, module))

        for path, module, symbol, alias in self.imports:
            for found in modules(path, module):
                if self.syntax[path].filter_import_symbols and (found, symbol) not in self.symbols:
                    continue
                self.edge(self.files[path], self.files[found], 'imports', 'EXTRACTED')
                if alias:
                    self.aliases[path, alias].add((found, symbol))
        lookup = lru_cache(maxsize=32768)(self.lookup)
        for path, owner, name, fn in self.pending:
            cls = lookup(path, owner)
            if cls:
                self.methods[cls, name].add(fn)
            self.edge(cls or self.files[path], fn, 'contains', 'EXTRACTED')
        for path, owner, relation, base in self.bases:
            cls, parent = lookup(path, owner), lookup(path, base)
            if cls and parent:
                self.parents[cls].add(parent)
                if parent in self.interfaces and cls not in self.interfaces:
                    relation = 'implements'
                self.edge(cls, parent, relation)
        method = lru_cache(maxsize=32768)(self.method)
        for path, src, owner, obj, name, new, arity in self.calls:
            cls = lookup(path, owner)
            dst = None
            if obj:
                if obj in ('this', 'self', 'cls', 'super', 'Self'):
                    dst = method(cls, name, arity, obj == 'super')
                else:
                    attr = obj.split('.', 1)[1] if obj.startswith(('self.', 'this.')) else obj
                    vals = (self.bindings.get((src, obj)) or self.bindings.get((cls, attr))
                            or self.bindings.get(((path, owner), attr))
                            or self.bindings.get((self.files[path], obj)))
                    if vals:
                        obj = self.unique(vals) or '?'
                    if obj and obj != '?':
                        dst = method(lookup(path, obj), name, arity)
                        if not vals:
                            dst = dst or lookup(path, obj + '.' + name)
            else:
                if cls and self.syntax[path].implicit_self and not new:
                    dst = method(cls, name, arity)
                dst = dst or lookup(path, name)
            if dst:
                is_type = self.nodes[dst]['kind'] == 'type'
                if is_type or not new:
                    self.edge(src, dst, 'instantiates' if is_type else 'calls')
        return dict(nodes=list(self.nodes.values()), warnings=sorted(self.warnings),
                    edges=[dict(source=s, target=t, relation=r, confidence=c) for s,t,r,c in sorted(self.edges)])


def build(files, adapters, nodes, edges, label, limit):
    from tree_sitter import Language, Parser
    graph = Graph(nodes, edges, label, limit)
    parsers = {}
    for path in files:
        suffix = Path(path).suffix.lower()
        key = BY_SUFFIX[suffix]
        plugin, adapter = PLUGINS[key], adapters[key]
        if suffix not in parsers:
            module = importlib.import_module('tree_sitter_' + plugin.grammar)
            parsers[suffix] = Parser(Language(adapter.grammar(module, suffix)))
        graph.scan(path, parsers[suffix].parse(Path(path).read_bytes()), adapter, plugin.family or key)
    return graph.link()
