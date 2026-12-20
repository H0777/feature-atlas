"""Optional offline analyzer tests. Build dart/bin/atlas_dart for integration cases."""
import json
import os
import sys
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import atlas_cache
import dart_backend as dart


class Validation(unittest.TestCase):

    def test_rejects_unsafe_package_names_and_invalid_targets(self):
        for invalid in ('x:y', 'a/b', '../foo', 'Upper', 'a' * 81, ''):
            with self.subTest(package=invalid), self.assertRaises(ValueError):
                dart.for_package(invalid)
        with self.assertRaises(ValueError):
            dart._project({'partial': False, 'nodes': [['other.dart', 'file', 'other.dart', 1]],
                           'edges': []}, {'a.dart'})
        with self.assertRaises(ValueError):
            dart._project({'partial': False, 'nodes': [['a.dart', 'file', 'a.dart', 1]],
                           'edges': [[0, 1, 'calls']]}, {'a.dart'})

    def test_worker_must_match_the_native_platform_and_architecture(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp).resolve() / 'worker'
            headers = {
                ('linux', 'aarch64'): b'\x7fELF\x02\x01' + bytes(12) + b'\xb7\x00',
                ('linux', 'x86_64'): b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\x00',
                ('darwin', 'arm64'): b'\xcf\xfa\xed\xfe\x0c\x00\x00\x01' + bytes(12),
                ('darwin', 'x86_64'): b'\xcf\xfa\xed\xfe\x07\x00\x00\x01' + bytes(12),
            }
            for target, header in headers.items():
                binary.write_bytes(header)
                binary.chmod(0o700)
                for system, machine in headers:
                    with (self.subTest(target=target, host=(system, machine)),
                          mock.patch.object(dart, '_WORKER', binary),
                          mock.patch.object(sys, 'platform', system),
                          mock.patch.object(os, 'uname', create=True, return_value=SimpleNamespace(machine=machine))):
                        self.assertEqual(dart.available(), target == (system, machine))

    @unittest.skipUnless(os.name == 'nt' and dart._WORKER.is_file(), 'native Windows Dart build')
    def test_windows_worker_startup_and_selection(self):
        import win_guard
        result = win_guard.run_dart(dart._WORKER, b'{"probe":true}')
        if result.returncode == 255 and result.stdout.startswith(b'Usage: dartvm'):
            # Known hosted Windows Server restriction. On desktop, a startup
            # failure must fail this test. Never accept other errors.
            self.assertNotEqual(sys.getwindowsversion().product_type, 1)
            self.assertFalse(dart.available())
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                dart.extract(Path.cwd(), ['a.dart'])
        else:
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b'atlas-dart-ready')
            self.assertTrue(dart.available())

    def test_missing_worker_does_not_degrade_silently(self):
        with mock.patch.object(dart, 'available', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                dart.extract(Path('/'), ['a.dart'])


@unittest.skipUnless(dart.available(), 'optional offline Dart analyzer was not built')
class Integration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.root = self.parent / 'project'
        (self.root / 'lib').mkdir(parents=True)

    def write(self, files):
        for name, value in files.items():
            (self.root / name).write_text(value, encoding='utf-8')

    def links(self, graph):
        names = {n['id']: (n['file'], n['label'], n['line']) for n in graph['nodes']}
        return {(names[e['source']], e['relation'], names[e['target']]) for e in graph['edges']}

    def test_calls_are_resolved_by_element_even_when_method_names_collide(self):
        files = {
            'lib/base.dart': 'class Base { void save() {} }\nclass Other { void save() {} }',
            'lib/app.dart': "import 'base.dart';\nclass Form extends Base {}\n"
                            "void submit() { Form().save(); print('NEVER_EMIT_THIS'); }",
        }
        self.write(files)
        result = dart.extract(self.root, list(files))
        self.assertNotIn('NEVER_EMIT_THIS', json.dumps(result))
        self.assertNotIn(dart._PARTIAL, result['warnings'])
        links = self.links(result)
        self.assertIn((('lib/app.dart', 'Form', 2), 'inherits', ('lib/base.dart', 'Base', 1)), links)
        self.assertEqual([link for link in links if link[1] == 'calls'],
                         [(('lib/app.dart', 'submit()', 3), 'calls', ('lib/base.dart', '.save()', 1))])

    def test_package_alias_is_explicit_no_host_files_or_project_metadata(self):
        files = {'lib/app.dart': "import 'package:demo/event.dart';\nvoid run() => fire();",
                 'lib/event.dart': 'void fire() {}'}
        self.write(files)
        metadata = self.root / '.dart_tool'
        metadata.mkdir()
        (metadata / 'package_config.json').write_text(json.dumps(
            {'configVersion': 2, 'packages': [{'name': 'demo', 'rootUri': '../', 'packageUri': 'lib/'}]}))
        unbound = dart.extract(self.root, list(files))
        self.assertIn(dart._PARTIAL, unbound['warnings'])
        self.assertFalse(any(e['relation'] == 'calls' for e in unbound['edges']))
        engine, extract = dart.for_package('demo')
        self.assertNotEqual(engine, dart.ENGINE_ID)
        bound = extract(self.root, list(files))
        self.assertIn((('lib/app.dart', 'run()', 2), 'calls', ('lib/event.dart', 'fire()', 1)),
                      self.links(bound))
        self.assertNotIn(dart._PARTIAL, bound['warnings'])
        limited = extract(self.root, ['lib/app.dart'])
        self.assertIn(dart._PARTIAL, limited['warnings'])
        self.assertFalse(any(e['relation'] == 'calls' for e in limited['edges']))

    def test_mixed_graph_warnings_and_cache_round_trip(self):
        files = {'lib/f.dart': "import 'package:flutter/material.dart';\n"
                              "void run() { local(); }\nvoid local() {}",
                 'lib/main.py': 'def launch(): pass\n'}
        self.write(files)

        def query():
            return atlas_cache.get_index(self.root, 'demo', ['lib'], self.parent / 'cache',
                                         dart.ENGINE_ID, set(dart.SUPPORTED), dart.extract)

        graph, meta = query()
        self.assertEqual(meta['cache'], 'miss')
        self.assertIn('launch()', [node['label'] for node in graph['nodes']])
        self.assertIn((('lib/f.dart', 'run()', 2), 'calls', ('lib/f.dart', 'local()', 3)),
                      self.links(graph))
        self.assertEqual(set(graph['warnings']), {dart._PARTIAL, dart._SCOPE})
        cached, second = query()
        self.assertEqual(second['cache'], 'hit')
        self.assertEqual(graph, cached)
        self.write({'lib/f.dart': 'void run() {}'})
        changed, last = query()
        self.assertEqual(last['cache'], 'miss')
        self.assertNotIn('local()', [node['label'] for node in changed['nodes']])
        self.assertNotIn(dart._PARTIAL, changed['warnings'])

    def test_invalid_syntax_and_symlinks(self):
        self.write({'lib/f.dart': "void broken( { print('BAD_SOURCE'); }"})
        graph = dart.extract(self.root, ['lib/f.dart'])
        self.assertIn(dart._PARTIAL, graph['warnings'])
        self.assertNotIn('BAD_SOURCE', json.dumps(graph))
        if os.name == 'nt':
            os.link(self.root / 'lib/f.dart', self.root / 'lib/copy.dart')
        else:
            (self.root / 'lib/copy.dart').symlink_to(self.root / 'lib/f.dart')
        with self.assertRaises(ValueError):
            dart.extract(self.root, ['lib/copy.dart'])


if __name__ == '__main__':
    unittest.main()
