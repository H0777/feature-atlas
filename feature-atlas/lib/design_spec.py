"""Portable, versioned design documents. All input, including recorded approvals, is untrusted."""
import json
import re
import secrets
import unicodedata
from pathlib import PurePosixPath

import bridge
import living_map
from review import digest
from test_evidence import _SOURCE_SUFFIXES

MAX_SPEC = 512 * 1024
DESIGN = ('title', 'goal', 'plan', 'criteria', 'targets', 'relations')
MEMORY = ('background', 'requirements', 'decisions')
FIELDS = (*DESIGN, *MEMORY, 'reviewers')
RELATIONS = {'imports', 'imports_from', 'contains', 'calls', 'inherits', 'implements', 'mixes_in', 'instantiates'}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def exact(row, names):
    need(isinstance(row, dict) and set(row) == set(names), 'missing or unknown design fields')


def plain(value, limit=2000, empty=False):
    need(isinstance(value, str) and len(value) <= limit and (empty or value.strip())
         and all(c == '\n' or not unicodedata.category(c).startswith('C') for c in value),
         'provide bounded plain text without control characters')
    return value


def identifier(value):
    need(isinstance(value, str) and re.fullmatch(living_map.ID, value), 'invalid design identifier')
    return value


def items(values, maximum=64):
    need(isinstance(values, list) and len(values) <= maximum, 'invalid or oversized design list')
    return values


def named(values):
    need(isinstance(values, dict) and len(values) <= 64, 'expected up to 64 keyed entries')
    for key, value in values.items():
        yield identifier(key), value


def references(values, available):
    need(all(identifier(x) in available for x in items(values)) and len(set(values)) == len(values),
         'unknown or repeated reference')


def source(path):
    need(bridge.source_key(path) == path and PurePosixPath(path).suffix.lower() in _SOURCE_SUFFIXES,
         'expected a canonical source path')


def validate_content(content, roles):
    exact(content, FIELDS)
    plain(content['title'], 300)
    plain(content['goal'], 4000, empty=True)
    plain(content['background'], 8000, empty=True)
    for step in items(content['plan']):
        plain(step)
    for _, statement in named(content['requirements']):
        plain(statement)
    for _, decision in named(content['decisions']):
        exact(decision, ('choice', 'reason'))
        plain(decision['choice'])
        plain(decision['reason'])
    for _, target in named(content['targets']):
        need(isinstance(target, dict), 'expected a design target')
        exact(target, ('file', 'label', 'kind', 'line') if 'label' in target else ('file',))
        source(target['file'])
        if 'label' in target:
            need(plain(target['label'], 180).isprintable() and target['kind'] in
                 ('type', 'method', 'callable', 'symbol') and type(target['line']) is int
                 and 1 <= target['line'] <= 10**9, 'invalid exact symbol target')
    for _, edge in named(content['relations']):
        exact(edge, ('source', 'relation', 'target'))
        need(identifier(edge['source']) in content['targets'] and identifier(edge['target']) in content['targets']
             and isinstance(edge['relation'], str) and edge['relation'] in RELATIONS, 'invalid expected relationship')
    for _, rule in named(content['criteria']):
        exact(rule, ('expect', 'requirements', 'targets', 'tests'))
        plain(rule['expect'])
        for key in ('requirements','targets'):
            references(rule[key], content[key])
        seen = set()
        for test in items(rule['tests'], 16):
            exact(test, ('file', 'test'))
            source(test['file'])
            label = plain(test['test'], 160)
            need(label == label.strip() and label.isprintable() and '](' not in label
                 and '![' not in label and not set(label).intersection('<>' + chr(96) + '\\|'),
                 'invalid test name')
            pair = (test['file'], label)
            need(pair not in seen, 'duplicate test reference')
            seen.add(pair)
    references(content['reviewers'], roles)


def lint(content):
    gaps = []
    if not content['goal'].strip():
        gaps.append('missing_goal')
    if not content['criteria']:
        gaps.append('missing_criteria')
    covered = {r for criterion in content['criteria'].values() for r in criterion['requirements']}
    gaps.extend('unmapped_requirement/' + k for k in sorted(content['requirements'].keys() - covered))
    return gaps


def make(project, feature, row, edits, roles, prior=None):
    need(isinstance(edits, dict) and not (edits.keys() - set(FIELDS)), 'invalid design input')
    if prior:
        content = prior['content'] | edits
        need(content != prior['content'], 'revision must change the design or its memory or review policy')
        history = prior['history'] + [digest(prior)]
    else:
        content = dict(title=row.get('title', feature), goal='', background='', requirements={},
                       decisions={}, plan=[], criteria={}, relations={}, targets={},
                       reviewers=['goldfish','intent'])
        if row.get('source'):
            content['targets']['primary'] = {'file':bridge.source_key(row['source'])}
        content.update(edits)
        history = []
    validate_content(content, roles)
    return dict(version=1, project=project, feature=identifier(feature), revision=len(history)+1,
                history=history, nonce=secrets.token_hex(16), content=content, reports={},
                resolutions={}, approval=None)


def validate(doc, project, roles):
    exact(doc, ('version','project','feature','revision','history','nonce','content','reports',
                'resolutions','approval'))
    need(type(doc['version']) is int and doc['version']==1 and identifier(doc['project'])==project,
         'incorrect design version or project')
    identifier(doc['feature'])
    need(type(doc['revision']) is int and doc['revision'] == len(items(doc['history'], 999))+1
         and all(isinstance(x, str) and re.fullmatch('[0-9a-f]{64}', x) for x in doc['history'])
         and isinstance(doc['nonce'], str) and re.fullmatch('[0-9a-f]{32}', doc['nonce']), 'invalid revision metadata')
    validate_content(doc['content'], roles)
    need(isinstance(doc['reports'],dict) and isinstance(doc['resolutions'],dict),
         'invalid review records')
    need(len(json.dumps(doc, ensure_ascii=False).encode()) <= MAX_SPEC, 'design exceeds 512 KiB')
