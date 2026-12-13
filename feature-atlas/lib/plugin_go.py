import posixpath
from plugin_api import Syntax, children, field, first, ident, text, typename


class Adapter(Syntax):
    types = ('type_spec',)
    functions = ('method_declaration', 'function_declaration', 'method_elem')
    constructors = {'composite_literal': 'type'}
    members = {'selector_expression': ('operand', 'field')}
    variables = {'parameter_declaration': ('name','type','value'), 'var_spec': ('name','type','value'),
                 'field_declaration': ('name','type','value')}
    implicit_self = False
    package = 'go'

    def namespace(self, node):
        return ident(first(node)) if node.type == 'package_clause' else ''

    def imports(self, node):
        if node.type == 'import_spec':
            path = text(field(node, 'path'))[1:-1]
            yield path, '', ident(field(node, 'name')) or path.split('/')[-1]

    def owner(self, node):
        if node.type == 'method_declaration':
            return typename(field(first(field(node, 'receiver')), 'type'))
        return ''

    def bases(self, node):
        for entry in children(first(field(node, 'type'))):
            if entry.type == 'field_declaration' and not field(entry, 'name'):
                yield 'mixes_in', typename(field(entry, 'type'))

    def receiver(self, node):
        if node and node.type == 'unary_expression' and text(node.child(0)) == '&':
            node = first(node)
        return super().receiver(node)

    def binding(self, node):
        if node.type in ('short_var_declaration', 'assignment_statement'):
            left, right = field(node, 'left'), field(node, 'right')
            if len(children(left)) == len(children(right)) == 1:
                return ident(first(left)), self.receiver(first(right))
        return super().binding(node)

    def resolve(self, index, path, module):
        paths = index.groups[index.family[path]]
        matches = {posixpath.dirname(f) for f in paths
                   if module == posixpath.dirname(f) or module.endswith('/' + posixpath.dirname(f))}
        if matches:
            directory = max(matches, key=len)
            return [f for f in paths if posixpath.dirname(f) == directory]
        return ()
