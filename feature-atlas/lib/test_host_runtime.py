"""Exercise the target mapping separately from the real host isolation probe."""
import platform
import sys
import unittest
from unittest import mock

import host_runtime as host
import release


class RuntimeTests(unittest.TestCase):
    def test_architecture_aliases(self):
        for name, expected in [('amd64', 'x86_64'), ('x86_64', 'x86_64'),
                               ('ARM64', 'arm64'), ('aarch64', 'arm64')]:
            for system, prefix in [('darwin', 'macos'), ('linux', 'linux')]:
                self.assertEqual(host.target(system, name), prefix + '-' + expected)

    def test_native_windows_x64(self):
        self.assertEqual(host.target('win32','AMD64'), 'windows-x86_64')
        self.assertEqual(host.environment('win32','10'), 'windows')

    def test_unknown_architectures_require_other_runtimes(self):
        for key in [('win32', 'i686'), ('linux', 'i686'), ('freebsd', 'amd64')]:
            with self.assertRaises(ValueError):
                host.target(*key)

    def test_kernel_labels(self):
        self.assertEqual(host.environment('linux', '6.6.0-microsoft-standard-WSL2'), 'wsl2')
        self.assertEqual(host.environment('linux', '4.4.0-Microsoft'), 'wsl')
        self.assertEqual(host.environment('linux', '6.1-amd64'), 'linux')
        self.assertEqual(host.environment('darwin', '25.1'), 'macos')

    def test_real_worker_probe_and_diagnostics(self):
        result = release.doctor()
        self.assertTrue(result['checks']['sandbox'], result)
        self.assertEqual(result['target'], host.target(sys.platform, platform.machine()))
        self.assertFalse(result['project_checked'])

    def test_unavailable_isolation_prevents_healthy_status(self):
        with mock.patch.object(host, 'probe', return_value=(False, 'isolation unavailable')):
            result = release.doctor()
        self.assertFalse(result['ok'])
        self.assertIn('sandbox', result['failed'])
        self.assertEqual(result['sandbox_detail'], 'isolation unavailable')
