import posixpath
from plugin_api import Syntax, children, field, ident, typename


class Adapter(Syntax):
    types = ('struct_item', 'enum_item', 'trait_item', 'union_item')
    functions = ('function_item', 'function_signature_item')
    constructors = {'struct_expression': 'name'}
    members = {'field_expression': ('value', 'field'), 'scoped_identifier': ('path', 'name')}
    variables = {'parameter': ('pattern', 'type', 'value'), 'let_declaration': ('pattern', 'type', 'value')}
    implicit_self = False

    def imports(self, node):
        if node.type != 'use_declaration':
            return
        pending = [('', field(node, 'argument'))]
        while pending:
            prefix, item = pending.pop()
            if not item:
                continue
            path = prefix + ident(field(item, 'path') if item.type in ('use_as_clause', 'scoped_use_list') else item)
            if item.type == 'scoped_use_list':
                pending.extend((path + '.', c) for c in children(field(item, 'list')))
            else:
                module, _, name = path.rpartition('.')
                yield module, name, ident(field(item, 'alias')) or name

    def owner(self, node):
        return typename(field(node, 'type')) if node.type == 'impl_item' else ''

    def bases(self, node):
        if node.type == 'impl_item':
            yield 'implements', typename(field(node, 'trait'))

    def resolve(self, index, path, module):
        parts = module.split('.')
        directory = posixpath.dirname(path)
        if parts[0] == 'crate':
            parts.pop(0)
            directory = path.split('src/')[0] + 'src' if 'src/' in path else ''
        elif parts[0] in ('self', 'super'):
            parts.pop(0)
        target = posixpath.join(directory, *parts)
        return index.by_stem(path, target, target + '/mod')
