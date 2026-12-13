"""Build release archives from HEAD, excluding all untracked or local files."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import zipfile


def git(*args):
    return subprocess.check_output(['git', *args], cwd=Path(__file__).resolve().parents[1])


def package(tag, dest):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise ValueError('Expected a version tag such as v0.3.2')
    version = tag[1:]
    commit = git('rev-parse', 'HEAD').decode().strip()
    files = {}
    for entry in git('ls-tree', '-rz', commit).split(b'\0'):
        if not entry:
            continue
        metadata, name = entry.split(b'\t', 1)
        mode, kind, oid = metadata.decode().split()
        if kind != 'blob' or mode not in ('100644', '100755', '120000'):
            raise ValueError('Unexpected tree entry')
        path = name.decode('utf-8')
        data = git('cat-file', 'blob', oid)
        if mode == '120000' and (path, data) != ('feature-atlas/lib/living_map.py', b'../../scripts/map.py'):
            raise ValueError('Unexpected link in archive')
        files[path] = data
    skill = 'skills/feature-atlas/'
    paths = {p[len(skill):] for p in files if p.startswith(skill)}
    if paths != {'SKILL.md', 'references/usage-ar.md', 'LICENSE'}:
        raise ValueError('Unexpected skill contents')
    if (f'  version: "{version}"\n'.encode() not in files[skill+'SKILL.md']
            or f"VERSION = '{version}'\n".encode() not in files['feature-atlas/lib/release.py']
            or files[skill+'LICENSE'] != files['LICENSE']
            or files[skill+'references/usage-ar.md'] != files['feature-atlas/references/usage-ar.md']):
        raise ValueError('Tag, license, guide or engine mismatch')

    def make_zip(path, prefix, contents):
        with zipfile.ZipFile(path, 'x') as archive:
            for name in sorted(contents):
                # A Windows archive carries the map link as a plain text target.
                item = zipfile.ZipInfo(prefix + '/' + name)
                item.create_system = 0
                item.external_attr = 0x20
                archive.writestr(item, contents[name], compress_type=zipfile.ZIP_DEFLATED)

    dest.mkdir(parents=True, exist_ok=False)
    name = 'feature-atlas-' + version
    unix = dest / (name + '.tar.gz')
    windows = dest / (name + '-windows.zip')
    instructions = dest / ('feature-atlas-skill-' + version + '.zip')
    unix.write_bytes(git('archive', '--format=tar.gz', '--prefix=' + name + '/', commit))
    make_zip(windows, name, files)
    make_zip(instructions, 'feature-atlas', {p: files[skill+p] for p in paths})
    (dest / 'SHA256SUMS').write_bytes(''.join(
        hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
        for p in (unix, windows, instructions)).encode())


if __name__ == '__main__':
    package(sys.argv[1], Path(sys.argv[2]))
