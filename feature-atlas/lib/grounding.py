"""Bounded checks on typed propositions. Only installed code registers rules."""

from collections import Counter, defaultdict
import hashlib
import re

from bridge import source_key
from test_evidence import json_data, read_sidecar

RULES = {}
LIMIT = 1 << 20


def require(condition, message="invalid claim"):
    if not condition:
        raise ValueError(message)


def read(fd, path, stream):
    if path != "-":
        return read_sidecar(fd, path, LIMIT)
    raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "claims exceed 1 MiB")
    return json_data(raw)


def boundaries(selected, document):
    return dict(
        tests_run_by_atlas=False,
        external_execution="unknown",
        imported_runs=sum(map(len, selected.values())),
        coverage_supplied="coverage" in document,
        missing_result="unknown",
        runtime_behavior="unknown",
        absence_of_link="unknown",
        acceptance_proven=False,
    )


def rule(kind, *fields):
    def install(fn):
        require(kind not in RULES)
        RULES[kind] = (set(fields), fn)
        return fn

    return install


def string(s, limit=180):
    require(isinstance(s, str) and 0 < len(s) <= limit and s.strip() == s and s.isprintable())
    return s


def path(p):
    require(isinstance(p, str) and p == source_key(p))
    return p


def location(c):
    require(type(c["line"]) is int and 0 < c["line"] <= 1000000000)
    return path(c["file"]), c["line"]


def result(state, reason, **facts):
    return dict(state=state, reason=reason, evidence=facts)


def compare(actual, expected, reason, **facts):
    return result("supported" if actual == expected else "contradicted", reason, **facts)


class Evidence:
    def __init__(self, q, inputs, selected, coverage):
        self.q, self.inputs, self.coverage = q, inputs, coverage.get("files", {})
        self.lines = {}
        self.by_name = defaultdict(lambda: defaultdict(list))
        self.runs = defaultdict(set)
        for nid, n in q.nodes.items():
            if n.get("kind") != "file" and n.get("line"):
                label = n["label"]
                short = label.removeprefix(".").removesuffix("()")
                for key in {label, short}:
                    self.by_name[n["file"], key][n["line"]].append(nid)
        for feature, rows in selected.items():
            for row in rows:
                self.runs[feature, row["file"], row["test"]].add(row["status"])
        self.groups = defaultdict(lambda: defaultdict(list))

    def group(self, c, key, value):
        self.groups[c["kind"], key][value].append(c["id"])

    def line(self, p, i):
        if p not in self.lines:
            data = self.inputs[p]
            lines = data.split(b"\n")
            if lines[-1] == b"":
                lines.pop()
            self.lines[p] = lines
        lines = self.lines[p]
        return lines[i - 1].removesuffix(b"\r") if i <= len(lines) else None


@rule("citation", "file", "line", "quote")
def citation(e, c):
    p, i = location(c)
    quote = c["quote"]
    require(isinstance(quote, str) and 0 < len(quote) <= 2048 and not any(x in quote for x in "\n\r\0"))
    e.group(c, (p, i), quote)
    if p not in e.inputs:
        return result("unknown", "outside_index")
    raw = e.line(p, i)
    if raw is None:
        return result("contradicted", "line_out_of_range", file=p, line=i)
    return compare(
        raw, quote.encode(), "exact_source_line", file=p, line=i, sha256=hashlib.sha256(raw).hexdigest()
    )


@rule("declaration", "file", "line", "label")
def declaration(e, c):
    p, i = location(c)
    matches = e.by_name.get((p, string(c["label"])), {})
    if p not in e.inputs:
        return result("unknown", "outside_index")
    if e.line(p, i) is None:
        return result("contradicted", "line_out_of_range", file=p, line=i)
    if len(matches.get(i, [])) == 1:
        return result("supported", "indexed_declaration", file=p, line=i)
    if not matches:
        return result("unknown", "unresolved_symbol")
    if len(matches) > 1 or len(next(iter(matches.values()))) != 1:
        return result("unknown", "ambiguous_symbol", candidate_lines=sorted(matches)[:12])
    # An annotation or decorator can begin an indexed node before its name.
    if c["label"].removeprefix(".").removesuffix("()").encode() in e.line(p, i):
        return result("unknown", "possible_multiline_declaration", candidate_lines=sorted(matches))
    return result("contradicted", "different_indexed_line", file=p, line=next(iter(matches)))


@rule("edge", "source", "target", "relation")
def edge(e, c):
    import precision

    require(c["relation"] in ("calls", "instantiates", "imports", "inherits", "contains"))
    ids = []
    for item in (c["source"], c["target"]):
        require(isinstance(item, dict) and set(item) == {"file", "label", "line"})
        p, i = location(item)
        ids.append(e.by_name.get((p, string(item["label"])), {}).get(i, []))
    if any(len(a) != 1 for a in ids):
        return result("unknown", "unresolved_endpoint")
    src, dst = ids[0][0], ids[1][0]
    for i in e.q.incident.get(src, ()):
        if tuple(e.q.edges[i][:3]) == (src, dst, c["relation"]):
            info = precision.evidence(e.q, i)
            state = "supported" if info["confidence"] == "EXTRACTED" else "inferred"
            return result(state, "static_link", **info)
    return result("unknown", "no_indexed_link")


