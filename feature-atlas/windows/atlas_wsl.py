"""Windows host for the optional Feature Atlas WSL 2 installation (Python 3.9+)."""
import argparse
import base64
import json
import ntpath
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


HERE = Path(__file__).resolve().parent
LINK = 'feature-atlas/lib/living_map.py'
TARGET = '../../scripts/map.py'
# Only include runtime sources, docs and verification fixtures. Never send a venv,
# working project, .git, local Dart executable, cache or build directory.
SKILL_FILES = ('skills/feature-atlas/SKILL.md', 'skills/feature-atlas/LICENSE',
               'skills/feature-atlas/references/usage-ar.md')
SOURCES = (
    'LICENSE', *SKILL_FILES,
    'scripts/map.py', 'scripts/test_map.py', 'feature-atlas/install.py',
    'feature-atlas/README.md', 'feature-atlas/bin/feature-atlas',
    'feature-atlas/requirements-linux-*.lock', 'feature-atlas/requirements-macos-*.lock',
    'feature-atlas/lib/*.py', 'feature-atlas/run.py',
    'feature-atlas/references/*.md', 'feature-atlas/ci/*.yml',
    'feature-atlas/dart/pubspec.yaml', 'feature-atlas/dart/pubspec.lock', 'feature-atlas/dart/build.py',
    'feature-atlas/dart/bin/worker.dart', 'feature-atlas/dart/README.md',
    # A trial run can leave private drafts and imported reports next to the demo.
    'examples/booking/FEATURES.md', 'examples/booking/README.md', 'examples/booking/feature-atlas.json',
    'examples/booking/feature-atlas-symbols.json', 'examples/booking/feature-atlas-targets.json',
    'examples/booking/design-input.json', 'examples/booking/src/booking.py', 'examples/booking/src/notices.py',
)


def bundle(repo):
    files = {}
    for pattern in SOURCES:
        folder, _, name = pattern.rpartition('/')
        parent = repo
        for part in Path(folder).parts:
            parent /= part
            if parent.exists():
                info = parent.lstat()
                if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
                    raise ValueError('Unexpected source directory link: ' + folder)
        for path in sorted(parent.glob(name)):
            key = path.relative_to(repo).as_posix()
            if key == LINK and path.is_symlink():
                if os.readlink(path).replace('\\', '/') != TARGET:
                    raise ValueError('Unexpected map engine link')
                files[key] = TARGET
                continue
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
                raise ValueError('Unexpected source link: ' + key)
            files[key] = path.read_text(encoding='utf-8')
    for required in ('LICENSE', *SKILL_FILES, 'scripts/map.py', LINK, 'feature-atlas/install.py',
                     'feature-atlas/bin/feature-atlas', 'feature-atlas/lib/atlas.py'):
        if required not in files:
            raise ValueError('Incomplete trusted source checkout, missing ' + required)
    return json.dumps(files, ensure_ascii=False).encode('utf-8')


def distribution(raw, requested):
    # wsl.exe's redirected management output is usually UTF-16LE, sometimes UTF-8.
    data = raw.decode('utf-16-le' if b'\0' in raw else 'utf-8-sig').lstrip('\ufeff')
    for row in data.splitlines():
        match = re.fullmatch(r'\s*(\*?)\s*([\w.-]+)\s+.+?\s+([12])\s*', row)
        if match:
            star, name, version = match.groups()
            if (requested is None and star) or (requested is not None and requested.casefold() == name.casefold()):
                if version != '2':
                    raise ValueError('Select a WSL 2 distribution, not WSL 1')
                return name
    raise ValueError('Cannot select a distribution. Check wsl.exe --list --verbose and use --distro NAME')


def host_root(path, distro):
    if not path or any(ord(c) < 32 for c in path):
        raise ValueError('Invalid project root')
    # Reject ambiguous per-drive current directories and keep parent traversal
    # visible to the same policy as Linux roots before abspath collapses it.
    if re.match(r'^[A-Za-z]:(?![\\/])', path) or '..' in path.replace('\\', '/').split('/'):
        raise ValueError('Use a specific path without drive-relative or parent traversal components')
    if path.startswith('/') and not path.startswith('//'):
        return path
    path = ntpath.abspath(path)
    if path.startswith('\\\\'):
        parts = path[2:].replace('\\', '/').split('/')
        if (len(parts) < 3 or parts[0].lower() not in ('wsl$', 'wsl.localhost')
                or parts[1].casefold() != distro.casefold()):
            raise ValueError('Use a local drive or a WSL share in the selected distribution')
        return '/' + '/'.join(parts[2:])
    if not re.match(r'^[A-Za-z]:\\', path):
        raise ValueError('Expected a local drive or Linux project path')
    return path


def call(args):
    if not args or args[0] in ('-h', '--help'):
        print('py -3 -IB atlas_wsl.py [--distro NAME] install [--check] [--wheelhouse DIR]\n'
              'py -3 -IB atlas_wsl.py [--distro NAME] COMMAND [ATLAS OPTIONS]')
        return 0
    name = None
    if args[0] == '--distro':
        if len(args) < 3:
            raise ValueError('Expected --distro NAME COMMAND')
        name, args = args[1], args[2:]
    if os.name != 'nt':
        raise ValueError('Run this launcher with Windows Python. In Linux use bin/feature-atlas')
    system = 'Sysnative' if os.environ.get('PROCESSOR_ARCHITEW6432') else 'System32'
    wsl = str(Path(os.environ['SystemRoot']) / system / 'wsl.exe')
    result = subprocess.run([wsl, '--list', '--verbose'], stdout=subprocess.PIPE, check=True)
    distro = distribution(result.stdout, name)
    return dispatch(wsl, distro, args)


def dispatch(wsl, distro, args):
    install = args[0] == 'install'
    args = list(args)
    if install:
        parser = argparse.ArgumentParser(prog='atlas_wsl.py install', allow_abbrev=False)
        parser.add_argument('--check', action='store_true')
        parser.add_argument('--wheelhouse')
        parser.parse_args(args[1:])
    for i, item in enumerate(args):
        key, equals, value = item.partition('=')
        if key in (('--wheelhouse',) if install else ('--root',)):
            if equals:
                args[i] = key + '=' + host_root(value, distro)
            elif i + 1 < len(args) and not args[i + 1].startswith('-'):
                args[i + 1] = host_root(args[i + 1], distro)
    # Encode argv separately. No user-controlled text is parsed as shell or Python.
    payload = base64.b64encode(json.dumps(args).encode()).decode('ascii')
    program = (HERE / 'wsl_guest.py').read_text(encoding='utf-8')
    command = [wsl, '--distribution', distro, '--cd', '/', '--exec',
               '/usr/bin/python3', '-IB', '-c', program, payload]
    # In normal use inherit the three stdio streams unchanged (including apply JSON).
    return subprocess.run(command, input=bundle(HERE.parents[1]) if install else None).returncode


if __name__ == '__main__':
    try:
        sys.exit(call(sys.argv[1:]))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit('Feature Atlas WSL: ' + str(exc))
