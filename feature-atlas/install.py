"""Provision a trusted Feature Atlas checkout on macOS, Linux or Windows x64."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile


PACKAGE = Path(__file__).resolve().parent
SKILL = PACKAGE.parent / 'skills/feature-atlas'
SKILL_FILES = ('SKILL.md', 'LICENSE', 'references/usage-ar.md')
LAUNCHER = PACKAGE / 'bin/feature-atlas'
EXAMPLE = PACKAGE.parent / 'examples/booking'


def verify_lock(lock, pins):
    found = {}
    for row in lock.read_text(encoding='utf-8').splitlines():
        if not row or row.startswith('#'):
            continue
        match = re.fullmatch(r'([a-z0-9-]+)==([0-9.]+) --hash=sha256:[a-f0-9]{64}', row)
        if not match or match[1] in found:
            raise ValueError('Invalid or duplicate entry in ' + lock.name)
        found[match[1]] = match[2]
    if found != pins:
        raise ValueError(lock.name + ' does not match the structural parser versions.')


def existing_venv(prefix):
    if not os.path.lexists(prefix):
        return False
    cfg = prefix / 'pyvenv.cfg'
    if os.name == 'nt':
        import winfs
        with winfs.directory(prefix) as fd:
            if (not winfs.private(fd) or cfg.is_symlink() or not cfg.is_file()
                    or not (prefix/'Scripts/python.exe').is_file()
                    or not (prefix/'worker/python.exe').is_file()):
                raise ValueError('Unrecognized or shared Windows environment')
    elif (prefix.is_symlink() or not prefix.is_dir() or prefix.stat().st_uid != os.getuid()
            or prefix.stat().st_mode & 0o022 or cfg.is_symlink() or not cfg.is_file()
            or cfg.stat().st_uid != os.getuid() or cfg.stat().st_mode & 0o022
            or not (prefix / 'bin/python').is_file() or not os.access(prefix / 'bin/python', os.X_OK)):
        raise ValueError(f'Refusing to replace or run an unrecognized environment at {prefix}.')
    # One matching line is insufficient when a later setting changes isolation.
    settings = []
    for row in cfg.read_text(encoding='utf-8').splitlines():
        key, sep, value = row.partition('=')
        if sep and key.strip().lower() == 'include-system-site-packages':
            settings.append(value.strip().lower())
    if settings != ['false']:
        raise ValueError(f'Refusing to replace or run an unrecognized environment at {prefix}.')
    return True


def preflight(prefix, wheelhouse):
    windows = sys.platform == 'win32'
    if windows:
        sys.path.insert(0, str(PACKAGE / 'lib'))
        import winfs
        with winfs.directory(PACKAGE):
            pass
    if (sys.implementation.name != 'cpython' or not (
            sys.version_info[:2] == (3, 14) or windows and (3, 12, 6) <= sys.version_info < (3, 14))
            or sys.maxsize < 2**32 or sysconfig.get_config_var('Py_GIL_DISABLED')):
        raise ValueError('Use 64-bit CPython 3.14 with GIL and venv (Windows x64 also accepts 3.12.6+ and 3.13).')
    engine = PACKAGE / 'lib/living_map.py'
    script = PACKAGE.parent / 'scripts/map.py'
    if not (script.is_file() and (engine.samefile(script) or
            (windows and not engine.is_symlink() and engine.read_bytes() == b'../../scripts/map.py'))
            and (EXAMPLE / 'src').is_dir() and (PACKAGE.parent / 'LICENSE').is_file()
            and all((SKILL / f).is_file() and not (SKILL / f).is_symlink() for f in SKILL_FILES)
            and (PACKAGE / 'references/usage-ar.md').is_file()
            and LAUNCHER.is_file() and os.access(LAUNCHER, os.X_OK)):
        raise ValueError('Use a complete checkout with symlinks and executable permissions preserved.')
    if wheelhouse is not None and not wheelhouse.is_dir():
        raise ValueError('--wheelhouse must point to a local directory of trusted wheels.')
    reuse = existing_venv(prefix)
    if not reuse and any(importlib.util.find_spec(m) is None for m in ('venv', 'ensurepip')):
        raise ValueError('Install CPython 3.14 with venv and ensurepip support.')
    sys.path.insert(0, str(PACKAGE / 'lib'))
    try:
        import release
        _, checks = release.skill_checks(PACKAGE, SKILL)
        if not all(checks.values()):
            raise ValueError('Skill version, license or reference does not match this engine.')
        import host_runtime
        name = host_runtime.target(sys.platform, platform.machine())
        ok, reason = host_runtime.probe()
        if not ok:
            raise ValueError(reason)
        import graph_backend
        if windows:
            name += '-cp%d%d' % sys.version_info[:2]
        lock = PACKAGE / f'requirements-{name}.lock'
        verify_lock(lock, graph_backend._PINS)
        return lock, reuse
    finally:
        sys.path.pop(0)


def registration(home):
    if home.stat().st_uid != os.getuid() or not home.is_dir():
        raise ValueError('Registration requires a user-owned home directory.')
    skill = home / '.agents/skills/feature-atlas'
    links = {skill / f: SKILL / f for f in SKILL_FILES}
    links[home / '.local/bin/feature-atlas'] = LAUNCHER
    pending = {}
    for dest, source in links.items():
        parent = home
        for part in dest.relative_to(home).parts[:-1]:
            parent = parent / part
            if os.path.lexists(parent) and (parent.is_symlink() or not parent.is_dir()
                    or parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o002):
                raise ValueError(f'Unsafe registration directory at {parent}.')
        if os.path.lexists(dest):
            if not dest.is_symlink() or dest.resolve() != source:
                raise ValueError(f'Refusing to overwrite {dest}.')
        else:
            pending[dest] = source
    if skill.exists() and (skill / 'SKILL.md') in pending and any(skill.iterdir()):
        raise ValueError(f'Refusing to merge into an existing skill at {skill}.')
    return pending


def register(pending):
    created, directories = [], []
    try:
        for dest, source in pending.items():
            missing = []
            parent = dest.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for path in reversed(missing):
                path.mkdir(mode=0o700)
                directories.append(path)
            dest.symlink_to(source)
            created.append(dest)
    except BaseException:
        for dest in reversed(created):
            if dest.is_symlink() and dest.readlink() == pending[dest]:
                dest.unlink()
        for directory in reversed(directories):
            try:
                directory.rmdir()
            except OSError:
                pass  # A concurrent change belongs to the user.
        raise


def provision(prefix, lock, wheelhouse, env):
    subprocess.run([sys.executable, '-IB', '-m', 'venv', prefix], env=env,
                   stdout=sys.stderr, check=True)
    source = (['--no-index', '--find-links', wheelhouse.resolve()] if wheelhouse
              else ['--index-url', 'https://pypi.org/simple'])
    python = prefix / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    subprocess.run([python, '-IB', '-m', 'pip', '--isolated',
                    '--disable-pip-version-check', '--no-cache-dir', '--require-virtualenv',
                    'install', '--no-input', '--no-deps', '--only-binary=:all:', '--require-hashes',
                    *source, '-r', lock], env=env, stdout=sys.stderr, check=True)


    if os.name == 'nt':
        import win_guard
        win_guard.prepare(prefix/'worker', packages=prefix/'Lib/site-packages')


def smoke_test(env):
    def output(*args):
        launcher = ([PACKAGE/'venv/Scripts/python.exe', '-IB', '-X', 'utf8', PACKAGE/'lib/atlas.py']
                    if os.name == 'nt' else [LAUNCHER])
        run = subprocess.run([*launcher, *args], env=env, stdout=subprocess.PIPE, timeout=90)
        if run.returncode:
            raise ValueError(f'{args[0]} failed. {run.stdout.decode(errors="replace")[:1000]}')
        return json.loads(run.stdout)

    if output('doctor').get('ok') is not True:
        raise ValueError('Feature Atlas doctor failed.')
    trace = output('trace', '--root', EXAMPLE, '--feature', 'confirm-booking',
                   '--scope', 'src')['result']
    if trace.get('acceptance_proven') is not False or not any(
            edge['relation'] == 'calls' and edge['source']['label'] == 'confirm_booking()'
            and edge['target']['label'] == 'send_notice()' for edge in trace['code_relations']):
        raise ValueError('The bundled booking example failed its structural trace.')


def install(prefix, lock, wheelhouse, reuse):
    # Keep pip configuration, caches and the example's private graph out of the user's home.
    with tempfile.TemporaryDirectory(prefix='atlas-setup-') as work:
        tmp = str(Path(work).resolve())
        env = {'HOME': tmp, 'TMPDIR': tmp, 'PATH': os.defpath, 'PIP_CONFIG_FILE': os.devnull}
        if os.name == 'nt':
            env.update(SystemRoot=os.environ['SystemRoot'], LOCALAPPDATA=tmp, APPDATA=tmp,
                       TEMP=tmp, TMP=tmp, USERPROFILE=tmp)
        if reuse:
            smoke_test(env)
            return
        prefix.mkdir(mode=0o700)
        created = prefix.lstat()
        try:
            provision(prefix, lock, wheelhouse, env)
            smoke_test(env)
        except BaseException:
            if prefix.exists() and os.path.samestat(created, prefix.lstat()):
                shutil.rmtree(prefix)
            raise


def windows_skill(home, write):
    # Create the instruction package as one directory. No Developer Mode required.
    import winfs
    dest = home/'.agents/skills/feature-atlas'
    try:
        with winfs.directory(dest.parent, create=write):
            if os.path.lexists(dest):
                with winfs.directory(dest):
                    if (any(p.is_symlink() or p.is_junction() for p in dest.rglob('*')) or
                            any((dest/f).read_bytes() != (SKILL/f).read_bytes() for f in SKILL_FILES)):
                        raise ValueError('Refusing to overwrite a different Windows skill registration')
                return
            if write:
                with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                    folder = Path(tmp)/'skill'
                    for name in SKILL_FILES:
                        (folder/name).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(SKILL/name, folder/name)
                    folder.rename(dest)
    except FileNotFoundError:
        if write or os.path.lexists(dest):
            raise


def windows_command(args):
    if args.register:
        raise ValueError('--register is available only when running directly in Linux or macOS.')
    command = [sys.executable, '-IB', PACKAGE / 'windows/atlas_wsl.py']
    if args.distro is not None:
        command.extend(['--distro', args.distro])
    command.append('install')
    if args.check:
        command.append('--check')
    if args.wheelhouse is not None:
        command.extend(['--wheelhouse', args.wheelhouse])
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--check', action='store_true', help='Check prerequisites without installing.')
    parser.add_argument('--register', action='store_true',
                        help='Copy skill files to ~/.agents/skills on Windows. On Unix, link the skill there and CLI in ~/.local/bin.')
    parser.add_argument('--wheelhouse', metavar='DIR',
                        help='Use a local wheel directory with no package index access.')
    parser.add_argument('--distro', metavar='NAME', help='Windows only. Select the WSL 2 distribution.')
    args = parser.parse_args()
    if args.wheelhouse == '' or args.distro == '':
        parser.error('An explicit wheelhouse or distribution must not be empty.')
    prefix = PACKAGE / 'venv'
    try:
        if sys.platform == 'win32' and args.distro:
            return subprocess.run(windows_command(args)).returncode
        if args.distro:
            raise ValueError('--distro is only for the Windows WSL 2 launcher.')
        os.umask(0o077)
        wheelhouse = Path(args.wheelhouse) if args.wheelhouse is not None else None
        lock, reuse = preflight(prefix, wheelhouse)
        home = Path.home().resolve(strict=True) if args.register else None
        if home is not None and os.name != 'nt':
            registration(home)
        elif home is not None:
            windows_skill(home, False)
        if not args.check:
            install(prefix, lock, wheelhouse, reuse)
            if home is not None:
                # Recheck all destinations after the potentially long installation.
                if os.name == 'nt':
                    windows_skill(home, True)
                else:
                    register(registration(home))
    except (ImportError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'feature-atlas setup failed. {exc}\n')
    print(json.dumps({'ok': True, 'check_only': args.check, 'lock': lock.name,
                      'launcher': str(PACKAGE/'run.py' if os.name == 'nt' else LAUNCHER), 'existing_venv': reuse,
                      'registered': args.register and not args.check}))


if __name__ == '__main__':
    sys.exit(main())
