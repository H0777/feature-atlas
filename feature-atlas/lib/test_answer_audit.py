"""End-to-end v0.8 acceptance tests on isolated source fixtures."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import answer_review
import design_hosts
import panel_score
import prose_claims

ENGINE = Path(__file__).resolve().parents[1]
EXAMPLE = ENGINE / "examples/booking"
if not EXAMPLE.exists():
    EXAMPLE = ENGINE.parent / "examples/booking"


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "booking"
        shutil.copytree(EXAMPLE, self.root)
        self.env = dict(HOME=str(self.home), TMPDIR=str(self.home), PATH="/usr/bin:/bin")
        self.targets = [dict(file="src/notices.py", line=1, label="send_notice")]
        self.body = dict(version=1, targets=self.targets)

    def query(self, data, mode="balanced", *flags, expected=0):
        p = subprocess.run(
            [
                ENGINE / "bin/feature-atlas",
                "audit",
                "--root",
                self.root,
                "--scope",
                "src",
                "--mode",
                mode,
                "--input",
                "-",
                *flags,
            ],
            input=json.dumps(data),
            capture_output=True,
            text=True,
            cwd=self.home,
            env=self.env,
            timeout=60,
        )
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn(p.returncode, expected if isinstance(expected, tuple) else (expected,), p.stderr)
        if p.returncode == 1:
            return p.stderr
        return json.loads(p.stdout)["result"]

    def test_flow_and_strict_binding(self):
        doc = self.query(self.body)
        row = doc["evidence"][0]
        self.assertNotIn("quote", row)
        self.assertTrue(row["flow"]["possible_stub"])
        self.assertEqual(row["flow"]["single_literal"], "true")
        self.assertFalse(row["flow"]["runtime_verified"])
        self.assertNotIn("flow", self.query(self.body, "basic")["evidence"][0])
        template = "src/notices.py:1 send_notice returns True"
        pinned = dict(self.body, packet_id=doc["packet_id"], draft=template)
        self.query(pinned, "strict", expected=2)
        claim = template + " [" + row["id"] + "]"
        approved = self.query(dict(pinned, draft=claim), "strict")
        self.assertTrue(approved["all_supported"])
        self.assertEqual(approved["coverage"]["direct_coverage"], 1)
        for bad in [
            claim + " and the message was sent",
            claim.replace("True", "False"),
            claim.replace("True", "True()"),
            claim + " nonsense",
            claim.replace(row["id"], "E-" + "0" * 24),
        ]:
            self.query(dict(pinned, draft=bad), "strict", expected=2)
        self.query(dict(self.body, draft=claim), "strict", expected=1)

    def test_verified_suggestions_in_two_languages(self):
        req = dict(
            self.body,
            subjects=[["feature_status", "reminder-plan"]],
            targets=[*self.targets, dict(file="src/booking.py", line=4), dict(file="src/absent.py", line=2)],
        )
        for lang in ("en", "ar"):
            packet = self.query(req, "strict", "--suggest", "--include-lines", "--ui-language", lang)
            suggestions = packet["suggestions"]
            self.assertEqual(len(suggestions), 3)
            draft = "\n".join(suggestions)
            self.assertEqual("يعيد" in draft, lang == "ar")
            review = self.query(dict(req, packet_id=packet["packet_id"], draft=draft), "strict")
            self.assertEqual(review["coverage"]["verified"], 3)
        self.assertNotIn("suggestions", self.query(req))

    def test_multilingual_and_unchecked(self):
        text = "تم تنفيذ تسجيل الدخول باستخدام Firebase، وجميع الاختبارات نجحت، والميزة جاهزة للإنتاج. No one ran tests. Fog."
        out = self.query(dict(version=1, draft=text))
        self.assertEqual(out["coverage"]["counts"], dict(unknown=4, unchecked=1))
        self.assertEqual(out["coverage"]["units"], 5)
        self.assertNotIn("Firebase", json.dumps(out))
        self.assertIsNone(out["coverage"]["probability_of_truth"])
        claims = prose_claims.extract('src/main.py:1 = "hello, world. and bye"; src/main.py:2 يعرّف start')
        self.assertEqual([c["kind"] for c in claims], ["citation", "declaration"])
        doc = self.query(
            dict(version=1, draft="الميزة reminder-plan حالتها مخططة. Feature reminder-plan is source.")
        )
        self.assertEqual(doc["coverage"]["counts"], {"supported": 1, "contradicted": 1})
        self.assertTrue(all("conflict_group" in c for c in doc["claims"]))

    def test_freshness_dependency_and_unrelated(self):
        (self.root / "src/spare.py").write_text("x=1")
        req = dict(
            version=1,
            targets=[
                dict(file="src/booking.py", line=3, label="confirm_booking"),
                dict(file="src/spare.py", line=1),
            ],
        )
        first = self.query(req)
        (self.root / "src/notices.py").write_text("def send_notice():\n    return False\n")
        second = self.query(dict(req, memory=first["memory"]))
        self.assertIn(first["evidence"][0]["id"], second["freshness"]["invalidated"])
        self.assertEqual(second["freshness"]["unchanged"], 1)
        self.query(dict(req, packet_id=first["packet_id"]), expected=1)
        first["memory"]["pins"]["map"] = "edited"
        self.query(dict(req, memory=first["memory"]), expected=1)

    def test_report_freshness(self):
        req = dict(version=1, draft="Report confirm-booking tests/test_demo.py sample passed")
        doc = self.query(req)
        self.assertEqual(doc["claims"][0]["state"], "unknown")
        pins = doc["memory"]["pins"]
        row = dict(feature="confirm-booking", file="tests/test_demo.py", test="sample", status="passed")

        def write(runs):
            (self.root / "report.json").write_text(
                json.dumps(
                    dict(version=1, checkout_id=pins["checkout"], scope_fingerprint=pins["scope"], runs=runs)
                )
            )

        write([row])
        report = self.query(req, "balanced", "--test-results", "report.json")
        self.assertEqual(report["claims"][0]["state"], "supported")
        write([row, dict(row, status="failed")])
        mixed = self.query(dict(req, memory=report["memory"]), "balanced", "--test-results", "report.json")
        self.assertEqual(mixed["claims"][0]["state"], "conflict")
        self.assertIn("reports", mixed["freshness"]["changed_fields"])

    def test_branches_and_nested_functions(self):
        (self.root / "src/notices.py").write_text(
            "def send_notice(x):\n    def inner(): return True\n    if x:\n        print(x)\n        return False\n    return x\n"
        )
        out = self.query(dict(self.body, draft="src/notices.py:1 send_notice returns True"))
        flow = out["evidence"][0]["flow"]
        self.assertEqual(flow["branches"], [3])
        self.assertEqual(flow["returns"], [5, 6])
        self.assertEqual(flow["returned_references"], [6])
        self.assertEqual(flow["calls"], [4])
        self.assertEqual(out["claims"][0]["state"], "unknown")

    def test_data_and_call_paths(self):
        (self.root / "src/notices.py").write_text(
            "def send_notice():\n    result = helper()\n    return result\ndef helper():\n    return second()\ndef second():\n    return True\n"
        )
        rec = self.query(self.body)["evidence"][0]
        self.assertEqual(
            rec["flow"]["possible_value_paths"], [dict(assignment=2, returned=3, from_call=True)]
        )
        paths = rec["static_paths"]
        self.assertFalse(paths["execution_proven"])
        self.assertEqual([hop["line"] for hop in paths["paths"][-1]], [4, 6])
        audit = self.query(
            dict(self.body, draft="src/notices.py:1 send_notice calls helper [" + rec["id"] + "]")
        )
        self.assertEqual(audit["coverage"]["counts"], dict(inferred=1))
        self.assertEqual(audit["coverage"]["citation_support_rate"], 0)

    def test_js_automatic_semicolon(self):
        (self.root / "src/example.js").write_text("function run(){return\ntrue;}\n")
        row = self.query(dict(version=1, targets=[dict(file="src/example.js", line=1, label="run")]))[
            "evidence"
        ][0]
        self.assertIsNone(row["flow"]["single_literal"])

    def test_unsafe_and_malformed_inputs(self):
        for body in [
            dict(version=True, draft="hi"),
            {},
            dict(self.body, targets=self.targets * 2),
            dict(self.body, extra="x"),
            dict(self.body, targets=[dict(file="../x.py", line=2)]),
            dict(self.body, draft=" \n"),
            dict(self.body, review={}),
            dict(self.body, memory={}),
            dict(self.body, targets=[dict(file="src/x.py", line=True)]),
        ]:
            self.query(body, expected=1)
        out = self.query(dict(version=1, draft="../outside.py:1 declares fn. other.py:1 declares fn."))
        self.assertFalse(out["all_supported"])
        self.assertEqual(out["coverage"]["counts"], dict(unknown=1, unchecked=1))
        (self.root / "linked.py").symlink_to(self.root / "src/notices.py")
        self.assertFalse(
            self.query(dict(version=1, targets=[dict(file="linked.py", line=1)]))["evidence"][0]["available"]
        )

    def test_review_all_hosts(self):
        p = self.query(self.body)
        draft = "src/notices.py:1 declares send_notice [" + p["evidence"][0]["id"] + "]"
        request = dict(self.body, draft=draft, packet_id=p["packet_id"])
        for host in design_hosts.HOSTS:
            config = dict(harness=host)
            result = self.query(dict(request, review=config), "deep", expected=2)
            review = result["review"]
            self.assertFalse(review["dispatched"])
            self.assertEqual(len(review["handoffs"]), 4)
            replies = [self.reply(h) for h in review["handoffs"]]
            self.assertTrue(
                self.query(dict(request, review=dict(config, responses=replies)), "deep")["all_supported"]
            )
        replies[0]["session"] = replies[1]["session"]
        self.query(dict(request, review=dict(responses=replies)), "deep", expected=1)
        budget = self.query(dict(request, review=dict(max_sessions=1)), "deep", expected=2)
        self.assertEqual(len(budget["review"]["budget_blocked"]), 3)
        self.query(dict(request, draft=draft + "!", review=dict(responses=[replies[1]])), "deep", expected=1)
        self.query(dict(request, review=dict(max_sessions=0)), "deep", expected=1)

    def reply(self, envelope):
        payload = envelope["dispatch"]
        args = payload.get("arguments", payload)
        task = json.loads(args.get("message") or args["prompt"])
        return dict(
            role=task["role"],
            review_id=task["review_id"],
            session="fresh-" + task["review_id"],
            fresh=True,
            findings=[],
        )

    def test_loop_corrects_but_never_overrides_guard(self):
        p = self.query(self.body)
        draft = "src/notices.py:1 send_notice returns False [" + p["evidence"][0]["id"] + "]"
        initial = dict(self.body, draft=draft, packet_id=p["packet_id"])

        def audit(data):
            return self.query(data, "deep", expected=(0, 2))

        cycle = answer_review.review_loop(
            initial, audit, self.reply, lambda s, *_: s.replace("False", "True"), roles=["evidence"]
        )
        self.assertTrue(cycle["result"]["all_supported"])
        self.assertEqual(len(cycle["history"]), 2)
        limited = answer_review.review_loop(
            initial, audit, self.reply, lambda *_: "bad", roles=["evidence"], max_sessions=1
        )
        self.assertFalse(limited["result"]["all_supported"])
        self.assertEqual(len(limited["history"]), 1)


class Panel(unittest.TestCase):
    def test_paired_panel(self):
        row = dict(
            model="m",
            case="p",
            category="negative",
            trial="first",
            lang="ar",
            id="i",
            truth="U",
            answers=dict(plain="Y", v7="U", v8="U", deep="U"),
        )
        data = dict(version=2, baseline="plain", rows=[row, dict(row, case="q", truth="Y")])
        out = panel_score.score(data)
        self.assertEqual(out["overall"]["arms"]["deep"]["unnecessary_abstentions"], 1)
        self.assertEqual(out["overall"]["arms"]["v8"]["corrected"], 1)
        self.assertEqual(out["accuracy_uncertainty"]["arms"]["v7"]["mean_project_gain_pp"], 0)
        self.assertIsNone(out["overall"]["arms"]["deep"]["relative_decisive_error_reduction"])
        for invalid in [
            dict(data, rows=[row, row]),
            dict(data, sessions=[]),
            dict(data, rows=[row, dict(row, model="b", truth="N")]),
            dict(data, baseline="bad"),
            dict(data, rows=[dict(row, answers={"plain": "N"})]),
        ]:
            with self.assertRaises(ValueError):
                panel_score.score(invalid)


if __name__ == "__main__":
    unittest.main()
