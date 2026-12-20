"""Real native CLI, including the packaged Python parser and disposable checkouts."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == 'win32', 'native Windows installation')
class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / 'تجربة حجز Windows'
        shutil.copytree(TOOL.parent / 'examples/booking', self.project)
        self.env = dict(os.environ, LOCALAPPDATA=str(self.base), USERPROFILE=str(self.base))

    def cli(self, *args, data=None, fail=False, html=False):
        proc = subprocess.run([sys.executable, '-IB', TOOL/'run.py', *args], env=self.env,
                              cwd=self.base, timeout=90, capture_output=True,
                              input=None if data is None else json.dumps(data, ensure_ascii=False).encode())
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors='replace')[:1200])
        return proc.stdout.decode() if html else json.loads(proc.stdout)

    def test_preflight_needs_no_wsl(self):
        report = self.cli('install', '--check')
        self.assertTrue(report['ok'])
        self.assertIn('windows-x86_64', report['lock'])

    def test_concurrent_doctor(self):
        with ThreadPoolExecutor(max_workers=3) as workers:
            results = list(workers.map(self.cli, ['doctor'] * 3))
        self.assertTrue(all(r['ok'] and r['checks']['sandbox'] for r in results))

    def test_isolation_and_project(self):
        state = self.cli('doctor')
        self.assertTrue(state['ok'] and state['checks']['sandbox'])
        self.assertEqual(state['environment'], 'windows')
        self.assertIn('AppContainer', state['sandbox_detail'])
        args = ('--root', self.project, '--scope', 'src', '--analyzer', 'auto')
        trace = self.cli('trace', *args, '--feature', 'confirm-booking',
                         '--bindings', 'feature-atlas-symbols.json')['result']
        self.assertTrue(any(r['relation']=='calls' and r['target']['label']=='send_notice()'
                            for r in trace['code_relations']))
        impact = ('impact', *args, '--file', r'src\notices.py')
        before = self.cli(*impact)['result']
        self.assertEqual(before['direct_features'], ['notice-delivery'])
        self.assertEqual(before['one_hop_features'], ['confirm-booking'])
        self.assertEqual(before['product_dependents'], ['reminder-plan'])
        self.assertIs(before['acceptance_proven'], False)
        self.assertIn('confirm-booking', self.cli(*impact, '--format', 'html', html=True))
        (self.project/'src/booking.py').write_text('def confirm_booking():\n    return True\n')
        self.assertEqual(self.cli(*impact)['result']['one_hop_features'], [])
        self.cli('cleanup')

    def test_default_backend_and_claims(self):
        args = ('--root', self.project, '--scope', 'src')
        trace = self.cli('trace', *args, '--feature', 'confirm-booking')['result']
        self.assertTrue(any(e['relation']=='calls' and e['target']['label']=='send_notice()'
                            for e in trace['code_relations']))
        claims = dict(version=1, claims=[dict(id='booking',kind='citation',file='src/booking.py',
                                             line=4, quote='    return send_notice()')])
        result = self.cli('guard', *args, '--claims', '-', data=claims)
        self.assertTrue(result['result']['all_supported'])
        request = dict(version=1,targets=[dict(file='src/notices.py',line=1,label='send_notice')])
        audit = self.cli('audit', *args, '--mode','strict','--suggest','--input','-', data=request)
        self.assertEqual(audit['result']['evidence'][0]['flow']['single_literal'], 'true')

    def test_deep_snapshot_both_parsers(self):
        # The checkout is short enough for legacy Windows, but the internal
        # cache key and staging directories push the copy beyond MAX_PATH.
        deep = self.project/'src'/('nested-path/' * 10)
        deep.mkdir(parents=True)
        (deep/'handler.py').write_text('def handler(): return True\n')
        for options in ((), ('--analyzer','auto')):
            result = self.cli('index','--root',self.project,'--scope',
                              deep.relative_to(self.project),*options)
            self.assertGreaterEqual(result['graph']['nodes'], 2)

    def test_review_files_and_map_update(self):
        draft = ('design','draft','--root',self.project,'--feature','confirm-booking',
                 '--input','design-input.json','--save','draft.atlas.json')
        self.cli(*draft)
        self.cli(*draft, fail=True)
        legacy = self.base/'قديم'
        legacy.mkdir()
        shutil.copyfile(TOOL/'tests/fixtures/living-v1.md', legacy/'map.md')
        args = ('--root',legacy,'--project','demo','--map','map.md')
        prior = self.cli('read', *args)
        self.assertEqual(prior['revision'], 2)
        update = ('apply', *args, '--writer-approved','--expect',prior['token'])
        record = dict(id='visit',title='زيارة محدّثة',links=['@VISIT'],status='planned')
        self.cli(*update, data=record)
        self.cli(*update, data=record, fail=True)
        saved = self.cli('trace', *args, '--feature','visit')
        self.assertEqual(saved['map']['revision'], 3)
        self.assertEqual(saved['result']['product']['incoming'], ['note'])
        self.assertEqual(saved['result']['product']['title'], record['title'])
        self.assertFalse((legacy/'map.md.living-map.lock').exists())

    def test_refuse_directory_redirection_and_streams(self):
        folder = self.project/'alias'
        subprocess.run(['cmd.exe','/d','/c','mklink','/J',folder,self.project/'src'],
                       capture_output=True,check=True)
        self.cli('index','--root',self.project,'--scope','alias',fail=True)
        self.cli('index','--root',self.project,'--scope','src/notices.py:data',fail=True)
        self.cli('index','--root',self.project,'--scope','../src',fail=True)
