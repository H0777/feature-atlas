"""Synthetic tests. These do not launch wsl.exe or provision a distribution."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import atlas_wsl as host
import wsl_guest as guest


class WslTests(unittest.TestCase):
    def test_guard_paths(self):
        self.assertEqual(guest.translate(["--claims", r"docs\facts.json", r"--answers=eval\ab.json"]),
                         ["--claims", "docs/facts.json", "--answers=eval/ab.json"])
        self.assertEqual(guest.translate(["--claims", "-"]), ["--claims", "-"])

    def test_distribution(self):
        rows = '  NAME          STATE           VERSION\r\n* Ubuntu-24.04  يعمل            2\r\n  Debian        Stopped         1\r\n'
        for encoding in ('utf-16-le', 'utf-8'):
            data = rows.encode(encoding)
            self.assertEqual(host.distribution(data, None), 'Ubuntu-24.04')
            self.assertEqual(host.distribution(data, 'ubuntu-24.04'), 'Ubuntu-24.04')
            with self.assertRaisesRegex(ValueError, 'WSL 1'):
                host.distribution(data, 'Debian')
            with self.assertRaisesRegex(ValueError, 'Cannot select'):
                host.distribution(data, 'Other')

    def test_roots(self):
        for path in ('/home/me/demo', r'\\wsl$\Ubuntu\home\me\demo',
                     r'\\wsl.localhost\ubuntu\home\me\demo'):
            self.assertEqual(host.host_root(path, 'Ubuntu'), '/home/me/demo')
        for path in (r'\\wsl$\Debian\home\me', r'\\host\share\project', '',
                     r'C:project', r'C:\work\..\other', r'\\?\C:\example', '/home/me/../other'):
            with self.assertRaises(ValueError):
                host.host_root(path, 'Ubuntu')

    def test_design_paths_and_stdin_are_forwarded(self):
        args = ['design', 'context', '--spec', r'docs\published.json',
                r'--memory=docs\one.json', '--memory', r'docs\اثنان.json']
        self.assertEqual(guest.translate(args), [
            'design', 'context', '--spec', 'docs/published.json',
            '--memory=docs/one.json', '--memory', 'docs/اثنان.json'])
        self.assertEqual(guest.translate(['--input', r'inputs\spec.json', '--input=-']),
                         ['--input', 'inputs/spec.json', '--input=-'])
        # Preserve traversal for rejection by the shared sidecar validator. No
        # path conversion is allowed for session identifiers or --save names.
        args = [r'--spec=..\draft.json', '--session', r'host\session', '--save', r'dir\draft.atlas.json']
        self.assertEqual(guest.translate(args), ['--spec=../draft.json', *args[1:]])

    def test_abbreviated_install_options_never_trigger_install(self):
        with patch.object(subprocess, 'run') as run, patch('sys.stderr', new=io.StringIO()):
            for flag in ('--ch', '--wheel=foo', '--register'):
                with self.assertRaises(SystemExit) as raised:
                    host.dispatch('wsl.exe', 'Ubuntu', ['install', flag])
                self.assertEqual(raised.exception.code, 2)
            run.assert_not_called()

    def test_no_shell_and_inherited_stdio(self):
        query = 'a "quoted" & $HOME %TEMP% | arbitrary; $()'
        args = ['search', '--root=C:/My Projects/مجلد', '--scope', r'src\app',
                r'--scope=lib\x', '--query', query]
        with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 6)) as run:
            self.assertEqual(host.dispatch('wsl.exe', 'Ubuntu', args), 6)
            command, = run.call_args.args
            self.assertEqual(run.call_args.kwargs, {'input': None})
            self.assertIn('--exec', command)
            self.assertNotIn(query, ' '.join(command))
            encoded = json.loads(base64.b64decode(command[-1]))
        with patch.object(subprocess, 'check_output', return_value='/mnt/c/My Projects/مجلد\n'.encode()) as invoke:
            self.assertEqual(guest.translate(encoded), ['search', '--root=/mnt/c/My Projects/مجلد',
                              '--scope', 'src/app', '--scope=lib/x', '--query', query])
            invoke.assert_called_once_with(['/usr/bin/wslpath', '-u', r'C:\My Projects\مجلد'])

    def test_windows_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / 'source'
            for path in (guest.LAUNCHER, 'LICENSE', *host.SKILL_FILES,
                         'feature-atlas/install.py', 'scripts/map.py',
                         'feature-atlas/lib/atlas.py', 'feature-atlas/venv/secrets.py',
                         'feature-atlas/dart/bin/atlas_dart', '.env', host.LINK,
                         'examples/booking/draft.atlas.json', 'examples/booking/private-notes.md',
                         'examples/booking/src/unrelated.py', 'feature-atlas/dart/pubspec.backup'):
                file = repo / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(host.TARGET.encode() if path == host.LINK else b'# text\r\n')
            payload = json.loads(host.bundle(repo))
            self.assertEqual(len(payload), 9)
            self.assertEqual(payload['LICENSE'], payload['skills/feature-atlas/LICENSE'])
            self.assertEqual(payload[guest.LAUNCHER], '# text\n')
            if os.name != 'nt':
                stage = Path(temp) / 'stage'
                guest.unpack(stage, payload)
                self.assertTrue((stage / host.LINK).samefile(stage / 'scripts/map.py'))
                self.assertTrue(os.access(stage / guest.LAUNCHER, os.X_OK))
                (repo / host.LINK).unlink()
                (repo / host.LINK).symlink_to(host.TARGET)
                self.assertEqual(json.loads(host.bundle(repo)), payload)
                (repo / 'feature-atlas/lib/extra.py').symlink_to(host.TARGET)
                with self.assertRaisesRegex(ValueError, 'source link'):
                    host.bundle(repo)

    def test_prevent_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'Invalid release path'):
                guest.unpack(Path(temp), {'scripts/../../untrusted': 'bad'})
            with self.assertRaisesRegex(ValueError, 'Invalid release path'):
                guest.unpack(Path(temp), {'skills/../../untrusted': 'bad'})
            with self.assertRaisesRegex(ValueError, 'Invalid release path'):
                guest.unpack(Path(temp), {'LICENSE/extra': 'bad'})

    def test_install_bundle_and_wheelhouse(self):
        with patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            host.dispatch('wsl.exe', 'Ubuntu', ['install', '--check', '--wheelhouse', r'C:\My Wheels'])
        command, = run.call_args.args
        self.assertEqual(json.loads(base64.b64decode(command[-1])),
                         ['install', '--check', '--wheelhouse', r'C:\My Wheels'])
        files = json.loads(run.call_args.kwargs['input'])
        for key in ('LICENSE', *host.SKILL_FILES, 'feature-atlas/install.py', 'feature-atlas/lib/linux_guard.py',
                    'examples/booking/FEATURES.md', 'feature-atlas/requirements-linux-arm64.lock',
                    'feature-atlas/requirements-linux-x86_64.lock', 'feature-atlas/run.py',
                    'feature-atlas/requirements-macos-arm64.lock',
                    'feature-atlas/requirements-macos-x86_64.lock', guest.LAUNCHER, host.LINK):
            self.assertIn(key, files)

    @unittest.skipIf(os.name == 'nt', 'Linux filesystem semantics')
    def test_atomic_install_and_failed_upgrade(self):
        files = {guest.LAUNCHER: '#!/bin/sh\nexit 0\n', 'feature-atlas/install.py': 'pass'}
        with tempfile.TemporaryDirectory() as temp, patch.object(guest.shutil, 'which', return_value='/usr/bin/python3.14'):
            base = Path(temp).resolve() / 'atlas'
            with patch.object(subprocess, 'run') as run:
                guest.install(base, files, ['--check'])
                self.assertEqual(run.call_args.args[0][-1], '--check')
            self.assertFalse(list(base.parent.iterdir()))
            base.mkdir()
            with patch.object(subprocess, 'run') as run:
                guest.install(base, files, ['--wheelhouse', '/wheels'])
                self.assertEqual(run.call_args_list[0].args[0][-2:], ['--wheelhouse', '/wheels'])
            before = (base / 'current').resolve(strict=True)
            with patch.object(subprocess, 'run', side_effect=subprocess.CalledProcessError(2, 'install.py')):
                with self.assertRaises(subprocess.CalledProcessError):
                    guest.install(base, files, [])
            self.assertEqual((base / 'current').resolve(strict=True), before)
            self.assertEqual(list(base.glob('release-*')), [before])


if __name__ == '__main__':
    unittest.main()
