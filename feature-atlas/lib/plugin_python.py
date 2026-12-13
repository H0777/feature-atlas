import posixpath
from plugin_api import Syntax, children, field, first, ident, text, typename


class Adapter(Syntax):
    types = ('class_definition',)
    functions = ('function_definition',)
    calls = ('call',)
    members = {'attribute': ('object', 'attribute')}
    variables = {'assignment': ('left', 'type', 'right'), 'typed_default_parameter': ('name', 'type', 'value')}
    implicit_self = False

    def bases(self, node):
        for base in children(field(node, 'superclasses')):
            yield 'inherits', ident(base)

    def binding(self, node):
        if node.type == 'typed_parameter':
            return ident(first(node)), typename(field(node, 'type')) or '?'
        return super().binding(node)

    def imports(self, node):
        if node.type in ('import_from_statement', 'import_statement'):
            module = text(field(node, 'module_name'))
            for item in node.children_by_field_name('name'):
                name = ident(field(item, 'name') or item)
                alias = ident(field(item, 'alias')) or name
                yield (module, name, alias) if module else (name, '', alias)

    def resolve(self, index, path, module):
        depth = len(module) - len(module.lstrip('.'))
        target = module.lstrip('.').replace('.', '/')
        if depth:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), '../' * (depth-1), target))
            return index.by_stem(path, target, target + '/__init__')
        return index.by_stem(path, target, target + '/__init__', 'src/' + target, 'src/' + target + '/__init__')
