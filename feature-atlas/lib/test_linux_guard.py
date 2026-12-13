"""Fail-closed checks and live Linux worker policy tests on synthetic inputs."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import graph_backend
import linux_guard


class GuardContract(unittest.TestCase):
    def test_unknown_platform_never_falls_back_to_an_unrestricted_parser(self):
        with mock.patch.object(sys, "platform", "unknown"):
            with self.assertRaisesRegex(RuntimeError, "sandbox"):
                graph_backend._confine(Path("work"), Path("source"))
            self.assertFalse(linux_guard.probe()[0])

    def test_worker_propagates_lockdown_errors(self):
        with (mock.patch.object(sys, "platform", "linux"),
              mock.patch.object(linux_guard, "confine", side_effect=RuntimeError("blocked"))):
            with self.assertRaisesRegex(RuntimeError, "blocked"):
                graph_backend._confine(Path("work"), Path("source"))

    def test_probe_reports_missing_kernel_support_and_timeout(self):
        with mock.patch.object(sys, "platform", "linux"):
            with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                ok, reason = linux_guard.probe()
                self.assertFalse(ok)
                self.assertIn("Landlock", reason)
            with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired([], 10)):
                self.assertFalse(linux_guard.probe()[0])


@unittest.skipUnless(sys.platform == "linux", "requires a Linux kernel")
class LiveGuard(unittest.TestCase):
    def test_doctor_does_not_restrict_its_caller(self):
        ok, reason = linux_guard.probe()
        self.assertTrue(ok, reason)
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "after").write_text("ok")

    def test_parser_can_only_open_inputs_and_write_scratch(self):
        # Deliberately leave all test files writable by the caller. A failed
        # write must be caused by the policy, not ordinary file permissions.
        program = """
from pathlib import Path
import os, socket, sys
sys.path.insert(0, sys.argv[1])
import linux_guard
sys.path.pop(0)
root, work, outside = Path('source'), Path('work'), Path('outside')
linux_guard.confine(work, root)
(work / 'temp').write_bytes((root / 'sample').read_bytes())
if (work / 'temp').read_bytes() != b'selected':
    raise RuntimeError('allowed I/O failed')
def fork():
    if os.fork() == 0:
        os._exit(0)
for operation in (
    outside.read_bytes, (work / 'link').read_bytes,
    lambda: outside.write_bytes(b'changed'),
    lambda: outside.chmod(0o600),
    lambda: os.truncate(root / 'sample', 0),
    lambda: (root / 'sample').write_bytes(b'changed'),
    lambda: (root / 'new').write_bytes(b'new'),
    lambda: socket.socket(socket.AF_INET, socket.SOCK_STREAM),
    lambda: socket.socket(socket.AF_UNIX, socket.SOCK_STREAM),
    fork, lambda: os.execv('/missing-probe-executable', ['probe']),
):
    try:
        operation()
    except PermissionError:
        continue
    raise RuntimeError('forbidden operation allowed')
"""
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "source").mkdir()
            (base / "work").mkdir()
            (base / "source/sample").write_bytes(b"selected")
            (base / "outside").write_bytes(b"private")
            (base / "work/link").symlink_to(base / "outside")
            child = subprocess.run(
                [sys.executable, "-IBS", "-c", program, str(Path(__file__).resolve().parent)],
                env={"HOME": temp, "TMPDIR": temp, "PATH": ""}, cwd=temp,
                capture_output=True, timeout=10, text=True,
            )
            self.assertEqual(child.returncode, 0, child.stderr)
            self.assertEqual((base / "outside").read_bytes(), b"private")
            self.assertEqual((base / "source/sample").read_bytes(), b"selected")


if __name__ == "__main__":
    unittest.main()
