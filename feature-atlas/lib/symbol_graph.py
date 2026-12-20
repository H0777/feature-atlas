"""Two-pass, bounded, source-only symbol linker for trusted syntax adapters."""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import importlib
import json
from pathlib import Path
import posixpath

from analyzers import BY_SUFFIX, PLUGINS
from plugin_api import field, ident, typename

SCOPE = 'Language plugins infer links within selected sources. Dynamic calls and external symbols may be missing.'
PARTIAL = 'Language plugins reported syntax errors. The graph is partial.'
AMBIGUOUS = 'Language plugins omitted ambiguous links.'


class Graph:
    def __init__(self, nodes, edges, label, limit):
        self.max_nodes, self.max_edges, self.max_label, self.limit = nodes, edges, label, limit
        self.nodes, self.edges, self.counts = {}, set(), Counter()
        self.warnings = {SCOPE}
        self.files, self.syntax, self.namespace, self.family = {}, {}, {}, {}
        self.enclosing = {}
        self.symbols, self.aliases, self.bindings = defaultdict(set), defaultdict(set), defaultdict(set)
        self.parents, self.methods = defaultdict(set), defaultdict(set)
        self.imports, self.bases, self.calls, self.pending = [], [], [], []
        self.interfaces = set()
        self.arities = {}
        self.returns = {}
        self.site_count = 0

    def declaration(self, uid, node, owner):
        info = self.nodes[uid]
        body = field(node, 'body')
        name = field(node, 'name')
        info['owner'] = owner[:self.max_label]
        info['end_line'] = node.end_point.row + 1
        if name:
            info['name_line'] = name.start_point.row + 1
            info['column'] = name.start_point.column
        if body and node.end_byte - node.start_byte <= 65536:
            raw = node.text
            offset = body.start_byte - node.start_byte
            info['signature_hash'] = hashlib.sha256(raw[:offset].strip()).hexdigest()
            info['body_hash'] = hashlib.sha256(raw[offset:]).hexdigest()

    def site(self, src, node, name):
        if self.site_count >= 12000:
            self.warnings.add('Call-site detail limited to 12000 sites. Narrow the scope for complete locations.')
            return {}
        self.site_count += 1
        fn = field(node, 'function') or field(node,'name') or field(node,'constructor')
        if not fn and node.named_child_count:
            fn = node.named_child(0)
        if fn:
            fn = field(fn,'property') or field(fn,'attribute') or field(fn,'field') or fn
        point = fn.start_point if fn else node.start_point
        site = dict(name=name[:self.max_label], line=point.row+1, column=point.column)
        self.nodes[src].setdefault('sites',[]).append(site)
        return site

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
        # A method belongs to its class structurally, but its parameters,
        # nested functions and local imports belong to its own lexical scope.
        stack = [(root, '', unit, unit)]
        while stack:
            node, owner, src, scope = stack.pop()
            if node.type in adapter.local_scopes:
                if len(self.enclosing) >= self.max_nodes:
                    raise self.limit()
                # Keep the enclosing callable as the source of edges but
                # restrict callback parameters to the callback itself.
                local = path, node.start_byte, node.end_byte
                self.enclosing[local] = scope
                scope = local
            if package := adapter.namespace(node):
                self.namespace[path] = package
            for module, symbol, alias in adapter.imports(node):
                if module:
                    self.imports.append((path, scope, module, symbol, alias))
            if target := adapter.owner(node):
                owner = target
            is_type = node.type in adapter.types
            if is_type:
                name = ident(field(node, 'name'))
                if name:
                    owner = name
                    obj = self.add(path, 'type', name, node.start_point.row + 1)
                    self.declaration(obj, node, '')
                    self.edge(src, obj, 'contains', 'EXTRACTED')
                    self.symbols[scope, name].add(obj)
                    if node.type in ('protocol_declaration', 'interface_declaration', 'trait_item'):
                        self.interfaces.add(obj)
                    src = obj
            if is_type or target:
                for relation, base in adapter.bases(node):
                    if owner and base:
                        self.bases.append((path, scope, owner, relation, base))
            if name := adapter.function(node):
                kind = 'method' if owner and self.nodes[src]['kind'] in ('type', 'file') else 'callable'
                fn = self.add(path, kind, name, node.start_point.row + 1, owner)
                self.arities[fn] = adapter.arity(node)
                self.declaration(fn, node, owner)
                if getattr(self, "observe", None):
                    facts=self.observe(node,adapter,family)
                    if facts:self.nodes[fn]["flow"]=facts
                annotation = field(node, 'return_type')
                if annotation and (returned := typename(annotation)):
                    self.returns[fn] = path, scope, returned
                if kind == 'method':
                    self.pending.append((path, scope, owner, name, fn))
                else:
                    self.symbols[scope, name].add(fn)
                    self.edge(src, fn, 'contains', 'EXTRACTED')
                if adapter.is_default(node):
                    self.symbols[scope, 'default'].add(fn)
                self.enclosing[fn] = scope
                src = scope = fn
            elif is_type and adapter.is_default(node):
                self.symbols[scope, 'default'].add(src)
            elif binding := adapter.binding(node):
                var, kind = binding
                if var:
                    if owner and var.startswith(('self.', 'this.')):
                        self.bindings[(path, owner), var.split('.', 1)[1]].add(kind)
                    else:
                        binding_scope = src if scope in self.nodes else scope
                        self.bindings[binding_scope, var].add(kind)
            if call := adapter.call(node):
                obj, name, new = call
                if name:
                    self.calls.append((path, scope, src, owner, obj, name, new, adapter.arity(node), self.site(src,node,name)))
            if len(self.calls) + len(self.imports) + len(self.bindings) + len(self.bases) > self.max_edges * 2:
                raise self.limit()
            stack.extend((c, owner, src, scope) for c in reversed(node.named_children))

    def by_stem(self, path, *candidates):
        found = self.unique({f for stem in candidates for f in self.stems.get((self.family[path], stem), ())})
        return (found,) if found else ()

    def frame(self, scope, name):
        """Find the innermost declaration, including an unresolved local binding."""
        for _ in range(64):
            key = scope, name
            if (scope not in self.enclosing or key in self.symbols
                    or key in self.aliases or key in self.bindings):
                return scope
            scope = self.enclosing[scope]
        self.warnings.add(AMBIGUOUS)

    def lookup(self, path, scope, name):
        if not name or '?' in name:
            return None
        prefix, dot, tail = name.rpartition('.')
        local = prefix if dot else name
        frame = self.frame(scope, local)
        if not frame or (frame, local) in self.bindings:
            return None
        direct = self.symbols.get((frame, name))
        if direct:
            return self.unique(direct)
        aliases = self.aliases.get((frame, local))
        if aliases is not None:
            # Only namespace imports expose the module's other symbols.
            return self.unique({uid for unit, original in aliases if not dot or not original
                                for uid in self.symbols.get((unit, tail if dot else original), ())})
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
        for (scope, name), ids in self.symbols.items():
            if scope in self.enclosing:
                continue
            path = self.nodes[scope]['file']
            if self.syntax[path].package:
                self.shared[self.group(path), name].update(ids)
        @lru_cache(maxsize=4096)
        def modules(path, module):
            return tuple(self.syntax[path].resolve(self, path, module))

        for path, scope, module, symbol, alias in self.imports:
            syntax = self.syntax[path]
            matches = modules(path, module)
            if symbol and (submodule := syntax.submodule(module, symbol, matches)):
                if not any((self.files[f], symbol) in self.symbols for f in matches):
                    nested = modules(path, submodule)
                    if nested:
                        matches, symbol = nested, ''
            if alias:
                # An unresolved local import must still shadow outer names.
                targets = self.aliases[scope, alias]
            for found in matches:
                unit = self.files[found]
                if syntax.filter_import_symbols and (unit, symbol) not in self.symbols:
                    continue
                self.edge(self.files[path], unit, 'imports', 'EXTRACTED')
                if alias:
                    targets.add((unit, symbol))
        lookup = lru_cache(maxsize=32768)(self.lookup)
        for path, scope, owner, name, fn in self.pending:
            cls = lookup(path, scope, owner)
            if cls:
                self.methods[cls, name].add(fn)
            self.edge(cls or self.files[path], fn, 'contains', 'EXTRACTED')
        for path, scope, owner, relation, base in self.bases:
            cls, parent = lookup(path, scope, owner), lookup(path, scope, base)
            if cls and parent:
                self.parents[cls].add(parent)
                if parent in self.interfaces and cls not in self.interfaces:
                    relation = 'implements'
                self.edge(cls, parent, relation)
        method = lru_cache(maxsize=32768)(self.method)
        for path, scope, src, owner, obj, name, new, arity, site in self.calls:
            initial = obj
            reason = 'lexical_lookup'
            vals = None
            cls = lookup(path, scope, owner)
            dst = None
            if obj:
                if obj in ('this', 'self', 'cls', 'super', 'Self'):
                    dst = method(cls, name, arity, obj == 'super')
                else:
                    explicit = obj.startswith(('self.', 'this.'))
                    attr = obj.split('.', 1)[1] if explicit else obj
                    frame = self.frame(scope, obj)
                    vals = self.bindings.get((frame, obj))
                    if explicit or (self.syntax[path].implicit_self and frame == self.files[path]):
                        vals = (self.bindings.get((cls, attr)) or
                                self.bindings.get(((path, owner), attr)) or vals)
                    if vals:
                        obj = self.unique(vals) or '?'
                    if obj and obj != '?':
                        if obj.startswith('@return:'):
                            factory = lookup(path,scope,obj[8:])
                            if factory in self.returns:
                                dst = method(lookup(*self.returns[factory]),name,arity)
                                reason = 'declared_return_type'
                        else:
                            dst = method(lookup(path, scope, obj), name, arity)
                            reason = 'bound_receiver' if vals else 'qualified_receiver'
                        if not vals and not obj.startswith('@return:'):
                            dst = dst or lookup(path, scope, obj + '.' + name)
            else:
                if (cls and self.syntax[path].implicit_self and not new
                        and self.frame(scope, name) == self.files[path]):
                    dst = method(cls, name, arity)
                dst = dst or lookup(path, scope, name)
            if dst:
                is_type = self.nodes[dst]['kind'] == 'type'
                if is_type or not new:
                    relation = 'instantiates' if is_type else 'calls'
                    if not initial and (self.frame(scope,name),name) in self.aliases:
                        reason = 'explicit_import'
                    if initial in ('self','this','super','cls','Self'):
                        reason = 'class_receiver'
                    site.update(target=dst, reason=reason, relation=relation)
                    self.edge(src, dst, relation)
        return dict(nodes=list(self.nodes.values()), warnings=sorted(self.warnings),
                    edges=[dict(source=s, target=t, relation=r, confidence=c) for s,t,r,c in sorted(self.edges)])


def build(files, adapters, nodes, edges, label, limit, observe=None, *, root=Path(".")):
    from tree_sitter import Language, Parser
    graph = Graph(nodes, edges, label, limit)
    graph.observe = observe
    parsers = {}
    for path in files:
        suffix = Path(path).suffix.lower()
        key = BY_SUFFIX[suffix]
        plugin, adapter = PLUGINS[key], adapters[key]
        if suffix not in parsers:
            module = importlib.import_module('tree_sitter_' + plugin.grammar)
            parsers[suffix] = Parser(Language(adapter.grammar(module, suffix)))
        graph.scan(path, parsers[suffix].parse((root / path).read_bytes()), adapter, plugin.family or key)
    return graph.link()
