"""Local diagnostic checks. No network requests and no changes to the installation."""
from pathlib import Path
import hashlib
import json
import os
import platform
import re
import sys
import sysconfig

VERSION = '0.10.1'
PACKAGE = Path(__file__).resolve().parents[1]


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def skill_metadata(body):
    """Parse the shipped two-level front matter, never examples in the Markdown body."""
    lines = body.splitlines()
    if not lines or lines[0] != '---':
        return {}
    fields = {}
    section = None
    for line in lines[1:]:
        if line == '---':
            return fields
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        field = re.fullmatch(r'(  )?([\w-]+):[ \t]*(.*)', line)
        if not field:
            return {}
        indent, key, value = field.groups()
        if indent:
            if not section:
                return {}
            key = section + '.' + key
        else:
            section = key if not value else None
        if key in fields:
            return {}
        value = value.strip()
        if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
            value = value[1:-1]
        fields[key] = value
    return {}


def skill_checks(package, skill, *, local=False):
    checks = {}
    try:
        metadata = skill_metadata((skill/'SKILL.md').read_text(encoding='utf-8'))
    except (OSError, UnicodeError):
        metadata = {}
    version = metadata.get('metadata.version')
    checks['skill_matches'] = version == VERSION and metadata.get('name') == 'feature-atlas'
    try:
        license_text = (skill/'LICENSE').read_bytes()
        checks['license'] = (b'MIT License' in license_text and metadata.get('license') == 'MIT'
                             and (local or license_text == (package.parent/'LICENSE').read_bytes()))
    except OSError:
        checks['license'] = False
    try:
        guide = package/('docs/usage-ar.md' if local else 'references/usage-ar.md')
        checks['reference'] = (skill/'references/usage-ar.md').read_bytes() == guide.read_bytes()
    except OSError:
        checks['reference'] = False
    return version, checks


def doctor(package=PACKAGE):
    import graph_backend, analyzers, semantic, coverage_import
    checks = {}
    import host_runtime
    try:
        target = host_runtime.target(sys.platform, platform.machine())
    except ValueError:
        target = None
    checks['platform'] = target is not None
    checks['sandbox'], sandbox_detail = host_runtime.probe()
    checks['interpreter'] = (sys.implementation.name == 'cpython' and sys.maxsize > 2**32
                             and (sys.version_info[:2] == (3, 14) or (os.name == 'nt' and sys.version_info[:2] in ((3,12),(3,13)))) and sys.prefix != sys.base_prefix
                             and not sysconfig.get_config_var('Py_GIL_DISABLED'))
    try:
        graph_backend._verify_runtime()
        checks['parser_versions'] = True
    except RuntimeError:
        checks['parser_versions'] = False
    try:
        import dart_backend
        dart = dart_backend.available()
    except (ImportError, OSError, ValueError, RuntimeError):
        dart = False
    # The repository bundles a skill. A local Hermes installation has a separate
    # canonical directory, also referenced by the Codex skill symlink.
    local = package == Path.home()/'.hermes/local-tools/feature-atlas'
    skill = (Path.home()/'.hermes/skills/software-development/feature-atlas'
             if local else package.parent/'skills/feature-atlas')
    skill_version, metadata_checks = skill_checks(package, skill, local=local)
    checks.update(metadata_checks)
    launcher = package/('run.py' if os.name == 'nt' else 'bin/feature-atlas')
    checks['launcher'] = launcher.is_file() and os.access(launcher, os.X_OK)
    if local:
        for key, link, expected in (('codex', '.agents/skills/feature-atlas', skill),
                                     ('command', '.local/bin/feature-atlas', package/'bin/feature-atlas')):
            try:
                checks[key] = (Path.home()/link).samefile(expected)
            except OSError:
                checks[key] = False
        try:
            manifest = json.loads((package/'receipts/atlas-installed.json').read_text())
            paths = {p.relative_to(package).as_posix(): p for pattern in
                     ('lib/*.py', 'bin/feature-atlas', 'dart/bin/atlas_dart', 'docs/usage-ar.md')
                     for p in package.glob(pattern)}
            paths.update({'skill/SKILL.md':skill/'SKILL.md', 'skill/LICENSE':skill/'LICENSE',
                          'skill/references/usage-ar.md':skill/'references/usage-ar.md'})
            checks['release_files'] = (manifest['version'] == VERSION and
                {k: sha256(p) for k,p in paths.items()}
                == manifest['sha256'])
        except (KeyError, ValueError, OSError, TypeError):
            checks['release_files'] = False
    return {'version':VERSION, 'skill_version':skill_version, 'ok':all(checks.values()),
            'checks':checks, 'failed':[k for k,v in checks.items() if not v],
            'target':target, 'environment':host_runtime.environment(sys.platform, platform.release()),
            'sandbox_detail':sandbox_detail,
            'system':platform.system(), 'machine':platform.machine(), 'python':platform.python_version(),
            'optional':{'audit_modes':['basic','balanced','strict','deep'],'panel_score':2,'guard':1,'source_only':True,'ground':True,'paired_answers':1,'analysis':['structural','semantic','auto'], 'semantic_adapters':sorted(semantic.PROVIDERS),
                        'server_availability_checked':False, 'reports':sorted([*coverage_import.IMPORTERS,'junit']),
                        'interactive_languages':['ar','en']},
            'analyzers':analyzers.catalog(dart, checks['parser_versions']),
            'dart_analyzer_available':bool(dart), 'project_checked':False}
