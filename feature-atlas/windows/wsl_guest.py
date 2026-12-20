# WSL 2 guest bootstrap. Sent by atlas_wsl.py over wsl.exe --exec.
import base64
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


LAUNCHER = 'feature-atlas/bin/feature-atlas'
RELATIVE = {'--map', '--scope', '--file', '--bindings', '--baseline', '--test-results',
            '--input', '--spec', '--memory', '--coverage', '--truth', '--claims', '--answers', '--previous'}


def translate(args):
    args = list(args)
    for i, item in enumerate(args):
        key, eq, _ = item.partition('=')
        if key not in RELATIVE and key not in ('--root', '--wheelhouse'):
            continue
        j = i if eq else i + 1
        if j == len(args) or (not eq and args[j].startswith('-')):
            continue
        val = args[j].partition('=')[2] if eq else args[j]
        if key in RELATIVE:
            val = val.replace('\\', '/')
        elif re.match(r'^[A-Za-z]:\\', val):
            if key == '--root' and len(val) == 3:
                raise ValueError('Choose a specific project directory, not the drive root')
            val = subprocess.check_output(['/usr/bin/wslpath', '-u', val]).decode().rstrip('\n')
            if not val.startswith('/'):
                raise ValueError('Could not translate Windows drive path')
        args[j] = key + '=' + val if eq else val
    return args


def private_dir(installing):
    import pwd
    uid = os.geteuid()
    home = Path(pwd.getpwuid(uid).pw_dir)
    base = home / '.feature-atlas-wsl'
    if not uid or not home.is_absolute() or home.resolve() != home or home.stat().st_uid != uid:
        raise ValueError('Use a regular WSL user with a physical Linux home')
    for folder in (home, base, home / '.cache', home / '.cache/feature-atlas', home / '.cache/feature-atlas/v1'):
        if not os.path.lexists(folder):
            continue
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or (folder == base and (info.st_uid != uid or info.st_mode & 0o077)):
            raise ValueError('Expected a private Linux directory: ' + str(folder))
        fs = subprocess.check_output(['/usr/bin/stat', '-f', '-c', '%T', str(folder)]).strip()
        if fs not in (b'ext2/ext3', b'btrfs', b'xfs'):
            raise ValueError('Installation requires a native Linux filesystem in the WSL home')
    if installing:
        base.mkdir(mode=0o700, exist_ok=True)
    os.environ.update(HOME=str(home), XDG_CACHE_HOME=str(base / 'cache'),
                      TMPDIR=str(base), PATH='/usr/local/bin:/usr/bin:/bin')
    return base


def unpack(dest, files):
    for name, content in files.items():
        parts = name.split('/')
        if name != 'LICENSE' and parts[0] not in ('feature-atlas', 'scripts', 'examples', 'skills'):
            raise ValueError('Invalid release path')
        if any(
                p in ('', '.', '..') or '\\' in p for p in parts):
            raise ValueError('Invalid release path')
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # A Windows Git checkout can represent the symlink as plain text.
        if name == 'feature-atlas/lib/living_map.py' and content.strip() == '../../scripts/map.py':
            path.symlink_to('../../scripts/map.py')
        else:
            with path.open('x', encoding='utf-8') as handle:
                handle.write(content)
    (dest / LAUNCHER).chmod(0o700)


def install(base, files, options):
    python = shutil.which('python3.14')
    if not python:
        raise ValueError('Install Python 3.14 with venv in /usr/bin or /usr/local/bin in WSL')
    if '--check' in options:
        with tempfile.TemporaryDirectory(prefix='.atlas-check-', dir=base.parent) as temp:
            unpack(Path(temp), files)
            subprocess.run([python, '-IB', str(Path(temp) / 'feature-atlas/install.py'), *options],
                           cwd=temp, check=True)
        return
    release = Path(tempfile.mkdtemp(prefix='release-', dir=base))
    link = base / ('new-' + release.name)
    current = base / 'current'
    try:
        unpack(release, files)
        subprocess.run([python, '-IB', str(release / 'feature-atlas/install.py'), *options],
                       cwd=release, check=True)
        # install.py verifies doctor and the synthetic booking trace before returning.
        if current.exists() and not current.is_symlink():
            raise ValueError('Unexpected existing current installation')
        link.symlink_to(release.name)
        link.replace(current)
    except BaseException:
        link.unlink(missing_ok=True)
        shutil.rmtree(release)
        raise


def main():
    os.umask(0o077)
    args = translate(json.loads(base64.b64decode(sys.argv[1])))
    base = private_dir(args[0] == 'install' and '--check' not in args)
    if args[0] == 'install':
        install(base, json.load(sys.stdin.buffer), args[1:])
        return
    current = base / 'current'
    launcher = current / LAUNCHER
    if (not current.is_symlink() or not re.fullmatch(r'release-[a-z0-9_]+', os.readlink(current))
            or current.resolve().parent != base or not launcher.is_file()):
        raise ValueError('Run atlas_wsl.py install in this distribution first')
    os.execv(str(launcher), [str(launcher), *args])


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit('Feature Atlas WSL: ' + str(exc))
