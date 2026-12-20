"""Deterministic bilingual extractors. Unparsed spans always count in the denominator."""

import json
import re
from collections import defaultdict
from grounding import require, result, compare, path

EXTRACTORS = []


def register(fn):
    EXTRACTORS.append(fn)
    return fn


REF = re.compile(r"\s*\[(E-[0-9a-f]{24})\]\s*$")
LOCATION = r"(?P<file>[\w./+-]{1,512}):(?P<line>[1-9]\d{0,8})"
NAME = r"[\w$]{1,120}"
POLICIES = {
    "absolute": r"\b(?:all|always|impossible|never|every|none|no|unused|cannot|nothing|nobody|zero|no[- ]one|only)\b|جميع|دائم[ًا]*|مستحيل|قط\b|أبد|(?:^|\s)(?:لم|لن|ليس|كل|لا|غير مستخدم|صفر)(?:\s|$)",
    "execution": r"\b(?:ran|runs?|executed|passed|failed|delivered|sent|deployed|shipped|production|sends?|guarantees?|works?|coverage|tests?|runtime)\b|شغّل|تشغيل|اختبار|تغطية|الإنتاج|للإنتاج|تم إرسال|يرسل|نجح|فشل",
    "implementation": r"\b(?:uses?|implemented|supports?|exists?|ready|calls?|returns?|defined|depends|contains)\b|يستخدم|منفذ|جاهز|يدعم|يوجد|يستدعي|تعيد|يعيد|تنفيذ|تسجيل الدخول",
}


@register
def located(body):
    m = re.fullmatch(LOCATION + r"\s+(?:=|reads|نصه|نص السطر)\s+(.+)", body)
    if m:
        try:
            value = json.loads(m[3])
        except (ValueError, RecursionError):
            return None
        if isinstance(value, str) and 0 < len(value) <= 2048 and not any(c in value for c in "\0\r\n"):
            return dict(kind="citation", file=m["file"], line=int(m["line"]), quote=value)
    m = re.fullmatch(LOCATION + r"\s+(?:declares|يعرّف|يعرف|تعريف)\s+(" + NAME + r")(?:\(\))?", body)
    if m:
        return dict(kind="declaration", file=m[1], line=int(m[2]), label=m[3])
    m = re.fullmatch(
        r"(?:function |الدالة )?("
        + NAME
        + r")(?:\(\))?\s+(?:is defined at|is declared at|معرفة في|معرّفة في)\s+"
        + LOCATION,
        body,
    )
    if m:
        return dict(kind="declaration", file=m[2], line=int(m[3]), label=m[1])
    m = re.fullmatch(
        LOCATION + r"\s+(" + NAME + r")\s+(returns|calls|يعيد|تُعيد|يستدعي)\s+(" + NAME + r")(?:\(\))?", body
    )
    if m:
        kind = "call_site" if m[4] in ("calls", "يستدعي") else "literal"
        if kind == "literal" and body.endswith("()"):
            return None
        return dict(kind=kind, file=m[1], line=int(m[2]), label=m[3], value=m[5])
    m = re.fullmatch(LOCATION + r"\s+(?:contains|يحوي)\s+(" + NAME + r")", body)
    if m:
        return dict(kind="contains", file=m[1], line=int(m[2]), value=m[3])


@register
def products(body):
    m = re.fullmatch(
        r"(?:Feature|feature|الميزة)\s+([\w.-]{1,80})\s+(?:is|حالتها)\s+(planned|source|مخططة|مرتبطة)", body
    )
    if m:
        return dict(
            kind="feature_status",
            feature=m[1],
            status={"مخططة": "planned", "مرتبطة": "source"}.get(m[2], m[2]),
        )
    m = re.fullmatch(
        r"(?:Report|التقرير)\s+([\w.-]+)\s+([\w./+-]+)\s+([\w.-]+)\s+(passed|failed|skipped)", body
    )
    if m:
        return dict(kind="test_result", feature=m[1], test_file=m[2], test=m[3], status=m[4])
    m = re.fullmatch(r"(?:Coverage|التغطية)\s+([\w./+-]+)\s+(\d{1,3}(?:\.\d{1,2})?)%", body)
    if m and float(m[2]) <= 100:
        return dict(kind="coverage", target=m[1], percent=float(m[2]))


