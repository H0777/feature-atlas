from plugin_api import Navigation, child, children, field, first, ident, typename


class Adapter(Navigation):
    types = ('class_declaration', 'object_declaration')
    functions = ('function_declaration',)
    package = 'package'
    filter_import_symbols = True

    def namespace(self, node):
        return ident(first(node)) if node.type == 'package_header' else ''

    def imports(self, node):
        if node.type == 'import':
            path, _, name = ident(first(node)).rpartition('.')
            yield path, name, ident(child(node, 'identifier')) or name

    def bases(self, node):
        for spec in children(child(node, 'delegation_specifiers')):
            base = first(spec)
            if base:
                yield ('inherits' if base.type == 'constructor_invocation' else 'implements'), typename(base)

    def binding(self, node):
        if node.type in ('parameter', 'class_parameter'):
            return ident(field(node, 'name') or first(node)), typename(child(node, 'user_type', 'nullable_type')) or '?'
        if node.type == 'property_declaration' and (var := child(node, 'variable_declaration')):
            return ident(first(var)), typename(child(var, 'user_type')) or self.receiver(node.named_children[-1])
