"""Host selection and local confinement checks shared by setup and doctor."""
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile


def target(system, machine):
    if system == 'win32' and machine.lower() in ('amd64', 'x86_64'):
        return 'windows-x86_64'
    if system not in ('linux', 'darwin'):
        raise ValueError('Use native Windows x64, Linux, macOS or WSL 2.')
    arch = {'x86_64': 'x86_64', 'amd64': 'x86_64',
            'arm64': 'arm64', 'aarch64': 'arm64'}.get(machine.lower())
    if not arch:
        raise ValueError('Requires a 64-bit x86_64 or arm64 interpreter.')
    return ('macos' if system == 'darwin' else 'linux') + '-' + arch


def environment(system, kernel):
    if system == 'linux' and 'microsoft' in kernel.lower():
        return 'wsl2' if 'wsl2' in kernel.lower() else 'wsl'
    return {'win32': 'windows', 'linux': 'linux', 'darwin': 'macos'}.get(system, 'unsupported')


def _mac_worker():
    # Apply an irreversible profile in a short-lived interpreter, never in doctor.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from graph_backend import _confine
    base = Path.cwd()
    src, work = base / 'source', base / 'tmp'
    src.mkdir()
    work.mkdir()
    (src / 'sample').write_bytes(b'ok')
    (base / 'outside').write_bytes(b'secret')
    _confine(work, src)
    (work / 'result').write_bytes((src / 'sample').read_bytes())
    for operation in ((base / 'outside').read_bytes, (src / 'forbidden').touch):
        try:
            operation()
        except PermissionError:
            continue
        raise RuntimeError('macOS sandbox test failed')


def probe():
    try:
        target(sys.platform, platform.machine())
        if sys.platform == 'win32':
            import win_guard
            return win_guard.probe()
        if sys.platform == 'linux':
            libc = os.confstr('CS_GNU_LIBC_VERSION') or ''
            version = re.fullmatch(r'glibc (\d+)\.(\d+)', libc)
            if not version or tuple(map(int, version.groups())) < (2, 17):
                return False, 'Linux requires glibc 2.17 or newer for the locked wheels.'
            import linux_guard
            return linux_guard.probe()
        with tempfile.TemporaryDirectory(prefix='atlas-mac-') as tmp:
            result = subprocess.run(
                [sys.executable, '-IBS', str(Path(__file__).resolve()), '--mac-probe'],
                cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=10, umask=0o077,
                env={'HOME': tmp, 'TMPDIR': tmp, 'PATH': ''})
        if result.returncode:
            return False, 'macOS sandbox unavailable or failed its file access checks.'
        return True, 'macOS sandbox active in the probe worker'
    except (AttributeError, ImportError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        return False, 'Sandbox check failed: ' + str(exc)


if __name__ == '__main__' and sys.argv[1:] == ['--mac-probe'] and sys.platform == 'darwin':
    _mac_worker()
