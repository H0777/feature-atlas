"""Local diagnostic checks. No network requests and no changes to the installation."""
from pathlib import Path
import hashlib
import json
import platform
import re
import sys
import sysconfig

VERSION = '0.5.0'
PACKAGE = Path(__file__).resolve().parents[1]


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def doctor(package=PACKAGE):
    import graph_backend, analyzers
    checks = {}
    import host_runtime
    try:
        target = host_runtime.target(sys.platform, platform.machine())
    except ValueError:
        target = None
    checks['platform'] = target is not None
    checks['sandbox'], sandbox_detail = host_runtime.probe()
    checks['interpreter'] = (sys.implementation.name == 'cpython' and sys.maxsize > 2**32
                             and sys.version_info[:2] == (3, 14) and sys.prefix != sys.base_prefix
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
    try:
        body = (skill/'SKILL.md').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        body = ''
    version = re.search(r'''(?m)^\s*version:\s*["']?([0-9]+\.[0-9]+\.[0-9]+)''', body.split('\n---', 1)[0])
    skill_version = version[1] if version else None
    checks['skill_matches'] = skill_version == VERSION and '\nname: feature-atlas\n' in body
    try:
        license_text = (skill/'LICENSE').read_bytes()
        checks['license'] = (b'MIT License' in license_text and '\nlicense: MIT\n' in body
                             and (local or license_text == (package.parent/'LICENSE').read_bytes()))
    except OSError:
        checks['license'] = False
    try:
        guide = package/('docs/usage-ar.md' if local else 'references/usage-ar.md')
        checks['reference'] = (skill/'references/usage-ar.md').read_bytes() == guide.read_bytes()
    except OSError:
        checks['reference'] = False
    checks['launcher'] = (package/'bin/feature-atlas').is_file()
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
            'analyzers':analyzers.catalog(dart, checks['parser_versions']),
            'dart_analyzer_available':bool(dart), 'project_checked':False}
