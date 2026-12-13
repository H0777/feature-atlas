from plugin_api import Navigation, child, children, field, ident, typename


class Adapter(Navigation):
    types = ('class_declaration', 'protocol_declaration')
    functions = ('function_declaration', 'protocol_function_declaration')
    package = 'scope'

    def bases(self, node):
        for spec in children(node):
            if spec.type == 'inheritance_specifier':
                yield 'inherits', typename(field(spec, 'inherits_from'))

    def binding(self, node):
        if node.type == 'parameter':
            return ident(field(node, 'name')), typename(child(node, 'user_type', 'optional_type')) or '?'
        if node.type == 'property_declaration':
            return ident(field(node, 'name')), typename(child(node, 'type_annotation')) or self.receiver(field(node, 'value')) or '?'
