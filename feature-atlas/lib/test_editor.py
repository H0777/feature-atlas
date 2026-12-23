"""The offline editor and the batch write it proposes, on disposable copies of the demo."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import map_changes

PACKAGE = HERE.parent
# Native Windows has no shell launcher. Use the interpreter and flags that run.py uses there.
CLI = ([str(PACKAGE/'venv/Scripts/python.exe'), '-IB', '-X', 'utf8', str(PACKAGE/'lib/atlas.py')]
       if os.name == 'nt' else [str(PACKAGE/'bin/feature-atlas')])
DEMO = PACKAGE.parent/'examples/booking' if (PACKAGE.parent/'examples/booking').is_dir() else PACKAGE/'examples/booking'
NATIVE = PACKAGE.parent/'scripts/map.py' if (PACKAGE.parent/'scripts/map.py').is_file() else HERE/'living_map.py'
PIN = dict(revision=3, map_digest='0' * 64)


def row(fid, links, **extra):
    return dict(dict(id=fid, title=fid, links=links, status='planned'), **extra)


def proposal(*records, layout=None, project='atlas-demo', base=PIN):
    return dict(version=1, kind=map_changes.KIND, project=project, base=base,
                records=[dict(before=before, after=after) for before, after in records], layout=layout)


class Changes(unittest.TestCase):
    def test_parse_sorts_links_and_rejects_anything_unexpected(self):
        parsed = map_changes.parse(proposal((None, row('a', ['z', '@project']))), 'atlas-demo')
        self.assertEqual(parsed['records'][0]['after']['links'], ['@project', 'z'])
        good = proposal((None, row('a', ['@project'])))
        bad = [None, [], dict(good, extra=1), dict(good, version=True), dict(good, kind='other'),
               dict(good, project='else'), dict(good, base={'revision': 3}), dict(good, records={}),
               dict(good, layout={}), dict(good, layout={'nodes': {'a': [1]}}),
               dict(good, layout={'nodes': {'a': [1.5, 0]}}), dict(good, layout={'nodes': {'a': [10**9, 0]}}),
               proposal((None, row('a', ['@project'], note='x'))),
               proposal((row('b', ['@project']), row('a', ['@project']))),
               proposal((None, row('a', ['@project'])), (None, row('a', ['@project']))),
               proposal((None, row('a', ['@project'], title='x' * 20000)))]
        for value in bad:
            with self.subTest(value=str(value)[:90]), self.assertRaises(ValueError):
                map_changes.parse(value, 'atlas-demo')

    def test_pending_orders_new_links_and_reports_conflicts_and_loops(self):
        store = {'old': row('old', ['@project'])}

        def pending(*records):
            return map_changes.pending(map_changes.parse(proposal(*records), 'atlas-demo'), store, {'@project': 'p'})

        ordered = pending((None, row('a', ['b'])), (None, row('b', ['c'])), (None, row('c', ['old'])))
        self.assertEqual([r['id'] for r in ordered], ['c', 'b', 'a'])
        self.assertEqual(pending((None, store['old'])), [], 'an applied record is skipped')
        with self.assertRaisesRegex(ValueError, 'after the editor opened: old'):
            pending((row('old', ['@project'], title='earlier'), row('old', ['@project'], title='mine')))
        with self.assertRaisesRegex(ValueError, 'after the editor opened: old'):
            pending((None, row('old', ['@project'], title='same new ID elsewhere')))
        with self.assertRaisesRegex(ValueError, 'loop'):
            pending((None, row('a', ['b'])), (None, row('b', ['a'])))
        with self.assertRaisesRegex(ValueError, 'unknown link target'):
            pending((None, row('a', ['nowhere'])))


class Page(unittest.TestCase):
    def test_embedded_project_text_cannot_end_the_script(self):
        import editor
        hostile = '</script><script>alert(1)</script>'
        page = editor.render({'editor': {'project': 'p', 'features': {'a': {'title': hostile}}}, 'warnings': [hostile]})
        self.assertNotIn('<script>alert', page)
        self.assertIn(r'\u003c/script', page)
        self.assertEqual(page.count('</script>'), 2)

    def test_arabic_page_translates_every_known_notice(self):
        import atlas_cache
        import editor

        lib = Path(editor.__file__).parent
        source = "".join((lib / name).read_text(encoding="utf-8") for name in ("atlas.py", "atlas_cache.py"))
        for text in atlas_cache._PUBLIC_NOTICES | set(editor._ARABIC_NOTICES):
            self.assertIn(text, source)
            self.assertNotEqual(editor.notice(text, "ar"), text)
            self.assertEqual(editor.notice(text, "en"), text)
        layout = editor.notice("Saved box positions were ignored: bad file", "ar")
        self.assertNotIn("ignored", layout)
        self.assertTrue(layout.endswith("bad file"))

    def test_only_the_arabic_page_shows_the_translation_and_unknown_notices_stay(self):
        import editor

        known = next(iter(editor._ARABIC_NOTICES))
        document = {"editor": {"project": "p"}, "warnings": [known, "A new notice."]}
        for language, shown in (("ar", editor.notice(known, "ar")), ("en", known)):
            page = editor.render(document, language)
            payload = page.split('id="payload">', 1)[1].split("</script>", 1)[0]
            self.assertEqual(json.loads(payload)["warnings"], [shown, "A new notice."])
            self.assertTrue(page.isascii())


class Editor(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.project = self.home/'booking'
        shutil.copytree(DEMO, self.project)
        self.map = self.project/'FEATURES.md'
        self.layout = self.project/'feature-atlas-layout.json'
        self.original = self.map.read_bytes()

    def run_cli(self, name, *args, data=None):
        env = (dict(os.environ) if os.name == 'nt'
               else dict(PATH='/usr/bin:/bin', HOME=str(self.home), TMPDIR=str(self.home)))
        return subprocess.run([*CLI, name, '--root', str(self.project), *args], env=env,
                              input=json.dumps(data) if data is not None else '',
                              capture_output=True, encoding='utf-8', timeout=60)

    def call(self, name, *args, data=None, bad=False):
        p = self.run_cli(name, *args, data=data)
        if bad:
            self.assertNotEqual(p.returncode, 0, p.stdout[:500])
            self.assertNotIn('Traceback', p.stderr)
            return p.stderr
        self.assertEqual(p.returncode, 0, p.stderr[:800])
        return p.stdout if name == 'editor' else json.loads(p.stdout)

    def page(self, *args):
        html = self.call('editor', *args)
        return html, json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html)[1])

    def apply(self, changes, *args, bad=False, token=True):
        extra = ['--writer-approved', '--expect', self.call('read')['token']] if token else []
        return self.call('apply-changes', '--input', '-', *extra, *args, data=changes, bad=bad)

    def edit(self, **layout):
        """Rename one saved feature, then add two new ones that link to each other one way."""
        _, model = self.page()
        old = model['features']['reminder-plan']
        return proposal(
            (old, dict(old, title='تذكير قبل الموعد')),
            (None, row('digest', ['follow-up'])),
            (None, row('follow-up', ['confirm-booking'], title='متابعة')),
            base=dict(revision=model['revision'], map_digest=model['map_digest']),
            layout={'nodes': layout} if layout else None)

    def test_page_is_offline_read_only_and_carries_no_write_token(self):
        html, model = self.page('--ui-language', 'ar', '--scope', 'src', '--bindings', 'feature-atlas-targets.json')
        self.assertIn('<html lang="ar" dir="rtl">', html)
        self.assertTrue(html.isascii(), 'a shell that re-encodes redirected output must not change the page')
        script = html.split('<script>', 1)[1].rsplit('</script>', 1)[0]
        self.assertIn("script-src 'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(), html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn('token', model)
        self.assertNotRegex(html, r'fa1:[0-9a-f]{64}')
        self.assertEqual(model['map_digest'], hashlib.sha256(self.original).hexdigest())
        self.assertIn('src/booking.py', model['files'])
        self.assertIn(['src/booking.py', 'src/notices.py'], [link[:2] for link in model['code']['links']])
        self.assertTrue(all(t['found'] for t in model['code']['targets']['confirm-booking']))
        self.assertIsNone(self.page()[1]['code'], 'no code layer without an approved scope')
        self.assertEqual(self.map.read_bytes(), self.original)
        self.assertFalse(self.layout.exists())

    def test_preview_writes_nothing_and_approval_publishes_one_batch(self):
        changes = self.edit(**{'digest': [0, 0], 'follow-up': [300, -40], 'gone': [1, 1]})
        preview = self.apply(changes, token=False)['result']
        self.assertFalse(preview['written'])
        self.assertEqual([c['feature'] for c in preview['changes']], ['reminder-plan', 'follow-up', 'digest'])
        self.assertEqual(preview['changes'][0]['title']['after'], 'تذكير قبل الموعد')
        self.assertEqual(self.map.read_bytes(), self.original)
        self.assertFalse(self.layout.exists())

        saved = self.apply(changes)
        self.assertTrue(saved['result']['written'])
        self.assertEqual(saved['map']['revision'], 6)
        self.assertEqual(saved['result']['layout'], {'status': 'written', 'file': 'feature-atlas-layout.json'})
        native = subprocess.run([sys.executable, '-IB', '-X', 'utf8', str(NATIVE), 'check', '--project', 'atlas-demo',
                                 '--map', 'FEATURES.md'], cwd=self.project, capture_output=True, check=True)
        features = json.loads(native.stdout)['features']
        self.assertEqual(features['reminder-plan']['title'], 'تذكير قبل الموعد')
        self.assertEqual(features['digest']['links'], ['follow-up'])
        layout = json.loads(self.layout.read_text(encoding='utf-8'))
        self.assertEqual(layout['nodes'], {'digest': [0, 0], 'follow-up': [300, -40]}, 'unknown boxes are dropped')
        self.assertNotIn(b'300', self.map.read_bytes().split(b'"history"')[1], 'positions stay out of history')
        self.assertEqual(self.page()[1]['layout'], layout['nodes'])

        written = self.map.read_bytes()
        again = self.apply(changes)['result']
        self.assertEqual((again['written'], again['changes'], again['already_applied']), (False, [], 3))
        self.assertEqual(again['layout']['status'], 'unchanged')
        self.assertEqual(self.map.read_bytes(), written)

    def test_refusals_leave_the_map_untouched(self):
        changes = self.edit()
        token = self.call('read')['token']
        for args in (['--writer-approved'], ['--expect', token],
                     ['--writer-approved', '--expect', 'fa1:' + '0' * 64]):
            self.call('apply-changes', '--input', '-', *args, data=changes, bad=True)
        self.call('apply-changes', data=changes, bad=True)
        self.apply(dict(changes, project='another'), bad=True)
        broken = json.loads(json.dumps(changes))
        broken['records'][-1]['after']['title'] = '<b>'
        self.assertIn('invalid title', self.apply(broken, bad=True), 'one bad record refuses the whole batch')
        self.apply(broken, token=False, bad=True)
        lock = self.map.with_name('FEATURES.md.living-map.lock')
        lock.write_text('other writer')
        self.apply(changes, bad=True)
        self.assertEqual(lock.read_text(), 'other writer')
        lock.unlink()
        self.assertEqual(self.map.read_bytes(), self.original)

    def test_an_edit_made_after_the_page_opened_is_never_overwritten(self):
        changes = self.edit()
        current = self.page()[1]['features']['reminder-plan']
        theirs = dict(current, title='someone else')
        self.call('apply', '--writer-approved', '--expect', self.call('read')['token'], data=theirs)
        saved = self.map.read_bytes()
        self.assertIn('after the editor opened: reminder-plan', self.apply(changes, bad=True))
        self.assertEqual(self.map.read_bytes(), saved)
        # An edit to a different feature does not block the batch.
        changes['records'] = changes['records'][1:]
        result = self.apply(changes)['result']
        self.assertTrue(result['written'] and result['map_changed_since_export'])

    def test_new_source_evidence_needs_an_approved_scope_that_contains_it(self):
        _, model = self.page()
        planned = model['features']['reminder-plan']
        claim = dict(planned, status='source', source='src/notices.py')
        changes = proposal((planned, claim), base=dict(revision=3, map_digest=model['map_digest']))
        self.assertEqual(self.apply(changes, token=False)['result']['needs_scope'], ['reminder-plan'])
        self.assertIn('--scope', self.apply(changes, bad=True))
        self.assertIn('no indexed nodes', self.apply(changes, '--scope', 'src/booking.py', bad=True))
        changes['records'][0]['after']['source'] = 'src/missing.py'
        self.apply(changes, '--scope', 'src', bad=True)
        self.assertEqual(self.map.read_bytes(), self.original)
        changes['records'][0]['after']['source'] = 'src/notices.py'
        result = self.apply(changes, '--scope', 'src')['result']
        self.assertTrue(result['written'] and result['source_verified_after_write'])
        self.assertEqual(self.call('trace', '--feature', 'reminder-plan')['result']['product']['status'], 'source')

    def test_layout_never_replaces_a_link_or_a_foreign_file(self):
        outside = self.home/'outside.json'
        outside.write_text('{"keep": true}')
        self.layout.symlink_to(outside)
        result = self.apply(self.edit(digest=[1, 2]))
        self.assertTrue(result['result']['written'], 'the map edit is independent of box positions')
        self.assertEqual(result['result']['layout']['status'], 'failed')
        self.assertTrue(any('positions' in w for w in result['warnings']))
        self.assertTrue(self.layout.is_symlink())
        self.assertEqual(outside.read_text(), '{"keep": true}')

        self.layout.unlink()
        self.layout.write_text('{"keep": true}')
        html = self.run_cli('editor')
        self.assertEqual(html.returncode, 0, html.stderr[:500])
        self.assertIn('Saved box positions were ignored', html.stdout)
        _, model = self.page()
        only = proposal(layout={'nodes': {'digest': [3, 4]}}, base=dict(revision=6, map_digest=model['map_digest']))
        self.assertEqual(self.apply(only)['result']['layout']['status'], 'failed')
        self.assertEqual(self.layout.read_text(), '{"keep": true}')
        self.assertEqual(sorted(p.name for p in self.project.glob('.feature-atlas-*')), [])

    def test_editor_needs_an_existing_map(self):
        self.map.unlink()
        self.assertIn('not initialized', self.call('editor', bad=True))
        self.assertFalse(self.map.exists())


if __name__ == '__main__':
    unittest.main()
