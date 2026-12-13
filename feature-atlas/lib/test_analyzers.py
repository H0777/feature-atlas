"""Exercise the installed grammars inside the actual offline worker."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import analyzers
import dart_backend
import graph_backend
from symbol_graph import AMBIGUOUS, PARTIAL


CASES = {
    'python': ('py', 'class Base:\n def save(self): pass\nclass Other:\n def save(self): pass\n',
               'from .data import Base as B\nclass Form(B): pass\ndef submit():\n Form().save()\n'),
    'typescript': ('ts', 'export class Base {save() {}} export class Other {save() {}}',
                   "import {Base as B} from './data'; class Form extends B {} function submit(p:Form) {p.save()}"),
    'javascript': ('js', 'export class Base {save() {}} export class Other {save() {}}',
                   "import {Base as B} from './data'; class Form extends B {} const submit=()=>new Form().save()"),
    'java': ('java', 'package one; public class Base {public void save(){}} class Other {void save(){}}',
             'package two; import one.Base; class Form extends Base {void submit(Form p){p.save();}}'),
    'kotlin': ('kt', 'package one\nopen class Base {\n fun save() {}\n}\nclass Other {\n fun save() {}\n}\n',
               'package two\nimport one.Base as B\nclass Form : B()\nfun submit() {\n val p = Form()\n p.save()\n}\n'),
    'swift': ('swift', 'class Base {func save() {}}\nclass Other {func save() {}}\n',
              'class Form: Base {}\nfunc submit(_ p: Form) { p.save() }\n'),
    'go': ('go', 'package x\ntype Base struct{}\ntype Other struct{}\nfunc (b Base) save(){}\nfunc (o Other) save(){}\n',
           'package x\ntype Form struct { Base }\nfunc submit(){p := Form{}; p.save()}\n'),
    'rust': ('rs', 'pub struct Base {} impl Base {pub fn save(&self){}} struct Other {} impl Other {fn save(&self){}}',
             'use crate::data::Base as B; fn submit(p: &B){p.save();}'),
}


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def analyze(self, files, names=('auto',)):
        for name, body in files.items():
            p = self.root/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body)
        graph = analyzers.select(names)[1](self.root, list(files))
        self.nodes = {n['id']:n for n in graph['nodes']}
        self.assertEqual(len(self.nodes), len(graph['nodes']))
        self.edges = [(self.nodes[e['source']], e['relation'], self.nodes[e['target']]) for e in graph['edges']]
        return graph

    def test_parallel_languages_resolve_only_the_correct_owner(self):
        files = {}
        for name, (ext, data, main) in CASES.items():
            folder = 'rust/src' if name == 'rust' else name
            files[folder + '/data.' + ext] = data
            files[folder + '/main.' + ext] = main
        if dart_backend.available():
            files['dart/data.dart'] = 'class Base {void save(){}} class Other {void save(){}}'
            files['dart/main.dart'] = "import 'data.dart'; class Form extends Base {} void submit(){ Form().save(); }"
        graph = self.analyze(files)
        self.assertNotIn(PARTIAL, graph['warnings'])
        for lang in {path.split('/')[0] for path in files}:
            with self.subTest(language=lang):
                links = [(s, r, t) for s,r,t in self.edges if s['analyzer'] == lang]
                self.assertTrue(all(t['analyzer'] == lang for s,r,t in links))
                calls = [t for s,r,t in links if r == 'calls' and s['label'].endswith('submit()')]
                self.assertEqual([t['label'] for t in calls], ['.save()'])
                self.assertEqual([s['label'] for s,r,t in links if r == 'contains' and t == calls[0]], ['Base'])
                if lang != 'rust':
                    self.assertTrue(any(r in ('inherits', 'mixes_in') and t['label']=='Base' for s,r,t in links))
                if lang not in ('go', 'swift'):
                    self.assertTrue(any(r == 'imports' for s,r,t in links))

    def test_mixed_extensions_imports_and_unselected_fallback(self):
        self.analyze({'lib.mjs':'export default class Store {save(){}}',
                      'app.tsx':"import S from './lib.mjs'; const run=()=>new S().save()",
                      'other.py':'def save(): pass'}, ['typescript','javascript'])
        self.assertEqual([(s['file'], t['file']) for s,r,t in self.edges if r=='calls'], [('app.tsx','lib.mjs')])
        self.assertTrue(any(n['file']=='other.py' and not n.get('analyzer') for n in self.nodes.values()))

    def test_modules_aliases_and_interface(self):
        self.analyze({'src/notify.py':'def send(): pass',
                      'src/main.py':'from .notify import send as go\ndef submit(): go()\n',
                      'src/repo/r.go':'package repo\nfunc Send() {}\n',
                      'src/ui/m.go':'package ui\nimport x "test/src/repo"\nfunc Submit() { x.Send() }\n',
                      'src/core.ts':'export interface Storage {save():void}',
                      'src/store.ts':"import {Storage} from './core'; class Store implements Storage {save(){}}"})
        self.assertEqual({(s['label'],r,t['label']) for s,r,t in self.edges if r in ('calls','implements')},
                         {('submit()','calls','send()'), ('Submit()','calls','Send()'), ('Store','implements','Storage')})

    def test_unresolved_ambiguous_and_syntax_warnings(self):
        g = self.analyze({'X.java':'class X { void save(String a){} void save(int a){} void go(){this.save(1);} }',
                          'a.py':'class X:\n def save(self): pass\ndef go(obj): obj.save()\n',
                          'b.ts':'function broken( { /* USER_LITERAL */'})
        self.assertFalse(any(r=='calls' for s,r,t in self.edges))
        self.assertNotIn('USER_LITERAL', json.dumps(g))
        self.assertTrue({PARTIAL, AMBIGUOUS}.issubset(g['warnings']))

    def test_java_overloads_by_argument_count(self):
        self.analyze({'Y.java': 'class Y { void save(){}\n void save(int n){}\n void go(){this.save(1);} }'})
        self.assertEqual([t['line'] for s,r,t in self.edges if r == 'calls'], [2])

    def test_instance_fields_and_commonjs(self):
        self.analyze({'m.py': 'class A:\n def save(self): pass\nclass X:\n def __init__(self): self.a=A()\n def submit(self): self.a.save()',
                      'n.js': 'class A {save(){}} class X {constructor(){this.a=new A()} submit(){this.a.save()}}',
                      'm.cjs': 'function send(){}; module.exports = {send};',
                      'main.cjs': "const m=require('./m.cjs'); function go(){m.send()}"})
        self.assertEqual({(s['file'], t['label']) for s,r,t in self.edges if r=='calls'},
                         {('m.py','.save()'), ('n.js','.save()'), ('main.cjs','send()')})

    def test_isolated_backend_import_and_source_shadowing(self):
        probe = ("import runpy,sys; before = sys.path[:]; "
                 "mod = runpy.run_path(sys.argv[1]); "
                 "assert '.java' in mod['SUPPORTED'] and before == sys.path")
        (self.root/'analyzers.py').write_text("raise SystemExit('project module ran')")
        subprocess.run([sys.executable, '-IB', '-c', probe, graph_backend.__file__],
                       cwd=self.root, check=True, timeout=10)
        graph = self.analyze({'plugin_python.py': 'raise SystemExit(1)\\ndef run(): pass',
                              'entry.py': 'from plugin_python import run\\ndef submit(): run()'})
        self.assertTrue(any(e['relation']=='calls' for e in graph['edges']))

    def test_registry_and_cache_keys(self):
        self.assertEqual(set(analyzers.BY_SUFFIX), graph_backend.SUPPORTED)
        self.assertEqual(analyzers.select(['python','go'])[0], analyzers.select(['go','python'])[0])
        self.assertNotEqual(analyzers.select(['python'])[0], analyzers.select(['go'])[0])
        for invalid in ([], ['auto','go'], ['../project'], ['plugin_python']):
            with self.assertRaises(ValueError):
                analyzers.select(invalid)
        with patch.object(dart_backend, 'available', return_value=False):
            with self.assertRaises(ValueError):
                analyzers.select(['dart'])
            with self.assertRaises(ValueError):
                analyzers.select(['auto'], 'app')
            g = self.analyze({'a.dart':'void go(){}', 'a.java':'class A {}'})
            self.assertTrue(any('regex' in w for w in g['warnings']))

    def test_cli_cache_hit_edit_and_switch(self):
        launcher = Path(__file__).resolve().parents[1]/'bin/feature-atlas'
        project = self.root/'project'
        project.mkdir()
        source = project/'app.py'
        source.write_text('def start(): pass\n')
        def run(plugin):
            return json.loads(subprocess.check_output([launcher, 'index', '--root', project,
                '--project','demo','--scope','app.py','--analyzer',plugin],
                env={'HOME':str(self.root), 'TMPDIR':str(self.root), 'PATH':'/usr/bin:/bin'}))
        a,b = run('auto'),run('auto')
        self.assertEqual(a['graph']['analyzers'], ['python'])
        self.assertEqual(b['graph']['cache'], 'hit')
        self.assertEqual(a['warnings'], b['warnings'])
        source.write_text('def renamed(): pass\n')
        c = run('auto')
        self.assertNotEqual(a['graph']['fingerprint'], c['graph']['fingerprint'])
        self.assertEqual(run('go')['graph']['cache'], 'miss')
