from plugin_api import Syntax, children, field, first, ident, typename


class Adapter(Syntax):
    types = ('class_declaration', 'interface_declaration', 'enum_declaration', 'record_declaration')
    functions = ('method_declaration', 'constructor_declaration')
    calls = ('method_invocation',)
    constructors = {'object_creation_expression': 'type'}
    variables = {'formal_parameter': ('name', 'type', 'value')}
    package = 'package'
    filter_import_symbols = True

    def namespace(self, node):
        return ident(first(node)) if node.type == 'package_declaration' else ''

    def imports(self, node):
        if node.type == 'import_declaration':
            path, _, name = ident(first(node)).rpartition('.')
            yield path, name, name

    def bases(self, node):
        for clause in children(node):
            if clause.type == 'superclass':
                yield 'inherits', typename(first(clause))
            if clause.type in ('super_interfaces', 'extends_interfaces'):
                for item in children(first(clause)):
                    yield ('implements' if clause.type == 'super_interfaces' else 'inherits'), typename(item)

    def call(self, node):
        if node.type in self.calls:
            return self.receiver(field(node, 'object')), ident(field(node, 'name')), False
        return super().call(node)

    def binding(self, node):
        if node.type == 'variable_declarator':
            kind = typename(field(node.parent, 'type'))
            if not kind or kind == 'var':
                kind = self.receiver(field(node, 'value'))
            return ident(field(node, 'name')), kind or '?'
        return super().binding(node)

    def arity(self, node):
        values = field(node, 'parameters') or field(node, 'arguments')
        if values and all(c.type != 'spread_parameter' for c in children(values)):
            return sum(1 for c in children(values) if 'comment' not in c.type)
