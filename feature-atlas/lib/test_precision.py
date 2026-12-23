"""Cross-feature acceptance and negative cases for the optional 0.6.0 surfaces."""

import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import accuracy
import coverage_import as cov
import design_hosts
import design_review
import design_spec
import review_plan
import semantic

ENGINE = Path(__file__).resolve().parents[1]
EXAMPLE = ENGINE / "examples/booking"
if not EXAMPLE.exists():
    EXAMPLE = ENGINE.parent / "examples/booking"


class Precision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "booking"
        shutil.copytree(EXAMPLE, self.root)
        self.env = dict(HOME=str(self.home), TMPDIR=str(self.home), PATH="/usr/bin:/bin")
        self.seed = json.loads((self.root / "design-input.json").read_bytes())

    def cli(self, *args, fail=False):
        p = subprocess.run(
            [ENGINE / "bin/feature-atlas", *args, "--root", self.root],
            env=self.env,
            cwd=self.home,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotIn("Traceback", p.stderr)
        self.assertEqual(p.returncode != 0, fail, p.stderr[:400])
        if fail:
            return p.stderr
        return p.stdout if "interactive" in args or "html" in args else json.loads(p.stdout)

    def git(self, *args):
        return subprocess.check_output(["/usr/bin/git", *args], cwd=self.root, env=self.env, text=True)

    def repo(self):
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", ".")
        self.git("commit", "-qm", "before")

    def write(self, name, obj):
        (self.root / name).write_text(json.dumps(obj))

    def test_inbound_explanation_and_reverse_filter(self):
        args = ["impact", "--file", "src/notices.py", "--scope", "src", "--explain"]
        inbound = self.cli(*args, "--direction", "callers")
        witness = inbound["result"]["impact_paths"][1]
        self.assertEqual(witness["directions"], ["incoming"])
        self.assertIn("explicit_import", witness["steps"][0]["reasons"])
        self.assertEqual(witness["steps"][0]["call_lines"], [4])
        self.assertEqual(witness["strength"], "high")
        self.assertFalse(witness["runtime_verified"])
        self.assertEqual(self.cli(*args, "--direction", "dependencies")["result"]["one_hop_features"], [])
        self.assertEqual(self.cli(*args, "--direction", "callers")["result"], inbound["result"])
        trace = self.cli("explain", "--feature", "confirm-booking", "--scope", "src")
        self.assertTrue(any(e["relation"] == "calls" for e in trace["result"]["explanations"]))

    def test_unresolved_and_suggestions_are_read_only(self):
        path = self.root / "src/x.py"
        path.write_text(
            "class A:\n def run(self): pass\nclass B:\n def run(self): pass\ndef go(x): x.run()\n"
        )
        rows = self.cli("unresolved", "--scope", "src")["result"]["items"]
        self.assertEqual([r["owner"] for r in rows[0]["candidates"]], ["A", "B"])
        self.assertEqual(rows[0]["reason"], "ambiguous_name")
        target = self.root / "src/booking.py"
        target.write_text("\n" + target.read_text())
        old = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        d = self.cli(
            "suggest-bindings",
            "--scope",
            "src",
            "--bindings",
            "feature-atlas-symbols.json",
            "--feature",
            "confirm-booking",
        )["result"]
        self.assertEqual(d["items"][0]["candidates"][0]["line"], 4)
        self.assertFalse(d["written"])
        self.assertEqual(old, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_expected_call_and_test_name_are_not_proof(self):
        self.cli("design", "draft", "--feature", "confirm-booking", "--input", "design-input.json",
                 "--save", "sample.atlas.json")
        args = ("design", "verify", "--spec", "sample.atlas.json", "--analysis", "structural")
        before = self.cli(*args, "--scope", "src")["result"]
        self.assertEqual(before["drift"]["relations"]["notify"]["status"], "observed")
        partial = self.cli(*args, "--scope", "src/booking.py")["result"]
        self.assertEqual(partial["drift"]["relations"]["notify"]["status"], "unresolved_target")
        file = self.root / "src/booking.py"
        file.write_text(file.read_text().replace("return send_notice()", "return True  # send_notice()"))
        after = self.cli(*args, "--scope", "src")["result"]
        relation = after["drift"]["relations"]["notify"]
        self.assertEqual((relation["status"], relation["witnesses"]), ("not_observed", []))
        for result in (before, partial, after):
            self.assertEqual(result["criteria"]["confirmed"]["status"], "unreported")
            self.assertFalse(result["tests_executed"])
            self.assertFalse(result["acceptance_proven"])

    def test_auto_fallback_and_strict_semantic(self):
        d = self.cli("index", "--scope", "src", "--analysis", "auto")
        self.assertEqual(d["graph"]["semantic"]["unavailable"], ["python"])
        self.assertTrue(any("Semantic provider" in w for w in d["warnings"]))
        self.cli("index", "--scope", "src", "--analysis", "semantic", fail=True)
        self.cli("index", "--scope", "src", "--analysis", "semantic", "--semantic-image", "latest", fail=True)
        self.cli(
            "health", "--scope", "src", "--analysis", "structural", "--semantic-image", "latest", fail=True
        )

    def test_labelled_project(self):
        truth = [
            {
                "from": "src/booking.py#confirm_booking",
                "relation": "calls",
                "to": ["src/notices.py#send_notice"],
            }
        ]
        self.write("truth.json", truth)
        self.assertEqual(self.cli("benchmark", "--scope", "src", "--truth", "truth.json")["failure_count"], 0)
        truth[0]["expected_line"] = 77
        self.write("truth.json", truth)
        self.assertFalse(
            self.cli("benchmark", "--scope", "src", "--truth", "truth.json")["checks"]["binding_accuracy"]
        )
        del truth[0]["expected_line"]
        truth[0]["to"] = []
        self.write("truth.json", truth)
        m = self.cli("benchmark", "--scope", "src", "--truth", "truth.json")["metrics"]["overall"]
        self.assertEqual((m["fp"], m["correct_negatives"]), (1, 0))
        self.write("truth.json", truth * 2)
        self.cli("benchmark", "--scope", "src", "--truth", "truth.json", fail=True)

    def test_baseline_cases_include_hard_negatives_and_edits(self):
        r = accuracy.benchmark()
        self.assertTrue(r["edit_detected"] and r["repeat_equal"] and r["edited_equals_clean"])
        self.assertGreaterEqual(r["metrics"]["overall"]["correct_negatives"], 10)
        self.assertEqual(r["failures"], [])
        self.assertTrue(all(r["checks"].values()))

    def test_committed_deletion_retains_callers_and_reports(self):
        self.repo()
        self.git("rm", "-q", "src/notices.py")
        self.git("commit", "-qm", "after")
        d = self.cli(
            "impact",
            "--scope",
            "src",
            "--diff",
            "HEAD~1..HEAD",
            "--semantic",
            "--direction",
            "callers",
            "--explain",
        )
        r = d["result"]
        self.assertEqual(r["removed_call_count"], 1)
        self.assertEqual(r["entries"][0]["before"]["one_hop_features"], ["confirm-booking"])
        self.assertNotIn("after", r["entries"][0])
        self.assertEqual(r["declarations"][0]["change"], "removed")
        self.assertIn("notice-delivery", r["related_features"])

    def test_independent_shortest_paths(self):
        import precision

        parent = {"end": ("x", 1), "x": ("top", 2), "y": ("top", 3), "top": ("start", 4)}
        graph = {"end": {"x", "y"}, "x": {"top"}, "y": {"top"}, "top": {"start"}}
        self.assertEqual(precision.disjoint("end", parent, graph), 1)
        graph.update(y={"other"}, other={"start"})
        self.assertEqual(precision.disjoint("end", parent, graph), 2)

    def test_worktree_missing_explicit_scope(self):
        self.repo()
        shutil.rmtree(self.root / "src")
        for scope, count in [("src", 2), ("src/notices.py", 1)]:
            result = self.cli("impact", "--scope", scope, "--working-tree")["result"]
            self.assertEqual(result["changed_file_count"], count)
            self.assertTrue(all(row["status"] == "removed" for row in result["entries"]))

    def test_staged_and_live_are_distinct(self):
        self.repo()
        file = self.root / "src/notices.py"
        file.write_text("def send_notice(value):\n    return True\n")
        self.git("add", "src/notices.py")
        file.write_text("def send_notice():\n    return False\n")
        (self.root / "src/extra.py").write_text("def extra(): pass")
        args = ["impact", "--scope", "./src/"]
        staged = self.cli(*args, "--staged")["result"]
        live = self.cli(*args, "--working-tree", "--limit", "1")["result"]
        self.assertEqual(staged["changed_file_count"], 1)
        self.assertEqual(staged["declarations"][0]["change"], "signature_changed")
        self.assertEqual((live["changed_file_count"], live["next_offset"]), (2, 1))
        changes = self.cli(*args, "--working-tree")["result"]["declarations"]
        self.assertEqual(
            {(row["after"]["file"], row["change"]) for row in changes},
            {("src/notices.py", "body_changed"), ("src/extra.py", "added")},
        )
        self.assertEqual(self.git("diff", "--cached", "--name-only").strip(), "src/notices.py")
        self.cli(*args, "--working-tree", "--staged", fail=True)

    def test_rename_is_a_candidate_not_a_map_write(self):
        self.repo()
        self.git("mv", "src/notices.py", "src/mail.py")
        result = self.cli("impact", "--scope", "src", "--staged")["result"]
        self.assertEqual(result["declarations"][0]["change"], "possible_move_or_rename")
        self.assertIn("src/notices.py", (self.root / "FEATURES.md").read_text())

    def test_test_and_coverage_join(self):
        (self.root / "tests").mkdir()
        (self.root / "tests/test_booking.py").write_text("def test_one_notice(): pass")
        args = ["--scope", "src", "--scope", "tests", "--analyzer", "auto"]
        indexed = self.cli("index", *args)

        def add(fmt, name, data, **kwargs):
            (self.root / name).write_bytes(data.encode())
            return dict(format=fmt, file=name, sha256=hashlib.sha256(data.encode()).hexdigest(), **kwargs)

        records = [
            add("lcov", "report.info", "SF:src/notices.py\nDA:1,1\nDA:2,0\nend_of_record\n"),
            add(
                "junit",
                "suite.xml",
                '<testsuite><testcase file="tests/test_booking.py" name="test_one_notice"><failure/></testcase></testsuite>',
                feature="confirm-booking",
            ),
        ]
        manifest = dict(
            version=1,
            checkout_id=indexed["map"]["checkout_id"],
            scope_fingerprint=indexed["graph"]["fingerprint"],
            reports=records,
        )
        self.write("reports.json", manifest)
        args.extend(["--coverage", "reports.json"])
        d = self.cli("health", *args)
        self.assertEqual(d["coverage"]["features"]["notice-delivery"]["percent"], 50)
        self.assertIsNone(d["coverage"]["features"]["confirm-booking"]["percent"])
        self.assertEqual(d["result"]["test_plan"]["recommendations"][0]["action"], "rerun_failed")
        self.cli(
            "design",
            "draft",
            "--feature",
            "confirm-booking",
            "--input",
            "design-input.json",
            "--save",
            "draft.atlas.json",
        )
        verified = self.cli("design", "verify", "--spec", "draft.atlas.json", *args)
        self.assertEqual(verified["result"]["criteria"]["confirmed"]["status"], "failed")
        report = self.root / "report.info"
        original = report.read_bytes()
        report.write_text("changed")
        self.cli("health", *args, fail=True)
        report.write_bytes(original)
        (self.root / "src/notices.py").write_text("def send_notice(): pass")
        self.cli("health", *args, fail=True)

    def test_review_plans_and_focused_reports(self):
        self.seed["reviewers"] = list(design_hosts.ROLES)
        prior = design_spec.make("atlas-demo", "confirm-booking", {}, self.seed, design_hosts.ROLES)
        task = design_review.request(prior, "goldfish")
        reply = dict(role="goldfish", review_id=task["review_id"], summary="No gaps", findings=[])
        prior = design_review.record(prior, reply, "one", "generic")
        new = design_spec.make(
            "atlas-demo", "confirm-booking", {}, dict(goal="A revised goal"), design_hosts.ROLES, prior
        )
        self.write("prior.json", prior)
        self.write("current.json", new)
        args = ["design", "plan", "--spec", "current.json", "--previous", "prior.json", "--changed-only"]
        d = self.cli(*args, "--max-sessions", "1")
        self.assertEqual((d["sessions"], len(d["deferred"])), (1, 6))
        job = d["jobs"][0]
        self.assertTrue(job["advisory_only"])
        prompt = json.loads(job["task"]["dispatch"]["prompt"])
        self.assertEqual(prompt["document"], {"goal": "A revised goal"})
        with self.assertRaises(ValueError):
            design_review.record(new, dict(reply, review_id=prompt["review_id"]), "two", "generic")
        self.assertEqual(self.cli(*args, "--max-bytes", "1")["sessions"], 0)
        self.assertEqual(self.cli(*args)["sessions"], 7)
        self.cli("design", "plan", "--spec", "current.json", "--changed-only", fail=True)

    def test_sdk_budgets_include_retries(self):
        d = design_spec.make("atlas-demo", "confirm-booking", {}, self.seed, design_hosts.ROLES)
        calls = []
        result = design_hosts.run_pending(
            d,
            "generic",
            lambda task: calls.append(task),
            roles=["goldfish", "intent"],
            retries=1,
            max_sessions=1,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["incomplete"], ["goldfish", "intent"])
        design_hosts.run_pending(d, "generic", lambda task: calls.append(task), roles=["intent"], max_bytes=1)
        self.assertEqual(len(calls), 1)

    def test_static_and_interactive_reports(self):
        args = ["impact", "--scope", "src", "--file", "src/notices.py"]
        static = self.cli(*args, "--format", "html")
        self.assertNotIn("<script", static)
        text = self.cli(*args, "--format", "interactive", "--ui-language", "ar")
        self.assertIn('dir="rtl"', text)
        self.assertIn("default-src 'none'", text)
        self.assertNotIn("innerHTML", text)
        self.assertNotIn('src="http', text)
        self.assertTrue(text.isascii(), "a shell that re-encodes redirected output must not change the page")
        script = text.split("<script>", 1)[1].rsplit("</script>", 1)[0]
        sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + sha, text)


class Unit(unittest.TestCase):
    def test_all_line_importers(self):
        fixtures = {
            "lcov": "SF:x.py\nDA:1,1",
            "flutter": "SF:x.py\nDA:1,1",
            "coverage.py": '{"files":{"x.py":{"executed_lines":[1],"missing_lines":[]}}}',
            "istanbul": '{"x.py":{"s":{"0":2},"statementMap":{"0":{"start":{"line":1}}}}}',
            "cobertura": '<coverage><class filename="x.py"><lines><line number="1" hits="1"/></lines></class></coverage>',
            "jacoco": '<!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd"><report><package name=""><sourcefile name="x.py"><line nr="1" ci="1"/></sourcefile></package></report>',
            "go": "mode: count\nx.py:1.1,1.7 1 2",
        }
        for fmt, func in cov.IMPORTERS.items():
            self.assertEqual(list(func(fixtures[fmt])), [("x.py", 1, True)])

    def test_untrusted_report_errors(self):
        for raw in ('<!DOCTYPE r [<!ENTITY a "z">]><r>&a;</r>', "<x>", "<x>\0</x>"):
            with self.assertRaises(ValueError):
                cov.xml(raw)
        with self.assertRaises(ValueError):
            list(cov.go("mode: count\nmain.go:1.1,999999.3 1 1"))

    def test_review_merge_retains_ids_and_flags_conflicts(self):
        row = dict(
            id="a",
            path="/goal",
            quote="Evidence",
            issue="Missing",
            action="Add",
            severity="major",
            reviewer="a",
        )
        s = review_plan.reconcile(
            dict(
                findings=[
                    row,
                    dict(row, id="b", reviewer="b"),
                    dict(row, id="c", reviewer="c", severity="minor", action="Remove"),
                ]
            )
        )
        self.assertEqual(s["groups"][0]["members"], ["a", "b"])
        self.assertEqual(len(s["potential_conflicts"]), 1)

    def test_provider_confirms_only_matching_positions(self):
        n = dict(
            id="fn",
            file="a.py",
            label="a()",
            kind="callable",
            line=1,
            name_line=1,
            column=4,
            sites=[dict(line=1, column=9, name="a")],
        )
        g = dict(nodes=[n], edges=[])
        with patch.object(semantic, "invoke", return_value={"python": [[0, "a.py", 1, 4]]}):
            state = semantic.enrich(g, {"a.py": b"def a(): a()"}, "fixture", True)
        self.assertEqual(state["resolved_sites"], 1)
        self.assertEqual(g["edges"][0]["confidence"], "EXTRACTED")
        with patch.object(semantic, "invoke", return_value={"python": None}):
            with self.assertRaises(ValueError):
                semantic.enrich(g, {"a.py": b"def a(): a()"}, "fixture", True)

    def test_registered_providers_use_scoped_utf16_locations(self):
        import semantic_worker
        import sys

        # A real framed stdio session with a deterministic stand-in for each server.
        server = """
import sys,json
while True:
    header=sys.stdin.buffer.readline()
    if not header: break
    assert sys.stdin.buffer.readline().strip()==b''
    packet=json.loads(sys.stdin.buffer.read(int(header.split(b':')[1])))
    if 'id' not in packet: continue
    result={'capabilities':{'definitionProvider':True}}
    if packet['method']=='textDocument/definition':
        doc=packet['params']['textDocument']
        result=[dict(uri=doc['uri'],range={'start':{'line':0,'character':3}})]
    response=json.dumps(dict(id=packet['id'],result=result))
    print('Content-Length:',len(response),end=chr(13)+chr(10)+chr(13)+chr(10))
    print(response,end='',flush=True)
"""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            graph = dict(nodes=[], edges=[])
            inputs = {}
            for lang, (ext, _) in accuracy.SAMPLES.items():
                if lang == "dart":
                    continue
                name = "a." + ext
                inputs[name] = "😀 a a".encode()
                (root / name).write_bytes(inputs[name])
                graph["nodes"].append(
                    dict(
                        id=name,
                        file=name,
                        name_line=1,
                        column=5,
                        kind="callable",
                        sites=[dict(line=1, column=7, name="a")],
                    )
                )

            def invoke(image, payload):
                result = {}
                for key, (cmd, files, queries) in payload["jobs"].items():
                    self.assertEqual(cmd, semantic.PROVIDERS[key])
                    self.assertTrue(all(q[3] == 5 for q in queries))
                    result[key] = semantic_worker.run(
                        [sys.executable, "-IBS", "-c", server], files, queries, root
                    )
                return result

            with patch.object(semantic, "invoke", side_effect=invoke):
                result = semantic.enrich(graph, inputs, "fixture", True)
            self.assertEqual(result["resolved_sites"], 8)
            self.assertEqual(set(result["providers"]), set(semantic.PROVIDERS))
            self.assertEqual(len(graph["edges"]), 8)

    def test_embedded_data_cannot_end_script(self):
        import explorer

        page = explorer.render({"result": {"x": "</script><script>alert(1)</script>"}})
        self.assertNotIn("<script>alert", page)
        self.assertIn(r"\u003c/script", page)

    def test_explorer_page_is_ascii_and_keeps_its_text(self):
        import explorer

        page = explorer.render({"result": {"x": "تأكيد الحجز 😀"}}, "ar")
        self.assertTrue(page.isascii())
        data = page.split('id="payload">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(data)["result"]["x"], "تأكيد الحجز 😀")
        self.assertIn("&#1576;&#1581;&#1579;", page, "Arabic labels outside the script stay readable")