@rule("feature_status", "feature", "status")
def feature(e, c):
    fid = string(c["feature"], 80)
    require(c["status"] in ("planned", "source"))
    e.group(c, fid, c["status"])
    if fid not in e.q.records:
        return result("unknown", "missing_record")
    status = e.q.records[fid]["status"]
    return compare(status, c["status"], "map_record", status=status)


@rule("test_result", "feature", "file", "test", "status")
def test(e, c):
    key = (string(c["feature"], 80), path(c["file"]), string(c["test"], 160))
    require(c["status"] in ("passed", "failed", "skipped"))
    e.group(c, key, c["status"])
    statuses = e.runs.get(key, set())
    if not statuses:
        return result("unknown", "no_matching_report")
    if len(statuses) > 1:
        return result("conflict", "mixed_reported_outcomes", statuses=sorted(statuses))
    return compare(next(iter(statuses)), c["status"], "imported_unverified", statuses=sorted(statuses))


@rule("coverage", "file", "percent")
def coverage(e, c):
    p = path(c["file"])
    require(type(c["percent"]) in (float, int) and 0 <= c["percent"] <= 100)
    e.group(c, p, c["percent"])
    value = e.coverage.get(p, {}).get("percent")
    if value is None:
        return result("unknown", "unmeasured_file")
    return compare(value, c["percent"], "imported_unverified", percent=value)


@rule("external_execution", "test", "executed")
def external(e, c):
    require(type(c["executed"]) is bool)
    e.group(c, string(c["test"], 160), c["executed"])
    return result("unknown", "execution_history_unverified")


def evaluate(data, q, inputs, selected, document, *, strict=False, conflicts=True):
    pins = dict(
        scope_fingerprint=document["graph"]["fingerprint"],
        checkout_id=document["map"]["checkout_id"],
        map_digest=document["map"]["map_digest"],
    )
    require(
        isinstance(data, dict)
        and set(data) <= set(pins) | {"version", "claims"}
        and type(data.get("version")) is int
        and data["version"] == 1
        and isinstance(data.get("claims"), list)
        and 1 <= len(data["claims"]) <= 500,
        "expected v1 with 1..500 claims",
    )
    for key, value in pins.items():
        require((not strict and key not in data) or data.get(key) == value, "missing or stale " + key)
    e = Evidence(q, inputs, selected, document.get("coverage", {}))
    rows = {}
    for c in data["claims"]:
        require(
            isinstance(c, dict)
            and isinstance(c.get("id"), str)
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", c["id"])
            and c["id"] not in rows,
            "invalid or duplicate claim ID",
        )
        kind = string(c.get("kind"))
        require(kind in RULES, "unknown claim kind")
        keys, fn = RULES[kind]
        require(set(c) == keys | {"id", "kind"}, "unexpected or missing claim fields")
        rows[c["id"]] = dict(id=c["id"], kind=kind, **fn(e, c))
    collisions = []
    if conflicts:
        for values in e.groups.values():
            if len(values) > 1:
                group = sorted(k for ids in values.values() for k in ids)
                collisions.append(group)
                for k in group:
                    rows[k]["conflict_group"] = len(collisions)
    counts = Counter(r["state"] for r in rows.values())
    return dict(
        version=1,
        pins=pins,
        claims=list(rows.values()),
        counts=dict(counts),
        conflicts=collisions,
        conflicts_checked=conflicts,
        all_supported=counts["supported"] == len(rows) and not collisions,
        acceptance_proven=False,
    )


def check(a, fd, root, st, extensions, document, q, selected, stream):
    import atlas_cache

    data = read(fd, a.claims, stream)
    meta = document["graph"]
    with atlas_cache._approved_selection(root, a.scope, expected_root_stat=st) as (_, pinned, _, scopes):
        inputs = atlas_cache._collect(pinned, scopes, extensions)
        require(
            atlas_cache._fingerprint(inputs, meta["engine"]) == meta["fingerprint"], "guard scope changed"
        )
        if a.audit:
            import answer_audit
            out=answer_audit.audit(data,q,inputs,selected,document,a,root,fd)
        else:
            out = evaluate(data, q, inputs, selected, document, strict=a.strict, conflicts=not a.no_conflicts)
        if a.source_only:
            require(
                all(row["kind"] == "citation" for row in out["claims"]),
                "--source-only accepts citations only",
            )
        atlas_cache._verify_live(root, pinned, scopes, extensions, meta["engine"], meta["fingerprint"])
        return out
