"""Stateless syntax adapter contract. Only names and relationships leave the AST."""
import re


def field(node, key):
    return node.child_by_field_name(key) if node else None


def children(node):
    return node.named_children if node else ()


def first(node):
    return node.named_child(0) if node and node.named_child_count else None


def child(node, *types):
    return next((c for c in children(node) if c.type in types), None)


def text(node):
    return node.text.decode('utf-8', 'replace') if node and node.end_byte - node.start_byte <= 512 else ''


def ident(node):
    value = text(node).replace('::', '.')
    return value if re.fullmatch(r'[\w$]+(?:\.[\w$]+)*', value) else ''


def typename(node):
    for _ in range(8):
        if not node:
            break
        if node.type in ('pointer_type', 'reference_type', 'generic_type', 'type_annotation',
                         'type', 'user_type', 'nullable_type', 'optional_type', 'constructor_invocation'):
            node = field(node, 'type') or first(node)
        else:
            return ident(node)
    return ''


class Syntax:
    types = ()
    functions = ()
    local_scopes = ()  # Anonymous callbacks and signatures without a graph node.
    calls = ('call_expression',)
    constructors = {}  # node type -> field naming the constructed type
    members = {}       # node type -> (receiver field, member field)
    variables = {}     # node type -> (name, type, initializer fields)
    implicit_self = True
    package = ''       # languages sharing a namespace without imports
    filter_import_symbols = False

    def resolve(self, index, path, module):
        """Return selected filenames only. Package imports can span many files."""
        return index.packages.get((index.family[path], module), ()) if self.package else ()

    def arity(self, node):
        """Return exact positional argument count only where unambiguous."""
        return None

    def grammar(self, module, suffix):
        return module.language()

    def namespace(self, node):
        return ''

    def imports(self, node):
        """Iterable of (module path, requested symbol or '', local alias or '')."""
        return ()

    def submodule(self, module, symbol, matches):
        """Optional module fallback when a package does not declare a named import."""
        return ''

    def bases(self, node):
        return ()

    def owner(self, node):
        """Out-of-line method or implementation target."""
        return ''

    def function(self, node):
        return ident(field(node, 'name')) if node.type in self.functions else ''

    def call(self, node):
        if node.type in self.constructors:
            return '', typename(field(node, self.constructors[node.type])), True
        if node.type in self.calls:
            fn = field(node, 'function') or first(node)
            if fn and fn.type in self.members:
                obj, member = self.members[fn.type]
                return self.receiver(field(fn, obj)), ident(field(fn, member)), False
            return '', ident(fn), False

    def is_default(self, node):
        return False

    def receiver(self, node):
        if not node:
            return ''
        if node.type in self.constructors or node.type in self.calls:
            if node.end_byte - node.start_byte > 2048:
                return '?'
            # A direct constructor or Rust associated constructor can supply
            # the type. Do not treat arbitrary chained calls as class names.
            # Avoid descending into nested call chains.
            fn = field(node, 'function') or first(node)
            if (node.type in self.calls and fn and
                    (fn.type in self.members or fn.type == 'navigation_expression') and
                    fn.type != 'scoped_identifier'):
                return '?'
            call = self.call(node)
            if call:
                obj, name, new = call
                if name == 'new' and obj:
                    return obj
                if name == 'super' and not obj:
                    return 'super'
                if new or (not obj and name[:1].isupper()):
                    return name
                if not obj and name and field(node, 'function'):
                    return '@return:' + name
            return '?'
        return ident(node) or '?'

    def binding(self, node):
        if node.type in self.variables:
            name, type_key, value = self.variables[node.type]
            return (ident(field(node, name)), typename(field(node, type_key)) or
                    self.receiver(field(node, value)) or '?')


class Navigation(Syntax):
    """Both Swift and Kotlin represent calls using navigation expressions."""
    def call(self, node):
        if node.type not in self.calls:
            return super().call(node)
        fn = first(node)
        if fn and fn.type == 'navigation_expression' and fn.named_child_count:
            tail = fn.named_children[-1]
            return self.receiver(first(fn)), ident(field(tail, 'suffix') or tail), False
        return super().call(node)
