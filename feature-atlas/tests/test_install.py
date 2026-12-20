"""Offline checks. No environment is provisioned and registration uses a private home."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


PACKAGE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PACKAGE), str(PACKAGE / 'lib')]
try:
    import install
    import host_runtime
    from graph_backend import _PINS
finally:
    del sys.path[:2]


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.prefix = self.home / 'venv'

    def test_lock_matrix(self):
        for system, platform in [('linux', 'linux'), ('darwin', 'macos')]:
            for machine, arch in [('x86_64', 'x86_64'), ('aarch64', 'arm64'), ('arm64', 'arm64')]:
                name = host_runtime.target(system, machine)
                self.assertEqual(name, f'{platform}-{arch}')
                lock = PACKAGE / f'requirements-{name}.lock'
                install.verify_lock(lock, _PINS)
        for system, machine in [('win32', 'AMD64'), ('linux', 'ppc64le')]:
            with self.assertRaises(ValueError):
                host_runtime.target(system, machine)

    def test_rejects_non_pinned_rows_and_pip_directives(self):
        lock = self.home / 'requirements.lock'
        row = 'tool==1 --hash=sha256:' + 'c' * 64 + '\n'
        for text in ['', row + row, row + '--extra-index-url https://invalid\n',
                     row.replace('==1', '==2'), row.replace('sha256:', 'sha1:')]:
            lock.write_text(text)
            with self.assertRaises(ValueError):
                install.verify_lock(lock, {'tool': '1'})

    @unittest.skipIf(os.name == 'nt', 'POSIX venv only')
    def test_reuse_requires_one_isolated_venv_setting(self):
        self.prefix.mkdir(mode=0o700)
        (self.prefix / 'bin').mkdir(mode=0o700)
        (self.prefix / 'bin/python').symlink_to(sys.executable)
        config = self.prefix / 'pyvenv.cfg'
        config.write_text('include-system-site-packages = false\n')
        config.chmod(0o600)
        self.assertTrue(install.existing_venv(self.prefix))
        config.chmod(0o620)
        with self.assertRaises(ValueError):
            install.existing_venv(self.prefix)
        config.chmod(0o600)
        config.write_text('include-system-site-packages = false\ninclude-system-site-packages = true\n')
        with self.assertRaises(ValueError):
            install.existing_venv(self.prefix)

    @unittest.skipUnless(sys.platform in ('linux', 'darwin') and sys.version_info[:2] == (3, 14),
                         'Native preflight requires CPython 3.14')
    def test_preflight_rejects_drift_before_provisioning(self):
        skill = self.home / 'skill'
        shutil.copytree(install.SKILL, skill)
        with patch.object(install, 'SKILL', skill), patch.object(host_runtime, 'probe', return_value=(True, 'ok')):
            for name in install.SKILL_FILES:
                path = skill / name
                original = path.read_bytes()
                with self.subTest(asset=name):
                    path.write_bytes(b'out of date')
                    with self.assertRaises(ValueError):
                        install.preflight(self.prefix, None)
                path.write_bytes(original)
        self.assertFalse(self.prefix.exists())

    @unittest.skipIf(os.name == 'nt', 'Registration belongs to POSIX systems')
    def test_register_is_explicit_and_idempotent(self):
        links = install.registration(self.home)
        self.assertFalse(list(self.home.iterdir()))
        install.register(links)
        self.assertEqual(install.registration(self.home), {})
        self.assertEqual(len(links), 4)
        skill = self.home / '.agents/skills/feature-atlas'
        self.assertEqual(links[skill / 'SKILL.md'], PACKAGE.parent / 'skills/feature-atlas/SKILL.md')
        self.assertEqual((skill / 'LICENSE').read_bytes(), (PACKAGE.parent / 'LICENSE').read_bytes())
        for dest, source in links.items():
            self.assertTrue(dest.is_symlink())
            self.assertTrue(dest.samefile(source))

    @unittest.skipIf(os.name == 'nt', 'Registration belongs to POSIX systems')
    def test_rejects_redirection_and_rolls_back_on_a_late_collision(self):
        links = install.registration(self.home)
        command = self.home / '.local/bin/feature-atlas'
        command.parent.mkdir(parents=True)
        command.write_text('mine')
        with self.assertRaises(ValueError):
            install.registration(self.home)
        with self.assertRaises(FileExistsError):
            install.register(links)
        self.assertEqual(command.read_text(), 'mine')
        self.assertFalse((self.home / '.agents').exists())
        command.unlink()
        (self.home / '.agents').symlink_to(self.home / '.local')
        with self.assertRaises(ValueError):
            install.registration(self.home)

    @unittest.skipIf(os.name == 'nt', 'POSIX venv only')
    def test_failed_install_removes_only_the_new_environment(self):
        with patch.object(install, 'provision', side_effect=ValueError('failed')):
            with self.assertRaises(ValueError):
                install.install(self.prefix, None, None, False)
        self.assertFalse(self.prefix.exists())
        self.prefix.mkdir()
        existing = self.prefix / 'personal'
        existing.write_text('keep')
        with self.assertRaises(ValueError):
            install.existing_venv(self.prefix)
        with patch.object(install, 'smoke_test', side_effect=ValueError('failed')):
            with self.assertRaises(ValueError):
                install.install(self.prefix, None, None, True)
        self.assertEqual(existing.read_text(), 'keep')
        linked = self.home / 'redirect'
        linked.symlink_to(self.prefix)
        with self.assertRaises(ValueError):
            install.existing_venv(linked)

    def test_offline_pip_command(self):
        with patch.object(install.subprocess, 'run') as run:
            install.provision(self.prefix, 'lock', self.home, {})
        command = run.call_args.args[0]
        for flag in ('--no-index', '--require-hashes', '--no-deps', '--only-binary=:all:',
                     '--require-virtualenv', '--isolated'):
            self.assertIn(flag, command)
        self.assertNotIn('--index-url', command)

    def test_windows_forwarding(self):
        options = argparse.Namespace(register=False, distro='Ubuntu', check=True, wheelhouse='/wheels')
        self.assertEqual(install.windows_command(options)[3:],
                         ['--distro', 'Ubuntu', 'install', '--check', '--wheelhouse', '/wheels'])
        options.register = True
        with self.assertRaises(ValueError):
            install.windows_command(options)


if __name__ == '__main__':
    unittest.main()