@register
def risk(body):
    for policy, expr in POLICIES.items():
        if re.search(expr, body, re.I):
            return dict(kind=policy)


def units(text):
    # Keep quoted lines intact. Unknown fragments and unsupported qualifiers fail closed.
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        start = 0
        quoted = escaped = False
        for i, c in enumerate(line):
            if escaped:
                escaped = False
                continue
            if c == "\\" and quoted:
                escaped = True
                continue
            if c == '"':
                quoted = not quoted
            if not quoted and (c in ";؛،!?؟" or c in ".," and (i == len(line) - 1 or line[i + 1].isspace())):
                if line[start:i].strip():
                    yield line[start:i].strip()
                start = i + 1
        if line[start:].strip():
            yield line[start:].strip()


def extract(draft):
    rows = []
    cursor = 0
    for raw in units(draft):
        # The format is deliberately conservative. Split ordinary conjunctions in prose only.
        chunks = (
            [raw]
            if '"' in raw
            else re.split(r"\s+(?:and|but|و|لكن)\s+|\s+و(?=(?:جميع|تم |كل |لا |الميزة|الاختبارات))", raw)
        )
        for part in chunks:
            ref = REF.search(part)
            body = (part[: ref.start()] if ref else part).strip()
            body = re.sub(r"^[-*]\s+", "", body)
            claim = None
            for fn in EXTRACTORS:
                claim = fn(body)
                if claim:
                    break
            if not claim:
                claim = dict(kind="unchecked")
            if "file" in claim:
                try:
                    path(claim["file"])
                except ValueError:
                    claim = dict(kind="unchecked")
            start = draft.index(part, cursor)
            cursor = start + len(part)
            rows.append(
                dict(
                    start=start,
                    end=cursor,
                    id="C" + str(len(rows) + 1),
                    span=part,
                    ref=ref[1] if ref else None,
                    **claim,
                )
            )
            require(len(rows) <= 160, "too many claim units")
    require(rows, "no reviewable content")
    return rows


def report_key(c):
    if c["kind"] == "feature_status":
        return ("feature_status", c["feature"])
    if c["kind"] == "test_result":
        return ("test_result", c["feature"], c["test_file"], c["test"])
    if c["kind"] == "coverage":
        return ("coverage", c["target"])


def inspect(c, rec):
    k = c["kind"]
    if k == "unchecked":
        return result("unchecked", "unrecognized_text")
    if k in POLICIES:
        return result(
            "unknown",
            {
                "absolute": "scope_cannot_prove_universal",
                "execution": "runtime_unverified",
                "implementation": "requires_evidence",
            }[k],
        )
    if rec is None:
        return result("unknown", "missing_or_ambiguous_target")
    if not rec["available"]:
        return result("unknown", "missing_evidence")
    if report_key(c):
        if rec.get("mixed"):
            return result("conflict", "mixed_reported_outcomes")
        return compare(
            rec["observed"],
            c.get("status", c.get("percent")),
            "map_record" if k == "feature_status" else "imported_unverified",
        )
    if k == "citation":
        import hashlib

        return compare(rec["sha256"], hashlib.sha256(c["quote"].encode()).hexdigest(), "exact_source_line")
    if k == "contains":
        return compare(c["value"] in rec["_line"], True, "literal_substring")
    if rec.get("declaration", "").removeprefix(".").removesuffix("()") != c["label"]:
        return result("unknown", "unresolved_symbol")
    if k == "declaration":
        return result("supported", "indexed_declaration")
    if k == "call_site":
        for site in rec.get("call_sites", []):
            if site["name"] == c["value"]:
                return result("inferred", "syntactic_call_site", line=site["line"])
        return result("unknown", "no_matching_site")
    if k == "literal":
        literal = rec.get("flow", {}).get("single_literal")
        if literal is not None and c["value"] in (
            "True",
            "False",
            "None",
            "true",
            "false",
            "null",
            "nil",
            "0",
            "1",
        ):
            return compare(
                literal,
                {"nil": "null", "none": "null"}.get(c["value"].lower(), c["value"].lower()),
                "single_return_expression",
            )
        return result("unknown", "no_single_literal_body")
    return result("unchecked", "unregistered_rule")


