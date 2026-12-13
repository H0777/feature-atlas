"""Real interruption and recovery checks using only temporary synthetic sources."""
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import atlas_cache as cache


LIB = Path(__file__).resolve().parent
CHILD = """
import signal, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import atlas_cache
def paused(root, files):
    # Model both the protected snapshot and adjacent parser workspace.
    temp = root.parent / '.atlas-graphify-test'
    temp.mkdir(mode=0o700)
    (temp / 'copy').write_bytes((root / files[0]).read_bytes())
    print(str(root.parent), flush=True)
    signal.pause()
atlas_cache.get_index(Path(sys.argv[2]), 'demo', ['src'], Path(sys.argv[3]), 'v1', {'.py'}, paused)
"""


class CleanupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.base = self.home / '.cache/feature-atlas/v1'
        self.root = self.home / 'demo'
        (self.root / 'src').mkdir(parents=True)
        self.file = self.root / 'src/main.py'
        self.file.write_text('# local test source')

    def build(self, project='demo'):
        return cache.get_index(self.root, project, ['src'], self.base, 'v1', {'.py'},
                               lambda *args: {'nodes': [], 'edges': []})

    def interrupted(self, sig):
        with subprocess.Popen([sys.executable, '-IBS', '-c', CHILD, str(LIB),
                               str(self.root), str(self.base)], text=True,
                              stdout=subprocess.PIPE, start_new_session=True) as owner:
            try:
                self.assertTrue(select.select([owner.stdout], [], [], 10)[0])
                path = owner.stdout.readline().strip()
                self.assertTrue(path)
                stage = Path(path)
                self.assertEqual(cache.cleanup(self.base), {'busy': 1, 'removed': 0, 'failed': 0})
                self.assertTrue((stage / 'source/src/main.py').exists())
                os.killpg(owner.pid, sig)
                self.assertEqual(owner.wait(timeout=10), -sig)
            finally:
                if owner.poll() is None:
                    owner.kill()
        deadline = time.monotonic() + 8
        while stage.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(stage.exists(), 'no new query should be needed')
        self.assertEqual(self.file.read_text(), '# local test source')
        self.assertEqual(self.build()[1]['cache'], 'miss')

    def test_forced_kill_of_indexer_group(self):
        self.interrupted(signal.SIGKILL)

    def test_termination_of_indexer_group(self):
        self.interrupted(signal.SIGTERM)

    def test_guard_start_failure_prevents_source_copy(self):
        with patch.object(cache.subprocess, 'Popen', side_effect=OSError('unavailable')), \
                patch.object(cache, '_populate') as populate:
            with self.assertRaises(OSError):
                self.build()
            populate.assert_not_called()
        self.assertFalse(list(self.base.rglob('snapshot-*')))

    def test_cleanup_recovers_legacy_stages_across_keys_without_maps_or_indexes(self):
        self.build()
        self.build('second')
        before = {p: p.read_bytes() for p in self.base.rglob('index.json')}
        self.assertEqual(len(before), 2)
        for index in before:
            stage = index.parent / ('snapshot-' + 'a' * 32)
            stage.mkdir(mode=0o700)
            (stage / 'link').symlink_to(self.root, target_is_directory=True)
            (index.parent / ('write-' + 'b' * 32)).touch(mode=0o600)
            (index.parent / 'snapshot-keep').mkdir(mode=0o700)
        self.assertEqual(cache.cleanup(self.base), {'busy': 0, 'removed': 4, 'failed': 0})
        self.assertEqual(cache.cleanup(self.base)['removed'], 0)
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertTrue(all((p.parent / 'snapshot-keep').is_dir() for p in before))
        self.assertTrue(self.file.is_file())

    def test_untrusted_or_redirected_stages_are_refused(self):
        self.build()
        key = next(self.base.rglob('index.lock')).parent
        (key / ('snapshot-' + 'a' * 32)).symlink_to(self.root, target_is_directory=True)
        (key.parent / ('b' * 64)).symlink_to(key, target_is_directory=True)
        self.assertEqual(cache.cleanup(self.base)['failed'], 2)
        self.assertTrue(self.file.is_file())
        key.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            cache.cleanup(self.base)

    def test_cleanup_command_rejects_paths_and_leaves_empty_home_unchanged(self):
        def run(*args):
            return subprocess.run([sys.executable, '-IB', str(LIB / 'atlas.py'), 'cleanup', *args],
                                  env={'HOME': str(self.home), 'PATH': '/usr/bin:/bin'},
                                  capture_output=True, text=True, timeout=15)
        self.assertNotEqual(run('--root', str(self.root)).returncode, 0)
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'busy': 0, 'removed': 0, 'failed': 0})
        self.assertFalse(self.base.exists())
        self.build()
        key = next(self.base.rglob('index.lock')).parent
        stray = key / ('snapshot-' + 'a' * 32)
        stray.mkdir(mode=0o700)
        self.assertEqual(json.loads(run().stdout)['removed'], 1)
        self.assertFalse(stray.exists())
        self.assertEqual(self.build()[1]['cache'], 'hit')
