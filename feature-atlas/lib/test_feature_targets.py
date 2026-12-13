"""Synthetic regressions for multi-source records and impact explanations."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import bridge
import symbol_bindings


def ledger():
    features = {
        key: dict(id=key, title=key, status='source', source=f'src/{key}.py', links=['@project'])
        for key in ('a', 'b', 'c', 'd')
    }
    features['todo'] = dict(id='todo', title='Todo', status='planned', links=['c'])
    return dict(checkout_id='a' * 64, features=features, incoming={'c': ['todo']}, anchors={})


def graph():
    nodes = [dict(id=key, label=f'{key}()', file=f'src/{key}.py', line=3, kind='callable')
             for key in 'abcd']
    edges = [dict(source=a, target=b, relation='calls', confidence='EXTRACTED')
             for a, b in ('ab', 'cb', 'cd', 'dc')]
    return dict(checkout_id='a' * 64, nodes=nodes, edges=edges)


def exact(key, feature=None, line=3):
    return dict(feature=feature or key, file=f'src/{key}.py', label=f'{key}()', line=line, kind='callable')


class TargetTests(unittest.TestCase):
    def load(self, rows, version=2):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'bindings.json'
            path.write_text(json.dumps(dict(version=version, bindings=rows)))
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                return symbol_bindings.load(fd, path.name)
            finally:
                os.close(fd)

    def test_v2_binds_several_files_and_symbols_and_retains_path_provenance(self):
        rows = [exact('c', 'a'), exact('a'), {'feature': 'a', 'file': 'src/b.py'}]
        q = bridge.Query(ledger(), graph(), self.load(rows))
        trace = q.feature('a')
        self.assertEqual(trace['evidence']['binding'], 'multiple_targets')
        self.assertEqual(trace['evidence']['target_count'], 3)
        self.assertEqual([s['id'] for s in trace['evidence']['symbols']], ['a', 'c', 'b'])
        self.assertEqual(q.impact('src/b.py')['direct_features'], ['a', 'b'])
        self.assertNotIn('a', q.impact('src/b.py')['one_hop_features'])
        self.assertEqual(q.impact('src/c.py', symbol_label='c()')['direct_features'], ['a'])
        uncertain = q.impact('src/b.py', symbol_label='b()')
        self.assertIn('a', uncertain['one_hop_features'])
        self.assertIn('a', uncertain['unbound_file_features'])
        self.assertFalse(trace['acceptance_proven'])
        diagram = bridge.diagram(trace)
        names = {line.split('["')[1][:-2]: line.split('["')[0].strip()
                 for line in diagram.splitlines() if '["' in line}
        for key in 'abc':
            self.assertIn(f'{names[f"src/{key}.py"]} -.->|indexed symbol| {names[key + "#40;#41;"]}', diagram)

    def test_two_symbols_in_a_file_do_not_bind_the_entire_file(self):
        g = graph()
        g['nodes'].extend([dict(id=key, label=f'{key}()', file='src/a.py', line=6, kind='callable')
                           for key in ('second', 'unrelated')])
        rows = [exact('a'), {**exact('a'), 'label': 'second()', 'line': 6}]
        q = bridge.Query(ledger(), g, self.load(rows))
        self.assertEqual(q.feature('a')['evidence']['symbol_count'], 2)
        self.assertEqual(q.impact('src/a.py', symbol_label='second()')['direct_features'], ['a'])
        unrelated = q.impact('src/a.py', symbol_label='unrelated()')
        self.assertEqual((unrelated['direct_features'], unrelated['unbound_file_features']), ([], []))

    def test_primary_remains_visible_and_secondary_outside_scope_is_diagnostic(self):
        q = bridge.Query(ledger(), graph(), self.load([{'feature': 'a', 'file': 'src/extra.py'}]))
        self.assertEqual(q.binding_diagnostics('a'), [
            dict(feature='a', file='src/a.py', status='recorded_file'),
            dict(feature='a', file='src/extra.py', status='no_symbols_in_scope')])
        trace = q.feature('a', limit=1)
        self.assertEqual(trace['evidence']['binding'], 'partial_targets')
        self.assertEqual((trace['evidence']['target_count'], len(trace['evidence']['targets'])), (2, 1))
        self.assertEqual(trace['binding_warnings'][0]['file'], 'src/extra.py')
        self.assertEqual(q.impact('src/a.py', symbol_label='a()')['unbound_file_features'], ['a'])
        self.assertEqual(q.binding_diagnostics('todo'), [])
        self.assertEqual(bridge.Query(ledger()).binding_diagnostics('c')[0]['status'], 'graph_not_requested')

    def test_v2_duplicate_path_aliases_unknown_and_planned_records_rejected(self):
        row = {'feature': 'a', 'file': 'src/a.py'}
        for rows in ([row, {**row, 'file': './src//a.py'}], [exact('a'), exact('a')],
                     [{**row, 'file': 'src/../other.py'}], [{**row, 'line': 2}],
                     [{**exact('a'), 'kind': []}], [{**exact('a'), 'line': True}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.load(rows)
        with self.assertRaises(ValueError):
            self.load([row], version=1)
        for fid in ('todo', 'unknown'):
            with self.assertRaises(ValueError):
                bridge.Query(ledger(), graph(), self.load([{**row, 'feature': fid}]))
        with self.assertRaises(ValueError):
            bridge.Query(ledger(), graph(), self.load([exact('b', 'a')], version=1))

    def test_line_drift_keeps_unverified_candidates_and_tests_despite_display_limit(self):
        rows = [exact('a', line=2), exact('b', line=2)]
        q = bridge.Query(ledger(), graph(), self.load(rows, version=1))
        self.assertEqual(q.binding_diagnostics('a')[0]['suggested_line'], 3)
        with self.assertRaisesRegex(ValueError, 'line 3'):
            q.impact('src/a.py', symbol_label='a()', symbol_line=2)
        self.assertEqual(q.feature('a')['evidence']['symbols'], [])
        impact = q.impact('src/a.py', symbol_label='a()', symbol_line=3, limit=1, include_related=True)
        self.assertEqual(impact['direct_features'], [])
        self.assertEqual(impact['one_hop_features'], [])
        self.assertEqual(impact['stale_binding_features'], ['a'])
        self.assertEqual(impact['counts']['stale_binding'], 2)
        self.assertEqual(impact['binding_warnings'][0]['status'], 'line_changed')
        self.assertEqual(impact['_related_feature_ids'], ['a', 'b'])

    def test_missing_and_ambiguous_symbols_never_guess(self):
        g = graph()
        g['nodes'].append({**g['nodes'][0], 'id': 'second', 'line': 5})
        bindings = {'a': exact('a', line=4), 'b': {**exact('b'), 'label': 'gone()'}}
        q = bridge.Query(ledger(), g, bindings)
        self.assertEqual(q.binding_diagnostics('a')[0]['status'], 'ambiguous_symbol')
        self.assertNotIn('suggested_line', q.binding_diagnostics('a')[0])
        self.assertEqual(q.binding_diagnostics('b')[0]['status'], 'symbol_not_found_in_scope')
        self.assertEqual(q.impact('src/b.py', symbol_label='b()')['stale_binding_features'], ['a', 'b'])
        self.assertEqual(q.feature('a')['evidence']['symbol_count'], 0)

    def test_file_bfs_has_cycles_shortest_paths_and_product_links_separate(self):
        q = bridge.Query(ledger(), graph())
        self.assertEqual(q.impact('src/a.py')['multi_hop_features'], [])
        two = q.impact('src/a.py', depth=2)
        self.assertEqual(two['one_hop_features'], ['b'])
        self.assertEqual(two['multi_hop_features'], ['c'])
        self.assertEqual(two['product_dependents'], ['todo'])
        proof = two['impact_paths'][-1]
        self.assertEqual(proof['files'], ['src/a.py', 'src/b.py', 'src/c.py'])
        self.assertEqual(proof['relations'], ['calls', 'calls'])
        self.assertEqual(proof['directions'], ['outgoing', 'incoming'])
        all_hops = q.impact('src/a.py', depth=5, limit=1, include_related=True)
        self.assertEqual(all_hops['counts']['multi_hop'], 2)
        self.assertEqual(all_hops['counts']['impact_paths'], 4)
        self.assertEqual(all_hops['_related_feature_ids'], ['a', 'b', 'c', 'd', 'todo'])
        for bad in (-1, 0, 6, 2.5, True):
            with self.subTest(depth=bad), self.assertRaises(ValueError):
                q.impact('src/a.py', depth=bad)

    def test_exact_bfs_never_crosses_a_file_container(self):
        g = graph()
        g['nodes'] += [dict(id='file', kind='file', label='a.py', file='src/a.py', line=1),
                       dict(id='sibling', kind='callable', label='other()', file='src/a.py', line=8)]
        g['edges'] += [dict(source='file', target=node, relation='contains') for node in ('a', 'sibling')]
        m = ledger()
        m['features']['sibling'] = {**m['features']['a'], 'id': 'sibling'}
        rows = [exact(key) for key in 'abcd'] + [{**exact('a', 'sibling'), 'label': 'other()', 'line': 8}]
        q = bridge.Query(m, g, self.load(rows))
        impact = q.impact('src/a.py', depth=5, symbol_label='a()', include_related=True)
        self.assertEqual(impact['multi_hop_features'], ['c', 'd'])
        self.assertNotIn('sibling', impact['_related_feature_ids'])
        self.assertEqual([s['id'] for s in impact['impact_paths'][-1]['symbols']], list('abcd'))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / 'project'
        (self.root / 'src').mkdir(parents=True)

    def query(self, cmd, *options, payload=None):
        cli = Path(__file__).resolve().parents[1] / 'bin' / 'feature-atlas'
        proc = subprocess.run(
            [str(cli), cmd, '--root', str(self.root), '--project', 'demo', '--map', 'FEATURES.md', *options],
            input=json.dumps(payload) if payload else None,
            env={'PATH': '/usr/bin:/bin', 'HOME': str(self.home), 'TMPDIR': str(self.home)},
            text=True, capture_output=True, timeout=45)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def initialize(self, sources):
        token = self.query('init', '--writer-approved', '--expect', self.query('read')['token'])['token']
        for key, path in sources.items():
            row = dict(id=key, title=key.title(), links=['@project'], status='source', source=path)
            token = self.query('apply', '--writer-approved', '--expect', token, payload=row)['token']

    def test_two_hop_file_query_and_multiple_targets_under_cli(self):
        (self.root / 'src/first.py').write_text('from middle import connect\n\ndef begin():\n    return connect()\n')
        (self.root / 'src/middle.py').write_text('from last import finish\n\ndef connect():\n    return finish()\n')
        (self.root / 'src/last.py').write_text('def finish():\n    return True\n')
        self.initialize({'first': 'src/first.py', 'delivery': 'src/last.py'})
        (self.root / 'bindings.json').write_text(json.dumps(dict(version=2, bindings=[
            dict(feature='first', file='src/first.py', label='begin()', kind='callable', line=3),
            dict(feature='first', file='src/middle.py')])))
        options = ('--scope', 'src', '--bindings', 'bindings.json')
        before = (self.root / 'FEATURES.md').read_bytes()
        trace = self.query('trace', '--feature', 'first', *options)['result']
        self.assertEqual(trace['evidence']['binding'], 'multiple_targets')
        impact = self.query('impact', '--file', 'src/first.py', '--depth', '2', *options)['result']
        self.assertEqual(impact['multi_hop_features'], ['delivery'])
        self.assertEqual(impact['impact_paths'][-1]['files'], ['src/first.py', 'src/middle.py', 'src/last.py'])
        self.assertEqual(impact['one_hop_features'], [])
        self.assertEqual(self.query('impact', '--file', 'src/middle.py', *options)['result']['direct_features'], ['first'])
        self.assertEqual(before, (self.root / 'FEATURES.md').read_bytes())

    def test_failed_run_survives_stale_binding_in_real_cli(self):
        (self.root / 'src/booking.py').write_text('\ndef book():\n    return True\n')
        self.initialize({'booking': 'src/booking.py'})
        indexed = self.query('index', '--scope', 'src')
        (self.root / 'tests.json').write_text(json.dumps(dict(
            version=1, checkout_id=indexed['map']['checkout_id'],
            scope_fingerprint=indexed['graph']['fingerprint'],
            runs=[dict(feature='booking', test='test_booking', file='src/test_booking.py', status='failed')])))
        (self.root / 'bindings.json').write_text(json.dumps(dict(
            version=2, bindings=[dict(feature='booking', file='src/booking.py', label='book()', kind='callable', line=1)])))
        impact = self.query('impact', '--scope', 'src', '--file', 'src/booking.py', '--symbol', 'book()', '--line', '2',
                     '--bindings', 'bindings.json', '--test-results', 'tests.json')
        self.assertEqual(impact['result']['direct_features'], [])
        self.assertEqual(impact['result']['binding_warnings'][0]['suggested_line'], 2)
        self.assertEqual(impact['test_evidence']['counts']['failed'], 1)
        self.assertEqual(impact['test_evidence']['other_feature_run_count'], 0)
        self.assertFalse(impact['result']['acceptance_proven'])


if __name__ == '__main__':
    unittest.main()
