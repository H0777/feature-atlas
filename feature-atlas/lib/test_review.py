"""End-to-end checks of release diagnostics, repairs and cross-run comparisons."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest

import release

PACKAGE = Path(__file__).resolve().parents[1]
CLI = PACKAGE/'bin/feature-atlas'
DEMO = PACKAGE.parent/'examples/booking' if (PACKAGE.parent/'examples/booking').is_dir() else PACKAGE/'examples/booking'


class Review(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        self.project = self.home/'booking'
        shutil.copytree(DEMO, self.project)
        self.env = dict(PATH='/usr/bin:/bin', HOME=str(self.home), TMPDIR=str(self.home))
        self.map = self.project/'FEATURES.md'
        self.original = self.map.read_bytes()

    def call(self, name, *args, data=None, bad=False):
        argv = [str(CLI), name]
        if name not in ('--version','doctor'):
            argv += ['--root',str(self.project)]
        p = subprocess.run([*argv,*args], input=json.dumps(data) if data is not None else '',
                            env=self.env, capture_output=True, text=True, timeout=60)
        if bad:
            self.assertNotEqual(p.returncode,0)
            self.assertNotIn('Traceback',p.stderr)
            return p.stderr
        self.assertEqual(p.returncode,0,p.stderr[:500])
        return p.stdout if 'html' in args or name=='--version' else json.loads(p.stdout)

    def test_version_and_skill_drift(self):
        self.assertIn(release.VERSION,self.call('--version'))
        fake = self.home/'fake'
        fake.mkdir()
        skill = self.home/'skills/feature-atlas'
        skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text('---\nname: feature-atlas\nmetadata:\n  version: "0.0.1"\n---')
        result = release.doctor(fake)
        self.assertEqual(result['skill_version'], '0.0.1')
        self.assertIn('skill_matches',result['failed'])
        self.assertIn('license', result['failed'])
        self.assertIn('parser_versions',release.doctor(fake)['checks'])
        self.call('doctor','--root',str(self.project),bad=True)

    def test_rename_preview_and_verified_repair(self):
        (self.project/'src/notices.py').rename(self.project/'src/new_name.py')
        self.call('check',bad=True)
        read = self.call('read')
        self.assertEqual(read['missing_sources'],['notice-delivery'])
        self.assertEqual(self.call('trace','--feature','confirm-booking')['result']['product']['id'],'confirm-booking')
        health = self.call('health','--scope','src')['result']
        self.assertEqual(health['counts']['missing_source'],1)
        self.assertIn('src/new_name.py',health['features'][0]['review_candidates'])
        patch = {'notice-delivery':'src/new_name.py'}
        preview = self.call('repair','--scope','src',data=patch)['result']
        self.assertFalse(preview['written'])
        self.call('repair','--scope','src','--expect',read['token'],data=patch,bad=True)
        self.call('repair','--scope','src','--writer-approved',data=patch,bad=True)
        self.call('repair','--scope','src','--writer-approved','--expect','wrong',data=patch,bad=True)
        self.call('repair','--scope','src/booking.py',data=patch,bad=True)
        self.call('repair','--scope','src',data={'notice-delivery':'../new_name.py'},bad=True)
        self.assertEqual(self.map.read_bytes(),self.original)
        out=self.call('repair','--scope','src','--writer-approved','--expect',read['token'],data=patch)
        self.assertTrue(out['result']['written'])
        self.assertEqual(out['map']['revision'],4)
        self.assertIn('src/notices.py',self.map.read_text())
        self.assertEqual(self.call('check')['revision'],4)
        self.assertEqual(self.call('trace','--feature','notice-delivery')['result']['product']['source'],'src/new_name.py')
        self.call('repair','--scope','src','--writer-approved','--expect',read['token'],data=patch,bad=True)

    def test_batch_repair_refuses_partial_or_locked_writes(self):
        for name in ('notices','booking'):
            (self.project/f'src/{name}.py').rename(self.project/f'src/{name}2.py')
        token=self.call('read')['token']
        args = ('repair','--scope','src','--writer-approved','--expect',token)
        patch={'notice-delivery':'src/notices2.py'}
        self.call(*args, data=patch, bad=True)
        patch['confirm-booking']='src/booking2.py'
        lock=self.map.with_name('FEATURES.md.living-map.lock')
        lock.write_text('fixture')
        self.call(*args, data=patch, bad=True)
        self.assertEqual(lock.read_text(),'fixture')
        self.assertEqual(self.map.read_bytes(), self.original)
        lock.unlink()
        self.assertEqual(self.call(*args,data=patch)['map']['revision'],5)
        check=self.call('health','--scope','src','--bindings','feature-atlas-symbols.json')
        self.assertEqual(check['result']['unmatched_bindings'],{'confirm-booking':'stale_primary'})

    def test_diagnostics_keep_history_and_path_validation_strict(self):
        (self.project/'src/notices.py').unlink()
        self.map.write_bytes(self.original.replace(b'n2 --> n0', b'n2 --> n1'))
        self.assertNotEqual(self.map.read_bytes(),self.original)
        self.call('read',bad=True)
        self.call('health','--scope','src',bad=True)
        self.map.write_bytes(self.original)
        (self.project/'src/notices.py').symlink_to(self.project/'src/booking.py')
        self.call('read',bad=True)

    def test_health_pagination_and_snapshot_comparison(self):
        args=('health','--scope','src','--bindings','feature-atlas-symbols.json')
        before = self.call(*args,'--snapshot')
        self.assertNotIn('token',before)
        path = self.project/'before.json'
        path.write_text(json.dumps(before))
        self.assertEqual(self.call(*args,'--limit','1')['result']['next_offset'],1)
        self.assertEqual(self.call(*args,'--limit','1','--offset','1')['result']['next_offset'],2)
        self.assertEqual(self.call(*args,'--baseline','before.json')['result']['comparison']['source_changed'],[])
        f=self.project/'src/booking.py'
        f.write_text('\n'+f.read_text())
        report = self.call(*args,'--baseline','before.json')['result']
        self.assertEqual(report['counts']['line_changed'],1)
        self.assertEqual(report['features'][0]['targets'][0]['suggested_line'],4)
        self.assertEqual(report['comparison']['source_changed'],['confirm-booking'])
        self.assertTrue(report['comparison']['selected_code_changed'])
        html = self.call(*args,'--format','html')
        self.assertNotIn('<script', html)
        self.assertIn('تغيّر موضع الدالة',html)
        self.assertIn('تأكيد الحجز',html)
        self.call('health','--scope','src/booking.py','--baseline','before.json',bad=True)
        self.call(*args,'--baseline','../before.json',bad=True)
        self.call(*args,'--snapshot','--baseline','before.json',bad=True)
        self.assertEqual(self.map.read_bytes(),self.original)

    def test_health_test_recommendations_and_failures(self):
        args=('health','--scope','src')
        (self.project/'src/test_booking.py').write_text('from .booking import confirm_booking\n\ndef test_valid():\n    return confirm_booking()\n')
        doc=self.call(*args)
        plan=doc['result']['test_plan']
        self.assertFalse(plan['executed'])
        self.assertIn('src/test_booking.py',str(plan))
        tests={'version':1,'scope_fingerprint':doc['graph']['fingerprint'],'checkout_id':doc['map']['checkout_id'],
               'runs':[dict(feature='notice-delivery',test='delivery',status='failed',file='src/test_notify.py')]}
        (self.project/'report.json').write_text(json.dumps(tests))
        details=self.call(*args,'--test-results','report.json','--limit','1')['result']
        self.assertEqual(details['features'][0]['feature'],'notice-delivery')
        self.assertEqual(details['counts']['reported_failure'],1)
        self.assertEqual(details['counts']['no_imported_results'],1)
        self.assertEqual(details['test_plan']['recommendations'][0]['action'],'rerun_failed')
        self.assertFalse(details['acceptance_proven'])

    def test_health_counts_failures_on_proposals_and_orders_runs_before_slicing(self):
        args=('health','--scope','src')
        snapshot=self.call(*args,'--snapshot')
        (self.project/'prior.json').write_text(json.dumps(snapshot))
        doc=self.call(*args)
        tests={'version':1,'scope_fingerprint':doc['graph']['fingerprint'],'checkout_id':doc['map']['checkout_id'],
               'runs':[dict(feature=fid,test=name,status=state,file='src/test_notify.py')
                       for fid in ('notice-delivery','reminder-plan')
                       for name,state in (('aaa','passed'),('zzFail','failed'),('bbb','skipped'))]}
        (self.project/'report.json').write_text(json.dumps(tests))
        doc=self.call(*args,'--test-results','report.json','--baseline','prior.json','--limit','1')
        result=doc['result']
        self.assertEqual(result['counts']['reported_failure'],2)
        self.assertEqual(result['comparison']['counts']['new_failures'],2)
        self.assertEqual(result['test_plan']['recommendations'][0]['reported_tests'],['zzFail'])
        self.assertEqual(doc['test_evidence']['counts']['failed'],2)
        self.assertEqual(result['counts']['planned'],1)
        self.assertEqual(self.map.read_bytes(),self.original)

    def test_unusable_ancestor_is_not_treated_as_absent(self):
        (self.project/'src').rename(self.project/'lib')
        (self.project/'src').write_text('not a directory')
        self.call('read',bad=True)
        self.call('repair','--scope','lib',data={'notice-delivery':'lib/notices.py',
                                                 'confirm-booking':'lib/booking.py'},bad=True)
        self.assertEqual(self.map.read_bytes(),self.original)

    def test_dart_flag_and_claim_use_the_same_engine(self):
        import dart_backend
        if not dart_backend.available():
            self.skipTest("Dart helper not built")
        lib=self.project/'lib'
        lib.mkdir()
        (lib/'event.dart').write_text('void send() {}')
        (lib/'app.dart').write_text("import 'package:demo/event.dart'; void book() => send();")
        args=('--scope','lib','--dart-analyzer','--dart-package','demo')
        indexed=self.call('index',*args)
        report={'version':1,'scope_fingerprint':indexed['graph']['fingerprint'],
                'checkout_id':indexed['map']['checkout_id'],'runs':[]}
        (self.project/'tests.json').write_text(json.dumps(report))
        out=self.call('impact',*args,'--file','lib/event.dart','--test-results','tests.json')
        self.assertEqual(out['graph']['cache'],'hit')
        self.assertIn('calls',[v['relation'] for v in out['result']['code_relations']])
        self.call('impact','--scope','lib','--file','lib/event.dart','--test-results','tests.json',bad=True)
        self.call('index','--scope','lib','--dart-package','demo',bad=True)

    def test_diff_accepts_equivalent_source_spelling_through_final_verification(self):
        def git(*args):
            subprocess.run(['/usr/bin/git','-C',str(self.project),*args],check=True,
                           capture_output=True,env=self.env)
        git('init','-q')
        git('config','user.name','Fixture')
        git('config','user.email','example@example.invalid')
        git('add','.')
        git('commit','-qm','base')
        f = self.project/'src/notices.py'
        f.write_text(f.read_text()+'\n')
        git('commit','-qam','edit')
        args=('impact','--diff','HEAD~1..HEAD','--scope')
        expected=self.call(*args,'src')['result']
        for scope in ('./src','src/','./src//'):
            with self.subTest(scope=scope):
                self.assertEqual(self.call(*args,scope)['result'],expected)
        f.write_text(f.read_text()+'# uncommitted\n')
        self.call(*args,'./src/',bad=True)

    def test_distinct_reported_tests_preserve_paths_and_worst_status(self):
        args=('health','--scope','src')
        current=self.call(*args)
        runs=[dict(feature='notice-delivery',test='test_send',status=state,file=file)
              for state,file in (('passed','tests/a.py'),('skipped','tests/b.py'),('failed','tests/a.py'))]
        data={'version':1,'scope_fingerprint':current['graph']['fingerprint'],
              'checkout_id':current['map']['checkout_id'],'runs':runs}
        (self.project/'report.json').write_text(json.dumps(data))
        report=self.call(*args,'--test-results','report.json')
        rec=report['result']['test_plan']['recommendations'][0]
        self.assertEqual(rec['reported_test_count'],2)
        self.assertEqual(rec['reported_cases'],[
            dict(file='tests/a.py',test='test_send',status='failed'),
            dict(file='tests/b.py',test='test_send',status='skipped')])
        self.assertEqual(report['test_evidence']['counts'],dict(failed=1,passed=1,skipped=1))

    def test_impact_warns_on_an_unindexed_start_and_counts_call_confidence(self):
        opts=('--scope','src','--analyzer','auto')
        doc=self.call('impact','--file','other/not_selected.py',*opts)
        self.assertFalse(doc['result']['in_index'])
        self.assertIn('not indexed',' '.join(doc['warnings']))
        self.assertEqual(doc['graph']['call_confidence'],{'INFERRED':1})
        self.assertNotIn('not indexed',' '.join(self.call('impact','--file','src/notices.py',*opts)['warnings']))

    def test_diagnostics_reject_extraneous_options_and_bad_baseline_types(self):
        self.call('doctor','--limit','10',bad=True)
        self.call('doctor','--offset','0',bad=True)
        args=('health','--scope','src')
        snapshot=self.call(*args,'--snapshot')
        for change in ({'revision':-1},{'fingerprint':int('1'*64)}):
            (self.project/'wrong.json').write_text(json.dumps(snapshot|change))
            self.call(*args,'--baseline','wrong.json',bad=True)

    def test_git_pagination_preserves_all_candidate_tests(self):
        def git(*opts):
            subprocess.run(['/usr/bin/git','-C',str(self.project),*opts],check=True,capture_output=True,env=self.env)
        git('init','-q')
        git('config','user.name','Example')
        git('config','user.email','fixture@example.invalid')
        git('add','.')
        git('commit','-qm','base')
        for f in (self.project/'src').glob('*.py'):
            f.write_text(f.read_text()+'\n')
        git('commit','-qam','changed')
        args=('impact','--diff','HEAD~1..HEAD','--scope','src','--limit','1','--depth','3')
        first=self.call(*args)['result']
        second=self.call(*args,'--offset','1')['result']
        self.assertEqual(first['next_offset'],1)
        self.assertIsNone(second['next_offset'])
        self.assertEqual(second['related_feature_count'],3)
        self.assertEqual(first['test_plan'],second['test_plan'])
        self.assertNotEqual(first['entries'][0]['change']['path'],second['entries'][0]['change']['path'])
        self.call('impact','--file','src/booking.py','--scope','src','--offset','1',bad=True)
        self.call('trace','--feature','confirm-booking','--depth','3',bad=True)


if __name__ == '__main__':
    unittest.main()
