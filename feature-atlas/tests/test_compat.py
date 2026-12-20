"""Exercise the installed legacy entry point on a disposable v1 map."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
FORWARDER = REPO / 'compat/living-feature-map/scripts/map.py'
ENGINE = REPO / 'scripts/map.py'


class LegacyCallerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'project with spaces'
        self.root.mkdir()
        self.file = self.root / 'map.md'
        self.file.write_bytes((REPO / 'feature-atlas/tests/fixtures/living-v1.md').read_bytes())

    def call(self, cmd, *args, payload=None, target=ENGINE, fail=False):
        result = subprocess.run(
            [sys.executable, '-IB', FORWARDER, cmd, '--map', 'map.md', '--project', 'demo', *args],
            cwd=self.root, env=dict(os.environ, FEATURE_ATLAS_MAP_CLI=str(target)),
            capture_output=True, encoding='utf-8', timeout=20,
            input=json.dumps(payload, ensure_ascii=False) if payload else '')
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_legacy_writer_round_trip_and_stale_token(self):
        state = self.call('read')
        self.assertEqual(state['revision'], 2)
        row = dict(state['features']['visit'], title='تأكيد الموعد')
        updated = self.call('apply', '--expect', state['token'], payload=row)
        self.assertEqual(updated['revision'], 3)
        self.assertEqual(updated['incoming']['visit'], ['note'])
        saved = self.file.read_bytes()
        self.call('apply', '--expect', state['token'], payload=state['features']['visit'], fail=True)
        self.assertEqual(self.file.read_bytes(), saved)
        self.assertEqual(self.call('check')['features']['visit'], row)

    def test_invalid_targets_leave_map_untouched(self):
        before = self.file.read_bytes()
        for target in ('map.py', self.root / 'missing.py', FORWARDER):
            with self.subTest(target=target):
                self.call('read', target=target, fail=True)
        self.assertEqual(self.file.read_bytes(), before)
