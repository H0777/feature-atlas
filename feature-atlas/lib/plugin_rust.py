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
        # A file ui.rs owns the same logical directory as ui/mod.rs.
        # Keep super inside its selected crate, including nested workspaces.
        prefix = path.split('/')[:-1]
        while prefix and prefix[-1] != 'src':
            prefix.pop()
        root = '/'.join(prefix)
        if parts[0] == 'crate':
            parts.pop(0)
            directory = root
        elif parts[0] in ('self', 'super'):
            if posixpath.basename(path) not in ('main.rs', 'lib.rs', 'mod.rs'):
                directory = posixpath.splitext(path)[0]
            if parts[0] == 'self':
                parts.pop(0)
            while parts and parts[0] == 'super':
                if directory == root:
                    return ()
                directory = posixpath.dirname(directory)
                parts.pop(0)
        if not parts and directory == root:
            return index.by_stem(path, posixpath.join(root, 'lib'), posixpath.join(root, 'main'))
        target = posixpath.join(directory, *parts)
        return index.by_stem(path, target, target + '/mod')
