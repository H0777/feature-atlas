"""Build release archives from HEAD, excluding all untracked or local files."""
import ast
import gzip
import hashlib
from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'feature-atlas/lib'))
try:
    from release import skill_metadata
finally:
    sys.path.pop(0)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def make_tar(path, prefix, files, modes):
    # Git archive applies machine-local line-ending settings and export attributes.
    # Use the validated blobs from the ZIP build, preserving the map link and modes.
    with path.open('xb') as output, gzip.GzipFile(
            filename='', mode='wb', compresslevel=9, fileobj=output, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w', format=tarfile.PAX_FORMAT) as archive:
            for name in sorted(files):
                item = tarfile.TarInfo(prefix + '/' + name)
                if modes[name] == '120000':
                    item.type = tarfile.SYMTYPE
                    item.linkname = files[name].decode('utf-8')
                    item.mode = 0o777
                    archive.addfile(item)
                else:
                    item.mode = 0o755 if modes[name] == '100755' else 0o644
                    item.size = len(files[name])
                    archive.addfile(item, BytesIO(files[name]))


def package(tag, dest):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise ValueError('Expected a version tag such as v0.3.2')
    version = tag[1:]
    commit = git('rev-parse', 'HEAD').decode().strip()
    files, modes = {}, {}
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
        modes[path] = mode
    if (modes.get('feature-atlas/bin/feature-atlas') != '100755'
            or modes.get('feature-atlas/lib/living_map.py') != '120000'
            or 'scripts/map.py' not in files):
        raise ValueError('Missing executable launcher or map link and target')
    skill = 'skills/feature-atlas/'
    paths = {p[len(skill):] for p in files if p.startswith(skill)}
    if paths != {'SKILL.md', 'references/usage-ar.md', 'LICENSE'}:
        raise ValueError('Unexpected skill contents')
    metadata = skill_metadata(files[skill+'SKILL.md'].decode('utf-8'))
    engine = ast.parse(files['feature-atlas/lib/release.py'])
    versions = [ast.literal_eval(row.value) for row in engine.body
                if isinstance(row, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'VERSION'
                                                       for t in row.targets)]
    if (metadata.get('metadata.version') != version or metadata.get('name') != 'feature-atlas'
            or metadata.get('license') != 'MIT' or versions != [version]
            or b'MIT License' not in files['LICENSE']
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
                archive.writestr(item, contents[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

    dest.mkdir(parents=True, exist_ok=False)
    name = 'feature-atlas-' + version
    unix = dest / (name + '.tar.gz')
    windows = dest / (name + '-windows.zip')
    instructions = dest / ('feature-atlas-skill-' + version + '.zip')
    make_tar(unix, name, files, modes)
    make_zip(windows, name, files)
    make_zip(instructions, 'feature-atlas', {p: files[skill+p] for p in paths})
    (dest / 'SHA256SUMS').write_bytes(''.join(
        hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.name + '\n'
        for p in (unix, windows, instructions)).encode())


if __name__ == '__main__':
    package(sys.argv[1], Path(sys.argv[2]))
