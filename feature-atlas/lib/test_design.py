"""End-to-end design and adversarial input tests with synthetic records, never project code."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import design_hosts as hosts
import design_review
import design_spec


class Design(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.package = Path(__file__).resolve().parents[1]
        demo = self.package/'examples/booking'
        if not demo.exists():
            demo = self.package.parent/'examples/booking'
        self.root = self.home/'demo'
        shutil.copytree(demo, self.root)
        self.tool = self.package/'bin/feature-atlas'
        self.seed = json.loads((self.root/'design-input.json').read_text())
        self.seed['background'] = 'private-marker'
        self.seed['requirements']['internal'] = 'hidden-original'
        self.seed['criteria']['confirmed']['requirements'].append('internal')
        self.code = ('--scope','src','--analyzer','auto')
        self.file = ('--spec','spec.atlas.json')

    def cli(self, stage, *args, data=None, fails=False):
        if data is not None:
            args += ('--input','-')
        raw = data if isinstance(data,str) else json.dumps(data)
        ran = subprocess.run([self.tool,'design',stage,'--root',self.root,*args],cwd=self.home,
                env=dict(HOME=str(self.home),TMPDIR=str(self.home),PATH='/usr/bin:/bin'),
                input=raw,text=True,capture_output=True,timeout=30)
        self.assertNotIn('Traceback',ran.stderr)
        if fails:
            self.assertNotEqual(ran.returncode,0)
            return ran.stderr
        self.assertEqual(ran.returncode,0,ran.stderr)
        return ran.stdout if 'html' in args else json.loads(ran.stdout)

    def write(self, doc):
        (self.root/self.file[1]).write_text(json.dumps(doc))

    def seed_doc(self, **kwargs):
        doc = self.cli('draft','--feature','confirm-booking',data=self.seed | kwargs)
        self.write(doc)
        return doc

    def response(self, doc, role, issue=False):
        task = design_review.request(doc,role)
        findings = [dict(path='/goal',quote='confirmation',severity='major',
                         issue='Missing failure case.',action='Describe a retry.')] if issue else []
        return dict(role=role,review_id=task['review_id'],summary='Review complete.',findings=findings)

    def test_separate_sessions_memory_and_citations(self):
        doc = self.seed_doc()
        blind = self.cli('review',*self.file,'--role','goldfish','--harness','codex')
        task = blind['dispatch']['arguments']
        self.assertEqual(task['fork_turns'],'none')
        for private in ('private-marker','hidden-original','internal','reason','checkout_id','spec.atlas.json'):
            self.assertNotIn(private,json.dumps(blind))
        intent = self.cli('review',*self.file,'--role','intent')
        self.assertIn('private-marker',intent['dispatch']['prompt'])
        flags=(*self.file,'--session','run-A','--fresh-session')
        answer = self.response(doc,'goldfish',True)
        fake = deepcopy(answer)
        fake['findings'][0].update(path='/background',quote='private-marker')
        self.cli('record',*flags,data=fake,fails=True)
        self.cli('record',*flags,data=answer | {'summary':''},fails=True)
        doc = self.cli('record',*flags,data=answer)
        self.write(doc)
        self.cli('record',*flags,data=self.response(doc,'intent'),fails=True)
        self.cli('record',*flags,data=answer,fails=True)
        status = self.cli('status',*self.file)
        self.assertEqual(status['pending'],['intent'])
        self.assertFalse(status['ready_for_human_decision'])
        self.assertNotIn('Missing failure case.',json.dumps(self.cli('review',*self.file,'--role','intent')))

    def test_resolution_gate_approval_and_immutable_revision(self):
        doc = self.seed_doc(reviewers=['goldfish'])
        reply = self.response(doc,'goldfish',True)
        doc = self.cli('record',*self.file,'--fresh-session','--session','one',data=reply)
        self.write(doc)
        def gate():
            return (*self.file,'--human-approved','--confirm-token',self.cli('status',*self.file)['token'])
        before = gate()
        self.cli('approve',*before,fails=True)
        self.cli('resolve',*before,data={'goldfish-1':''},fails=True)
        cleared = self.cli('resolve',*before,data={'goldfish-1':'Covered by a separate release.'})
        self.write(cleared)
        self.cli('approve',*before,fails=True)
        approved = self.cli('approve',*gate())
        self.write(approved)
        self.assertTrue(self.cli('status',*self.file)['design_approval_recorded'])
        revised = self.cli('revise',*self.file,data={'goal':'New purpose.'})
        self.assertEqual(revised['revision'],2)
        self.assertFalse(revised['reports'])
        self.assertFalse(revised['approval'])
        self.assertEqual(len(revised['history']),1)
        self.assertEqual(revised['content']['decisions'],self.seed['decisions'])
        self.write(revised)
        self.cli('record',*self.file,'--session','new','--fresh-session',data=reply,fails=True)
        approved['content']['goal']='Edited in place'
        self.write(approved)
        self.cli('status',*self.file,fails=True)

    def test_offline_and_context_memory(self):
        prior = self.seed_doc(reviewers=[])
        context = self.cli('context','--feature','reminder-plan','--memory',self.file[1],*self.code)['result']
        self.assertEqual(context['memory'][0]['decisions'],prior['content']['decisions'])
        self.assertEqual(context['indexed_file_count'],2)
        self.assertIn('confirm-booking',context['neighbors'])
        status = self.cli('status',*self.file)
        self.assertEqual(status['review_state'],'disabled')
        self.assertTrue(status['ready_for_human_decision'])
        self.cli('review',*self.file,'--role','goldfish',fails=True)
        bare = self.home/'bare'
        bare.mkdir()
        self.root = bare
        spec = self.cli('draft','--feature','future')
        self.assertEqual(list(bare.iterdir()),[])
        self.assertIn('missing_goal',design_spec.lint(spec['content']))

    def test_graph_relation_drift_and_snapshots(self):
        self.seed_doc()
        options = (*self.file,*self.code)
        self.cli('snapshot',*options,'--save','before.atlas.json')
        baseline = ('--baseline','before.atlas.json')
        drift = self.cli('drift',*options,*baseline)['result']
        self.assertEqual(drift['findings'],[])
        self.assertEqual(drift['relations']['notify']['count'],1)
        source = self.root/'src/booking.py'
        source.write_text(source.read_text().replace('return send_notice()', 'return True'))
        result = self.cli('drift',*options,*baseline)['result']
        self.assertEqual({r['kind'] for r in result['findings']},{'relation_not_observed','target_bytes_changed'})
        self.assertEqual(result['targets']['booking']['status'],'recorded_symbol')
        self.cli('drift',*self.file,'--scope','src/booking.py',*baseline,fails=True)
        limited = self.cli('drift',*self.file,'--scope','src/booking.py','--analyzer','auto')['result']
        self.assertEqual(limited['targets']['delivery']['status'],'unselected_or_absent')
        self.assertEqual(limited['relations']['notify']['status'],'unresolved_target')
        source.write_text('\n'+source.read_text())
        change = self.cli('drift',*options,'--check','structure')['result']
        self.assertEqual(change['targets']['booking']['status'],'line_changed')
        self.assertEqual(change['targets']['booking']['suggested_line'],4)

    def test_evidence_matching_and_failure_precedence(self):
        self.seed_doc(reviewers=[])
        args = (*self.file,*self.code)
        base = self.cli('verify',*args)
        self.assertEqual(base['result']['criteria']['confirmed']['status'],'unreported')
        test = self.seed['criteria']['confirmed']['tests'][0]
        row = dict(**test,feature='confirm-booking',status='passed')
        path = self.root/'evidence.json'
        def report(runs):
            path.write_text(json.dumps(dict(version=1,scope_fingerprint=base['graph']['fingerprint'],
                                            checkout_id=base['map']['checkout_id'],runs=runs)))
            return self.cli('verify',*args,'--test-results',path.name)['result']
        wrong = report([row | {'file':'tests/test_else.py'}])
        self.assertEqual(wrong['criteria']['confirmed']['status'],'unreported')
        result = report([row, row|{'status':'failed'},row|{'test':'other','status':'skipped'}])
        self.assertIn('reported_failure',result['concerns'])
        self.assertEqual(result['criteria']['confirmed']['status'],'failed')
        self.assertEqual(len(result['unmatched_runs']),1)
        result = report([row])
        self.assertFalse(result['acceptance_proven'])
        self.assertFalse(result['tests_executed'])
        self.assertIn('design_approval_missing',result['concerns'])
        (self.root/'src/booking.py').write_text('def changed(): pass')
        self.cli('verify',*args,'--test-results',path.name,fails=True)

    def test_schema_scope_and_write_boundaries(self):
        for bad in ('{"goal":"a","goal":"b"}', 'null', '{"title":NaN}', '[]',
                    {'reviewers':['python.invalid']}, {'unknown':[]}, {'targets':{'x':{'file':'../a.py'}}},
                    {'relations':{'x':{'source':'unknown','relation':'calls','target':'delivery'}}}):
            self.cli('draft','--feature','test',data=bad,fails=True)
        before = (self.root/'FEATURES.md').read_bytes()
        self.cli('draft','--feature','test','--save','feature-atlas.json',fails=True)
        self.cli('draft','--feature','test','--save',self.file[1])
        self.cli('draft','--feature','test','--save',self.file[1],fails=True)
        link = self.root/'link.atlas.json'
        link.symlink_to(self.root/self.file[1])
        self.cli('status','--spec',link.name,fails=True)
        self.cli('draft','--feature','test','--save',link.name,fails=True)
        self.cli('status',*self.file,'--scope','src',fails=True)
        self.assertEqual(before,(self.root/'FEATURES.md').read_bytes())

    def test_all_harnesses_preserve_tasks_and_reject_mismatched_replies(self):
        doc = self.seed_doc()
        for name in hosts.HOSTS:
            with self.subTest(harness=name):
                def transport(dispatch):
                    args = dispatch.get('arguments', dispatch)
                    task = json.loads(args.get('message') or args['prompt'])
                    role = task['role']
                    self.assertEqual(task, design_review.request(doc,role))
                    self.assertEqual('private-marker' in json.dumps(task),role=='intent')
                    answer = self.response(doc,role)
                    if role=='intent':
                        answer['review_id'] = 'wrong-revision'
                    return dict(session=name+'-'+role, fresh=True, response=answer)
                result = hosts.run_pending(doc,name,transport,roles=['goldfish','intent'])
                self.assertEqual(result['incomplete'],['intent'])
                self.assertEqual(result['spec']['reports']['goldfish']['harness'],name)
                self.assertEqual(doc['reports'],{})

    def test_host_contract_and_extensibility(self):
        doc = self.seed_doc()
        task = design_review.request(doc,'goldfish')
        for name in hosts.HOSTS:
            payload = hosts.handoff(task,name)
            self.assertFalse(payload['dispatched'])
            self.assertNotIn('private-marker',json.dumps(payload))
            self.assertEqual(hosts.dispatch(task,name,lambda p:self.response(doc,'goldfish'))['role'],'goldfish')
            with self.assertRaises(ValueError):
                hosts.dispatch(task,name,lambda p:{})
        from unittest.mock import patch
        with patch.dict(hosts.ROLES,{'ux':hosts.Role('Check user flow.',('goal',))}):
            doc['content']['reviewers']=['ux']
            self.assertEqual(list(design_review.request(doc,'ux')['document']),['goal'])

    def test_html_safe_and_unmapped_requirement(self):
        self.seed_doc(goal='<script>alert(7)</script>',requirements=self.seed['requirements']|{'new':'New goal'})
        result = self.cli('status',*self.file)
        self.assertIn('unmapped_requirement/new',result['design_gaps'])
        html = self.cli('context',*self.file,'--format','html')
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('<script>',html)
        self.assertIn('Content-Security-Policy',html)

    def test_orchestrator_incidents_retry_and_resume(self):
        doc = self.seed_doc()
        sessions = []
        def receive(job):
            task = json.loads(job['arguments']['message'])
            role = task['role']
            sessions.append(role)
            if len(sessions)==1:
                raise TimeoutError('transient')
            return dict(session='one',fresh=True,response=self.response(doc,role))
        batch = hosts.run_pending(doc,'codex',receive,roles=['goldfish','intent'],retries=1)
        self.assertEqual(sessions,['goldfish','goldfish','intent','intent'])
        self.assertFalse(doc['reports'])
        self.assertEqual(batch['incomplete'],['intent'])
        self.assertEqual(batch['status']['review_state'],'incomplete')
        def fresh(job):
            return dict(session='two',fresh=True,response=self.response(doc,'intent'))
        done = hosts.run_pending(batch['spec'],'generic',fresh,roles=['intent'])
        self.assertFalse(done['incomplete'])
        self.assertTrue(done['status']['ready_for_human_decision'])
        self.assertFalse(done['status']['design_approval_recorded'])
        with self.assertRaises(ValueError):
            hosts.run_pending(done['spec'],'generic',fresh,roles=['goldfish'])

    def test_design_with_bindings_and_mismatched_baseline(self):
        doc = self.cli('draft','--feature','confirm-booking',*self.code,'--bindings','feature-atlas-targets.json')
        self.assertEqual(len(doc['content']['targets']),2)
        self.write(doc)
        self.cli('snapshot',*self.file,*self.code,'--save','snap.atlas.json')
        self.write(self.cli('revise',*self.file,data={'goal':'Revised.'}))
        self.cli('verify',*self.file,*self.code,'--baseline','snap.atlas.json',fails=True)

    def test_missing_or_corrupt_reply_never_passes(self):
        doc = self.seed_doc()
        for response in (None, {}, {'session':'s','fresh':False,'response':self.response(doc,'goldfish')}):
            result = hosts.run_pending(doc,'generic',lambda p:response,roles=['goldfish'])
            self.assertEqual(result['incomplete'],['goldfish'])
            self.assertEqual(result['status']['pending'],['goldfish','intent'])
            self.assertFalse(result['status']['ready_for_human_decision'])

    def test_snapshot_requires_exact_identity_and_complete_hashes(self):
        self.seed_doc()
        args = (*self.file,*self.code)
        snap = self.cli('snapshot',*args)
        file = self.root/'baseline.json'
        for change in ('missing_hash','extra_hash','boolean_revision','bad_product','empty'):
            with self.subTest(change=change):
                old = deepcopy(snap)
                if change == 'missing_hash':
                    old['file_hashes'].pop('src/booking.py')
                elif change == 'extra_hash':
                    old['file_hashes']['src/other.py'] = None
                elif change == 'boolean_revision':
                    old['identity']['revision'] = True
                elif change == 'bad_product':
                    old['product'] = {'id':'other'}
                else:
                    old = {}
                file.write_text(json.dumps(old))
                options = ('--check','structure') if change == 'empty' else ()
                self.cli('drift',*args,'--baseline',file.name,*options,fails=True)

    def test_baseline_tracks_a_moved_primary_without_false_scope_or_path_drift(self):
        self.seed_doc()
        args = (*self.file,*self.code)
        path = self.root/'FEATURES.md'
        path.write_text(path.read_text().replace('src/booking.py','./src//booking.py'))
        baseline = self.cli('snapshot',*args)
        self.assertEqual(self.cli('drift',*args)['result']['findings'],[])
        f = self.root/'before.json'
        # Match pre-0.5.1 snapshots, which stored the original scope spelling.
        baseline['identity']['scopes'] = ['./src/']
        f.write_text(json.dumps(baseline))
        path.write_text(path.read_text().replace('./src//booking.py','src/notices.py'))
        changed = self.cli('drift',*args,'--baseline',f.name)['result']
        self.assertIn('map_record_changed',{r['kind'] for r in changed['findings']})
        self.assertFalse(changed['baseline_verified'])

    def test_verification_surfaces_inferred_only_evidence(self):
        self.seed_doc(reviewers=[])
        token = self.cli('status',*self.file)['token']
        self.write(self.cli('approve',*self.file,'--human-approved','--confirm-token',token))
        args = (*self.file,*self.code)
        checks = self.cli('verify',*args)
        f = self.root/'tests.json'
        test = self.seed['criteria']['confirmed']['tests'][0]
        f.write_text(json.dumps(dict(version=1,scope_fingerprint=checks['graph']['fingerprint'],
                    checkout_id=checks['map']['checkout_id'],
                    runs=[dict(**test,feature='confirm-booking',status='passed')])))
        verified = self.cli('verify',*args,'--test-results',f.name)['result']
        self.assertIn('inspect_inferred_relations',verified['concerns'])
        self.assertEqual(verified['drift']['relations']['notify']['confidence_counts'],{'INFERRED':1})
        self.assertEqual(verified['disposition'],'needs_attention')
        self.assertFalse(verified['acceptance_proven'])

    def test_graphify_imports_from_is_a_valid_design_relationship(self):
        targets = dict(booking={'file':'src/booking.py'},delivery={'file':'src/notices.py'})
        relation = dict(source='booking',target='delivery',relation='imports_from')
        self.seed_doc(targets=targets,relations={'module':relation})
        result = self.cli('drift',*self.file,'--scope','src')['result']
        self.assertEqual(result['relations']['module']['status'],'observed')

    def test_retry_never_reuses_a_failed_session_or_expands_authorized_roles(self):
        doc = self.seed_doc()
        for first in ({'session':'shared','fresh':False,'response':{}},
                      {'session':'shared','fresh':True}):
            with self.subTest(first=first):
                roles = ['goldfish']
                calls = []
                def transport(packet):
                    calls.append(json.loads(packet['prompt'])['role'])
                    if len(calls)==1:
                        roles.append('intent')
                        return first
                    return dict(session='shared',fresh=True,response=self.response(doc,calls[-1]))
                result = hosts.run_pending(doc,'generic',transport,roles=roles,retries=1)
                self.assertEqual(calls,['goldfish','goldfish'])
                self.assertEqual(result['incomplete'],['goldfish'])
                self.assertEqual(result['spec'],doc)

    def test_save_never_exposes_a_partial_document(self):
        from unittest.mock import patch
        import design_cli
        doc = self.seed_doc()
        name = 'saved.atlas.json'
        before = set(self.root.iterdir())
        recorded = []
        def abort(fd):
            recorded.append((self.root/name).exists())
            raise OSError('simulated interruption')
        fd = os.open(self.root,os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close,fd)
        with patch.object(os,'fsync',abort), self.assertRaises(OSError):
            design_cli.save(fd,name,doc)
        self.assertEqual(recorded,[False])
        self.assertEqual(set(self.root.iterdir()),before)
        design_cli.save(fd,name,doc)
        self.assertEqual(json.loads((self.root/name).read_bytes()),doc)
        self.assertEqual((self.root/name).stat().st_nlink,1)
        self.assertFalse((self.root/name).stat().st_mode & 0o077)

    def test_sdk_rejects_malformed_identifiers_before_dispatch_and_nonstring_pointers(self):
        doc = self.seed_doc()
        sent = []
        with self.assertRaises(ValueError):
            hosts.run_pending(doc | {'project':'invalid project'},'generic',sent.append,roles=['intent'])
        self.assertFalse(sent)
        bad = self.response(doc,'goldfish',True)
        bad['findings'][0]['path'] = ['/goal']
        with self.assertRaises(ValueError):
            design_review.check_response(design_review.request(doc,'goldfish'),bad)

    def test_publication_rechecks_staging_and_preserves_a_competing_file(self):
        import design_cli
        doc = self.seed_doc()
        name = 'race.atlas.json'
        fd = os.open(self.root,os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close,fd)
        def change_staging():
            next(self.root.glob('.atlas-design-*')).write_bytes(b'changed')
        with self.assertRaises(ValueError):
            design_cli.save(fd,name,doc,before_publish=change_staging)
        self.assertFalse((self.root/name).exists())
        def competing_writer():
            (self.root/name).write_bytes(b'other draft')
        with self.assertRaises(FileExistsError):
            design_cli.save(fd,name,doc,before_publish=competing_writer)
        self.assertEqual((self.root/name).read_bytes(),b'other draft')
        self.assertFalse(list(self.root.glob('.atlas-design-*')))
