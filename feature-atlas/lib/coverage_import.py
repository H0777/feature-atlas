"""Offline report import. Source paths from tools are join keys, never files to open."""

from collections import defaultdict
import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from test_evidence import read_bytes, read_sidecar, json_data, _SOURCE_SUFFIXES
from atlas_cache import _approved_selection, _collect, _fingerprint
import graph_backend


def need(ok):
    if not ok:
        raise ValueError("invalid, stale, oversized or out-of-scope coverage evidence")


def number(value):
    if isinstance(value, str) and re.fullmatch("[0-9]{1,10}", value):
        value = int(value)
    need(type(value) is int and 0 <= value <= 10**10)
    return value


def lcov(raw):
    path = None
    for row in raw.splitlines():
        if row.startswith("SF:"):
            need(not path)
            path = row[3:]
        elif row.startswith("DA:"):
            need(path)
            parts = row[3:].split(",")
            need(2 <= len(parts) <= 3)
            yield path, number(parts[0]), number(parts[1]) > 0
        elif row == "end_of_record":
            path = None


def coverage_py(raw):
    for path, record in json_data(raw.encode())["files"].items():
        for key in ("executed_lines", "missing_lines"):
            for n in record[key]:
                yield path, number(n), key == "executed_lines"


def istanbul(raw):
    for path, record in json_data(raw.encode()).items():
        need(record.get("path", path) == path and record["statementMap"].keys() == record["s"].keys())
        for key, location in record["statementMap"].items():
            yield path, number(location["start"]["line"]), number(record["s"][key]) > 0


def go(raw):
    lines = raw.splitlines()
    need(lines and lines[0] in ("mode: set", "mode: count", "mode: atomic"))
    for row in lines[1:]:
        m = re.fullmatch(r"(.+):(\d+)\.\d+,(\d+)\.\d+ (\d+) (\d+)", row)
        need(m)
        path, start, end, statements, hits = m.groups()
        need(number(start) <= number(end) and number(end) - number(start) < 50000)
        if number(statements):
            for line in range(number(start), number(end) + 1):
                yield path, line, number(hits) > 0


def xml(raw):
    need("\0" not in raw)
    raw = re.sub(r"<!DOCTYPE\s+[\w:.-]+\s+(?:PUBLIC|SYSTEM)\s+[^<>[\]]{1,500}>", "", raw)
    need(not re.search(r"<!\s*(?:ENTITY|DOCTYPE)", raw, re.I))
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("malformed XML report") from exc


def jacoco(raw):
    # Drop only JaCoCo's literal public identifier. No DTD loading.
    raw = raw.replace('<!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">', "", 1)
    for pkg in xml(raw).iter("package"):
        for f in pkg.findall("sourcefile"):
            path = "/".join(x for x in (pkg.attrib["name"], f.attrib["name"]) if x)
            for line in f.findall("line"):
                yield path, number(line.attrib["nr"]), number(line.attrib["ci"]) > 0


def cobertura(raw):
    for item in xml(raw).iter("class"):
        for line in item.findall("./lines/line"):
            yield item.attrib["filename"], number(line.attrib["number"]), number(line.attrib["hits"]) > 0


def junit(raw, rec, inputs):
    tree = xml(raw)
    need(tree.tag in ("testsuites", "testsuite"))
    for case in tree.iter("testcase"):
        name = case.attrib["name"]
        source = case.get("file") or rec.get("test_file")
        path = rec.get("paths", {}).get(source, source)
        need(
            path in inputs
            and Path(path).suffix in _SOURCE_SUFFIXES
            and name.strip() == name
            and 0 < len(name) <= 160
            and name.isprintable()
            and not set(name).intersection("<>" + chr(96) + "\\|")
        )
        status = (
            "failed"
            if any(x.tag in ("error", "failure") for x in case)
            else "skipped"
            if case.find("skipped") is not None
            else "passed"
        )
        yield dict(file=path, test=name, status=status)


IMPORTERS = {
    "lcov": lcov,
    "flutter": lcov,
    "coverage.py": coverage_py,
    "istanbul": istanbul,
    "jacoco": jacoco,
    "cobertura": cobertura,
    "go": go,
}


def load(ctx, root, fd, st, meta, q, related, selected):
    manifest = read_sidecar(fd, ctx.coverage, 256 * 1024)
    need(
        isinstance(manifest, dict)
        and set(manifest) == {"version", "checkout_id", "scope_fingerprint", "reports"}
        and type(manifest["version"]) is int
        and manifest["version"] == 1
        and manifest["checkout_id"] == q.map["checkout_id"]
        and manifest["scope_fingerprint"] == meta["fingerprint"]
    )
    reports = manifest["reports"]
    need(isinstance(reports, list) and 1 <= len(reports) <= 16)
    with _approved_selection(root, ctx.scope, expected_root_stat=st) as (_, p, _, scopes):
        inputs = _collect(p, scopes, graph_backend.SUPPORTED)
    need(_fingerprint(inputs, meta["engine"]) == meta["fingerprint"])
    counts = {p: data.count(b"\n") + int(not data.endswith(b"\n")) for p, data in inputs.items()}
    lines = defaultdict(dict)
    tests = total = units = 0
    formats = []
    for rec in reports:
        need(
            isinstance(rec, dict)
            and set(rec) <= {"format", "file", "sha256", "paths", "feature", "test_file"}
            and isinstance(rec.get("paths", {}), dict)
        )
        fmt = rec["format"]
        formats.append(fmt)
        data = read_bytes(
            fd, rec["file"], 4 << 20, (".json", ".xml", ".info", ".lcov", ".out", ".cov", ".txt")
        )
        total += len(data)
        need(total <= 16 << 20 and hashlib.sha256(data).hexdigest() == rec["sha256"])
        raw = data.decode("utf-8-sig")
        previous = units + tests
        if fmt == "junit":
            fid = rec["feature"]
            need(fid in q.records)
            for run in junit(raw, rec, inputs):
                tests += 1
                need(tests <= 500)
                if fid in related:
                    selected.setdefault(fid, []).append(run)
            need(units + tests > previous)
            continue
        need(fmt in IMPORTERS)
        for path, line, hit in IMPORTERS[fmt](raw):
            units += 1
            name = rec.get("paths", {}).get(path, path)
            need(units <= 250000 and name in counts and 0 < line <= counts[name])
            lines[name][line] = lines[name].get(line, False) or hit
        need(units + tests > previous)

    def summarize(values):
        hit = sum(values)
        return dict(
            covered=hit, measured=len(values), percent=round(100 * hit / len(values), 2) if values else None
        )

    features = {}
    for fid in sorted(related):
        files = {d["file"] for d in q.binding_diagnostics(fid)}
        features[fid] = dict(
            **summarize([hit for p in files for hit in lines.get(p, {}).values()]),
            unmeasured_files=sorted(files - lines.keys()),
        )
    return dict(
        features=features,
        files={k: summarize(list(v.values())) for k, v in lines.items()},
        formats=formats,
        imported_tests=tests,
        level="target_files",
        provenance="imported_unverified",
        fingerprint_matched=True,
        acceptance_proven=False,
        tests_executed=False,
    )
