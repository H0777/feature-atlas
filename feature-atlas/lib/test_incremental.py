"""Check the real offline parser, byte-based invalidation and full-link parity."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import atlas_cache
import graph_backend
import parse_facts


class Incremental(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.root = self.work / 'project'
        self.src = self.root / 'src'
        self.src.mkdir(parents=True)
        self.caller = self.src / 'caller.py'
        self.callee = self.src / 'notices.py'
        self.caller.write_text('from notices import send\n\ndef book(): return send()\n')
        self.callee.write_text('def send(): return True\n')

    def index(self, cache='cache', engine=graph_backend.ENGINE_ID):
        return atlas_cache.get_index(self.root, 'fixture', ['src'], self.work / cache,
                                     engine, set(graph_backend.SUPPORTED), graph_backend.extract)

    def stored(self):
        return next((self.work / 'cache').rglob('index.json'))

    def test_relink_even_when_the_unchanged_caller_is_reused(self):
        before, cold = self.index()
        self.assertEqual(cold['files_reparsed'], 2)
        self.assertIn('calls', [e['relation'] for e in before['edges']])
        stamp = self.callee.stat()
        self.callee.write_text('def drop(): return True\n')
        os.utime(self.callee, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        after, edit = self.index()
        self.assertEqual((edit['rebuild_strategy'], edit['files_reused'], edit['files_reparsed']),
                         ('incremental', 1, 1))
        self.assertNotIn('calls', [e['relation'] for e in after['edges']])
        self.assertEqual(after, self.index('fresh')[0])
        self.callee.write_text('def send(): return False\n')
        repaired, meta = self.index()
        self.assertEqual(meta['files_reused'], 1)
        self.assertEqual(before, repaired)
        same, hit = self.index()
        self.assertEqual(repaired, same)
        self.assertEqual((hit['cache'], hit['files_reparsed']), ('hit', 0))

    def test_manifest_drift_engine_or_corruption_prevent_reuse(self):
        self.index()
        self.callee.rename(self.src / 'archive.py')
        graph, moved = self.index()
        self.assertEqual(moved['files_reused'], 0)
        self.assertEqual(graph, self.index('alternate')[0])
        self.assertEqual(self.index(engine='changed-engine')[1]['files_reused'], 0)
        saved = self.stored()
        record = json.loads(saved.read_bytes())
        record['incremental']['facts']['src/caller.py']['nodes'][0]['label'] = 'wrong'
        saved.write_text(json.dumps(record))
        self.assertEqual(self.index(engine='changed-engine')[1]['files_reused'], 0)

    def test_strict_fragments_never_store_comments_literals_or_snapshot_locations(self):
        (self.src / 'comment.py').write_text('# TODO: private_comment_text\ndef action(): pass\n')
        self.callee.write_text('def send():\n    """private_docstring_text"""\n    return "private_value_text"\n')
        self.index()
        payload = self.stored().read_bytes()
        for forbidden in (b'private_comment_text', b'private_docstring_text',
                          b'private_value_text', b'.atlas-graphify-', b'snapshot-', str(self.work).encode()):
            self.assertNotIn(forbidden, payload)
        facts = json.loads(payload)['incremental']['facts']
        self.assertNotIn('src/comment.py', facts)
        self.assertIn('src/caller.py', facts)
        self.assertEqual(facts['src/caller.py']['edges'][0]['target_file'], 'src/notices.py')

    def test_selected_languages_and_js_bypass_match_clean_analysis(self):
        samples = {
            'board.dart': 'class Panel {}\nclass Chart extends Panel {}\n',
            'view.kt': 'fun create() = true\n',
            'helper.rs': 'fn run() -> u32 { 1 }\n',
            'panel.swift': 'func render() -> Int { return 1 }\n',
            'display.go': 'package app\nfunc draw() int { return 42 }\n',
            'view.ts': 'export function show() { return true; }\n',
            'ui.js': 'export function update() { return true; }\n',
        }
        for path, body in samples.items():
            (self.src / path).write_text(body)
        self.index()
        self.callee.write_text('def send(): return False\n')
        graph, meta = self.index()
        self.assertEqual(meta['files_reparsed'], 3)
        self.assertEqual(graph, self.index('fresh')[0])
        self.assertTrue(any('regex' in note for note in graph['warnings']))

    def test_partial_graph_retains_warning_until_reparsed(self):
        self.caller.write_text('def broken(\n  return (\n')
        partial, cold = self.index()
        self.assertTrue(any('partial' in w for w in partial.get('warnings', [])))
        self.assertEqual(partial, self.index()[0])
        self.assertNotIn('incremental', json.loads(self.stored().read_bytes()))
        self.callee.write_text('def send(): return False\n')
        after, meta = self.index()
        self.assertEqual(meta['files_reused'], 0)
        self.assertEqual(partial.get('warnings'), after.get('warnings'))

    def test_cache_budget_degrades_to_graph_only(self):
        self.index()
        size = len(self.stored().read_bytes())
        self.callee.write_text('def send(): return None\n')
        with patch.object(atlas_cache, 'MAX_CACHE_BYTES', size - 1):
            self.index()
            self.assertNotIn('incremental', json.loads(self.stored().read_bytes()))
            self.assertEqual(self.index()[1]['cache'], 'hit')

    def test_unrecognized_or_unbounded_facts_are_reparsed(self):
        name = 'src/caller.py'
        node = {'id': 'call', 'source_file': name, 'label': 'call()', 'file_type': 'code'}
        for extra in ({'metadata': {'body': 'raw'}}, {'label': 'x' * 257}, {'text': 'raw'}):
            facts = parse_facts.FileFacts({name: {'nodes': [{**node, **extra}], 'edges': []}},
                                          [name], lambda s: s)
            self.assertIsNone(facts.load(Path(name), self.root))
            self.assertFalse(facts.next)


if __name__ == '__main__':
    unittest.main()
