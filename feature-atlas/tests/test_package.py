"""Package from synthetic Git blobs without writing to a checkout."""
import hashlib
import importlib.util
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/package_release.py'
spec = importlib.util.spec_from_file_location('package_release', SCRIPT)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

LINK = 'feature-atlas/lib/living_map.py'
LAUNCHER = 'feature-atlas/bin/feature-atlas'
HEADER = 'skills/feature-atlas/SKILL.md'
ENGINE = 'feature-atlas/lib/release.py'


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = {
            'LICENSE': b'MIT License\n',
            LAUNCHER: b'#!/bin/sh\nexit 0\n',
            LINK: b'../../scripts/map.py',
            'scripts/map.py': b'pass\n',
            ENGINE: b"VERSION = '1.2.3'\n",
            'feature-atlas/references/usage-ar.md': b'guide\n',
            'skills/feature-atlas/references/usage-ar.md': b'guide\n',
            'skills/feature-atlas/LICENSE': b'MIT License\n',
            HEADER: b'---\nname: feature-atlas\nlicense: MIT\nmetadata:\n  version: "1.2.3"\n---\n',
        }
        self.modes = {LAUNCHER: '100755', LINK: '120000'}
        mock = patch.object(builder, 'git', side_effect=self.git)
        mock.start()
        self.addCleanup(mock.stop)

    def git(self, cmd, *args):
        if cmd == 'rev-parse':
            return b'fixture\n'
        if cmd == 'ls-tree':
            return b''.join(
                f"{self.modes.get(name, '100644')} blob {i}\t{name}\0".encode()
                for i, name in enumerate(self.files))
        if cmd == 'cat-file':
            return list(self.files.values())[int(args[-1])]
        self.fail('unexpected Git command: ' + cmd)

    def test_archives_use_identical_blobs_and_stable_headers(self):
        dirs = [self.root / name for name in ('one', 'two')]
        for folder in dirs:
            builder.package('v1.2.3', folder)
        for archive in dirs[0].iterdir():
            self.assertEqual(archive.read_bytes(), (dirs[1]/archive.name).read_bytes())
        sums = (dirs[0]/'SHA256SUMS').read_text().splitlines()
        self.assertEqual(len(sums), 3)
        for line in sums:
            digest, path = line.split('  ')
            self.assertEqual(hashlib.sha256((dirs[0]/path).read_bytes()).hexdigest(), digest)
        prefix = 'feature-atlas-1.2.3/'
        windows_path = dirs[0]/'feature-atlas-1.2.3-windows.zip'
        with tarfile.open(dirs[0]/'feature-atlas-1.2.3.tar.gz') as unix, zipfile.ZipFile(windows_path) as windows:
            for name, data in self.files.items():
                member = unix.getmember(prefix + name)
                if name == LINK:
                    self.assertTrue(member.issym())
                    self.assertEqual(member.linkname.encode(), data)
                else:
                    self.assertEqual(unix.extractfile(member).read(), data)
                self.assertEqual(windows.read(prefix + name), data)
            self.assertTrue(unix.getmember(prefix + LAUNCHER).mode & 0o111)
        with zipfile.ZipFile(dirs[0]/'feature-atlas-skill-1.2.3.zip') as guide:
            self.assertEqual({n: guide.read(n) for n in guide.namelist()},
                             {k[len('skills/'):]: v for k,v in self.files.items() if k.startswith('skills/')})

    def test_rejects_stale_metadata_and_broken_file_modes(self):
        cases = [
            (self.files, HEADER, b'---\nname: feature-atlas\nlicense: MIT\n---\n  version: "1.2.3"\n'),
            (self.files, ENGINE, b"VERSION = '0.0.0'\n" + self.files[ENGINE]),
            (self.modes, LAUNCHER, '100644'),
            (self.modes, LINK, '100644'),
        ]
        for i, (mapping, key, replacement) in enumerate(cases):
            dest = self.root / str(i)
            with self.subTest(key=key), patch.dict(mapping, {key: replacement}):
                with self.assertRaises(ValueError):
                    builder.package('v1.2.3', dest)
                self.assertFalse(dest.exists())
