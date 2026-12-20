import posixpath
from plugin_api import Syntax, child, children, field, first, ident, text


class Ecma(Syntax):
    types = ('class_declaration', 'abstract_class_declaration', 'interface_declaration')
    local_scopes = ('arrow_function', 'function_expression', 'function_type', 'constructor_type')
    functions = ('function_declaration', 'generator_function_declaration', 'method_definition',
                 'method_signature', 'abstract_method_signature')
    constructors = {'new_expression': 'constructor'}
    members = {'member_expression': ('object', 'property')}
    variables = {'variable_declarator': ('name', 'type', 'value'), 'required_parameter': ('pattern','type','value'),
                 'optional_parameter': ('pattern','type','value'), 'public_field_definition': ('name','type','value')}
    implicit_self = False

    def is_default(self, node):
        return (node.parent and node.parent.type == 'export_statement'
                and any(c.type == 'default' for c in node.parent.children))

    def function(self, node):
        if node.type == 'variable_declarator' and child(node, 'arrow_function', 'function_expression'):
            return ident(field(node, 'name'))
        return super().function(node)

    def bases(self, node):
        for part in children(child(node, 'class_heritage', 'extends_type_clause')):
            if part.type in ('extends_clause', 'implements_clause'):
                for base in children(part):
                    yield ('implements' if part.type == 'implements_clause' else 'inherits'), ident(base)
            else:
                yield 'inherits', ident(part)

    def imports(self, node):
        if node.type == 'import_statement':
            path = text(field(node, 'source'))[1:-1]
            yield path, '', ''
            for clause in children(child(node, 'import_clause')):
                if clause.type == 'namespace_import':
                    yield path, '', ident(first(clause))
                elif clause.type == 'identifier':
                    yield path, 'default', ident(clause)
                elif clause.type == 'named_imports':
                    for spec in children(clause):
                        name = ident(field(spec, 'name'))
                        yield path, name, ident(field(spec, 'alias')) or name
        elif node.type == 'variable_declarator':
            rhs = field(node, 'value')
            if ident(field(rhs, 'function')) == 'require':
                path = text(child(field(rhs, 'arguments'), 'string'))[1:-1]
                lhs = field(node, 'name')
                if ident(lhs):
                    yield path, '', ident(lhs)
                for pair in children(lhs):
                    yield path, ident(field(pair, 'key') or pair), ident(field(pair, 'value') or pair)

    def resolve(self, index, path, module):
        if not module.startswith('.'):
            return ()
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), module))
        if target in index.groups[index.family[path]]:
            return (target,)
        if target.endswith(('.js', '.mjs', '.cjs')):
            target = posixpath.splitext(target)[0]
        return index.by_stem(path, target, target + '/index')

    def binding(self, node):
        if node.type == 'identifier' and (node.parent.type == 'formal_parameters'
                or (node.parent.type == 'arrow_function' and node == field(node.parent, 'parameter'))):
            return ident(node), '?'
        if node.type == 'assignment_pattern' and node.parent.type == 'formal_parameters':
            return ident(field(node, 'left')), '?'
        if node.type == 'variable_declarator' and ident(field(field(node, 'value'), 'function')) == 'require':
            return None  # handled as a module import
        if node.type == 'assignment_expression':
            return ident(field(node, 'left')), self.receiver(field(node, 'right'))
        return super().binding(node)
