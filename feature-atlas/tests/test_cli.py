"""The host dispatches exact arguments to its trusted launcher."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('atlas_cli', PACKAGE / 'run.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class LauncherTests(unittest.TestCase):
    def test_installer_selection(self):
        for host in ('darwin', 'linux'):
            self.assertEqual(cli.command(['install', '--check'], host),
                [sys.executable, '-IB', str(PACKAGE / 'install.py'), '--check'])
            with self.assertRaises(ValueError):
                cli.command(['--distro', 'Ubuntu', 'doctor'], host)

    def test_windows_keeps_special_characters_and_distro(self):
        args = ['--distro', 'Ubuntu', 'trace', '--root', r'C:\Demo & test\الحجز', '--scope', 'src']
        self.assertEqual(cli.command(args, 'win32'),
                         [sys.executable, '-IB', str(PACKAGE / 'windows/atlas_wsl.py'), *args])

    def test_no_fallback_to_project_binaries(self):
        with self.assertRaises(ValueError):
            cli.command(['doctor'], 'other')
        with mock.patch.object(Path, 'is_file', return_value=False), self.assertRaises(ValueError):
            cli.command(['doctor'], 'linux')
        with mock.patch.object(Path, 'is_file', return_value=True):
            self.assertEqual(cli.command(['doctor'], 'darwin'), [str(PACKAGE / 'bin/feature-atlas'), 'doctor'])
