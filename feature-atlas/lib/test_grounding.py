"""Cross-boundary and failure tests for the optional v1 guard and answer scorer."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import answer_benchmark
import atlas_cache

ENGINE = Path(__file__).resolve().parents[1]
EXAMPLE = ENGINE / "examples/booking"
if not EXAMPLE.exists():
    EXAMPLE = ENGINE.parent / "examples/booking"


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "booking"
        shutil.copytree(EXAMPLE, self.root)
        self.quote = dict(
            kind="citation", id="a", file="src/booking.py", line=4, quote="    return send_notice()"
        )
        self.test = dict(
            kind="test_result",
            id="t",
            feature="confirm-booking",
            file="tests/test_booking.py",
            test="confirm",
            status="passed",
        )

    def cli(self, *args, status=0, raw=None):
        proc = subprocess.run(
            [ENGINE / "bin/feature-atlas", *args, "--root", self.root],
            env=dict(HOME=str(self.home), TMPDIR=str(self.home), PATH="/usr/bin:/bin"),
            cwd=self.home,
            input=raw,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.returncode, status, proc.stderr[:400])
        return json.loads(proc.stdout) if proc.stdout else proc.stderr

    def guard(self, claims, *args, status=0, pins=None):
        return self.cli(
            "guard",
            "--scope",
            "src",
            "--claims",
            "-",
            *args,
            status=status,
            raw=json.dumps(dict(version=1, claims=claims, **(pins or {}))),
        )

    def test_pin_gate_and_changes(self):
        q = self.quote
        pins = self.guard([q])["result"]["pins"]
        self.guard([q], "--strict", status=1)
        self.guard([q], "--strict", "--no-conflicts", pins=pins, status=1)
        self.assertTrue(self.guard([q], "--strict", pins=pins)["result"]["all_supported"])
        for key in pins:
            self.guard([q], pins={key: "old"}, status=1)
        self.guard([self.test], "--strict", pins=pins, status=2)
        (self.root / q["file"]).write_text("pass\n")
        self.guard([q], "--strict", pins=pins, status=1)

    def test_line_endings_and_scope(self):
        (self.root / "src/notice.py").write_bytes("a=1\r\n\t# تأكيد\r\n".encode())
        q = dict(self.quote, file="src/notice.py", line=2, quote="\t# تأكيد")
        doc = self.guard(
            [
                q,
                dict(q, id="b", line=3),
                dict(q, id="c", file="else.py"),
                dict(q, id="d", quote=q["quote"].strip()),
            ]
        )
        self.assertEqual(doc["result"]["counts"], dict(contradicted=2, unknown=1, supported=1))
        self.assertEqual(doc["result"]["conflicts"], [["a", "d"]])
        self.assertNotIn("تأكيد", json.dumps(doc, ensure_ascii=False))
        self.assertFalse(self.guard([q], "--no-conflicts")["result"]["conflicts_checked"])

    def test_validation(self):
        q = self.quote
        for claims in [
            [],
            [q, q],
            [dict(q, kind="shell")],
            [dict(q, file="../x.py")],
            [dict(q, line=True)],
            [dict(q, quote="x\ny")],
            [dict(q, unknown=True)],
            [dict(q, id="bad\n")],
        ]:
            self.guard(claims, status=1)
        args = ["guard", "--scope", "src", "--claims"]
        for raw in ('{"version":1,"version":1}', "x" * (1048577), "[" * 1500):
            self.cli(*args, "-", status=1, raw=raw)
        (self.root / "claims.json").symlink_to(self.root / "feature-atlas.json")
        self.cli(*args, "claims.json", status=1)
        self.cli("health", "--scope", "src", "--claims", "x.json", status=1)
        self.cli("health", "--scope", "src", "--ground", "--snapshot", status=1)

    def test_unknown_and_map(self):
        a = dict(id="planned", kind="feature_status", feature="reminder-plan", status="planned")
        b = dict(id="never", kind="external_execution", test="confirm", executed=False)
        report = self.guard(
            [
                a,
                dict(a, id="source", status="source"),
                b,
                dict(b, id="ran", executed=True),
                self.test,
                dict(id="zero", kind="coverage", file="src/booking.py", percent=0),
            ]
        )
        self.assertEqual(report["result"]["counts"], dict(supported=1, contradicted=1, unknown=4))
        self.assertEqual(len(report["result"]["conflicts"]), 2)
        args = ["trace", "--scope", "src", "--feature", "confirm-booking"]
        self.assertNotIn("grounding", self.cli(*args))
        self.assertEqual(self.cli(*args, "--ground")["grounding"]["external_execution"], "unknown")

    def test_reports_and_mixed_runs(self):
        pins = self.guard([self.test])["result"]["pins"]
        row = {k: self.test[k] for k in ("feature", "file", "test", "status")}
        meta = {k: v for k, v in pins.items() if k != "map_digest"}
        (self.root / "report.json").write_text(json.dumps(dict(version=1, runs=[row], **meta)))
        args = ["--test-results", "report.json"]
        doc = self.guard([self.test], *args)
        self.assertEqual(doc["grounding"]["external_execution"], "unknown")
        self.assertTrue(doc["result"]["all_supported"])
        (self.root / "report.json").write_text(
            json.dumps(dict(version=1, runs=[row, dict(row, status="failed")], **meta))
        )
        self.assertEqual(self.guard([self.test], *args)["result"]["counts"], {"conflict": 1})
        raw = b"SF:src/notices.py\nDA:1,1\nDA:2,0\nend_of_record\n"
        (self.root / "run.info").write_bytes(raw)
        manifest = dict(
            version=1,
            reports=[dict(format="lcov", file="run.info", sha256=hashlib.sha256(raw).hexdigest())],
            **meta,
        )
        (self.root / "cov.json").write_text(json.dumps(manifest))
        c = dict(id="cov", kind="coverage", file="src/notices.py", percent=50)
        self.assertTrue(self.guard([c], "--coverage", "cov.json")["result"]["all_supported"])

    def test_graph(self):
        s = dict(file="src/booking.py", line=3, label="confirm_booking")
        t = dict(file="src/notices.py", line=1, label="send_notice")
        edge = dict(id="edge", kind="edge", source=s, target=t, relation="calls")
        rows = self.guard(
            [
                dict(id="a", kind="declaration", **s),
                dict(id="b", kind="declaration", **dict(t, line=2)),
                edge,
                dict(edge, id="reverse", source=t, target=s),
            ]
        )["result"]["claims"]
        self.assertEqual([r["state"] for r in rows], ["supported", "contradicted", "inferred", "unknown"])
        self.assertFalse(rows[2]["evidence"]["runtime_verified"])

    def test_source_only(self):
        claims = []
        for i, ext in enumerate(sorted(atlas_cache.CODE_SUFFIXES)):
            name = f"src/sample{i}" + ext
            (self.root / name).write_text("example\n")
            claims.append(dict(self.quote, id=str(i), file=name, line=1, quote="example"))
        doc = self.guard(claims, "--source-only")
        self.assertFalse(doc["graph"]["indexed"])
        self.assertEqual(doc["result"]["counts"], {"supported": len(claims)})
        self.guard([self.test], "--source-only", status=1)
        self.guard(claims, "--source-only", "--analyzer", "auto", status=1)
        self.cli("guard", "--scope", "src", "--source-only", "--claims", "-", status=1, raw="{}")

    def test_scores(self):
        r = dict(model="m", case="app", id="q", truth="U", plain="N", atlas="U")
        data = dict(version=1, rows=[r, dict(r, id="q2", truth="N", plain="U", atlas="Y")])
        (self.root / "scores.json").write_text(json.dumps(data))
        out = self.cli("benchmark", "--answers", "scores.json")
        self.assertTrue(out["complete_panel"])
        self.assertEqual(out["overall"]["accuracy_gain_pp"], 50)
        self.assertEqual(out["overall"]["plain"]["unsupported_when_unknown"], 1)
        self.assertEqual(out["overall"]["atlas"]["contradictions"], 1)
        self.cli("benchmark", "--answers", "scores.json", "--truth", "x.json", status=2)
        for rows in [[r, r], [r, dict(r, model="m2", truth="N")], [dict(r, atlas="")], []]:
            with self.assertRaises(ValueError):
                answer_benchmark.score(dict(version=1, rows=rows))
        self.assertIsNone(
            answer_benchmark.score(dict(version=1, rows=[r]))["overall"]["relative_decisive_error_reduction"]
        )


if __name__ == "__main__":
    unittest.main()
