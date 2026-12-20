"""Common entry point for trusted releases. Requires Python 3.9+ on the host."""
import os
from pathlib import Path
import subprocess
import sys

PACKAGE = Path(__file__).resolve().parent


def command(args, system):
    python = [sys.executable, '-IB']
    if system == 'win32' and args[:1] != ['--distro']:
        if args[:1] == ['install']:
            return python + ['-X', 'utf8', str(PACKAGE / 'install.py'), *args[1:]]
        exe = PACKAGE / 'venv/Scripts/python.exe'
        if not exe.is_file():
            raise ValueError('Install first with py -3 -IB feature-atlas/run.py install')
        return [str(exe), '-IB', '-X', 'utf8', str(PACKAGE / 'lib/atlas.py'), *args]
    if system == 'win32':
        return python + [str(PACKAGE / 'windows/atlas_wsl.py'), *args]
    if system not in ('darwin', 'linux'):
        raise ValueError('Supported hosts are macOS, glibc Linux and Windows x64.')
    if args[:1] == ['--distro']:
        raise ValueError('--distro selects a WSL 2 distribution on Windows only.')
    if args[:1] == ['install']:
        return python + [str(PACKAGE / 'install.py'), *args[1:]]
    if not (PACKAGE / 'venv/bin/python').is_file():
        raise ValueError('Install first with python3.14 -IB feature-atlas/run.py install')
    return [str(PACKAGE / 'bin/feature-atlas'), *args]


def main(args):
    if not args or args[0] in ('-h', '--help'):
        print('run.py [--distro NAME] install [--check] [--wheelhouse DIR] [--register]\n'
              'run.py [--distro NAME] doctor\n'
              'run.py [--distro NAME] COMMAND --root PROJECT [ATLAS OPTIONS]\n'
              'Windows runs natively by default. Use --distro NAME only for WSL 2.')
        return 0
    cmd = command(args, sys.platform)
    if os.name == 'nt':
        return subprocess.run(cmd).returncode
    os.execv(cmd[0], cmd)


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        sys.exit('Feature Atlas: ' + str(exc))
