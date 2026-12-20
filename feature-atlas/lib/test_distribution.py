"""Contracts for the repository distribution, not a machine's installed copy."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import release


PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parent
DEMO = REPO / 'examples' / 'booking'


class DistributionTests(unittest.TestCase):
    def test_doctor_requires_version_name_and_license_in_the_header(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            skill = root / 'skills/feature-atlas'
            skill.mkdir(parents=True)
            for license_path in (root / 'LICENSE', skill / 'LICENSE'):
                license_path.write_text('MIT License')
            invalid = (
                f'---\nmetadata:\n  version: "{release.VERSION}"\n---\nname: feature-atlas\nlicense: MIT\n',
                f'---\nname: feature-atlas\nlicense: MIT\nversion: "{release.VERSION}"\n---\n',
                f'---\nname: feature-atlas\nlicense: MIT\nmetadata:\n  version: "{release.VERSION}"\n  version: "1.2.3"\n---\n',
                f'---\nname: feature-atlas\nlicense: MIT\nmetadata:\n  version: "{release.VERSION}-rc1"\n---\n',
            )
            for body in invalid:
                (skill / 'SKILL.md').write_text(body)
                with self.subTest(body=body), patch('host_runtime.probe', return_value=(True, 'ok')):
                    state = release.doctor(root / 'feature-atlas')
                    self.assertFalse(state['checks']['skill_matches'])
                    if body == invalid[0]:
                        self.assertFalse(state['checks']['license'])

    def test_optional_runner_template_checks_its_host_architecture(self):
        template=(PACKAGE/'ci/manual-validation.yml').read_text()
        for runner, arch, target in [('macos-15','arm64','macos-arm64'),
                                     ('macos-15-intel','x64','macos-x86_64'),
                                     ('ubuntu-24.04','x64','linux-x86_64'),
                                     ('ubuntu-24.04-arm','arm64','linux-arm64')]:
            self.assertIn(f'runner: {runner}, arch: {arch}, target: {target}', template)
            self.assertTrue((PACKAGE / f'requirements-{target}.lock').is_file())
        self.assertIn('d["target"] == "${{ matrix.target }}"', template)
        self.assertIn('runs-on: windows-2025', template)
        self.assertIn('discover -s feature-atlas/windows', template)
        self.assertIn('workflow_dispatch:', template)
        self.assertNotIn('pull_request:', template)

    def test_skill_is_a_single_self_contained_instructions_package(self):
        skill = REPO / 'skills/feature-atlas'
        self.assertFalse((PACKAGE / 'SKILL.md').exists())
        self.assertEqual({p.relative_to(skill).as_posix() for p in skill.rglob('*') if p.is_file()},
                         {'SKILL.md', 'references/usage-ar.md', 'LICENSE'})
        self.assertFalse(any(p.is_symlink() for p in skill.rglob('*')))
        self.assertEqual((skill / 'LICENSE').read_bytes(), (REPO / 'LICENSE').read_bytes())
        guide = 'references/usage-ar.md'
        self.assertEqual((skill / guide).read_bytes(), (PACKAGE / guide).read_bytes())
        body = (skill / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('\nlicense: MIT\n', body)
        self.assertIn('https://github.com/H0777/feature-atlas', body)

    def test_legacy_map_round_trip(self):
        # Frozen output from the v1 CLI at b78e4d2, with manually owned notes.
        fixture = PACKAGE / 'tests/fixtures/living-v1.md'
        start = '<!-- living-feature-map:v1 BEGIN -->'
        end = '<!-- living-feature-map:v1 END -->'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / 'project'
            root.mkdir()
            path = root / 'map.md'
            path.write_bytes(fixture.read_bytes())

            def cli(cmd, *args, row=None, fail=False):
                result = subprocess.run(
                    [PACKAGE / 'bin/feature-atlas', cmd, '--root', root, '--project', 'demo',
                     '--map', 'map.md', *args], cwd=root, capture_output=True,
                    input=json.dumps(row) if row else '', encoding='utf-8', timeout=20,
                    env={'HOME': str(root.parent), 'TMPDIR': str(root.parent), 'PATH': '/usr/bin:/bin'})
                if fail:
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)

            def parts():
                prefix, block = path.read_text(encoding='utf-8').split(start)
                managed, suffix = block.split(end)
                doc = json.loads(managed.split('```json')[1].split('```')[0])
                return prefix, doc['history'], suffix

            prefix, history, suffix = parts()
            state = cli('read')
            self.assertEqual(state['revision'], 2)
            self.assertEqual(path.read_bytes(), fixture.read_bytes())
            row = dict(history[0]['record'], title='موعد جديد', links=['@VISIT', '@project'])
            write = ('apply', '--writer-approved', '--expect')
            cli(*write, state['map_digest'], row=row, fail=True)
            self.assertEqual(path.read_bytes(), fixture.read_bytes())
            cli(*write, state['token'], row=row)
            before, updated, after = parts()
            self.assertEqual((before, updated[:-1], after), (prefix, history, suffix))
            self.assertEqual(updated[-1]['record'], row)
            product = cli('trace', '--feature', 'visit')['result']['product']
            self.assertEqual(product['incoming'], ['note'])
            self.assertEqual(product['links'], row['links'])
            saved = path.read_bytes()
            cli(*write, state['token'], row=history[0]['record'], fail=True)
            cli(*write, cli('read')['token'], row=row)
            self.assertEqual(cli('check')['revision'], 3)
            self.assertEqual(path.read_bytes(), saved)

    def test_native_engine_is_the_repositorys_original(self):
        original = REPO / 'scripts' / 'map.py'
        atlas_import = PACKAGE / 'lib' / 'living_map.py'
        self.assertTrue(atlas_import.is_file(), 'missing reference to the original map engine')
        self.assertTrue(atlas_import.samefile(original), 'do not maintain a second copy of the map engine')

    def test_launcher_reads_shipped_example_from_another_directory(self):
        launcher = PACKAGE / 'bin' / 'feature-atlas'
        self.assertTrue(os.access(launcher, os.X_OK), 'missing executable repository launcher')
        with tempfile.TemporaryDirectory() as tmp:
            temp = str(Path(tmp).resolve())
            ran = subprocess.run([str(launcher), 'check', '--root', str(DEMO)], cwd=temp,
                                 env={'HOME': temp, 'TMPDIR': temp, 'PATH': '/usr/bin:/bin'},
                                 capture_output=True, text=True, timeout=20)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            model = json.loads(ran.stdout)
            self.assertEqual((model['project'], model['revision'], model['counts']['features']),
                             ('atlas-demo', 3, 3))

    def test_booking_example_traces_real_call_and_reverse_impact_without_writes(self):
        launcher = str(PACKAGE / 'bin' / 'feature-atlas')
        def snapshot():
            return {p.relative_to(DEMO): p.read_bytes() for p in DEMO.rglob('*') if p.is_file()}
        before = snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            temp = str(Path(tmp).resolve())
            def query(command, *args):
                ran = subprocess.run([launcher, command, '--root', str(DEMO), '--scope', 'src', *args],
                                     env={'HOME': temp, 'TMPDIR': temp, 'PATH': '/usr/bin:/bin'}, cwd=temp,
                                     capture_output=True, text=True, timeout=45)
                self.assertEqual(ran.returncode, 0, ran.stderr)
                return json.loads(ran.stdout)
            trace = query('trace', '--feature', 'confirm-booking')
            exact = query('trace', '--feature', 'confirm-booking', '--bindings', 'feature-atlas-symbols.json')
            impact = query('impact', '--file', 'src/notices.py')
            proposal = query('trace', '--feature', 'reminder-plan')
        self.assertEqual((trace['graph']['cache'], impact['graph']['cache']), ('miss', 'hit'))
        calls = {(rel['source']['label'], rel['source']['file'], rel['target']['label'], rel['target']['file'])
                 for rel in trace['result']['code_relations'] if rel['relation'] == 'calls'}
        self.assertIn(('confirm_booking()', 'src/booking.py', 'send_notice()', 'src/notices.py'), calls)
        self.assertEqual(exact['result']['evidence']['binding'], 'recorded_symbol')
        self.assertEqual(exact['result']['evidence']['symbol_count'], 1)
        r = impact['result']
        self.assertEqual((r['direct_features'], r['one_hop_features'], r['product_dependents']),
                         (['notice-delivery'], ['confirm-booking'], ['reminder-plan']))
        self.assertEqual(proposal['result']['product']['status'], 'planned')
        self.assertEqual(proposal['result']['evidence']['symbols'], [])
        self.assertFalse(any(x['result']['acceptance_proven'] for x in (trace, impact, proposal)))
        self.assertEqual(before, snapshot())


if __name__ == '__main__':
    unittest.main()