def verify(claims, records, ev):
    rows = []
    groups = defaultdict(lambda: defaultdict(list))
    for c in claims:
        rk = report_key(c)
        candidates = [
            r
            for r in records
            if (
                tuple(r.get("subject", ())) == rk
                if rk
                else "file" in c
                and (r.get("file"), r.get("line")) == (c["file"], c["line"])
                and (not c.get("label") or not r.get("label") or c["label"] == r["label"])
            )
        ]
        if c["ref"]:
            candidates = [r for r in candidates if r["id"] == c["ref"]]
        rec = candidates[0] if len(candidates) == 1 else None
        if c["ref"] and rec is None:
            verdict = result("contradicted", "invalid_evidence_binding")
        else:
            view = rec
            if rec and c["kind"] == "contains" and rec["available"]:
                view = dict(rec, _line=ev.line(c["file"], c["line"]).decode())
            verdict = inspect(c, view)
        row = dict(
            id=c["id"],
            start=c["start"],
            end=c["end"],
            kind=c["kind"],
            bound=bool(c["ref"] and rec and rec["available"]),
            evidence_id=rec["id"] if rec else None,
            **verdict,
        )
        if rk or c["kind"] in ("literal", "citation"):
            group = rk or (c["kind"], c["file"], c["line"], c.get("label"))
            val = c.get("quote", c.get("value", c.get("percent", c.get("status"))))
            if c["kind"] == "literal":
                val = {"nil": "null", "none": "null"}.get(val.lower(), val.lower())
            groups[group][val].append(row)
        rows.append(row)
    for outcomes in groups.values():
        if len(outcomes) > 1:
            ids = [r["id"] for group in outcomes.values() for r in group]
            for group in outcomes.values():
                for r in group:
                    r["conflict_group"] = ids
    for row in rows:
        row["action"] = (
            "reconcile"
            if "conflict_group" in row
            else "cite"
            if row["state"] == "supported" and not row["bound"]
            else {
                "unknown": "qualify_or_request_evidence",
                "contradicted": "correct",
                "unchecked": "review_manually",
                "inferred": "qualify",
                "conflict": "reconcile",
                "supported": "retain",
            }[row["state"]]
        )
    return rows


def suggest(records, ev, language):
    """Offer only statements that round-trip through the same verifier."""
    ar = language == "ar"
    suggestions = []
    size = 0
    for r in records:
        if not r["available"] or r.get("mixed"):
            continue
        if "subject" in r:
            kind, *parts = r["subject"]
            phrase = " ".join(parts)
            observed = r["observed"]
            if kind == "feature_status":
                body = f"الميزة {phrase} حالتها {observed}" if ar else f"Feature {phrase} is {observed}"
            elif kind == "coverage":
                body = ("التغطية " if ar else "Coverage ") + phrase + f" {observed}%"
            else:
                body = ("التقرير " if ar else "Report ") + phrase + f" {observed}"
        else:
            location = f"{r['file']}:{r['line']} "
            if r.get("declaration"):
                name = r["declaration"].removeprefix(".").removesuffix("()")
                literal = r.get("flow", {}).get("single_literal")
                if literal is not None:
                    body = location + name + (" يعيد " if ar else " returns ") + literal
                else:
                    body = location + ("يعرّف " if ar else "declares ") + name
            elif r.get("quote"):
                body = location + ("نصه " if ar else "= ") + json.dumps(r["quote"], ensure_ascii=False)
            else:
                continue
        statement = body + " [" + r["id"] + "]"
        if size + len(statement.encode()) + 1 > 32768:
            break
        if len(statement) > 3200 or any(c in statement for c in "\n\r\u2028\u2029"):
            continue
        units = extract(statement)
        if len(units) != 1:
            continue
        row = verify(units, [r], ev)[0]
        if row["bound"] and row["state"] == "supported":
            suggestions.append(statement)
            size += len(statement.encode()) + 1
    return suggestions
